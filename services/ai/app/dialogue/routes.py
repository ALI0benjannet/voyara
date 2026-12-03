"""Route publique du dialogue guidé (étape 9) : `POST /api/ai/planifier/tour` (via le gateway)."""

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException, Request, status
from voyara_common.limiter import limiter

from app.dialogue.moteur import tour
from app.dialogue.schemas import ErreurDialogue, ReponseTour, RequeteTour

router = APIRouter(prefix="/planifier", tags=["Dialogue guidé (planifier)"])
FUSEAU_TUNIS = timezone(timedelta(hours=1), "Africa/Tunis")


@router.post("/tour", response_model=ReponseTour)
@limiter.limit("40/minute")
async def tour_de_dialogue(request: Request, corps: RequeteTour) -> ReponseTour:
    """Premier tour : `texte` (et/ou `destination_choisie`) → première question.
    Tours suivants : `demande` + `etat` renvoyés + `reponse` à la question posée → question suivante, ou
    `termine` avec le récapitulatif ; la `demande` finale va à `POST /api/ai/itineraire`.
    Au plus `DIALOGUE_QUESTIONS_MAX` questions ; 409 si l'alternance question → réponse n'est pas respectée."""
    reference = corps.date_reference or datetime.now(FUSEAU_TUNIS).date()
    try:
        return await tour(corps.texte, corps.destination_choisie, corps.demande, corps.etat, corps.reponse,
                          reference, getattr(request.app.state, "llm", None))
    except ErreurDialogue as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
