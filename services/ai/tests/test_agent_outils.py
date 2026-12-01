"""Contrat des 9 outils de l'agent (étape 8, lot A1) : sans base, sans réseau, sans LLM.

La compréhension utilise les vraies règles de l'étape 4 (hors ligne) ; le moteur de recherche, le
service transport et la météo sont remplacés par des doublures qui enregistrent leurs appels.
"""

import asyncio
from contextlib import contextmanager
from datetime import date
from types import SimpleNamespace

import pytest

from app.agent import outils as o
from app.transport.criteres import ResultatRechercheTransport

REFERENCE = date(2026, 11, 29)


class FausseSession:
    """Assez pour `aeroports_connus` (aucun POI aéroport) : `db.scalars(...).all()` → []."""

    def scalars(self, *_):
        return SimpleNamespace(all=lambda: [])


@contextmanager
def fabrique_session():
    yield FausseSession()


class FauxMoteur:
    def __init__(self):
        self.appels = []

    def rechercher(self, db, texte, filtres, k, mode, langue):
        self.appels.append({"texte": texte, "villes": filtres.villes, "sources": filtres.sources, "k": k,
                            "langue": langue})
        return {
            "requete": texte, "mode_demande": mode, "mode_effectif": "hybride", "candidats": {"bm25": 1},
            "resultats": [{
                "rang": 1, "source": "activite", "source_id": 12, "type": "Culture",
                "titre": "Atelier de poterie à Guellala", "ville": "Djerba", "latitude": 33.7, "longitude": 10.8,
                "prix": 40.0, "lien": "/activities/12",
                "scores": {"bm25": 3.2, "rang_bm25": 1, "cosinus": 0.81, "rang_vecteur": 1, "rrf": 0.0328},
            }],
            "avertissements": [], "modele": "multilingual-e5-base", "latence_ms": 12,
        }


class FauxTransport:
    def __init__(self):
        self.recherches = []

    async def executer(self, recherches, nb_offres):
        self.recherches += recherches
        return [ResultatRechercheTransport(
            cle=r.cle, type=r.type, criteres=r.criteres.model_dump(mode="json"), statut="ok", source="catalog", total=1,
            offres=[{"id": 7, "compagnie": "Tunisair", "prix_total": 210.0, "lien": "/flights"}])
            for r in recherches]


def contexte(**etat) -> o.ContexteOutils:
    state = SimpleNamespace(llm=None, recherche=FauxMoteur(), transport=FauxTransport())
    return o.ContexteOutils(state=state, session=fabrique_session, date_reference=REFERENCE,
                            methode_nlu="regles", etat=dict(etat))


def lancer(nom, arguments, ctx):
    return asyncio.run(o.executer_outil(nom, arguments, ctx))


# --------------------------------------------------------------------------- registre


def test_registre_des_9_outils_et_outils_proposes_au_llm():
    assert list(o.OUTILS) == ["analyser_demande", "rechercher", "rechercher_transport", "recommander",
                              "construire_itineraire", "modifier_itineraire", "justifier_choix", "obtenir_meteo",
                              "proposer_reservation"]
    proposes = [d.nom for d in o.definitions_llm()]
    # modifier_itineraire et justifier_choix branchés par le lot A2 (mémoire et versions),
    # construire_itineraire par le lot A4 (étape 7 + mémoire A2).
    assert proposes == ["analyser_demande", "rechercher", "rechercher_transport", "construire_itineraire",
                        "modifier_itineraire", "justifier_choix", "obtenir_meteo", "proposer_reservation"]
    assert len(o.definitions_llm(seulement_disponibles=False)) == 9
    for outil in o.definitions_llm(seulement_disponibles=False):
        assert outil.schema["type"] == "object" and outil.schema["additionalProperties"] is False
        assert outil.description


def test_outils_a_brancher_disent_quel_module_les_fournira():
    # construire_itineraire est branché depuis le lot A4 (étape 7 + mémoire A2) : il reste recommander.
    for nom in ("recommander",):
        r = lancer(nom, {}, contexte())
        assert r.statut == "indisponible" and "étape" in r.message
        assert not o.OUTILS[nom].disponible and o.OUTILS[nom].module_attendu


# --------------------------------------------------------------------------- erreurs : jamais d'exception


def test_outil_inconnu_et_champ_inattendu():
    r = lancer("reserver_vol", {}, contexte())
    assert r.statut == "arguments_invalides" and "analyser_demande" in r.message
    r = lancer("obtenir_meteo", {"ville": "Djerba", "pays": "Tunisie"}, contexte())
    assert r.statut == "arguments_invalides" and "pays" in r.message


