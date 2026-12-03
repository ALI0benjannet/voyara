"""Lot 6 : les éléments écartés par un connecteur (`collecter_detaille().rejets`) comptent dans `collectes.lues` et
`collectes.rejetees` ; leurs motifs vont dans les journaux. Un connecteur sans `collecter_detaille` (scraping)
fonctionne comme avant.

Base `voyara_catalog` réelle, transaction annulée à la fin de chaque test ; aucun appel réseau (réponse Duffel
enregistrée rejouée par `httpx.MockTransport`, doublures).
"""

import json
import logging
from datetime import date, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import func, select

from app.collecte.connecteurs.aiguilleur import ConnecteurApi
from app.collecte.connecteurs.commun import FUSEAU_TUNIS, Rejet, ResultatConnecteur
from app.collecte.connecteurs.duffel import ConnecteurDuffel
from app.collecte.contrat import OffreNormalisee
from app.collecte.modeles import OffreImportee, SourceDonneesModele
from app.collecte.planificateur import executer_source

DONNEES = Path(__file__).parent / "donnees" / "duffel"
TAUX_TEST = {"date": "2026-12-01", "source": "TEST — taux fictifs, pas la BCT", "taux": {"GBP": 4.0, "EUR": 3.5}}


@pytest.fixture(autouse=True)
def aucun_reseau(monkeypatch):
    def interdit(*_args, **_kwargs):
        raise AssertionError("appel réseau interdit dans les tests")

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", interdit)


def reponse_duffel(jour: date) -> dict:
    corps = json.loads((DONNEES / "offres_tun_dje.json").read_text(encoding="utf-8"))
    decalage = timedelta(days=(jour - date(2026, 12, 9)).days)
    for offre in corps["data"]["offers"]:
        for segment in offre["slices"][0]["segments"]:
            for champ in ("departing_at", "arriving_at"):
                segment[champ] = (datetime.fromisoformat(segment[champ]) + decalage).isoformat()
    return corps


def source(db, canal="api", configuration=None) -> SourceDonneesModele:
    s = SourceDonneesModele(nom=f"Source rejets ({canal})", canal=canal, confiance="auto", frequence_min=360,
                            configuration=configuration or {})
    db.add(s)
    db.flush()
    return s


def offre(src, ref="S-1", prix=180.0) -> OffreNormalisee:
    return OffreNormalisee(type_offre="sejour", source_id=src.id, ref_externe=ref, titre=f"Dar Rejets {ref}",
                           ville="Djerba", prix_dt=prix, collecte_le=datetime.now(FUSEAU_TUNIS),
                           details={"type": "maison_hotes", "description": "Au calme.",
                                    "localisation": "Djerba, Midoun", "capacite": 4})


class ConnecteurDetaille:
    """Doublure d'un connecteur du lot 2 : offres + rejets."""

    canal = "partenaire"

    def __init__(self, offres, rejets):
        self.resultat = ResultatConnecteur(offres=offres, rejets=rejets, requetes=1)

    def collecter(self, _source):
        raise AssertionError("collecter() ne doit plus être appelé quand collecter_detaille() existe")

    def collecter_detaille(self, _source):
        return self.resultat


class ConnecteurSimple:
    """Comme le scraping : seulement collecter()."""

    canal = "scraping"

    def __init__(self, offres):
        self.offres = offres

    def collecter(self, _source):
        return self.offres


def test_rejets_du_connecteur_comptes_avec_ceux_du_pipeline(db, caplog):
    src = source(db, canal="partenaire")
    connecteur = ConnecteurDetaille(
        offres=[offre(src, "OK"), offre(src, "CHER", prix=9999.0)],  # le 2e est rejeté par le pipeline (lot 6)
        rejets=[Rejet(2, "R-2", "« prix_dt » absent (chemin tarif.montant)"), Rejet(5, None, "pas un objet JSON")])
    with caplog.at_level(logging.INFO, logger="app.collecte.planificateur"):
        collecte = executer_source(db, src, connecteur=connecteur)
    assert collecte.statut == "ok", collecte.erreur
    assert (collecte.lues, collecte.creees, collecte.rejetees) == (4, 1, 3)  # 2 transmises + 2 écartées
    # Seuls les rejets du pipeline ont une ligne offres_importees (ceux du connecteur restent dans les journaux)
    assert db.scalar(select(func.count(OffreImportee.id)).where(OffreImportee.source_id == src.id)) == 2
    journal = caplog.text
    assert "élément 2, réf. R-2) : « prix_dt » absent (chemin tarif.montant)" in journal
    assert "élément 5, réf. None) : pas un objet JSON" in journal


def test_connecteur_sans_collecter_detaille_inchange(db):
    src = source(db, canal="scraping")
    collecte = executer_source(db, src, connecteur=ConnecteurSimple([offre(src, "A"), offre(src, "B")]))
    assert (collecte.statut, collecte.lues, collecte.creees, collecte.rejetees) == ("ok", 2, 2, 0)


def test_duffel_par_l_aiguilleur_rejets_comptes(db, caplog):
    jour = date.today() + timedelta(days=7)

    def faux(_requete):
        return httpx.Response(200, json=reponse_duffel(jour))

    duffel = ConnecteurDuffel(transport=httpx.MockTransport(faux),
                              lire_cle=lambda _nom: SecretStr("duffel_test_FAUX_JETON_POUR_LES_TESTS"),
                              maintenant=lambda: datetime.now(FUSEAU_TUNIS), attendre=lambda _s: None)
    src = source(db, configuration={"connecteur": "duffel", "lignes": [["TUN", "DJE"]], "jours": [7],
                                    "max_connexions": 0, "frequence_h": 6, "places_par_defaut": 9,
                                    "taux_change": TAUX_TEST})
    with caplog.at_level(logging.INFO, logger="app.collecte.planificateur"):
        collecte = executer_source(db, src, connecteur=ConnecteurApi(duffel=duffel))
    assert collecte.statut == "ok", collecte.erreur
    # 4 offres Duffel : A1/A2 fusionnées (non compté comme rejet), B1 (correspondance) et C1 (JPY) écartées
    assert (collecte.lues, collecte.creees, collecte.rejetees) == (3, 1, 2)
    assert "off_test_B1) : vol avec 1 correspondance(s) alors que max_connexions = 0" in caplog.text
    assert "off_test_C1) :" in caplog.text and "JPY" in caplog.text


def test_panne_du_connecteur_toujours_en_erreur(db):
    class EnPanne(ConnecteurDetaille):
        def collecter_detaille(self, _source):
            raise TimeoutError("API injoignable")

    src = source(db, canal="partenaire")
    collecte = executer_source(db, src, connecteur=EnPanne([], []))
    assert collecte.statut == "erreur" and "API injoignable" in collecte.erreur
    assert (collecte.lues, collecte.rejetees) == (0, 0)
