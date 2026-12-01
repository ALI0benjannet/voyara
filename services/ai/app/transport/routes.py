"""Route publique `POST /api/ai/transport/rechercher` (module 2, recherche structurée)."""

import logging
import time

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from voyara_common.auth import TokenIdentity, get_optional_identity
from voyara_common.limiter import limiter

from app.database import get_db
from app.models import Poi
from app.transport.criteres import (ReponseTransport, RequeteTransport, aeroports_par_ville, deriver_recherches,
                                    recherches_explicites)

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Transport (module 2)"])


def aeroports_connus(db: Session) -> dict[str, str]:
    """Ville → code IATA de l'aéroport le plus proche, d'après les POI `aeroport` (étape 2-bis)."""
    pois = db.scalars(select(Poi).where(Poi.type == "aeroport")).all()
    return aeroports_par_ville([{"iata": (p.tags or {}).get("iata"), "latitude": p.latitude,
                                 "longitude": p.longitude} for p in pois])


@router.post("/transport/rechercher", response_model=ReponseTransport)
@limiter.limit("30/minute")
async def rechercher_transport(
    request: Request,
    corps: RequeteTransport,
    db: Session = Depends(get_db),
    identite: TokenIdentity | None = Depends(get_optional_identity),
) -> ReponseTransport:
    """Vols, voitures et transferts disponibles, cherchés **en direct** dans catalog (jamais indexés),
    à partir d'une `DemandeVoyage` et/ou de critères explicites. Les offres sont celles de catalog,
    telles quelles, avec le lien de la page du site : l'agent propose, il ne réserve jamais.

    Catalog injoignable, lent ou lieu inconnu : liste vide et avertissement, jamais d'offre inventée."""
    reponse = await executer_transport(request.app.state.transport, db, corps)
    logger.info("Transport : %d recherche(s), statuts=%s, latence=%d ms, utilisateur=%s", len(reponse.recherches),
                [r.statut for r in reponse.recherches], reponse.latence_ms, identite.user_id if identite else "anonyme")
    return reponse


async def executer_transport(service, db: Session, corps: RequeteTransport) -> ReponseTransport:
    """Logique de la route, partagée avec l'outil `rechercher_transport` de l'agent (étape 8)."""
    debut = time.perf_counter()
    recherches, manquants, avertissements = [], [], []
    if corps.demande is not None:
        recherches, manquants, avertissements = deriver_recherches(corps.demande, aeroports_connus(db),
                                                                   corps.types)
    recherches += recherches_explicites(corps)
    resultats = await service.executer(recherches, corps.nb_offres)
    return ReponseTransport(recherches=resultats, champs_manquants=manquants, avertissements=avertissements,
                            latence_ms=round((time.perf_counter() - debut) * 1000))
