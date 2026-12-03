"""Connecteur Duffel (lot 2) : conversion, référence stable, erreurs, clé — sans aucun appel réseau.

Les réponses viennent de `tests/donnees/duffel/` (construites d'après la documentation Duffel v2, signalées
dans chaque fichier) et passent par `httpx.MockTransport`. Le jeton est factice, les taux de change aussi
(marqués « TEST »). Un garde-fou fait échouer tout vrai appel HTTP.
"""

import copy
import json
from datetime import datetime, timedelta
from pathlib import Path

import httpx
import pytest
from pydantic import SecretStr

from app.collecte import OffreNormalisee, SourceDonneesSimple
from app.collecte.cles import lire_cle
from app.collecte.connecteurs.commun import FUSEAU_TUNIS
from app.collecte.connecteurs.duffel import ConnecteurDuffel
from app.collecte.erreurs import (
    AuthentificationRefusee,
    CleAbsente,
    ConfigurationInvalide,
    DelaiDepasse,
    QuotaAtteint,
    ReponseInvalide,
    RequeteRefusee,
    SourceIndisponible,
)
from app.models import Flight

DONNEES = Path(__file__).parent / "donnees" / "duffel"
FAUX_JETON = "duffel_test_FAUX_JETON_POUR_LES_TESTS_0123456789"
TAUX_TEST = {"date": "2026-12-01", "source": "TEST — taux fictifs, pas la BCT", "taux": {"GBP": 4.0, "EUR": 3.5}}
MAINTENANT = datetime(2026, 12, 2, 10, 0, tzinfo=FUSEAU_TUNIS)
COLONNES_FLIGHTS = ("compagnie", "numero_vol", "aeroport_depart", "aeroport_arrivee", "ville_depart",
                    "ville_arrivee", "depart_le", "arrivee_le", "classe")


@pytest.fixture(autouse=True)
def aucun_reseau(monkeypatch):
    def interdit(*_args, **_kwargs):
        raise AssertionError("appel réseau interdit dans les tests")

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", interdit)


def test_garde_fou_reseau_actif():
    """Preuve que le garde-fou bloque un vrai appel HTTP (avant toute connexion)."""
    with pytest.raises(AssertionError, match="appel réseau interdit"):
        httpx.get("https://api.duffel.com/air/airlines")


def charger(nom: str) -> dict:
    return json.loads((DONNEES / nom).read_text(encoding="utf-8"))


def source(**config) -> SourceDonneesSimple:
    base = {"lignes": [["TUN", "DJE"]], "jours": [7], "taux_change": TAUX_TEST}
    return SourceDonneesSimple(id=3, nom="Duffel (test)", canal="api", configuration=base | config)


class FauxDuffel:
    """Transport simulé : enregistre chaque requête et renvoie les réponses prévues, dans l'ordre."""

    def __init__(self, *reponses):
        self.reponses = list(reponses)
        self.requetes: list[httpx.Request] = []

    def __call__(self, requete: httpx.Request) -> httpx.Response:
        self.requetes.append(requete)
        reponse = self.reponses.pop(0) if len(self.reponses) > 1 else self.reponses[0]
        if isinstance(reponse, Exception):
            raise reponse
        if isinstance(reponse, httpx.Response):
            return reponse
        return httpx.Response(200, json=reponse)


def connecteur(faux: FauxDuffel, jeton: str = FAUX_JETON, maintenant: datetime = MAINTENANT,
               attentes: list | None = None) -> ConnecteurDuffel:
    return ConnecteurDuffel(transport=httpx.MockTransport(faux), lire_cle=lambda _nom: SecretStr(jeton),
                            maintenant=lambda: maintenant,
                            attendre=attentes.append if attentes is not None else lambda _s: None)


def par_ref(offres: list[OffreNormalisee]) -> dict[str, OffreNormalisee]:
    return {o.ref_externe: o for o in offres}


# ---------------------------------------------------------------------------------------------- conversion


