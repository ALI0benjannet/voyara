"""Microservice `ai` — moteur IA de Voyara (port 8008, ADR-007).

Étape 3 : socle (configuration, base `voyara_ai` + pgvector, logs, limiteur, santé),
couche LLM hybride et client catalog. Étape 4 : module 1, compréhension du voyageur
(`POST /api/ai/comprendre`). Étape 5 : module 2, recherche hybride (`POST /api/ai/rechercher`,
`/internal/reindexer`) et transport en direct (`POST /api/ai/transport/rechercher`). Étape 6 : module 3,
recommandation explicable (`POST /api/ai/recommander`) et classement du transport. Étape 7 : modules 4
et 5, itinéraire et budget (`POST /api/ai/itineraire`). Étape 8 : module 6, agent conversationnel
(`POST /api/ai/agent/messages` en SSE, `GET /api/ai/agent/conversations/{id}`).
Endpoints métier sous le préfixe `/api/ai` routé par le gateway.
"""

import asyncio
import logging
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from slowapi.errors import RateLimitExceeded

from voyara_common.exceptions import register_exception_handlers
from voyara_common.limiter import limiter, rate_limit_exceeded_handler
from voyara_common.logging import setup_logging

from app.agent.boucle import BoucleLLM
from app.agent.routes import router as router_agent
from app.clients.catalog import ClientCatalog
from app.config import settings
from app.database import Base, SessionLocal, engine
from app.dialogue.routes import router as router_dialogue
from app.dl.routes import router as router_dl
from app.itineraire.construction import SourceCandidatsItineraire, SourceHebergementReelle
from app.itineraire.lieux_etapes import SourceAeroports
from app.itineraire.routes import router as router_itineraire
from app.itineraire.solveur import PlanificateurCPSAT
from app.lieux_routes import router as router_lieux
from app.llm.fabrique import creer_client_llm
from app.llm.journal import JournalLLM
from app.llm_test.routes import router as router_llm_test
from app.nlu.prechauffage import lancer_prechauffage
from app.nlu.routes import router as router_nlu
from app.recherche.encodeur import Encodeur
from app.nlu.exemples import creer_selecteur
from app.recherche.internes import EtatIndexation
from app.recherche.internes import router as router_internes
from app.recherche.moteur import MoteurRecherche
from app.recherche.routes import router as router_recherche
from app.recherche.sql import preparer_base
from app.clients.review import ClientReview
from app.recommandation.moteur import Recommandeur
from app.recommandation.parametres import lire_parametres
from app.recommandation.routes import router as router_recommandation
from app.routes import router
from app.transport.cache import CacheTTL
from app.transport.routes import router as router_transport
from app.transport.service import ServiceTransport

setup_logging(settings.SERVICE_NAME)
logger = logging.getLogger(__name__)


def initialiser_base() -> None:
    """Extensions (vector, unaccent), configuration plein texte de l'étape 5 puis tables,
    si AUTO_CREATE_TABLES."""
    if not settings.AUTO_CREATE_TABLES:
        return
    with engine.begin() as connexion:
        preparer_base(connexion)
    Base.metadata.create_all(bind=engine)
    logger.info("Extensions, configuration plein texte et tables vérifiées/créées (AUTO_CREATE_TABLES=true)")


