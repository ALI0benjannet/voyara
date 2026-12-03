"""Suggestions de lieux (étape 9) : référentiel des 29 villes + Photon simulé (aucun réseau)."""

import pytest
from fastapi.testclient import TestClient
from voyara_common.limiter import limiter

from app.config import settings
from app.lieux import (
    AVERTISSEMENT_PHOTON,
    ServiceLieux,
    depuis_photon,
    depuis_referentiel,
    ville_proche,
)
from app.main import app


def lieu(nom, lat, lon, pays="TN", ville=None):
    return {"type": "Feature", "geometry": {"type": "Point", "coordinates": [lon, lat]},
            "properties": {"name": nom, "countrycode": pays, "city": ville}}


PHOTON_MIDOUN = {"features": [
    lieu("Midoun", 33.8075, 10.9926, ville="Djerba"),
    lieu("Midoun Plage", 33.83, 11.01),
    lieu("Medenine", 33.3549, 10.5055),               # ville couverte : déjà dans le référentiel
    lieu("Midoun (France)", 48.85, 2.35, pays="FR"),  # hors Tunisie : écarté
]}


def test_referentiel_debut_puis_contenu():
    assert [s.ville for s in depuis_referentiel("sou", 5)] == ["Sousse"]
    noms = [s.ville for s in depuis_referentiel("bou", 10)]
    assert noms[0] == "Sidi Bouzid" or "Sidi Bou Saïd" in noms
    assert depuis_referentiel("", 5) == []


def test_photon_rattache_a_la_ville_couverte_la_plus_proche():
    s = depuis_photon(PHOTON_MIDOUN, settings.LIEUX_RAYON_MAX_KM)
    par_nom = {x.libelle.split(",")[0]: x for x in s}
    assert par_nom["Midoun"].ville == "Djerba" and par_nom["Midoun"].distance_km < 20
    assert "Midoun (France)" not in par_nom
    loin = depuis_photon({"features": [lieu("Désert lointain", 30.3, 9.5)]}, 20)
    assert loin == []  # à plus de 20 km de toute ville couverte


@pytest.mark.anyio
async def test_cache_un_seul_appel_et_panne_sans_erreur():
    appels = []

    async def photon(q, limite):
        appels.append(q)
        return PHOTON_MIDOUN

    service = ServiceLieux(appeler=photon, intervalle_s=0)
    a, avert_a = await service.suggerer("Midoun")
    b, _ = await service.suggerer("midoun ")
    assert a == b and len(appels) == 1 and avert_a == []
    assert any(x.libelle.startswith("Midoun") and x.ville == "Djerba" for x in a)

    async def panne(q, limite):
        raise TimeoutError("photon")

    service = ServiceLieux(appeler=panne, intervalle_s=0)
    s, avertissements = await service.suggerer("Sousse")
    assert [x.ville for x in s] == ["Sousse"] and avertissements == [AVERTISSEMENT_PHOTON]


@pytest.mark.anyio
async def test_saisie_courte_sans_appel_externe():
    async def interdit(q, limite):
        raise AssertionError("Photon appelé pour 2 lettres")

    s, _ = await ServiceLieux(appeler=interdit).suggerer("dj")
    assert [x.ville for x in s] == ["Djerba"]


def test_routes(monkeypatch):
    limiter.reset()

    async def photon(q, limite):
        return PHOTON_MIDOUN

    app.state.lieux = ServiceLieux(appeler=photon, intervalle_s=0)
    try:
        client = TestClient(app)
        r = client.get("/api/ai/lieux/suggestions", params={"q": "midoun"}).json()
        assert {"libelle", "ville", "latitude", "longitude", "source", "distance_km"} <= set(r["suggestions"][0])
        assert all(x["ville"] for x in r["suggestions"])
        assert client.get("/api/ai/lieux/suggestions", params={"q": ""}).status_code == 422
        proche = client.get("/api/ai/lieux/proche", params={"lat": 35.83, "lon": 10.64}).json()
        assert proche["ville"]["ville"] == "Sousse"
        assert client.get("/api/ai/lieux/proche", params={"lat": 48.85, "lon": 2.35}).json() == {"ville": None}
    finally:
        del app.state.lieux


def test_user_agent_ascii_et_ville_proche():
    settings.LIEUX_USER_AGENT.encode("ascii")
    assert ville_proche(33.8075, 10.9926)["ville"] == "Djerba"