def test_vol_direct_converti_et_tarif_le_moins_cher_garde():
    resultat = connecteur(FauxDuffel(charger("offres_tun_dje.json"))).collecter_detaille(source())
    offres = par_ref(resultat.offres)
    assert len(resultat.offres) == 2  # A1 et A2 = même vol (le moins cher gardé) ; B1 ; C1 écartée
    vol = offres["ZZ1234|TUN|DJE|2026-12-09T08:00|economy"]
    assert vol.type_offre == "vol" and vol.source_id == 3 and vol.source_url is None
    assert vol.prix_dt == 180.0  # 45 GBP × 4,0 (taux TEST), et non 62 GBP
    assert vol.prix_promo_dt is None
    assert vol.ville == "Djerba"
    assert vol.titre == "Duffel Airways ZZ1234 · TUN → DJE · 09/12 08:00"
    assert vol.collecte_le == MAINTENANT
    assert vol.valide_jusqu_au == MAINTENANT + timedelta(hours=12)  # 2 × fréquence (6 h)
    d = vol.details
    assert d["compagnie"] == "Duffel Airways" and d["numero_vol"] == "ZZ1234"
    assert (d["aeroport_depart"], d["aeroport_arrivee"]) == ("TUN", "DJE")
    assert (d["ville_depart"], d["ville_arrivee"]) == ("Tunis", "Djerba")
    assert (d["depart_le"], d["arrivee_le"]) == ("2026-12-09T08:00:00", "2026-12-09T09:05:00")
    assert d["classe"] == "economy" and d["classe_duffel"] == "economy"
    assert d["places_disponibles"] is None and d["places_estimees"] is False  # sans places_par_defaut
    assert d["escales"] == 0
    assert d["offre_duffel_id"] == "off_test_A1"
    assert d["offre_expire_le"] == "2026-12-02T09:30:00.000Z"
    assert (d["montant_origine"], d["devise_origine"]) == (45.0, "GBP")
    assert d["taux_change"] == {"valeur": 4.0, "date": "2026-12-01", "source": TAUX_TEST["source"]}
    assert d["mode_test"] is True
    json.dumps(vol.model_dump(mode="json"))  # entièrement sérialisable (file offres_importees du lot 1)


def test_vol_avec_correspondance():
    offres = connecteur(FauxDuffel(charger("offres_tun_dje.json"))).collecter(source())
    ref = "ZZ501|TUN|MIR|2026-12-09T11:30+ZZ502|MIR|DJE|2026-12-09T14:00|economy"
    vol = par_ref(offres)[ref]
    assert vol.prix_dt == 421.75  # 120,50 EUR × 3,5
    d = vol.details
    assert d["numero_vol"] == "ZZ501 + ZZ502"
    assert d["escales"] == 1
    assert (d["aeroport_depart"], d["aeroport_arrivee"]) == ("TUN", "DJE")
    assert (d["depart_le"], d["arrivee_le"]) == ("2026-12-09T11:30:00", "2026-12-09T15:00:00")
    assert d["compagnie_operante"] == "Duffel Airways + Partenaire Fictif"
    assert [s["numero"] for s in d["segments"]] == ["ZZ501", "ZZ502"]


def test_devise_sans_taux_ecartee_avec_motif():
    resultat = connecteur(FauxDuffel(charger("offres_tun_dje.json"))).collecter_detaille(source())
    assert resultat.nb_rejets == 1
    rejet = resultat.rejets[0]
    assert (rejet.indice, rejet.ref_externe) == (3, "off_test_C1")
    assert "JPY" in rejet.motif


def test_details_alimentent_les_colonnes_de_flights():
    vol = par_ref(connecteur(FauxDuffel(charger("offres_tun_dje.json"))).collecter(source()))[
        "ZZ1234|TUN|DJE|2026-12-09T08:00|economy"]
    colonnes = {c.name for c in Flight.__table__.columns}
    assert set(COLONNES_FLIGHTS) <= colonnes
    valeurs = {c: vol.details[c] for c in COLONNES_FLIGHTS}
    valeurs["depart_le"] = datetime.fromisoformat(valeurs["depart_le"])
    valeurs["arrivee_le"] = datetime.fromisoformat(valeurs["arrivee_le"])
    ligne = Flight(**valeurs, prix=vol.prix_dt)
    assert ligne.depart_le.tzinfo is None  # même convention que flights : heure locale, sans fuseau
    assert len(ligne.numero_vol) <= Flight.__table__.c.numero_vol.type.length