@asynccontextmanager
async def lifespan(app: FastAPI):
    initialiser_base()
    app.state.llm = creer_client_llm(settings, JournalLLM(SessionLocal))
    app.state.catalog = ClientCatalog(settings.CATALOG_SERVICE_URL, settings.CATALOG_TIMEOUT_S)
    # Module 2 (étape 5) : un seul encodeur e5 en mémoire, partagé par la recherche et l'indexation.
    app.state.encodeur = Encodeur()
    app.state.recherche = MoteurRecherche(app.state.encodeur, settings.RECHERCHE_RRF_K,
                                          settings.RECHERCHE_NB_CANDIDATS)
    app.state.indexation = EtatIndexation()
    app.state.transport = ServiceTransport(app.state.catalog, CacheTTL(settings.TRANSPORT_CACHE_S),
                                           settings.TRANSPORT_DELAI_S)
    # Module 3 (étape 6) : paramètres lus une fois au démarrage (fichier TOML, étape 10 : back-office).
    app.state.recommandation = Recommandeur(
        app.state.recherche, lire_parametres(settings.RECO_PARAMETRES_FICHIER), app.state.transport,
        ClientReview(settings.REVIEW_SERVICE_URL, settings.REVIEW_TIMEOUT_S), SessionLocal)
    # Module 6 (étape 8, lot A2) : candidats des étapes 5 et 6 pour les modifications de l'agent, et
    # planificateur simulé en attendant le solveur CP-SAT (lot O2), signalé dans chaque itinéraire.
    # Sous-classe O3 de SourceCandidatsReelle (A2) : ajoute `transport_detaille` (statut de chaque recherche).
    app.state.source_candidats = SourceCandidatsItineraire(app.state.recommandation, SessionLocal)
    # Modules 4 et 5 (étape 7, lot O3) : Top-3 des hébergements de la recommandation pour POST /itineraire.
    app.state.source_hebergement = SourceHebergementReelle(app.state.recommandation, SessionLocal)
    # Lot O2 : solveur OR-Tools CP-SAT (même interface `Planificateur`), glouton de secours intégré.
    app.state.planificateur = PlanificateurCPSAT()
    # Étape 9 : positions des aéroports (POI) pour la carte de l'itinéraire, chargées à la 1re demande.
    app.state.aeroports = SourceAeroports(SessionLocal)
    # Boucle agentique (lot A1, partie 2) : le LLM choisit les outils du contrat A1 (garde-fous dans boucle.py).
    app.state.boucle = BoucleLLM()
    if settings.RECHERCHE_PRECHAUFFAGE:
        app.state.encodeur.prechauffer()  # thread : le démarrage ne l'attend pas
    # Module 1 : exemples few-shot dynamiques (même encodeur e5) ; None tant que NLU_EXEMPLES=fixes.
    app.state.selecteur_exemples = creer_selecteur(settings, app.state.encodeur)
    logger.info("Fournisseur LLM : %s (clé Claude %s, clé Groq %s)", settings.LLM_PROVIDER,
                "présente" if settings.ANTHROPIC_API_KEY else "absente",
                "présente" if settings.GROQ_API_KEY else "absente")
    # Préchauffage d'Ollama en arrière-plan : le démarrage ne l'attend pas (pistes NLU).
    tache = lancer_prechauffage(app, settings)
    yield
    if tache is not None and not tache.done():
        tache.cancel()
        with suppress(asyncio.CancelledError):
            await tache


app = FastAPI(
    title=settings.PROJECT_NAME,
    description="Moteur IA : compréhension, recherche, recommandation, itinéraire, agent.",
    version="0.6.0",
    docs_url="/docs",
    redoc_url=None,
    openapi_url=f"{settings.API_AI_PREFIX}/openapi.json",
    lifespan=lifespan,
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, rate_limit_exceeded_handler)
register_exception_handlers(app)


@app.get("/health", tags=["Système"])
def health():
    """Santé minimale, interrogée par le /health agrégé du gateway."""
    return {"service": settings.SERVICE_NAME, "status": "ok", "environment": settings.ENVIRONMENT}


app.include_router(router, prefix=settings.API_AI_PREFIX)
app.include_router(router_nlu, prefix=settings.API_AI_PREFIX)
app.include_router(router_recherche, prefix=settings.API_AI_PREFIX)
app.include_router(router_transport, prefix=settings.API_AI_PREFIX)
app.include_router(router_recommandation, prefix=settings.API_AI_PREFIX)
# Modules 4 et 5 (étape 7, lot O3) : itinéraire et budget.
app.include_router(router_itineraire, prefix=settings.API_AI_PREFIX)
app.include_router(router_lieux, prefix=settings.API_AI_PREFIX)
app.include_router(router_dialogue, prefix=settings.API_AI_PREFIX)
# Module 6 (étape 8, lot A3) : conversation avec l'agent en Server-Sent Events.
app.include_router(router_agent, prefix=settings.API_AI_PREFIX)
# Routes /internal/* : appels service → service (clé interne), bloquées par le gateway.
app.include_router(router_internes)
# Démonstration temporaire de la validation DL (page « DL test » du site client), sans LLM.
app.include_router(router_dl, prefix=settings.API_AI_PREFIX)
# Démonstration temporaire de la validation LLM (page « LLM test »), à retirer avec « DL test ».
app.include_router(router_llm_test, prefix=settings.API_AI_PREFIX)
