"""Routes publiques du module 3 : `POST /api/ai/recommander` et `POST /api/ai/recommander/reformuler`."""

import logging

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from voyara_common.auth import TokenIdentity, get_optional_identity
from voyara_common.limiter import limiter

from app.config import settings
from app.database import get_db
from app.recommandation.reformulation import reformuler
from app.recommandation.schemas import (ReponseRecommander, ReponseReformuler, RequeteRecommander,
                                        RequeteReformuler)
from app.transport.routes import aeroports_connus

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Recommandation (module 3)"])


@router.post("/recommander", response_model=ReponseRecommander)
@limiter.limit("30/minute")
async def recommander(
    request: Request,
    corps: RequeteRecommander,
    db: Session = Depends(get_db),
    identite: TokenIdentity | None = Depends(get_optional_identity),
) -> ReponseRecommander:
    """Top N activités et hébergements (score explicable et pondéré, diversité MMR, raisons en fr / en / ar)
    et Top 3 vols, voiture, transferts pour les besoins « oui » de la demande.

    Aucun LLM : les faits viennent des bases (index de l'étape 5, catalog, review, cache météo), le
    classement d'un score mesurable. Chaque résultat porte le lien de la page du site : l'agent propose,
    il ne réserve jamais. Une source indisponible rend son critère non applicable (avertissement)."""
    recommandeur = request.app.state.recommandation
    aeroports = aeroports_connus(db) if corps.transport else {}
    reponse = await recommandeur.recommander(db, corps.demande, aeroports, corps.k_activites, corps.k_hebergements,
                                             corps.transport, corps.langue)
    logger.info("Recommandation : %d activité(s), %d hébergement(s), %d recherche(s) transport, %d ms, utilisateur=%s",
                len(reponse["activites"]), len(reponse["hebergements"]), len(reponse["transport"]),
                reponse["latence_ms"], identite.user_id if identite else "anonyme")
    return ReponseRecommander(**reponse)


@router.post("/recommander/reformuler", response_model=ReponseReformuler)
@limiter.limit("10/minute")
async def reformuler_raisons(request: Request, corps: RequeteReformuler) -> ReponseReformuler:
    """Reformulation facultative des raisons par le LLM (Ollama sur ce poste). Délai, puis repli sur les
    phrases d'origine ; une reformulation qui change un nombre ou le nombre de phrases est rejetée."""
    resultat = await reformuler(getattr(request.app.state, "llm", None), corps.langue, corps.phrases,
                                settings.RECO_DELAI_REFORMULATION_S)
    return ReponseReformuler(**resultat)