def test_places_par_defaut_marquees_comme_estimees():
    """Duffel ne donne pas les places : la source fixe une estimation, signalée dans `details` (le contrat
    `OffreNormalisee` ne change pas : `details` est un dictionnaire libre)."""
    offres = connecteur(FauxDuffel(charger("offres_tun_dje.json"))).collecter(source(places_par_defaut=9))
    assert offres and all(o.details["places_disponibles"] == 9 for o in offres)
    assert all(o.details["places_estimees"] is True for o in offres)


@pytest.mark.parametrize("valeur", [0, -1, 501])
def test_places_par_defaut_hors_bornes_refusees(valeur):
    with pytest.raises(ConfigurationInvalide, match="places_par_defaut"):
        connecteur(FauxDuffel(charger("offres_tun_dje.json"))).collecter(source(places_par_defaut=valeur))


def test_correspondance_ecartee_si_max_connexions_0():
    """`flights` n'a pas de colonne d'escales : avec max_connexions = 0, un vol avec correspondance renvoyé
    quand même est écarté avec un motif, au lieu de paraître direct dans le catalogue."""
    resultat = connecteur(FauxDuffel(charger("offres_tun_dje.json"))).collecter_detaille(source(max_connexions=0))
    assert all(o.details["escales"] == 0 for o in resultat.offres)
    assert [r.ref_externe for r in resultat.rejets if "correspondance" in r.motif] == ["off_test_B1"]
    assert "1 correspondance(s) alors que max_connexions = 0" in next(
        r.motif for r in resultat.rejets if r.ref_externe == "off_test_B1")


def test_reference_stable_entre_deux_collectes():
    """L'`id` Duffel change à chaque recherche : la référence, elle, ne change pas (mise à jour sans doublon)."""
    premiere = charger("offres_tun_dje.json")
    seconde = copy.deepcopy(premiere)
    for i, offre in enumerate(seconde["data"]["offers"]):
        offre["id"] = f"off_test_NOUVEL_ID_{i}"
        offre["total_amount"] = f"{float(offre['total_amount']) + 5:.2f}"
    avant = par_ref(connecteur(FauxDuffel(premiere)).collecter(source()))
    apres = par_ref(connecteur(FauxDuffel(seconde)).collecter(source()))
    assert avant.keys() == apres.keys()
    ref = "ZZ1234|TUN|DJE|2026-12-09T08:00|economy"
    assert (avant[ref].prix_dt, apres[ref].prix_dt) == (180.0, 200.0)
    assert apres[ref].details["offre_duffel_id"] == "off_test_NOUVEL_ID_0"


def test_validite_bornee_par_le_depart():
    offres = par_ref(connecteur(FauxDuffel(charger("offres_tun_dje.json"))).collecter(source(frequence_h=100)))
    vol = offres["ZZ1234|TUN|DJE|2026-12-09T08:00|economy"]
    assert vol.valide_jusqu_au == datetime(2026, 12, 9, 8, 0, tzinfo=FUSEAU_TUNIS)


def test_vol_deja_parti_ecarte():
    resultat = connecteur(FauxDuffel(charger("offres_tun_dje.json")),
                          maintenant=datetime(2026, 12, 9, 8, 30, tzinfo=FUSEAU_TUNIS)).collecter_detaille(source())
    assert [o.details["numero_vol"] for o in resultat.offres] == ["ZZ501 + ZZ502"]
    assert sum("vol déjà parti" in r.motif for r in resultat.rejets) == 2  # A1 et A2


def test_aucune_offre_n_est_pas_une_erreur():
    resultat = connecteur(FauxDuffel({"data": {"offers": []}})).collecter_detaille(source())
    assert (resultat.offres, resultat.rejets, resultat.requetes) == ([], [], 1)


def test_toutes_les_offres_invalides_font_echouer_la_collecte():
    reponse = charger("offres_tun_dje.json")
    reponse["data"]["offers"] = reponse["data"]["offers"][3:]  # la seule offre en JPY
    with pytest.raises(ReponseInvalide, match="tous invalides"):
        connecteur(FauxDuffel(reponse)).collecter(source())


