"""Route interne `/internal/reindexer` (jamais exposée par le gateway, clé interne exigée).

`POST` lance l'indexation dans un thread et répond 202 tout de suite (un réencodage complet sur
CPU dépasse le délai d'un appel HTTP) ; `GET` donne l'état et le dernier rapport. Un verrou
empêche deux indexations simultanées (409).
"""

import asyncio
import logging
import threading
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from voyara_common.internal import require_internal_key

from app.database import SessionLocal
from app.recherche.indexation import reindexer

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/internal", tags=["Interne"], include_in_schema=False,
                   dependencies=[Depends(require_internal_key)])

SOURCES = ("activite", "hebergement", "poi")


class EtatIndexation:
    def __init__(self):
        self._verrou = threading.Lock()
        self.en_cours = False
        self.demarre_le: str | None = None
        self.termine_le: str | None = None
        self.dernier_rapport: dict[str, Any] | None = None
        self.erreur: str | None = None

    def vers_dict(self) -> dict[str, Any]:
        return {"en_cours": self.en_cours, "demarre_le": self.demarre_le, "termine_le": self.termine_le,
                "dernier_rapport": self.dernier_rapport, "erreur": self.erreur}

    def demarrer(self, executer) -> bool:
        with self._verrou:
            if self.en_cours:
                return False
            self.en_cours, self.erreur = True, None
            self.demarre_le, self.termine_le = datetime.now(UTC).isoformat(timespec="seconds"), None
        threading.Thread(target=self._executer, args=(executer,), daemon=True, name="reindexation").start()
        return True

    def _executer(self, executer) -> None:
        try:
            self.dernier_rapport = executer()
        except Exception as exc:  # noqa: BLE001 — rapportée par GET /internal/reindexer
            logger.exception("Échec de la réindexation")
            self.erreur = f"{type(exc).__name__}: {str(exc)[:200]}"
        finally:
            self.termine_le = datetime.now(UTC).isoformat(timespec="seconds")
            self.en_cours = False


def _sources(valeur: str) -> tuple[str, ...]:
    choisies = tuple(s.strip() for s in valeur.split(",") if s.strip())
    inconnues = [s for s in choisies if s not in SOURCES]
    if inconnues or not choisies:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"sources inconnues : {inconnues}")
    return choisies


@router.post("/reindexer", status_code=status.HTTP_202_ACCEPTED)
def lancer_reindexation(request: Request, complet: bool = Query(False),
                        sources: str = Query(",".join(SOURCES))) -> dict[str, Any]:
    """Indexation incrémentale (par empreinte) ; `complet=true` réencode tout."""
    choisies = _sources(sources)
    etat: EtatIndexation = request.app.state.indexation
    etat_app = request.app.state

    def executer() -> dict[str, Any]:
        catalog, encodeur = etat_app.catalog, etat_app.encodeur
        with SessionLocal() as db:
            return asyncio.run(reindexer(catalog, db, encodeur, choisies, complet)).vers_dict()

    if not etat.demarrer(executer):
        raise HTTPException(status.HTTP_409_CONFLICT, "une indexation est déjà en cours")
    return etat.vers_dict()


@router.get("/reindexer")
def etat_reindexation(request: Request) -> dict[str, Any]:
    return request.app.state.indexation.vers_dict() | {"encodeur": request.app.state.encodeur.etat}
