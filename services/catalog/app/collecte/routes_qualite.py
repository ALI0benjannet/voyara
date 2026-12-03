"""Route admin des indicateurs de qualité et de fraîcheur de la collecte (lot 6).

`GET /api/v1/collecte/indicateurs?fenetre_jours=7` : indicateurs par source, doublons entre canaux et résumé
(voir `app/collecte/indicateurs.py`). Lecture seule, réservée à l'admin ; le gateway relaie déjà
`/api/v1/collecte`. Destinée à la page admin « Sources & collectes » (lot 5).
"""

from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from voyara_common.auth import require_admin

from app.collecte.indicateurs import calculer
from app.database import get_db

qualite_router = APIRouter(prefix="/collecte", tags=["Collecte des offres (admin)"],
                           dependencies=[Depends(require_admin)])


@qualite_router.get("/indicateurs")
def indicateurs(fenetre_jours: int = Query(7, ge=1, le=90, description="Fenêtre des collectes, en jours"),
                db: Session = Depends(get_db)) -> dict[str, Any]:  # noqa: B008 — convention FastAPI du service
    return calculer(db, fenetre_jours=fenetre_jours)
