"""Lot 2 branché sur le pipeline du lot 1 : aiguilleur du canal « api », publication des vols Duffel, recherche
de vols du catalog, 2e collecte sans doublon, fichier de la source de test.

Aucun appel réseau : la réponse Duffel enregistrée (`tests/donnees/duffel/offres_tun_dje.json`) et les pages de
l'API partenaire fictive passent par `httpx.MockTransport` ; jeton et taux factices. Base `voyara_catalog`
réelle, transaction annulée à la fin de chaque test (aucune donnée gardée ni supprimée).

La réponse enregistrée part le 09/12/2026 ; les routes de recherche comparent à l'heure réelle (départ au
plus tôt dans 3 h). Les horaires de la réponse sont donc décalés à J+7, et le connecteur reçoit l'heure réelle.
"""

import copy
import json
from datetime import date, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import func, select

from app.collecte.connecteurs.aiguilleur import ConnecteurApi, verifier_source
from app.collecte.connecteurs.api_partenaire import ConnecteurApiPartenaire
from app.collecte.connecteurs.commun import FUSEAU_TUNIS
from app.collecte.connecteurs.duffel import ConnecteurDuffel
from app.collecte.contrat import SourceDonneesSimple
from app.collecte.erreurs import ConfigurationInvalide
from app.collecte.modeles import OffreImportee, SourceDonneesModele
from app.collecte.planificateur import connecteur_pour, executer_source
from app.collecte.routes import SourceEcriture
from app.models import Flight

DONNEES = Path(__file__).parent / "donnees"
SOURCES_API = Path(__file__).resolve().parents[1] / "app" / "collecte" / "sources" / "api"
FAUX_JETON = "duffel_test_FAUX_JETON_POUR_LES_TESTS_0123456789"
TAUX_TEST = {"date": "2026-12-01", "source": "TEST — taux fictifs, pas la BCT", "taux": {"GBP": 4.0, "EUR": 3.5}}
JOUR_ENREGISTRE = date(2026, 12, 9)  # date de départ des vols de la réponse enregistrée
REF_ZZ1234 = "ZZ1234|TUN|DJE|{jour}T08:00|economy"


@pytest.fixture(autouse=True)
def aucun_reseau(monkeypatch):
    def interdit(*_args, **_kwargs):
        raise AssertionError("appel réseau interdit dans les tests")

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", interdit)


def reponse_duffel(jour: date, supplement: float = 0.0, nouveaux_ids: bool = False) -> dict:
    """Réponse enregistrée, horaires décalés au `jour` voulu ; prix augmentés de `supplement`."""
    corps = json.loads((DONNEES / "duffel" / "offres_tun_dje.json").read_text(encoding="utf-8"))
    decalage = timedelta(days=(jour - JOUR_ENREGISTRE).days)
    for i, offre in enumerate(corps["data"]["offers"]):
        if nouveaux_ids:  # l'id Duffel change à chaque recherche
            offre["id"] = f"off_test_NOUVEL_ID_{i}"
        offre["total_amount"] = f"{float(offre['total_amount']) + supplement:.2f}"
        for segment in offre["slices"][0]["segments"]:
            for champ in ("departing_at", "arriving_at"):
                segment[champ] = (datetime.fromisoformat(segment[champ]) + decalage).isoformat()
    return corps


def aiguilleur(*reponses: dict) -> tuple[ConnecteurApi, list[httpx.Request]]:
    requetes: list[httpx.Request] = []
    file = list(reponses)

    def faux(requete: httpx.Request) -> httpx.Response:
        requetes.append(requete)
        return httpx.Response(200, json=file.pop(0) if len(file) > 1 else file[0])

    duffel = ConnecteurDuffel(transport=httpx.MockTransport(faux), lire_cle=lambda _nom: SecretStr(FAUX_JETON),
                              maintenant=lambda: datetime.now(FUSEAU_TUNIS), attendre=lambda _s: None)
    return ConnecteurApi(duffel=duffel), requetes


