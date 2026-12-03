"""Démo du lot 6 : 7 jours de collecte simulés, joués dans une TRANSACTION ANNULÉE de `voyara_catalog`.

Aucun appel réseau, aucune donnée gardée : la transaction est annulée à la fin et les comptes des tables
touchées sont vérifiés identiques avant et après (sinon `RuntimeError`). Semaine fixe, du 01/12/2026 00:00 au
08/12/2026 00:00 (heure de Tunis) : les CSV sont reproductibles.

Sources (toutes en confiance « auto » pour que les offres soient publiées) :
1. **Traveltodo** (scraping, 1 fois par jour) : la page enregistrée par Ons (`tests/pages/traveltodo_carte.html`),
   servie par `httpx.MockTransport` avec un `robots.txt` permissif ; les pages secondaires répondent 404 ;
2. **Agence Démo** (partenaire, 1 fois par jour) : offres **CONSTRUITES** pour la démo, dont les 2 hôtels de la
   page Traveltodo (doublons entre canaux), une offre hors de prix, une remise de 90 %, une ville inconnue,
   une promotion sans date de fin, et un élément écarté par le connecteur ;
3. **Duffel** (api, toutes les 6 h) : la réponse enregistrée du lot 2 ; **en panne (HTTP 503) du jour 3 au
   jour 5** pour montrer le retard ;
4. **API partenaire fictive** (api, 1 fois par jour) : copie des pages fictives du lot 2
   (`scripts/donnees_demo/api_partenaire/`, avec type, description et localisation des offres valides) ; à chaque
   collecte, 3 éléments volontairement invalides écartés par le connecteur (sans prix, référence en double, pas
   un objet JSON), SEJ-005 écarté pour sa promotion supérieure au prix, 3 offres publiées.

Le scraping date ses offres avec l'heure réelle (`scraping.maintenant`) : pendant la démo seulement, elle est
remplacée par l'heure simulée.
"""

import json
import logging
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from unittest import mock
from zoneinfo import ZoneInfo

import httpx
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.collecte import scraping
from app.collecte.connecteurs.aiguilleur import ConnecteurApi
from app.collecte.connecteurs.api_partenaire import ConnecteurApiPartenaire
from app.collecte.connecteurs.commun import Rejet, ResultatConnecteur
from app.collecte.connecteurs.duffel import ConnecteurDuffel
from app.collecte.contrat import OffreNormalisee
from app.collecte.indicateurs import calculer, famille_motif
from app.collecte.modeles import SourceDonneesModele
from app.collecte.planificateur import executer_source
from app.collecte.qualite import CONTROLES, ContexteQualite, est_actif, tous_les_motifs
from scripts.indicateurs_collecte import ecrire, exporter

logger = logging.getLogger(__name__)

TUNIS = ZoneInfo("Africa/Tunis")
DEBUT = datetime(2026, 12, 1, 0, 0, tzinfo=TUNIS)
FIN = DEBUT + timedelta(days=7)
PANNE = (DEBUT + timedelta(days=2), DEBUT + timedelta(days=5))  # jours 3, 4 et 5
CATALOG = Path(__file__).resolve().parents[1]
TESTS = CATALOG / "tests"
DONNEES_DEMO = Path(__file__).resolve().parent / "donnees_demo"
TABLES = ("sources_donnees", "collectes", "offres_importees", "stays", "flights", "activities", "car_rentals",
          "transfers", "categories", "aeroports")
TAUX_TEST = {"date": "2026-12-01", "source": "TEST — taux fictifs, pas la BCT", "taux": {"GBP": 4.0, "EUR": 3.5}}


@dataclass
class Horloge:
    instant: datetime = DEBUT

    def __call__(self) -> datetime:
        return self.instant


@dataclass
class Journal:
    """Ce que les connecteurs ont renvoyé pendant la démo (offres et rejets), pour les CSV."""

    offres: dict[tuple[int, str], tuple[OffreNormalisee, datetime]] = field(default_factory=dict)
    rejets: Counter = field(default_factory=Counter)  # (source, famille) → nombre