def test_exception_d_un_outil_devient_une_erreur_lisible(monkeypatch):
    async def casse(args, ctx):
        raise RuntimeError("panne")

    monkeypatch.setitem(o.OUTILS, "proposer_reservation",
                        o.DefinitionOutil("proposer_reservation", "x", o.ArgsProposerReservation, casse))
    r = lancer("proposer_reservation", {"type": "vol", "identifiant": 3}, contexte())
    assert r.statut == "erreur" and "RuntimeError" in r.message and r.duree_ms >= 0


# --------------------------------------------------------------------------- outils disponibles


def test_analyser_demande_memorise_la_demande_pour_les_outils_suivants():
    ctx = contexte()
    r = lancer("analyser_demande", {"texte": "Je vais à Djerba 3 jours avec ma femme, 600 DT, plage et culture"}, ctx)
    assert r.statut == "ok" and r.donnees["methode"] == "regles"
    assert r.donnees["demande"]["destination"] == "Djerba"
    assert ctx.demande is not None and ctx.demande.destination == "Djerba"

    r = lancer("rechercher", {"sources": ["activite"]}, ctx)  # sans texte : la demande mémorisée sert
    assert r.statut == "ok"
    appel = ctx.state.recherche.appels[0]
    assert appel["villes"] == ["Djerba"] and appel["sources"] == ["activite"]
    resultat = r.donnees["resultats"][0]
    assert resultat == {"source": "activite", "source_id": 12, "titre": "Atelier de poterie à Guellala",
                        "ville": "Djerba", "type": "Culture", "prix_dt": 40.0, "lien": "/activities/12",
                        "score": 0.0328}
    assert ctx.etat["derniers_resultats"][0]["source_id"] == 12


def test_rechercher_sans_demande_ni_texte_puis_ville_inconnue():
    assert lancer("rechercher", {}, contexte()).statut == "arguments_invalides"
    r = lancer("rechercher", {"texte": "plage", "villes": ["Paris"]}, contexte())
    assert r.statut == "arguments_invalides" and "Paris" in r.message


def test_rechercher_texte_libre():
    ctx = contexte()
    r = lancer("rechercher", {"texte": "poterie", "villes": ["Djerba"], "k": 3}, ctx)
    assert r.statut == "ok" and ctx.state.recherche.appels[0]["texte"] == "poterie"
    assert ctx.state.recherche.appels[0]["k"] == 3


def test_rechercher_transport_criteres_explicites():
    ctx = contexte()
    vol = {"origine": "Tunis", "destination": "Djerba", "date": "2026-12-10", "nb_passagers": 2}
    r = lancer("rechercher_transport", {"vols": [vol], "nb_offres": 2}, ctx)
    assert r.statut == "ok"
    recherche = r.donnees["recherches"][0]
    assert recherche["type"] == "vol" and recherche["offres"][0]["prix_total"] == 210.0
    assert "rejets_controle" not in recherche
    assert ctx.state.transport.recherches[0].type == "vol"


def test_rechercher_transport_sans_demande_et_critere_mal_forme():
    assert lancer("rechercher_transport", {}, contexte()).statut == "arguments_invalides"
    r = lancer("rechercher_transport", {"vols": [{"origine": "Tunis", "destination": "Djerba"}]}, contexte())
    assert r.statut == "arguments_invalides" and "date" in r.message


def test_obtenir_meteo(monkeypatch):
    from app import meteo

    vus = {}

    def faux(db, ville, debut, nb_jours):
        vus.update(ville=ville, debut=debut, nb_jours=nb_jours)
        return [meteo.MeteoJour("Djerba", debut, 15.0, 24.0, 0.0, 1)]

    monkeypatch.setattr(meteo, "obtenir_meteo", faux)
    r = lancer("obtenir_meteo", {"ville": "Djerba", "nb_jours": 2}, contexte())
    assert r.statut == "ok" and r.donnees["jours"][0]["temp_max"] == 24.0
    assert vus == {"ville": "Djerba", "debut": REFERENCE, "nb_jours": 2}


def test_obtenir_meteo_indisponible(monkeypatch):
    from app import meteo

    def panne(*_):
        raise meteo.MeteoIndisponible("Open-Meteo injoignable et aucun cache")

    monkeypatch.setattr(meteo, "obtenir_meteo", panne)
    r = lancer("obtenir_meteo", {"ville": "Djerba"}, contexte())
    assert r.statut == "indisponible" and "Open-Meteo" in r.message


@pytest.mark.parametrize("type_offre, lien", [("activite", "/activities/12"), ("hebergement", "/stays"),
                                              ("vol", "/flights"), ("voiture", "/car-rentals"),
                                              ("transfert", "/transfers")])
def test_proposer_reservation_renvoie_seulement_un_lien(type_offre, lien):
    r = lancer("proposer_reservation", {"type": type_offre, "identifiant": 12}, contexte())
    assert r.statut == "ok" and r.donnees["lien"] == lien
    assert "réserve et paie lui-même" in r.message