def source_duffel(db, confiance="auto", **config) -> SourceDonneesModele:
    configuration = {"connecteur": "duffel", "cle_env": "DUFFEL_TOKEN", "lignes": [["TUN", "DJE"]], "jours": [7],
                     "max_connexions": 0, "frequence_h": 6, "places_par_defaut": 9, "taux_change": TAUX_TEST}
    s = SourceDonneesModele(nom="Duffel (test lot 2)", canal="api", confiance=confiance, frequence_min=360,
                            configuration=configuration | config)
    db.add(s)
    db.flush()
    return s


# --------------------------------------------------------------------------------------------- aiguillage


def test_aiguilleur_enregistre_pour_le_canal_api():
    import app.main  # noqa: F401 — enregistre les connecteurs comme au démarrage du service

    assert isinstance(connecteur_pour("api"), ConnecteurApi)


@pytest.mark.parametrize("configuration, motif", [
    ({"cle_env": "DUFFEL_TOKEN"}, "clé « connecteur » absente"),
    ({"connecteur": "amadeus"}, "connecteur « amadeus » inconnu"),
])
def test_connecteur_absent_ou_inconnu_collecte_en_erreur(db, configuration, motif):
    src = SourceDonneesModele(nom="API sans aiguillage", canal="api", confiance="auto", frequence_min=360,
                              configuration=configuration)
    db.add(src)
    db.flush()
    connecteur, requetes = aiguilleur(reponse_duffel(date.today() + timedelta(days=7)))
    collecte = executer_source(db, src, connecteur=connecteur)
    assert collecte.statut == "erreur" and motif in collecte.erreur
    assert requetes == []  # aucune requête envoyée
    assert db.scalar(select(func.count(OffreImportee.id)).where(OffreImportee.source_id == src.id)) == 0


def test_frequences_incoherentes_refusees(db):
    src = source_duffel(db)
    src.frequence_min = 1440  # frequence_h = 6 → 360 min attendues
    connecteur, requetes = aiguilleur(reponse_duffel(date.today() + timedelta(days=7)))
    collecte = executer_source(db, src, connecteur=connecteur)
    assert collecte.statut == "erreur" and "frequence_min = 1440 alors que frequence_h = 6" in collecte.erreur
    assert requetes == []


def test_cle_connecteur_retiree_avant_le_connecteur():
    """Les configurations Duffel et API partenaire refusent tout champ inconnu : la clé est retirée."""
    connecteur, requetes = aiguilleur(reponse_duffel(date.today() + timedelta(days=7)))
    src = SourceDonneesSimple(id=5, nom="Duffel", canal="api", configuration={
        "connecteur": "duffel", "lignes": [["TUN", "DJE"]], "jours": [7], "taux_change": TAUX_TEST})
    assert connecteur.collecter(src) and len(requetes) == 1


# ------------------------------------------------------------------ critère 1 : vols visibles dans le catalog


def test_vols_duffel_publies_et_visibles_dans_la_recherche(db, client, cle_interne):
    jour = date.today() + timedelta(days=7)
    src = source_duffel(db)
    connecteur, requetes = aiguilleur(reponse_duffel(jour))
    collecte = executer_source(db, src, connecteur=connecteur)

    # 4 offres reçues : A1 et A2 (même vol, le moins cher gardé), B1 (correspondance, max_connexions = 0) et
    # C1 (JPY sans taux) écartés par le connecteur → 1 vol publié. Depuis le lot 6, les 2 rejets du connecteur
    # sont comptés dans lues et rejetees.
    assert collecte.statut == "ok", collecte.erreur
    assert (collecte.lues, collecte.creees, collecte.mises_a_jour, collecte.rejetees) == (3, 1, 0, 2)
    assert len(requetes) == 1
    vol = db.scalar(select(Flight).where(Flight.source_id == src.id))
    assert vol.ref_externe == REF_ZZ1234.format(jour=jour.isoformat())
    assert (vol.numero_vol, vol.aeroport_depart, vol.aeroport_arrivee) == ("ZZ1234", "TUN", "DJE")
    assert vol.prix == 180.0  # 45 GBP × 4,0 (taux TEST)
    assert (vol.places_disponibles, vol.places_totales) == (9, 9)  # places_par_defaut (estimation)
    assert vol.valide_jusqu_au is not None and vol.collecte_le is not None

    publics = client.get("/api/v1/offres/vols", params={"depart": "TUN", "arrivee": "DJE", "jour": jour.isoformat()})
    assert publics.status_code == 200
    trouves = [v for v in publics.json() if v["id"] == vol.id]
    assert len(trouves) == 1 and trouves[0]["prix"] == 180.0

    interne = client.get("/internal/flights/search", headers=cle_interne,
                         params={"origine": "TUN", "destination": "DJE", "date": jour.isoformat()})
    assert interne.status_code == 200
    itineraires = [i for i in interne.json()["items"] if [s["id"] for s in i["segments"]] == [vol.id]]
    assert len(itineraires) == 1
    assert itineraires[0]["escales"] == 0 and itineraires[0]["prix_par_passager"] == 180.0
    assert itineraires[0]["places_restantes"] == 9

    # Groupe de 9 : encore proposé ; 10 passagers dépassent la borne de la route (9), donc rien à tester au-delà.
    groupe = client.get("/internal/flights/search", headers=cle_interne,
                        params={"origine": "TUN", "destination": "DJE", "date": jour.isoformat(), "nb_passagers": 9})
    assert any([s["id"] for s in i["segments"]] == [vol.id] for i in groupe.json()["items"])


