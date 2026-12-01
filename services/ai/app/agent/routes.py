"""Routes publiques de l'agent (étape 8, lot A3), via le gateway.

- `POST /api/ai/agent/messages` : un tour de conversation en Server-Sent Events.
- `GET /api/ai/agent/conversations/{id}` : historique et dernière version de l'itinéraire.

Authentification facultative, comme `/comprendre` : sans token, conversation anonyme (relue par
quiconque connaît son UUID) ; avec un token valide, conversation rattachée au compte et invisible pour
les autres ; token invalide ou expiré → 401.

Événements SSE émis, dans cet ordre :

| Événement               | Données                                                              |
|-------------------------|----------------------------------------------------------------------|
| `conversation`          | `id`, `langue`, `version` (dernière connue) — toujours en premier     |
| `texte`                 | `morceau` : texte de l'agent, dès qu'il est produit                   |
| `outil`                 | `etat` (`debut` / `fin`), `nom`, puis `statut`, `duree_ms`            |
| `itineraire_mis_a_jour` | une fois par nouvelle version : `version`, `version_precedente`,      |
|                         | `origine`, `consigne`, `changements`, `itineraire`                    |
| `fin`                   | `texte` complet, `nb_iterations`, `version`                           |
| `erreur`                | `code`, `message` — remplace `fin` (boucle absente, délai, panne)     |

Un commentaire `: ping` est envoyé après `AGENT_SSE_PING_S` secondes sans événement, pour qu'aucun
intermédiaire ne coupe la connexion pendant un appel LLM lent.
"""

import asyncio
import json
import logging
import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractContextManager
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from voyara_common.auth import TokenIdentity, get_optional_identity
from voyara_common.limiter import limiter

from app.agent import memoire
from app.agent.flux import Fin, OutilDebut, OutilFin, Texte
from app.agent.outils import ContexteOutils
from app.config import settings
from app.database import SessionLocal
from app.llm.base import Message

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/agent", tags=["Agent (module 6)"])

# La Tunisie est à UTC+1 toute l'année (même convention que /comprendre).
FUSEAU_TUNIS = timezone(timedelta(hours=1), "Africa/Tunis")
_ROLES_LLM = {"utilisateur": "user", "assistant": "assistant"}  # les résumés d'outils ne sont pas rejoués


class RequeteMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    texte: str = Field(..., min_length=1, max_length=2000)
    conversation_id: uuid.UUID | None = None
    langue: Literal["fr", "en", "ar"] | None = None


def fabrique_sessions() -> Callable[[], AbstractContextManager]:
    """Fabrique de sessions de la base `voyara_ai` (remplacée dans les tests)."""
    return SessionLocal


def _sse(evenement: str, donnees: dict[str, Any]) -> str:
    return f"event: {evenement}\ndata: {json.dumps(donnees, ensure_ascii=False, default=str)}\n\n"


def _utilisateur(identite: TokenIdentity | None) -> int | None:
    return int(identite.user_id) if identite is not None else None


def _introuvable() -> HTTPException:
    return HTTPException(status_code=404, detail="Conversation introuvable")


def _version_json(v: memoire.VersionItineraire, precedente: int) -> dict[str, Any]:
    return {"version": v.numero, "version_precedente": precedente, "origine": v.origine, "consigne": v.consigne,
            "changements": v.changements, "itineraire": v.itineraire.model_dump(mode="json")}


# =========================================================================== POST /agent/messages


@router.post("/messages", response_class=StreamingResponse,
             responses={200: {"content": {"text/event-stream": {}}}, 401: {}, 404: {}, 429: {}})