class Enregistreur:
    """Enveloppe un connecteur : garde ses offres et ses rejets, sans changer ce qu'il renvoie."""

    def __init__(self, connecteur, journal: Journal, horloge: Horloge, nom: str):
        self.connecteur, self.journal, self.horloge, self.nom = connecteur, journal, horloge, nom
        self.canal = connecteur.canal

    def collecter_detaille(self, source) -> ResultatConnecteur:
        if hasattr(self.connecteur, "collecter_detaille"):
            resultat = self.connecteur.collecter_detaille(source)
        else:
            resultat = ResultatConnecteur(offres=self.connecteur.collecter(source))
        for offre in resultat.offres:
            self.journal.offres[(source.id, offre.ref_externe)] = (offre, self.horloge.instant)
        for rejet in resultat.rejets:
            self.journal.rejets[(self.nom, famille_motif(rejet.motif))] += 1
        return resultat


class AgenceDemo:
    """Source partenaire CONSTRUITE pour la démo (aucun partenaire réel)."""

    canal = "partenaire"

    def __init__(self, horloge: Horloge):
        self.horloge = horloge

    def collecter_detaille(self, source) -> ResultatConnecteur:
        maintenant = self.horloge.instant
        jour = (maintenant - DEBUT).days

        def sejour(ref, titre, ville, prix, **champs):
            return OffreNormalisee(**({
                "type_offre": "sejour", "source_id": source.id, "ref_externe": ref, "titre": titre, "ville": ville,
                "prix_dt": prix, "collecte_le": maintenant, "valide_jusqu_au": maintenant + timedelta(days=2),
                "source_url": f"https://agence-demo.example/sejours/{ref}",
                "details": {"type": "hotel", "description": "Offre CONSTRUITE pour la démo du lot 6.",
                            "localisation": f"{ville}, centre", "capacite": 2}} | champs))

        offres = [
            sejour("AD-1", "Djerba Plaza Thalasso & Spa", "Djerba", 140.0 + jour),   # aussi chez Traveltodo
            sejour("AD-2", "Hôtel Tour Khalef", "Sousse", 165.0),                   # aussi chez Traveltodo
            sejour("AD-3", "Dar Démo Midoun", "Djerba", 120.0 + 2 * jour),
            sejour("AD-4", "Palais Démo hors de prix", "Hammamet", 9500.0),           # prix aberrant
            sejour("AD-5", "Dar Démo remise", "Nabeul", 200.0, prix_promo_dt=20.0,    # remise de 90 %
                   promo_fin=(maintenant + timedelta(days=1)).date()),
            sejour("AD-6", "Dar Démo Atlantide", "Atlantide", 150.0),                # ville inconnue (désactivé)
            sejour("AD-7", "Dar Démo promo", "Tozeur", 180.0, prix_promo_dt=150.0),  # promo sans fin (désactivé)
        ]
        return ResultatConnecteur(offres=offres, rejets=[Rejet(7, "AD-8", "« prix_dt » absent (chemin tarif)")],
                                  requetes=1)


def _page_traveltodo(requete: httpx.Request) -> httpx.Response:
    if requete.url.path == "/robots.txt":
        return httpx.Response(200, text="User-agent: *\nAllow: /\n")
    if requete.url.path == "/":
        return httpx.Response(200, html=(TESTS / "pages" / "traveltodo_carte.html").read_text(encoding="utf-8"))
    return httpx.Response(404, text="page absente de la démo")


def _connecteur_duffel(horloge: Horloge) -> ConnecteurApi:
    reponse = json.loads((TESTS / "donnees" / "duffel" / "offres_tun_dje.json").read_text(encoding="utf-8"))

    def faux(_requete: httpx.Request) -> httpx.Response:
        if PANNE[0] <= horloge.instant < PANNE[1]:
            return httpx.Response(503, json={"errors": [{"message": "service indisponible (panne simulée)"}]})
        return httpx.Response(200, json=reponse)

    duffel = ConnecteurDuffel(transport=httpx.MockTransport(faux),
                              lire_cle=lambda _nom: SecretStr("duffel_test_FAUX_JETON_DE_DEMO"),
                              maintenant=horloge, attendre=lambda _s: None)
    return ConnecteurApi(duffel=duffel)


