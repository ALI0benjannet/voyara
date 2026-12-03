import logging
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from voyara_common.exceptions import register_exception_handlers
from voyara_common.logging import setup_logging

from app.admin_routes import admin_router
from app.collecte.connecteurs import ConnecteurApi
from app.collecte.migration import appliquer as appliquer_migration_collecte
from app.collecte.planificateur import boucle_planifiee, enregistrer_connecteur
from app.collecte.routes import collecte_router
from app.collecte.routes_partenaires import partenaires_router
from app.collecte.routes_qualite import qualite_router
from app.collecte.scraping import ConnecteurScraping
from app.config import settings
from app.database import Base, SessionLocal, engine
from app.etiquetage_routes import etiquetage_router
from app.offres_routes import offres_router
from app.provider_routes import moderation_router, provider_router
from app.internal_offres_routes import internal_offres_router
from app.routers import internal_router, public_router
from app.travel_routes import travel_router

setup_logging(settings.SERVICE_NAME)
logger = logging.getLogger(__name__)

# Connecteurs de collecte disponibles (lot 4 : scraping autorisé ; lots 2 et 3 : API, partenaires)
enregistrer_connecteur(ConnecteurScraping())
enregistrer_connecteur(ConnecteurApi())  # lot 2 : Duffel et API partenaire, selon configuration.connecteur

app = FastAPI(
    title=settings.PROJECT_NAME,
    description="Service catalogue : activités, catégories et disponibilités.",
    version="1.0.0",
    docs_url="/docs",
    redoc_url=None,
    openapi_url=f"{settings.API_V1_PREFIX}/openapi.json",
)

register_exception_handlers(app)

# Photos d'activités — propriété du catalog-service (gateway : /static/activities → ici)
static_dir = Path(__file__).resolve().parents[1] / "static"
(static_dir / "activities").mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")


@app.on_event("startup")
def init_db() -> None:
    if settings.AUTO_CREATE_TABLES:
        Base.metadata.create_all(bind=engine)
        # Collecte (lot 1) : colonnes de provenance sur les tables existantes, idempotent.
        with engine.begin() as connexion:
            appliquer_migration_collecte(connexion)
        logger.info("Tables vérifiées/créées (AUTO_CREATE_TABLES=true)")


_taches_fond: list = []


@app.on_event("startup")
async def lancer_collecte_planifiee() -> None:
    """Collecte automatique des offres (COLLECTE_AUTO) : désactivée par défaut en développement."""
    if settings.COLLECTE_AUTO:
        import asyncio

        _taches_fond.append(asyncio.create_task(boucle_planifiee(SessionLocal, settings.COLLECTE_INTERVALLE_S)))
        logger.info("Collecte planifiée active (toutes les %.0f s)", settings.COLLECTE_INTERVALLE_S)


@app.on_event("shutdown")
async def arreter_collecte_planifiee() -> None:
    for tache in _taches_fond:
        tache.cancel()


@app.get("/health", tags=["Système"])
def health():
    return {"service": settings.SERVICE_NAME, "status": "ok", "environment": settings.ENVIRONMENT}


app.include_router(public_router, prefix=settings.API_V1_PREFIX)
app.include_router(admin_router, prefix=settings.API_V1_PREFIX)
app.include_router(travel_router, prefix=settings.API_V1_PREFIX)
app.include_router(offres_router, prefix=settings.API_V1_PREFIX)
app.include_router(provider_router, prefix=settings.API_V1_PREFIX)
app.include_router(moderation_router, prefix=settings.API_V1_PREFIX)
app.include_router(etiquetage_router, prefix=settings.API_V1_PREFIX)
app.include_router(collecte_router, prefix=settings.API_V1_PREFIX)
app.include_router(partenaires_router, prefix=settings.API_V1_PREFIX)  # flux des partenaires (lot 3)
app.include_router(qualite_router, prefix=settings.API_V1_PREFIX)  # lot 6 : indicateurs de la collecte
app.include_router(internal_router)
app.include_router(internal_offres_router)
