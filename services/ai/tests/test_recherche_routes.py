"""POST /api/ai/rechercher et /internal/reindexer : TestClient sans lifespan, faux encodeur, base de test."""

import pytest
from fastapi.testclient import TestClient

from voyara_common.internal import INTERNAL_HEADER, internal_headers

from app.database import get_db
from app.main import app
from app.recherche.internes import EtatIndexation
from app.recherche.moteur import MoteurRecherche
from tests.test_recherche_moteur import TYPE_TEST, FauxEncodeur, ajouter

client = TestClient(app)
URL = "/api/ai/rechercher"


@pytest.fixture
def api(db):
    ajouter(db, 900011, "Plongée aux récifs de Djerba zzroute", 1, ville="Djerba")
    ajouter(db, 900012, "Plongée aux récifs de Tunis zzroute", 2, ville="Tunis", lat=36.799, lon=10.17)
    app.dependency_overrides[get_db] = lambda: db
    app.state.recherche = MoteurRecherche(FauxEncodeur())
    yield client
    app.dependency_overrides.pop(get_db, None)
    del app.state.recherche


def test_recherche_texte(api):
    r = api.post(URL, json={"texte": "plongée récifs", "filtres": {"types": [TYPE_TEST]}, "k": 5})
    assert r.status_code == 200
    corps = r.json()
    assert corps["mode_effectif"] == "hybride" and corps["modele"] == "faux-encodeur"
    assert {x["source_id"] for x in corps["resultats"]} == {900011, 900012}
    assert set(corps["resultats"][0]["scores"]) == {"bm25", "rang_bm25", "cosinus", "rang_vecteur", "rrf"}


def test_recherche_depuis_une_demande_filtre_la_destination(api):
    demande = {"destination": "Djerba", "activites_souhaitees": ["plongée"], "preferences": ["nautique"],
               "langue": "fr"}
    r = api.post(URL, json={"demande": demande, "filtres": {"types": [TYPE_TEST]}})
    assert r.status_code == 200
    corps = r.json()
    assert corps["filtres"]["villes"] == ["Djerba"]
    assert corps["requete"] == "plongée, activités nautiques"
    assert [x["source_id"] for x in corps["resultats"]] == [900011]


@pytest.mark.parametrize("corps", [
    {},  # ni texte ni demande
    {"texte": "plage", "demande": {"destination": "Djerba"}},  # les deux
    {"texte": "   "},
    {"texte": "plage", "filtres": {"villes": ["Paris"]}},  # hors des 29 villes
    {"texte": "plage", "filtres": {"rayon_km": 5}},  # rayon sans point ni ville unique
    {"texte": "plage", "filtres": {"latitude": 36.8}},  # latitude sans longitude
    {"texte": "plage", "k": 51},
    {"texte": "plage", "mode": "llm"},
])
def test_requetes_invalides_422(api, corps):
    assert api.post(URL, json=corps).status_code == 422


def test_reindexer_cle_interne_obligatoire():
    app.state.indexation = EtatIndexation()
    try:
        assert client.get("/internal/reindexer").status_code == 401
        assert client.get("/internal/reindexer", headers={INTERNAL_HEADER: "mauvaise"}).status_code == 403
        assert client.post("/internal/reindexer").status_code == 401
    finally:
        del app.state.indexation


def test_reindexer_etat_et_409_si_deja_en_cours():
    app.state.indexation, app.state.encodeur = EtatIndexation(), FauxEncodeur(pret=False)
    try:
        corps = client.get("/internal/reindexer", headers=internal_headers()).json()
        assert corps["en_cours"] is False and corps["encodeur"] == "chargement"
        app.state.indexation.en_cours = True
        r = client.post("/internal/reindexer", headers=internal_headers())
        assert r.status_code == 409
        r = client.post("/internal/reindexer?sources=vol", headers=internal_headers())
        assert r.status_code == 422  # le transport n'est jamais indexé
    finally:
        del app.state.indexation, app.state.encodeur
