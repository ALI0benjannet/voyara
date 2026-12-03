"""Routes publiques des lieux (étape 9) : `GET /api/ai/lieux/suggestions` et `GET /api/ai/lieux/proche`."""

from dataclasses import asdict
from typing import Any

from fastapi import APIRouter, Query, Request
from voyara_common.limiter import limiter

from app.lieux import ServiceLieux, ville_proche

router = APIRouter(prefix="/lieux", tags=["Lieux (destination)"])


def _service(request: Request) -> ServiceLieux:
    service = getattr(request.app.state, "lieux", None)
    if service is None:
        service = request.app.state.lieux = ServiceLieux()
    return service


@router.get("/suggestions")
@limiter.limit("90/minute")
async def suggestions(request: Request, q: str = Query(..., min_length=1, max_length=100),
                      limite: int = Query(8, ge=1, le=15)) -> dict[str, Any]:
    """Saisie du client → lieux de Tunisie rattachés à une ville couverte (la `ville` va dans la demande)."""
    trouvees, avertissements = await _service(request).suggerer(q, limite)
    return {"suggestions": [asdict(s) for s in trouvees], "avertissements": avertissements}


@router.get("/proche")
@limiter.limit("30/minute")
async def proche(request: Request, lat: float = Query(..., ge=-90, le=90),
                 lon: float = Query(..., ge=-180, le=180)) -> dict[str, Any]:
    """Position du navigateur (avec l'accord du client) → ville couverte la plus proche ; rien n'est stocké."""
    return {"ville": ville_proche(lat, lon)}