# ------------------------------------------------------------------------------------- requêtes envoyées


def test_requete_conforme_a_l_api_duffel_v2():
    faux = FauxDuffel(charger("offres_tun_dje.json"))
    connecteur(faux).collecter(source())
    (requete,) = faux.requetes
    assert requete.method == "POST"
    assert str(requete.url.copy_with(query=None)) == "https://api.duffel.com/air/offer_requests"
    assert dict(requete.url.params) == {"return_offers": "true", "supplier_timeout": "10000"}
    assert requete.headers["Authorization"] == f"Bearer {FAUX_JETON}"
    assert requete.headers["Duffel-Version"] == "v2"
    assert requete.headers["Accept"] == "application/json"
    assert requete.headers["Content-Type"] == "application/json"
    assert json.loads(requete.content) == {"data": {
        "slices": [{"origin": "TUN", "destination": "DJE", "departure_date": "2026-12-09"}],
        "passengers": [{"type": "adult"}], "cabin_class": "economy", "max_connections": 1}}


def test_une_recherche_par_ligne_jour_classe_avec_pause():
    faux, attentes = FauxDuffel({"data": {"offers": []}}), []
    resultat = connecteur(faux, attentes=attentes).collecter_detaille(
        source(lignes=[["TUN", "DJE"], ["dje", "tun"]], jours=[7, 14], max_connexions=0))
    corps = [json.loads(r.content)["data"] for r in faux.requetes]
    assert [(c["slices"][0]["origin"], c["slices"][0]["destination"], c["slices"][0]["departure_date"])
            for c in corps] == [("TUN", "DJE", "2026-12-09"), ("TUN", "DJE", "2026-12-16"),
                                ("DJE", "TUN", "2026-12-09"), ("DJE", "TUN", "2026-12-16")]
    assert all(c["max_connections"] == 0 for c in corps)
    assert resultat.requetes == 4
    assert attentes == [1.0, 1.0, 1.0]  # une pause entre deux requêtes, aucune avant la première


def test_echec_d_une_recherche_ne_renvoie_aucune_offre():
    """Aucune collecte publiée à moitié : la 1re recherche réussit, la 2e échoue → exception, rien renvoyé."""
    faux = FauxDuffel(charger("offres_tun_dje.json"), httpx.Response(503, json={}))
    with pytest.raises(SourceIndisponible):
        connecteur(faux).collecter(source(jours=[7, 14]))
    assert len(faux.requetes) == 2


# ------------------------------------------------------------------------------------------ erreurs HTTP


@pytest.mark.parametrize(("reponse", "erreur", "extrait"), [
    (httpx.Response(401, json=charger("erreur_401.json")), AuthentificationRefusee,
     "Access token not found — The provided access token was not found (requête REQ_TEST_401)"),
    (httpx.Response(403, json={}), AuthentificationRefusee, "HTTP 403"),
    (httpx.Response(429, json=charger("erreur_429.json"), headers={"ratelimit-reset": "Wed, 02 Dec 2026 09:01:00 GMT"}),
     QuotaAtteint, "reprise annoncée : Wed, 02 Dec 2026 09:01:00 GMT"),
    (httpx.Response(422, json={"errors": [{"title": "Required field", "message": "slices is required"}]}),
     RequeteRefusee, "Required field — slices is required"),
    (httpx.Response(500, text="panne"), SourceIndisponible, "HTTP 500"),
    (httpx.Response(200, text="<html>pas du JSON</html>"), ReponseInvalide, "pas du JSON"),
    (httpx.Response(200, json={"data": {}}), ReponseInvalide, "data.offers"),
    (httpx.ReadTimeout("trop long"), DelaiDepasse, "délai"),
    (httpx.ConnectError("refusée"), SourceIndisponible, "connexion impossible"),
])
def test_erreurs_traduites_sans_jamais_exposer_le_jeton(reponse, erreur, extrait, caplog):
    caplog.set_level("DEBUG")
    with pytest.raises(erreur) as exc:
        connecteur(FauxDuffel(reponse)).collecter(source())
    assert extrait in str(exc.value)
    assert str(exc.value).startswith("Duffel")
    assert FAUX_JETON not in str(exc.value) and FAUX_JETON not in caplog.text


