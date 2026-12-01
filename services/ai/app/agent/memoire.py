"""Mémoire de l'agent (étape 8, lot A2) : conversations, messages et versions d'itinéraire.

Fonctions synchrones sur une `Session` SQLAlchemy de `voyara_ai`, sans dépendre de FastAPI : la
boucle (A1), l'endpoint SSE (A3) et les tests les appellent de la même façon.

Règles :
- une version n'est jamais modifiée : une modification enregistre la version suivante ;
- le numéro de version est calculé sous verrou (`SELECT … FOR UPDATE` sur la conversation) ;
- `base_numero` permet de refuser une version calculée à partir d'une version qui n'est plus la
  dernière (deux modifications simultanées) : « une modification part toujours de la dernière ».
"""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agent.planification import ContextePlanification
from app.config import settings
from app.itineraire.modeles import Itineraire
from app.models import ROLES_MESSAGE, Conversation, ItineraireVersion, Message

Role = Literal["utilisateur", "assistant", "outil"]
Origine = Literal["construction", "modification"]
LANGUES_CONVERSATION = ("fr", "en", "ar")


class ConversationIntrouvable(LookupError):
    """Conversation absente, ou appartenant à un autre compte (même réponse : rien n'est révélé)."""


class VersionPerimee(RuntimeError):
    """La version de base d'une modification n'est plus la dernière : recalculer depuis la dernière."""

    def __init__(self, attendue: int, derniere: int):
        super().__init__(f"version {attendue} attendue comme dernière, mais la dernière est la {derniere}")
        self.attendue = attendue
        self.derniere = derniere


@dataclass(frozen=True)
class VersionItineraire:
    """Vue d'une ligne `itineraires_versions`, avec l'itinéraire et le contexte revalidés."""

    conversation_id: uuid.UUID
    numero: int
    itineraire: Itineraire
    contexte: ContextePlanification
    origine: str
    consigne: str | None
    changements: dict[str, Any] | None
    cree_le: datetime | None


def _vue(ligne: ItineraireVersion) -> VersionItineraire:
    return VersionItineraire(
        conversation_id=ligne.conversation_id, numero=ligne.numero_version,
        itineraire=Itineraire.model_validate(ligne.itineraire),
        contexte=ContextePlanification.model_validate(ligne.contexte or {}),
        origine=ligne.origine, consigne=ligne.consigne, changements=ligne.changements, cree_le=ligne.cree_le)


def _uuid(valeur: uuid.UUID | str) -> uuid.UUID:
    try:
        return valeur if isinstance(valeur, uuid.UUID) else uuid.UUID(str(valeur))
    except ValueError as exc:
        raise ConversationIntrouvable(str(valeur)) from exc


# =========================================================================== conversations


def creer_conversation(db: Session, langue: str = "fr", utilisateur_id: int | None = None) -> Conversation:
    conversation = Conversation(langue=langue if langue in LANGUES_CONVERSATION else "fr",
                                utilisateur_id=utilisateur_id)
    db.add(conversation)
    db.commit()
    return conversation


def obtenir_conversation(db: Session, conversation_id: uuid.UUID | str,
                         utilisateur_id: int | None = None) -> Conversation:
    """La conversation, si l'appelant y a droit. Une conversation liée à un compte n'est rendue qu'à
    ce compte ; une conversation anonyme l'est à quiconque connaît son UUID."""
    conversation = db.get(Conversation, _uuid(conversation_id))
    if conversation is None:
        raise ConversationIntrouvable(str(conversation_id))
    if conversation.utilisateur_id is not None and conversation.utilisateur_id != utilisateur_id:
        raise ConversationIntrouvable(str(conversation_id))
    return conversation


def reprendre_ou_creer(db: Session, conversation_id: uuid.UUID | str | None, langue: str = "fr",
                       utilisateur_id: int | None = None) -> Conversation:
    if conversation_id is None:
        return creer_conversation(db, langue, utilisateur_id)
    return obtenir_conversation(db, conversation_id, utilisateur_id)


