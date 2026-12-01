"""Modèles du moteur IA (base `voyara_ai`).

Étape 1 : points d'intérêt OpenStreetMap et cache météo Open-Meteo.
Étape 3 : journal des appels LLM (`llm_appels`).
Étape 5 : index de recherche hybride (`documents_index`, pgvector + plein texte).
Étape 8 (lot A2) : mémoire de l'agent (`conversations`, `messages`, `itineraires_versions`).
Aucune référence SQL vers les autres services (database-per-service) : une
activité du catalogue n'est jamais jointe à un POI, le rapprochement se fait
par coordonnées GPS côté moteur.
"""

import uuid
from datetime import date, datetime

from sqlalchemy import (JSON, Computed, Date, DateTime, Float, ForeignKey, Index, Integer, String, Text,
                        UniqueConstraint, Uuid, func)
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.recherche.sql import CONFIG_FTS
from app.recherche.vecteur import Vecteur

# `aeroport` ajouté à l'étape 2-bis : position des aéroports pour les transferts et
# l'heure d'arrivée (le code IATA reste dans `tags["iata"]`, clé du référentiel catalog).
TYPES_POI = ("restaurant", "plage", "musee", "monument", "souk", "parc", "cafe", "aeroport")


class Poi(Base):
    __tablename__ = "pois"
    __table_args__ = (Index("ix_pois_ville_type", "ville", "type"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    type: Mapped[str] = mapped_column(String(20))
    nom: Mapped[str] = mapped_column(String(255))
    # Traductions issues de `name:en` / `name:ar` d'OSM ; `nom` sert de repli.
    nom_en: Mapped[str | None] = mapped_column(String(255), nullable=True)
    nom_ar: Mapped[str | None] = mapped_column(String(255), nullable=True)
    ville: Mapped[str] = mapped_column(String(100))
    latitude: Mapped[float] = mapped_column(Float)
    longitude: Mapped[float] = mapped_column(Float)
    # Valeur OSM `opening_hours` telle quelle, et sa version structurée
    # ({"lundi": [["09:00", "18:00"]], ...}) quand elle est analysable.
    horaires_ouverture: Mapped[str | None] = mapped_column(Text, nullable=True)
    # none_as_null : None devient un NULL SQL (et non le JSON `null`), mesurable par IS NULL
    horaires_normalises: Mapped[dict | None] = mapped_column(JSON(none_as_null=True), nullable=True)
    prix_moyen: Mapped[float | None] = mapped_column(Float, nullable=True)  # en DT
    tags: Mapped[dict] = mapped_column(JSON, default=dict)
    source: Mapped[str] = mapped_column(String(20), default="osm")
    # Identifiant chez la source (`node/123`, `way/456`) : clé de l'upsert idempotent.
    source_id: Mapped[str] = mapped_column(String(50), unique=True)
    maj_le: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class MeteoCache(Base):
    __tablename__ = "meteo_cache"
    __table_args__ = (UniqueConstraint("ville", "date", name="uq_meteo_ville_date"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    ville: Mapped[str] = mapped_column(String(100))
    date: Mapped[date] = mapped_column(Date)
    temp_min: Mapped[float | None] = mapped_column(Float, nullable=True)  # °C
    temp_max: Mapped[float | None] = mapped_column(Float, nullable=True)  # °C
    precipitations: Mapped[float | None] = mapped_column(Float, nullable=True)  # mm
    code_meteo: Mapped[int | None] = mapped_column(Integer, nullable=True)  # code WMO
    maj_le: Mapped[datetime] = mapped_column(DateTime(timezone=True))


# `delai` : appel coupé par le délai de l'appelant (route NLU à 25 s), pistes NLU du 28/11/2026.
STATUTS_APPEL_LLM = ("succes", "erreur", "refus", "bascule", "delai")


class LlmAppel(Base):
    """Une ligne par tentative d'appel LLM (étape 3) : coût, latence, fiabilité mesurables.

    Ni prompt, ni réponse, ni clé : seulement des métadonnées. Une bascule Claude -> Ollama
    donne deux lignes, la seconde pointant vers la première (`appel_parent_id`)."""

    __tablename__ = "llm_appels"
    __table_args__ = (Index("ix_llm_appels_provider_cree_le", "provider", "cree_le"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    provider: Mapped[str] = mapped_column(String(20))  # claude | ollama
    modele: Mapped[str] = mapped_column(String(100))
    usage: Mapped[str] = mapped_column(String(50), default="inconnu")  # essai, nlu, agent...
    statut: Mapped[str] = mapped_column(String(20))  # voir STATUTS_APPEL_LLM
    tokens_entree: Mapped[int] = mapped_column(Integer, default=0)
    tokens_sortie: Mapped[int] = mapped_column(Integer, default=0)
    latence_ms: Mapped[int] = mapped_column(Integer, default=0)
    cout_estime: Mapped[float | None] = mapped_column(Float, nullable=True)  # USD
    erreur: Mapped[str | None] = mapped_column(Text, nullable=True)  # classe + message court
    appel_parent_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)


# --- Étape 5 : index de recherche hybride (module 2) ------------------------------

SOURCES_DOCUMENT = ("activite", "hebergement", "poi")  # le transport n'est JAMAIS indexé
DIMENSION_EMBEDDING = 768  # multilingual-e5-base


class DocumentIndex(Base):
    """Un document cherchable : activité ou hébergement (copie de catalog, via /internal/*) ou POI.

    `source_id` est l'id chez le propriétaire (catalog pour une activité ou un hébergement, table
    `pois` pour un POI) : un simple entier, jamais une clé étrangère (database-per-service).
    `tsv` (BM25) et `embedding` (cosinus) sont les deux représentations de la recherche hybride."""

    __tablename__ = "documents_index"
    __table_args__ = (
        UniqueConstraint("source", "source_id", name="uq_documents_index_source"),
        Index("ix_documents_index_source_ville", "source", "ville"),
        Index("ix_documents_index_tsv", "tsv", postgresql_using="gin"),
        Index("ix_documents_index_embedding", "embedding", postgresql_using="hnsw",
              postgresql_ops={"embedding": "vector_cosine_ops"}),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(20))  # voir SOURCES_DOCUMENT
    source_id: Mapped[int] = mapped_column(Integer)
    # Catégorie d'une activité, type d'hébergement (hotel, maison_hotes...) ou type de POI
    type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    ville: Mapped[str | None] = mapped_column(String(100), nullable=True)  # l'une des 29 villes
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    prix: Mapped[float | None] = mapped_column(Float, nullable=True)  # DT : prix, prix_nuit ou prix_moyen
    titre: Mapped[str] = mapped_column(String(255))
    titre_en: Mapped[str | None] = mapped_column(String(255), nullable=True)
    titre_ar: Mapped[str | None] = mapped_column(String(255), nullable=True)
    texte_indexe: Mapped[str] = mapped_column(Text)  # titre + description + tags, fr puis en et ar
    texte_fts: Mapped[str] = mapped_column(Text)  # texte_indexe normalisé (texte.normaliser_fts)
    texte_embedding: Mapped[str] = mapped_column(Text)  # texte encodé par e5 (bloc fr + titres en/ar)
    tsv: Mapped[str] = mapped_column(
        TSVECTOR, Computed(f"to_tsvector('{CONFIG_FTS}'::regconfig, texte_fts)", persisted=True))
    embedding: Mapped[list[float]] = mapped_column(Vecteur(DIMENSION_EMBEDDING))
    modele_embedding: Mapped[str] = mapped_column(String(100))
    empreinte: Mapped[str] = mapped_column(String(64))  # sha256(modèle + texte_embedding)
    # Attributs pour les modules suivants (thèmes, public, niveau de marche, étoiles, capacité...)
    attributs: Mapped[dict] = mapped_column(JSON, default=dict)
    maj_le: Mapped[datetime] = mapped_column(DateTime(timezone=True))


# --- Étape 8 : mémoire de l'agent (module 6, lot A2) ----------------------------

ROLES_MESSAGE = ("utilisateur", "assistant", "outil")
ORIGINES_VERSION = ("construction", "modification")


class Conversation(Base):
    """Une conversation avec l'agent. L'identifiant est un UUID : la conversation sera relue par
    `GET /api/ai/agent/conversations/{id}` avec une authentification facultative (lot A3), un entier
    se devinerait. `utilisateur_id` est l'id du compte (service auth) : un simple entier, sans FK."""

    __tablename__ = "conversations"
    __table_args__ = (Index("ix_conversations_utilisateur", "utilisateur_id"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    utilisateur_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    langue: Mapped[str] = mapped_column(String(5), default="fr")  # fr | en | ar
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    maj_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(),
                                             onupdate=func.now())


class Message(Base):
    """Un message de la conversation : voyageur, agent, ou résultat d'outil (résumé)."""

    __tablename__ = "messages"
    __table_args__ = (Index("ix_messages_conversation_id_id", "conversation_id", "id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    # Clé étrangère interne à `voyara_ai` (même service) : autorisée par database-per-service.
    conversation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(String(20))  # voir ROLES_MESSAGE
    contenu: Mapped[str] = mapped_column(Text, default="")
    outil_nom: Mapped[str | None] = mapped_column(String(50), nullable=True)
    donnees: Mapped[dict | None] = mapped_column(JSON(none_as_null=True), nullable=True)
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ItineraireVersion(Base):
    """Une version de l'itinéraire d'une conversation. Une modification crée toujours la version
    suivante à partir de la dernière : les anciennes restent consultables, jamais modifiées.

    `itineraire` est le JSON du contrat O1 (`Itineraire`). `contexte` garde ce qu'il faut pour
    replanifier et justifier sans changer ce contrat : candidats avec leurs composantes de score
    (étape 6), Top-3 de chaque transport, choix imposés, activités écartées."""

    __tablename__ = "itineraires_versions"
    __table_args__ = (UniqueConstraint("conversation_id", "numero_version", name="uq_itineraire_version"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"))
    numero_version: Mapped[int] = mapped_column(Integer)
    itineraire: Mapped[dict] = mapped_column(JSON)
    contexte: Mapped[dict] = mapped_column(JSON, default=dict)
    origine: Mapped[str] = mapped_column(String(20))  # voir ORIGINES_VERSION
    consigne: Mapped[str | None] = mapped_column(Text, nullable=True)
    changements: Mapped[dict | None] = mapped_column(JSON(none_as_null=True), nullable=True)
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
