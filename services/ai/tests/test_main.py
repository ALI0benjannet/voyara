"""Point d'entrée FastAPI : santé, extension pgvector, routes publiques (Ollama simulé)."""

import httpx
from fastapi.testclient import TestClient

from app.main import app


def test_health_et_health_detaillee():
    with TestClient(app) as client:  # déclenche le lifespan : extension vector + tables
        app.state.llm.ollama.transport = httpx.MockTransport(lambda r: httpx.Response(200, json={"models": []}))
        assert client.get("/health").json()["status"] == "ok"

        corps = client.get("/api/ai/health").json()
        assert corps["status"] == "ok" and corps["base"] == "ok"
        assert corps["pgvector"] not in (None, "absente")  # extension vector active
        assert corps["llm"]["provider"] in ("claude", "ollama", "auto")
        assert corps["llm"]["ollama"]["joignable"] is True
        assert set(corps["llm"]["claude"]) == {"modele", "cle_configuree"}  # jamais la clé elle-même


def test_routes_exposees():
    chemins = set(app.openapi()["paths"])
    # Démonstration temporaire de la validation DL (page « DL test ») : 6 routes publiques sans LLM.
    dl = {f"/api/ai/dl/{r}" for r in ("resultats", "etat", "exemples", "prechauffer", "rechercher", "classifier")}
    # Démonstration temporaire de la validation LLM (page « LLM test ») ; l'aperçu des activités
    # (/llm/activites) est remplacé par la recommandation à l'étape 6.
    llm = {f"/api/ai/llm/{r}" for r in ("exemples", "resultats", "prechauffer", "comprendre",
                                         "signaler")} | {"/api/ai/llm/comprendre/{identifiant}"}
    # Module 2 (étape 5) : recherche hybride et transport ; /internal/reindexer reste hors du schéma.
    module2 = {"/api/ai/rechercher", "/api/ai/transport/rechercher"}
    # Module 3 (étape 6) : recommandation et reformulation facultative des raisons.
    module3 = {"/api/ai/recommander", "/api/ai/recommander/reformuler"}
    # Modules 4 et 5 (étape 7, lot O3) : itinéraire et budget.
    modules45 = {"/api/ai/itineraire"}
    # Module 6 (étape 8, lot A3) : conversation avec l'agent en SSE et relecture.
    module6 = {"/api/ai/agent/messages", "/api/ai/agent/conversations/{conversation_id}"}
    # Étape 9 : suggestions de destination (lieux) et dialogue guidé question → réponse.
    etape9 = {"/api/ai/lieux/suggestions", "/api/ai/lieux/proche", "/api/ai/planifier/tour"}
    assert chemins == ({"/health", "/api/ai/health", "/api/ai/comprendre"} | module2 | module3 | modules45 | module6
                       | etape9 | dl | llm)
    assert not any("/internal" in c for c in chemins)
