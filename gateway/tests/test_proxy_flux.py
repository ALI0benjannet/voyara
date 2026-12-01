"""Gateway : relais EN FLUX des routes SSE (étape 8, lot A3) et relais habituel des autres routes.

Le relais en flux est vérifié avec de vrais serveurs uvicorn (un service amont factice et le gateway) :
le client doit recevoir le premier morceau AVANT que le service amont ait fini sa réponse. Les autres
cas utilisent un transport httpx simulé.
"""

import asyncio
import threading
import time
from contextlib import contextmanager

import httpx
import pytest
import uvicorn
from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient

from app import main as gw
from app.config import settings

FLUX = "/api/ai/agent/messages"


@contextmanager
def serveur(application, lifespan="on"):
    srv = uvicorn.Server(uvicorn.Config(application, host="127.0.0.1", port=0, log_level="warning",
                                        lifespan=lifespan))
    fil = threading.Thread(target=srv.run, daemon=True)
    fil.start()
    limite = time.monotonic() + 10
    while not srv.started:
        assert time.monotonic() < limite, "uvicorn n'a pas démarré"
        time.sleep(0.02)
    try:
        yield f"http://127.0.0.1:{srv.servers[0].sockets[0].getsockname()[1]}"
    finally:
        srv.should_exit = True
        fil.join(timeout=10)


@pytest.fixture
def routes_vers(monkeypatch):
    """Redirige le préfixe /api/ai du gateway vers l'URL donnée."""
    def rediriger(url: str) -> None:
        monkeypatch.setattr(gw, "ROUTES", [("/api/ai", url, "ai")])
    return rediriger


def test_route_sse_relayee_morceau_par_morceau(routes_vers):
    porte = threading.Event()
    amont = FastAPI()

    @amont.post(FLUX)
    async def sse():
        async def corps():
            yield "event: texte\ndata: {\"morceau\": \"premier\"}\n\n"
            # Le service amont ne termine qu'après que le client a reçu le premier morceau.
            assert await asyncio.to_thread(porte.wait, 10)
            yield "event: fin\ndata: {}\n\n"
        return StreamingResponse(corps(), media_type="text/event-stream")

    with serveur(amont, lifespan="off") as url_amont:
        routes_vers(url_amont)
        with serveur(gw.app) as url_gateway, httpx.Client(timeout=20) as http:
            recu = ""
            porte_avant = None
            with http.stream("POST", url_gateway + FLUX, json={"texte": "Bonjour"}) as r:
                assert r.status_code == 200
                assert r.headers["content-type"].startswith("text/event-stream")
                assert r.headers["x-accel-buffering"] == "no"
                for morceau in r.iter_text():
                    recu += morceau
                    if porte_avant is None and "premier" in recu:
                        porte_avant = porte.is_set()
                        porte.set()
    assert porte_avant is False  # reçu à travers le gateway pendant que l'amont calculait encore
    assert recu.endswith("event: fin\ndata: {}\n\n")


def _client(gestionnaire) -> TestClient:
    client = TestClient(gw.app)  # sans `with` : client httpx simulé posé à la main
    gw.app.state.client = httpx.AsyncClient(transport=httpx.MockTransport(gestionnaire),
                                            timeout=settings.PROXY_TIMEOUT_SECONDS)
    return client


def test_delais_propres_a_la_route_en_flux_et_aux_autres(routes_vers):
    routes_vers("http://ai.test")
    delais = {}

    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        delais[requete.url.path] = requete.extensions["timeout"]
        if requete.url.path == FLUX:
            async def flux():  # une vraie réponse amont arrive en flux, elle n'est pas déjà lue
                yield b"event: fin\ndata: {}\n\n"
            return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=flux())
        return httpx.Response(200, json={"ok": True})

    client = _client(gestionnaire)
    assert client.post(FLUX, json={}).text == "event: fin\ndata: {}\n\n"
    assert client.get("/api/ai/health").json() == {"ok": True}
    assert delais[FLUX]["read"] == settings.PROXY_FLUX_DELAI_LECTURE_S and delais[FLUX]["connect"] == 5.0
    assert delais["/api/ai/health"]["read"] == settings.PROXY_TIMEOUT_SECONDS == 30.0
    # Le blocage de /internal reste prioritaire, même sous un préfixe en flux.
    assert client.post(FLUX + "/internal/x").status_code == 404


def test_service_injoignable_503(routes_vers):
    routes_vers("http://ai.test")

    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refusé", request=requete)

    r = _client(gestionnaire).post(FLUX, json={})
    assert r.status_code == 503 and r.json()["success"] is False


def test_flux_coupe_apres_la_duree_maximale(routes_vers, monkeypatch):
    routes_vers("http://ai.test")
    monkeypatch.setattr(settings, "PROXY_FLUX_DUREE_MAX_S", 0.2)

    async def sans_fin():
        for i in range(100):
            yield f": ping {i}\n\n".encode()
            await asyncio.sleep(0.05)

    r = _client(lambda req: httpx.Response(200, headers={"content-type": "text/event-stream"},
                                           content=sans_fin())).post(FLUX, json={})
    assert r.status_code == 200 and 0 < r.text.count(": ping") < 100