def test_source_manuelle_met_les_vols_en_attente(db, client):
    jour = date.today() + timedelta(days=7)
    src = source_duffel(db, confiance="manuelle")
    connecteur, _ = aiguilleur(reponse_duffel(jour))
    collecte = executer_source(db, src, connecteur=connecteur)
    assert (collecte.statut, collecte.en_attente, collecte.creees) == ("ok", 1, 0)
    assert db.scalar(select(func.count(Flight.id)).where(Flight.source_id == src.id)) == 0


# ------------------------------------------------------------------ critère 2 : 2e collecte sans doublon


def test_deuxieme_collecte_met_a_jour_sans_doublon(db):
    jour = date.today() + timedelta(days=7)
    src = source_duffel(db)
    premiere, _ = aiguilleur(reponse_duffel(jour))
    assert executer_source(db, src, connecteur=premiere).creees == 1

    # 2e recherche : nouveaux id Duffel, prix + 5 GBP. Même vol → même ref_externe → mise à jour.
    seconde, _ = aiguilleur(reponse_duffel(jour, supplement=5.0, nouveaux_ids=True))
    collecte = executer_source(db, src, connecteur=seconde)
    assert collecte.statut == "ok", collecte.erreur
    assert (collecte.lues, collecte.creees, collecte.mises_a_jour, collecte.doublons) == (3, 0, 1, 0)
    assert db.scalar(select(func.count(Flight.id)).where(Flight.source_id == src.id)) == 1
    assert db.scalar(select(func.count(OffreImportee.id)).where(OffreImportee.source_id == src.id)) == 1
    vol = db.scalar(select(Flight).where(Flight.source_id == src.id))
    assert vol.prix == 200.0  # (45 + 5) GBP × 4,0
    ligne = db.scalar(select(OffreImportee).where(OffreImportee.source_id == src.id))
    assert ligne.etat == "publiee" and ligne.donnees["details"]["offre_duffel_id"] == "off_test_NOUVEL_ID_0"


# ------------------------------------------------------------------ API partenaire par l'aiguilleur