def _connecteur_partenaire(horloge: Horloge) -> ConnecteurApi:
    dossier = DONNEES_DEMO / "api_partenaire"  # copie des pages du lot 2, avec les champs exigés pour un séjour
    pages = {p: json.loads((dossier / f"{f}.json").read_text(encoding="utf-8"))
             for p, f in (("1", "page_1"), ("2", "page_2"), ("3", "page_3_vide"))}
    partenaire = ConnecteurApiPartenaire(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json=pages[r.url.params["page"]])),
        lire_cle=lambda _nom: SecretStr("cle-FACTICE-demo"), maintenant=horloge, attendre=lambda _s: None)
    return ConnecteurApi(api_partenaire=partenaire)


def _sources(db: Session) -> list[tuple[SourceDonneesModele, int, int]]:
    """(source, fréquence en minutes, décalage du premier passage en minutes)."""
    traveltodo = json.loads((CATALOG / "app" / "collecte" / "sources" / "traveltodo.json").read_text(encoding="utf-8"))
    definitions = [
        ({"nom": "DÉMO Traveltodo (page enregistrée)", "canal": "scraping", "url": traveltodo["url"],
              "configuration": traveltodo["configuration"],
              "preuve_autorisation": "DÉMO — page enregistrée le 02/12/2026, aucune requête réelle"}, 1440, 60),
        ({"nom": "DÉMO Agence partenaire (CONSTRUIT)", "canal": "partenaire"}, 1440, 120),
        ({"nom": "DÉMO Duffel (réponse enregistrée)", "canal": "api",
              "configuration": {"connecteur": "duffel", "lignes": [["TUN", "DJE"]], "jours": [7], "max_connexions": 0,
                             "frequence_h": 6, "places_par_defaut": 9, "taux_change": TAUX_TEST}}, 360, 0),
        ({"nom": "DÉMO API partenaire fictive", "canal": "api",
              "configuration": {"connecteur": "api_partenaire", "url": "https://partenaire.example/v1/offres",
                             "cle_env": "PARTENAIRE_TEST_CLE", "type_offre": "sejour", "chemin_liste": "data.offres",
                             "pagination": {"type": "page", "parametre": "page", "max_pages": 5},
                             "correspondance": {"ref_externe": "id", "titre": "nom", "prix_dt": "tarif.montant",
                                                "ville": "lieu.ville", "source_url": "lien",
                                                "prix_promo_dt": "promo.prix", "promo_debut": "promo.debut",
                                                "promo_fin": "promo.fin", "valide_jusqu_au": "fin_validite"},
                             "details": {"type": "type", "description": "description",
                                         "localisation": "localisation", "capacite": "capacite",
                                         "etoiles": "classement"}}}, 1440, 180),
    ]
    sortie = []
    for valeurs, frequence, decalage in definitions:
        s = SourceDonneesModele(**valeurs, confiance="auto", frequence_min=frequence, actif=True, cree_le=DEBUT)
        db.add(s)
        sortie.append((s, frequence, decalage))
    db.flush()
    return sortie


def compter(engine: Engine) -> dict[str, int]:
    with engine.connect() as connexion:
        return {t: connexion.execute(text(f"SELECT count(*) FROM {t}")).scalar_one() for t in TABLES}


@contextmanager
def transaction_annulee(engine: Engine):
    connexion = engine.connect()
    transaction = connexion.begin()
    db = sessionmaker(bind=connexion, expire_on_commit=False, join_transaction_mode="create_savepoint")()
    try:
        yield db
    finally:
        db.close()
        transaction.rollback()
        connexion.close()