def test_quota_garde_l_heure_de_reprise():
    reponse = httpx.Response(429, json=charger("erreur_429.json"), headers={"ratelimit-reset": "Wed, 02 Dec 2026 09:01:00 GMT"})
    with pytest.raises(QuotaAtteint) as exc:
        connecteur(FauxDuffel(reponse)).collecter(source())
    assert exc.value.reprise == "Wed, 02 Dec 2026 09:01:00 GMT"


def test_jeton_absent_des_journaux_d_une_collecte_reussie(caplog):
    caplog.set_level("DEBUG")
    connecteur(FauxDuffel(charger("offres_tun_dje.json"))).collecter(source())
    assert "Collecte Duffel" in caplog.text and FAUX_JETON not in caplog.text


# ------------------------------------------------------------------------------- clé et configuration


def test_cle_absente_message_clair_et_aucune_requete(monkeypatch, tmp_path):
    monkeypatch.delenv("DUFFEL_TOKEN", raising=False)
    faux = FauxDuffel({"data": {"offers": []}})
    c = ConnecteurDuffel(transport=httpx.MockTransport(faux), lire_cle=lambda nom: lire_cle(nom, tmp_path / ".env"))
    with pytest.raises(CleAbsente, match="DUFFEL_TOKEN"):
        c.collecter(source())
    assert faux.requetes == []


def test_jeton_de_production_refuse_par_defaut():
    faux = FauxDuffel({"data": {"offers": []}})
    with pytest.raises(ConfigurationInvalide, match="duffel_test_") as exc:
        connecteur(faux, jeton="duffel_live_FAUX_JETON_0123456789").collecter(source())
    assert "duffel_live_FAUX" not in str(exc.value)
    assert faux.requetes == []


def test_jeton_de_production_accepte_si_autorise():
    offres = connecteur(FauxDuffel(charger("offres_tun_dje.json")), jeton="duffel_live_FAUX_0123456789").collecter(
        source(autoriser_production=True))
    assert offres and all(o.details["mode_test"] is False for o in offres)


@pytest.mark.parametrize(("config", "extrait"), [
    ({"taux_change": None}, "taux_change"),
    ({"lignes": [["TUNIS", "DJE"]]}, "codes IATA"),
    ({"lignes": [["TUN", "TUN"]]}, "identiques"),
    ({"lignes": [["TUN", "DJE"], ["DJE", "TUN"], ["TUN", "ORY"]], "jours": [7, 14, 21, 28, 35]},
     "15 recherches demandées"),
    ({"jours": [0]}, "entre 1 et 330"),
    ({"classes": ["premium_economy"]}, "classes"),
    ({"champ_inconnu": 1}, "champ_inconnu"),
    ({"delai_s": 5}, "delai_s"),
])
def test_configuration_invalide_avant_tout_appel(config, extrait):
    faux = FauxDuffel({"data": {"offers": []}})
    with pytest.raises(ConfigurationInvalide, match="Duffel \\(test\\)") as exc:
        connecteur(faux).collecter(source(**config))
    assert extrait in str(exc.value)
    assert faux.requetes == []


def test_lire_cle_environnement_puis_fichier_env(monkeypatch, tmp_path):
    fichier = tmp_path / ".env"
    fichier.write_text("CLE_DE_TEST=valeur_du_fichier\n", encoding="utf-8")
    monkeypatch.delenv("CLE_DE_TEST", raising=False)
    cle = lire_cle("CLE_DE_TEST", fichier)
    assert cle.get_secret_value() == "valeur_du_fichier"
    assert "valeur_du_fichier" not in repr(cle) and "valeur_du_fichier" not in str(cle)
    monkeypatch.setenv("CLE_DE_TEST", "valeur_de_l_environnement")
    assert lire_cle("CLE_DE_TEST", fichier).get_secret_value() == "valeur_de_l_environnement"
    monkeypatch.setenv("CLE_DE_TEST", "   ")
    assert lire_cle("CLE_DE_TEST", fichier).get_secret_value() == "valeur_du_fichier"  # vide = absente