# =========================================================================== messages


def ajouter_message(db: Session, conversation_id: uuid.UUID | str, role: Role, contenu: str,
                    outil_nom: str | None = None, donnees: dict[str, Any] | None = None) -> Message:
    if role not in ROLES_MESSAGE:
        raise ValueError(f"rôle inconnu : {role} (attendu : {', '.join(ROLES_MESSAGE)})")
    message = Message(conversation_id=_uuid(conversation_id), role=role, contenu=contenu, outil_nom=outil_nom,
                      donnees=donnees)
    db.add(message)
    db.commit()
    return message


def historique(db: Session, conversation_id: uuid.UUID | str, limite: int | None = None) -> list[Message]:
    """Les `limite` messages les plus récents (configuration par défaut), du plus ancien au plus récent."""
    limite = limite or settings.AGENT_HISTORIQUE_MAX
    lignes = db.scalars(select(Message).where(Message.conversation_id == _uuid(conversation_id))
                        .order_by(Message.id.desc()).limit(limite)).all()
    return list(reversed(lignes))


# =========================================================================== versions


def _dernier_numero(db: Session, conversation_id: uuid.UUID) -> int:
    return db.scalar(select(func.coalesce(func.max(ItineraireVersion.numero_version), 0))
                     .where(ItineraireVersion.conversation_id == conversation_id)) or 0


def enregistrer_version(db: Session, conversation_id: uuid.UUID | str, itineraire: Itineraire,
                        contexte: ContextePlanification, origine: Origine, consigne: str | None = None,
                        changements: dict[str, Any] | None = None,
                        base_numero: int | None = None) -> VersionItineraire:
    """Enregistre la version suivante. Avec `base_numero`, refuse (`VersionPerimee`) si une autre
    version a été enregistrée depuis celle qui a servi de base au calcul."""
    cid = _uuid(conversation_id)
    # Verrou sur la conversation : deux enregistrements simultanés ne prennent pas le même numéro.
    if db.scalar(select(Conversation.id).where(Conversation.id == cid).with_for_update()) is None:
        raise ConversationIntrouvable(str(conversation_id))
    dernier = _dernier_numero(db, cid)
    if base_numero is not None and base_numero != dernier:
        db.rollback()
        raise VersionPerimee(base_numero, dernier)
    ligne = ItineraireVersion(conversation_id=cid, numero_version=dernier + 1,
                              itineraire=itineraire.model_dump(mode="json"),
                              contexte=contexte.model_dump(mode="json"), origine=origine, consigne=consigne,
                              changements=changements)
    db.add(ligne)
    db.commit()
    return _vue(ligne)


def derniere_version(db: Session, conversation_id: uuid.UUID | str) -> VersionItineraire | None:
    ligne = db.scalars(select(ItineraireVersion).where(ItineraireVersion.conversation_id == _uuid(conversation_id))
                       .order_by(ItineraireVersion.numero_version.desc()).limit(1)).first()
    return _vue(ligne) if ligne else None


def version(db: Session, conversation_id: uuid.UUID | str, numero: int) -> VersionItineraire | None:
    ligne = db.scalars(select(ItineraireVersion).where(ItineraireVersion.conversation_id == _uuid(conversation_id),
                                                       ItineraireVersion.numero_version == numero)).first()
    return _vue(ligne) if ligne else None


def lister_versions(db: Session, conversation_id: uuid.UUID | str) -> list[dict[str, Any]]:
    """Résumé de toutes les versions (sans le JSON complet), de la première à la dernière."""
    lignes = db.execute(select(ItineraireVersion.numero_version, ItineraireVersion.origine,
                               ItineraireVersion.consigne, ItineraireVersion.cree_le)
                        .where(ItineraireVersion.conversation_id == _uuid(conversation_id))
                        .order_by(ItineraireVersion.numero_version)).all()
    return [{"numero": n, "origine": o, "consigne": c, "cree_le": d} for n, o, c, d in lignes]