def jouer(db: Session, sortie: Path) -> dict[str, Any]:
    """Joue la semaine simulée dans la session donnée et écrit les CSV ; ne valide rien (pas de commit)."""
    horloge, journal = Horloge(), Journal()
    sources = _sources(db)
    ids = {s.id for s, _, _ in sources}
    connecteurs = {
        sources[0][0].id: Enregistreur(scraping.ConnecteurScraping(client=httpx.Client(
            transport=httpx.MockTransport(_page_traveltodo)), attendre=lambda _s: None, delai_s=0), journal, horloge,
            sources[0][0].nom),
        sources[1][0].id: Enregistreur(AgenceDemo(horloge), journal, horloge, sources[1][0].nom),
        sources[2][0].id: Enregistreur(_connecteur_duffel(horloge), journal, horloge, sources[2][0].nom),
        sources[3][0].id: Enregistreur(_connecteur_partenaire(horloge), journal, horloge, sources[3][0].nom),
    }
    passages = sorted((DEBUT + timedelta(minutes=decalage + k * frequence), s.id, s)
                      for s, frequence, decalage in sources
                      for k in range(7 * 1440 // frequence) if decalage + k * frequence < 7 * 1440)
    instantanes = []
    prochain_releve = DEBUT + timedelta(hours=6)
    with mock.patch.object(scraping, "maintenant", horloge):
        for instant, source_id, source in passages:
            while prochain_releve <= instant:
                instantanes.append(_releve(db, prochain_releve, ids))
                prochain_releve += timedelta(hours=6)
            horloge.instant = instant
            executer_source(db, source, instant, connecteur=connecteurs[source_id])
        while prochain_releve <= FIN:
            instantanes.append(_releve(db, prochain_releve, ids))
            prochain_releve += timedelta(hours=6)

    resultat = exporter(db, FIN, 7, sortie, ids)
    motifs = resultat["_motifs_pipeline"] + [
        {"source": nom, "canal": next(s.canal for s, _, _ in sources if s.nom == nom), "origine": "connecteur",
         "famille": famille, "offres": n} for (nom, famille), n in sorted(journal.rejets.items())]
    ecrire(sortie / "collecte_motifs.csv", ("source", "canal", "origine", "famille", "offres"), motifs)
    ecrire(sortie / "collecte_retard.csv", ("instant", "source", "en_retard", "age_derniere_reussie_h",
                                            "offres_publiees", "offres_expirees"),
           [ligne for releve in instantanes for ligne in releve])
    controles = _effet_des_controles(db, journal)
    ecrire(sortie / "collecte_controles.csv", ("controle", "actif", "offres_refusees", "exemple"), controles)
    return {"indicateurs": resultat, "controles": controles, "retard": instantanes, "motifs": motifs,
            "passages": len(passages)}


def _releve(db: Session, instant: datetime, ids: set[int]) -> list[dict[str, Any]]:
    r = calculer(db, instant, 7, ids)
    return [{"instant": instant.isoformat(), "source": s["nom"], "en_retard": s["en_retard"],
             "age_derniere_reussie_h": s["age_derniere_reussie_h"], "offres_publiees": s["offres_publiees"],
             "offres_expirees": s["offres_expirees"]} for s in r["sources"]]


def _effet_des_controles(db: Session, journal: Journal) -> list[dict[str, Any]]:
    """Chaque contrôle du lot 6 appliqué seul aux offres distinctes reçues pendant la démo."""
    ctx = ContexteQualite.charger(db)
    refus: Counter = Counter()
    exemples: dict[str, str] = {}
    for offre, instant in journal.offres.values():
        for nom, motif in tous_les_motifs(ctx, offre, instant, forcer=True):
            refus[nom] += 1
            exemples.setdefault(nom, f"{offre.titre} → {motif}")
    return [{"controle": nom, "actif": est_actif(ctx, inter), "offres_refusees": refus[nom],
             "exemple": exemples.get(nom, "")} for nom, _, inter in CONTROLES]


def _markdown(r: dict[str, Any], avant: dict[str, int], apres: dict[str, int]) -> str:
    ind = r["indicateurs"]
    lignes = ["# Collecte des offres — indicateurs de qualité et de fraîcheur (démo du lot 6)", "",
              (f"Scénario simulé du {DEBUT:%d/%m/%Y} au {FIN:%d/%m/%Y} (heure de Tunis), {r['passages']} collectes, "
              "joué dans une transaction annulée de `voyara_catalog` : aucun appel réseau, aucune donnée gardée. "
              "Généré par `services/catalog/scripts/indicateurs_collecte.py --demo`."), "",
              ("Sources : page Traveltodo enregistrée (scraping), agence partenaire **CONSTRUITE** pour la démo, "
              "réponse Duffel enregistrée (en panne simulée du jour 3 au jour 5), API partenaire fictive."), "",
              f"## Indicateurs au {FIN:%d/%m/%Y %H:%M}", "",
              ("| Source | Canal | Collectes (erreurs) | Lues | Taux de rejet | Taux de doublons | Offres publiées | "
              "Âge moyen (h) | Expirées | Doublons entre canaux | En retard |"),
              "|---|---|---|---|---|---|---|---|---|---|---|"]
    for s in ind["sources"]:
        lignes.append(f"| {s['nom']} | {s['canal']} | {s['collectes']} ({s['collectes_en_erreur']}) | {s['lues']} | "
                      f"{_pct(s['taux_rejet'])} | {_pct(s['taux_doublons'])} | {s['offres_publiees']} | "
                      f"{_nb(s['age_moyen_offres_h'])} | "
                      f"{s['offres_expirees']} | {s['doublons_entre_canaux']} | {'oui' if s['en_retard'] else 'non'} |")
    retards = sorted({(x["source"], x["instant"]) for releve in r["retard"] for x in releve if x["en_retard"]})
    lignes += ["", "## Retard (relevés toutes les 6 h)", ""]
    if retards:
        par_source: dict[str, list[str]] = {}
        for nom, instant in retards:
            par_source.setdefault(nom, []).append(instant)
        for nom, instants in par_source.items():
            lignes.append(f"- {nom} : en retard sur {len(instants)} relevé(s), du "
                          f"{datetime.fromisoformat(instants[0]):%d/%m %H:%M} au "
                          f"{datetime.fromisoformat(instants[-1]):%d/%m %H:%M}")
    else:
        lignes.append("- aucune source en retard")
    lignes += ["", "## Doublons entre canaux", "", "| Canal A | Canal B | Offres communes |", "|---|---|---|"]
    lignes += [f"| {p['canal_a']} | {p['canal_b']} | {p['offres_communes']} |" for p in ind["doublons_entre_canaux"]]
    lignes += ["", "## Effet de chaque contrôle du lot 6 (offres distinctes reçues)", "",
               "| Contrôle | Actif | Offres refusées | Exemple |", "|---|---|---|---|"]
    lignes += [f"| {c['controle']} | {'oui' if c['actif'] else 'non (réglable)'} | {c['offres_refusees']} | "
               f"{c['exemple']} |" for c in r["controles"]]
    lignes += ["", "## Motifs de rejet", "",
               ("Les rejets du connecteur sont additionnés sur toutes les collectes de la semaine ; ceux du pipeline "
                "sont l'état actuel de chaque offre (une ligne par offre dans `offres_importees`, mise à jour à "
                "chaque collecte)."), "",
               "| Source | Origine | Famille | Offres |", "|---|---|---|---|"]
    lignes += [f"| {m['source']} | {m['origine']} | {m['famille']} | {m['offres']} |" for m in r["motifs"]]
    lignes += ["", "## Vérification : aucune donnée gardée", "", "| Table | Avant | Après |", "|---|---|---|"]
    lignes += [f"| {t} | {avant[t]} | {apres[t]} |" for t in TABLES]
    return "\n".join(lignes) + "\n"


def _nb(valeur: float | None) -> str:
    return "—" if valeur is None else f"{valeur:.1f}".replace(".", ",")


def _pct(valeur: float | None) -> str:
    return "—" if valeur is None else f"{valeur * 100:.1f} %".replace(".", ",")


def jouer_demo(engine: Engine, sortie: Path) -> dict[str, Any]:
    """Point d'entrée de `--demo` : comptes avant, démo dans une transaction annulée, comptes après."""
    sortie.mkdir(parents=True, exist_ok=True)
    avant = compter(engine)
    with transaction_annulee(engine) as db:
        resultat = jouer(db, sortie)
    apres = compter(engine)
    if avant != apres:
        raise RuntimeError(f"des données ont été gardées : avant {avant}, après {apres}")
    (sortie / "collecte_indicateurs.md").write_text(_markdown(resultat, avant, apres), encoding="utf-8")
    resume = resultat["indicateurs"]["resume"]
    print(f"Démo : {resultat['passages']} collectes simulées du {DEBUT:%d/%m} au {FIN:%d/%m}, "
          f"{resume['offres_publiees']} offres publiées au {FIN:%d/%m}, taux de rejet {resume['taux_rejet']}")
    print("Comptes des tables identiques avant et après : " + ", ".join(f"{t} {avant[t]}" for t in TABLES))
    print(f"CSV et collecte_indicateurs.md écrits dans {sortie}")
    resultat["comptes"] = (avant, apres)
    return resultat