@limiter.limit(lambda: settings.AGENT_LIMITE_MESSAGES)
async def envoyer_message(
    request: Request,
    corps: RequeteMessage,
    identite: TokenIdentity | None = Depends(get_optional_identity),
    fabrique: Callable[[], AbstractContextManager] = Depends(fabrique_sessions),
) -> StreamingResponse:
    """Un tour de conversation : la réponse de l'agent arrive en Server-Sent Events."""
    utilisateur_id = _utilisateur(identite)
    # Avant le flux : une conversation inconnue doit donner un vrai 404, pas un événement.
    with fabrique() as db:
        try:
            conversation = memoire.reprendre_ou_creer(db, corps.conversation_id, corps.langue or "fr", utilisateur_id)
        except memoire.ConversationIntrouvable:
            raise _introuvable() from None
        conversation_id, langue = conversation.id, corps.langue or conversation.langue
        memoire.ajouter_message(db, conversation_id, "utilisateur", corps.texte)
        messages = [Message(_ROLES_LLM[m.role], m.contenu) for m in memoire.historique(db, conversation_id)
                    if m.role in _ROLES_LLM]
        derniere = memoire.derniere_version(db, conversation_id)
    version_connue = derniere.numero if derniere else 0

    ctx = ContexteOutils(state=request.app.state, session=fabrique,
                         date_reference=datetime.now(FUSEAU_TUNIS).date(), langue=langue,
                         delai_nlu_s=settings.NLU_DELAI_LLM_S,
                         etat={"conversation_id": conversation_id, "version": version_connue})
    boucle = getattr(request.app.state, "boucle", None)
    logger.info("Agent : conversation=%s utilisateur=%s boucle=%s", conversation_id,
                utilisateur_id or "anonyme", type(boucle).__name__ if boucle else "absente")

    flux = _flux(boucle, messages, ctx, fabrique, conversation_id, langue, version_connue)
    return StreamingResponse(flux, media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


async def _flux(boucle: Any, messages: list[Message], ctx: ContexteOutils,
                fabrique: Callable[[], AbstractContextManager], conversation_id: uuid.UUID, langue: str,
                version_connue: int) -> AsyncIterator[str]:
    yield _sse("conversation", {"id": str(conversation_id), "langue": langue, "version": version_connue})
    if boucle is None:
        yield _sse("erreur", {"code": "agent_indisponible",
                              "message": "L'agent n'est pas encore branché (boucle du lot A1)."})
        return

    # La tâche productrice fait TOUT le travail ordonné (boucle, enregistrements, détection des versions)
    # et dépose des événements SSE déjà formés. Détecter les versions ici, juste après chaque outil et
    # avant que la boucle ne passe au suivant, garantit qu'une version est rattachée au bon outil même
    # si le client lit plus lentement que la boucle ne calcule.
    file: asyncio.Queue[str | None] = asyncio.Queue()

    async def produire() -> None:
        connue = version_connue
        textes: list[str] = []
        try:
            async with asyncio.timeout(settings.AGENT_DELAI_TOUR_S):
                async for evenement in boucle.executer(messages, ctx):
                    if isinstance(evenement, Texte):
                        textes.append(evenement.morceau)
                        await file.put(_sse("texte", {"morceau": evenement.morceau}))
                    elif isinstance(evenement, OutilDebut):
                        await file.put(_sse("outil", {"etat": "debut", "nom": evenement.nom,
                                                      "arguments": evenement.arguments}))
                    elif isinstance(evenement, OutilFin):
                        await file.put(_sse("outil", {"etat": "fin", "nom": evenement.nom, "statut": evenement.statut,
                                                      "duree_ms": evenement.duree_ms}))
                        for v in _nouvelles_versions(fabrique, conversation_id, connue, evenement):
                            await file.put(_sse("itineraire_mis_a_jour", _version_json(v, connue)))
                            connue = v.numero
                        ctx.etat["version"] = connue
                    elif isinstance(evenement, Fin):
                        texte = evenement.texte or "".join(textes)
                        with fabrique() as db:
                            memoire.ajouter_message(db, conversation_id, "assistant", texte)
                        await file.put(_sse("fin", {"texte": texte, "nb_iterations": evenement.nb_iterations,
                                                    "version": connue}))
        except TimeoutError:
            await file.put(_sse("erreur", {"code": "delai", "message":
                                           f"Réponse trop longue (plus de {settings.AGENT_DELAI_TOUR_S:.0f} s)."}))
        except Exception as exc:
            logger.exception("Boucle de l'agent en échec")
            await file.put(_sse("erreur", {"code": "erreur_agent",
                                           "message": f"L'agent a rencontré une erreur ({type(exc).__name__})."}))
        finally:
            await file.put(None)

    tache = asyncio.create_task(produire())
    try:
        while True:
            try:
                morceau = await asyncio.wait_for(file.get(), timeout=settings.AGENT_SSE_PING_S)
            except TimeoutError:
                yield ": ping\n\n"
                continue
            if morceau is None:
                break
            yield morceau
    finally:
        # Client déconnecté ou flux terminé : la boucle ne continue pas à consommer des appels LLM.
        if not tache.done():
            tache.cancel()


def _nouvelles_versions(fabrique: Callable[[], AbstractContextManager], conversation_id: uuid.UUID, connue: int,
                        evenement: OutilFin) -> list[memoire.VersionItineraire]:
    """Enregistre le résumé de l'outil et renvoie les versions créées depuis `connue`, dans l'ordre."""
    with fabrique() as db:
        memoire.ajouter_message(db, conversation_id, "outil", evenement.resume or evenement.statut,
                                outil_nom=evenement.nom,
                                donnees={"statut": evenement.statut, "duree_ms": evenement.duree_ms})
        derniere = memoire.derniere_version(db, conversation_id)
        numeros = range(connue + 1, (derniere.numero if derniere else 0) + 1)
        return [v for v in (memoire.version(db, conversation_id, n) for n in numeros) if v is not None]


# =========================================================================== GET /agent/conversations/{id}


@router.get("/conversations/{conversation_id}")
@limiter.limit(lambda: settings.AGENT_LIMITE_LECTURE)
async def lire_conversation(
    request: Request,
    conversation_id: str,
    identite: TokenIdentity | None = Depends(get_optional_identity),
    fabrique: Callable[[], AbstractContextManager] = Depends(fabrique_sessions),
) -> dict[str, Any]:
    """Historique des messages et dernière version de l'itinéraire (404 si inconnue ou à un autre compte)."""
    with fabrique() as db:
        try:
            conversation = memoire.obtenir_conversation(db, conversation_id, _utilisateur(identite))
        except memoire.ConversationIntrouvable:
            raise _introuvable() from None
        messages = memoire.historique(db, conversation.id)
        derniere = memoire.derniere_version(db, conversation.id)
        versions = memoire.lister_versions(db, conversation.id)
        return {
            "id": str(conversation.id), "langue": conversation.langue, "cree_le": conversation.cree_le,
            "messages": [{"role": m.role, "contenu": m.contenu, "outil_nom": m.outil_nom, "cree_le": m.cree_le}
                         for m in messages],
            "versions": versions,
            "version": derniere.numero if derniere else None,
            "itineraire": derniere.itineraire.model_dump(mode="json") if derniere else None,
        }
