"""Tables du socle de collecte (lot 1) : registre des sources, journal des collectes, file d'attente.

- `sources_donnees` satisfait l'interface `contrat.SourceDonnees` (id, nom, canal, configuration) ;
- `collectes` : une ligne par exécution d'une source (compteurs, durée, erreur) ;
- `offres_importees` : chaque offre collectée, normalisée, avec son état. Une offre n'arrive dans les
  tables du catalogue (stays, flights…) que par la publication du pipeline.

Aucun secret en base : `configuration` porte le NOM de la variable d'environnement d'une clé
(`{"cle_env": "PARTENAIRE_X_CLE"}`), jamais la clé.
"""

from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base

CANAUX = ("partenaire", "api", "scraping")
CONFIANCES = ("auto", "manuelle")          # auto : publication directe ; manuelle : validation admin
ETATS_OFFRE = ("en_attente", "publiee", "rejetee", "doublon")
STATUTS_COLLECTE = ("en_cours", "ok", "erreur")


class SourceDonneesModele(Base):
    __tablename__ = "sources_donnees"

    id: Mapped[int] = mapped_column(primary_key=True)
    nom: Mapped[str] = mapped_column(String(150), unique=True)
    canal: Mapped[str] = mapped_column(String(20))
    url: Mapped[str | None] = mapped_column(Text, nullable=True)
    prestataire_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    configuration: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    frequence_min: Mapped[int] = mapped_column(Integer, default=1440, server_default="1440")
    # Scraping : preuve de l'autorisation (référence de l'accord écrit, ou CGU relues et datées).
    preuve_autorisation: Mapped[str | None] = mapped_column(Text, nullable=True)
    autorisation_le: Mapped[date | None] = mapped_column(Date, nullable=True)
    actif: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    confiance: Mapped[str] = mapped_column(String(20), default="manuelle", server_default="manuelle")
    dernier_passage: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    prochain_passage: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Collecte(Base):
    __tablename__ = "collectes"

    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("sources_donnees.id", ondelete="CASCADE"), index=True)
    debut: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    fin: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    statut: Mapped[str] = mapped_column(String(20), default="en_cours")
    lues: Mapped[int] = mapped_column(Integer, default=0)
    creees: Mapped[int] = mapped_column(Integer, default=0)
    mises_a_jour: Mapped[int] = mapped_column(Integer, default=0)
    en_attente: Mapped[int] = mapped_column(Integer, default=0)
    rejetees: Mapped[int] = mapped_column(Integer, default=0)
    doublons: Mapped[int] = mapped_column(Integer, default=0)
    expirees: Mapped[int] = mapped_column(Integer, default=0)
    erreur: Mapped[str | None] = mapped_column(Text, nullable=True)


class OffreImportee(Base):
    __tablename__ = "offres_importees"
    __table_args__ = (UniqueConstraint("source_id", "ref_externe", name="uq_offres_importees_source_ref"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("sources_donnees.id", ondelete="CASCADE"), index=True)
    collecte_id: Mapped[int | None] = mapped_column(ForeignKey("collectes.id", ondelete="SET NULL"), nullable=True)
    type_offre: Mapped[str] = mapped_column(String(20))
    ref_externe: Mapped[str] = mapped_column(String(200))
    donnees: Mapped[dict] = mapped_column(JSONB)           # OffreNormalisee, en JSON
    empreinte: Mapped[str] = mapped_column(String(64), index=True)
    etat: Mapped[str] = mapped_column(String(20), default="en_attente", index=True)
    motif_rejet: Mapped[str | None] = mapped_column(Text, nullable=True)
    offre_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # id dans stays, flights…
    maj_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class CleApiPrestataire(Base):
    """Clé d'API d'un prestataire (collecte, lot 3) : lui permet de pousser ses offres automatiquement
    (`POST /prestataire/api/offres`, en-tête `X-Api-Key`), par le même chemin que l'import de fichier.

    Seule l'empreinte SHA-256 est stockée : la clé en clair n'est montrée qu'une fois, à sa création. Une
    clé aléatoire de 256 bits n'a pas besoin d'un hachage lent (bcrypt) : elle ne se devine pas par
    dictionnaire. La révocation garde la ligne (date de révocation) pour l'historique."""

    __tablename__ = "cles_api_prestataire"

    id: Mapped[int] = mapped_column(primary_key=True)
    prestataire_id: Mapped[int] = mapped_column(Integer, index=True)
    nom: Mapped[str] = mapped_column(String(100))
    # Début de la clé, affiché pour la reconnaître (« vya_AbCd1234… »).
    prefixe: Mapped[str] = mapped_column(String(16))
    empreinte: Mapped[str] = mapped_column(String(64), unique=True)
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    derniere_utilisation: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoquee_le: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