def test_api_partenaire_aiguillee_jusqu_au_pipeline(db):
    """Les pages fictives ne décrivent pas tous les champs d'un séjour (type, description, localisation) :
    le pipeline reçoit les 4 offres lues (SEJ-001, 002, 004 et 005 : la promotion n'est pas lue ici) et les
    rejette avec un motif, ce qui prouve que l'aiguillage va jusqu'à lui."""
    pages = {p: json.loads((DONNEES / "api_partenaire" / f"{f}.json").read_text(encoding="utf-8"))
             for p, f in (("1", "page_1"), ("2", "page_2"), ("3", "page_3_vide"))}
    requetes: list[httpx.Request] = []

    def faux(requete: httpx.Request) -> httpx.Response:
        requetes.append(requete)
        return httpx.Response(200, json=pages[requete.url.params["page"]])

    partenaire = ConnecteurApiPartenaire(transport=httpx.MockTransport(faux),
                                         lire_cle=lambda _nom: SecretStr("cle-FACTICE"),
                                         maintenant=lambda: datetime.now(FUSEAU_TUNIS), attendre=lambda _s: None)
    src = SourceDonneesModele(nom="Agence fictive (lot 2)", canal="api", confiance="auto", frequence_min=1440,
                              configuration={
                                  "connecteur": "api_partenaire", "url": "https://partenaire.example/v1/offres",
                                  "cle_env": "PARTENAIRE_TEST_CLE", "type_offre": "sejour", "chemin_liste": "data.offres",
                                  "pagination": {"type": "page", "parametre": "page", "max_pages": 5},
                                  "correspondance": {"ref_externe": "id", "titre": "nom", "prix_dt": "tarif.montant",
                                                     "ville": "lieu.ville"},
                                  "details": {"capacite": "capacite"}})
    db.add(src)
    db.flush()
    collecte = executer_source(db, src, connecteur=ConnecteurApi(api_partenaire=partenaire))
    assert collecte.statut == "ok", collecte.erreur
    assert len(requetes) == 3 and (collecte.lues, collecte.rejetees) == (7, 7)  # 4 au pipeline + 3 au connecteur
    motifs = list(db.scalars(select(OffreImportee.motif_rejet).where(OffreImportee.source_id == src.id)))
    assert len(motifs) == 4  # SEJ-005 n'a pas non plus de capacité : « …, localisation, capacite »
    assert all(m.startswith("champs manquants pour un(e) sejour : type, description, localisation") for m in motifs)


# ------------------------------------------------------------------ fichier de la source de test


def test_fichier_de_la_source_duffel_valide_et_prudent():
    from scripts import sources_api, sources_scraping

    fichiers = sorted(SOURCES_API.glob("*.json"))
    assert [f.name for f in fichiers] == ["duffel_test_tun_dje.json"]
    corps = sources_api.lire(fichiers[0])  # règles de la route admin + aiguilleur, sans base
    assert isinstance(corps, SourceEcriture)
    assert (corps.canal, corps.actif, corps.confiance, corps.frequence_min) == ("api", False, "manuelle", 360)
    cfg = corps.configuration
    assert cfg["connecteur"] == "duffel" and cfg["cle_env"] == "DUFFEL_TOKEN"
    assert cfg["lignes"] == [["TUN", "DJE"]] and cfg["max_connexions"] == 0 and cfg["places_par_defaut"] == 9
    assert cfg["taux_change"]["source"].startswith("TEST")
    assert not any(k.lower() in ("token", "jeton", "api_key") for k in cfg)  # seulement le nom de la variable
    assert corps.preuve_autorisation.startswith("API officielle Duffel, compte de test")
    # Le script de scraping d'Ons ne lit pas le sous-dossier api/ (recherche non récursive).
    assert fichiers[0] not in set(sources_scraping.DOSSIER.glob("*.json"))


def test_enregistrement_de_la_source_rejouable(db, capsys):
    from scripts import sources_api

    fichier = SOURCES_API / "duffel_test_tun_dje.json"
    nom = json.loads(fichier.read_text(encoding="utf-8"))["nom"]
    deja = db.scalar(select(SourceDonneesModele).where(SourceDonneesModele.nom == nom))
    premiere = sources_api.enregistrer(db, fichier)
    seconde = sources_api.enregistrer(db, fichier)
    assert premiere.id == seconde.id
    assert (seconde.actif, seconde.confiance, seconde.canal) == (False, "manuelle", "api")
    assert db.scalar(select(func.count(SourceDonneesModele.id)).where(SourceDonneesModele.nom == nom)) == 1
    sortie = capsys.readouterr().out
    assert ("+ source créée" in sortie) == (deja is None) and "= source mise à jour" in sortie


def test_verifier_source_ne_fait_aucun_appel():
    cfg = json.loads((SOURCES_API / "duffel_test_tun_dje.json").read_text(encoding="utf-8"))["configuration"]
    src = SourceDonneesSimple(id=1, nom="Duffel", canal="api", configuration=copy.deepcopy(cfg))
    assert verifier_source(src, frequence_min=360) == "duffel"
    with pytest.raises(ConfigurationInvalide, match="frequence_min = 60"):
        verifier_source(src, frequence_min=60)
