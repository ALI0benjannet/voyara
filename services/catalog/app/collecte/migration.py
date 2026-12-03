"""Migration idempotente du socle de collecte (lot 1).

`create_all` crée les nouvelles tables mais ne modifie pas une table existante (catalog n'utilise pas
Alembic) : cette fonction ajoute les colonnes de provenance et de promotion aux 5 tables d'offres et les
index d'unicité (source, identifiant externe). Elle ne fait que des ajouts, dans une transaction ;
relancée, elle ne change rien. Appelée au démarrage du service (si `AUTO_CREATE_TABLES`), par les tests
et par `scripts/add_collecte_offres.py`.
"""

from sqlalchemy import Connection, text

from app.collecte import modeles  # noqa: F401 — enregistre les tables dans Base.metadata
from app.database import Base

TABLES_OFFRES = ("activities", "stays", "flights", "car_rentals", "transfers")
COLONNES = (
    ("source_id", "INTEGER"),
    ("ref_externe", "VARCHAR(200)"),
    ("source_url", "TEXT"),
    ("collecte_le", "TIMESTAMPTZ"),
    ("valide_jusqu_au", "TIMESTAMPTZ"),
    ("prix_promo", "DOUBLE PRECISION"),
    ("promo_debut", "DATE"),
    ("promo_fin", "DATE"),
)


def instructions() -> list[str]:
    sortie = []
    for table in TABLES_OFFRES:
        sortie += [f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {nom} {type_}" for nom, type_ in COLONNES]
        sortie.append(f"CREATE INDEX IF NOT EXISTS ix_{table}_source_id ON {table} (source_id)")
        # Une offre collectée = une ligne par (source, identifiant externe) : la mise à jour ne crée pas de doublon.
        sortie.append(f"CREATE UNIQUE INDEX IF NOT EXISTS uq_{table}_source_ref ON {table} (source_id, ref_externe) "
                      "WHERE source_id IS NOT NULL")
        sortie.append(f"CREATE INDEX IF NOT EXISTS ix_{table}_valide_jusqu_au ON {table} (valide_jusqu_au) "
                      "WHERE valide_jusqu_au IS NOT NULL")
    return sortie


def appliquer(connexion: Connection) -> None:
    tables = [Base.metadata.tables[n] for n in ("sources_donnees", "collectes", "offres_importees", "cles_api_prestataire")]
    Base.metadata.create_all(connexion, tables=tables, checkfirst=True)
    for instruction in instructions():
        connexion.execute(text(instruction))
