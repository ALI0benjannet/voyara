"""Préparation de la base `voyara_ai` pour la recherche (étape 5), idempotente.

- extensions `vector` (pgvector) et `unaccent` ;
- configuration plein texte `voyara_simple` : la configuration `simple` (aucune racinisation
  propre à une langue, donc utilisable pour fr / en / ar / darija) précédée du dictionnaire
  `unaccent` (« Médina » == « medina »). Une configuration est IMMUTABLE pour `to_tsvector`,
  contrairement à la fonction `unaccent()` : elle peut servir dans la colonne générée `tsv`.

L'arabe (diacritiques, tatweel, formes de l'alif) est normalisé en Python (`texte.normaliser_fts`),
de la même façon à l'indexation et à la requête.
"""

from sqlalchemy import text
from sqlalchemy.engine import Connection

CONFIG_FTS = "voyara_simple"

INSTRUCTIONS = (
    "CREATE EXTENSION IF NOT EXISTS vector",
    "CREATE EXTENSION IF NOT EXISTS unaccent",
    f"""
    DO $$
    BEGIN
        IF NOT EXISTS (SELECT 1 FROM pg_ts_config WHERE cfgname = '{CONFIG_FTS}') THEN
            CREATE TEXT SEARCH CONFIGURATION {CONFIG_FTS} (COPY = simple);
            ALTER TEXT SEARCH CONFIGURATION {CONFIG_FTS}
                ALTER MAPPING FOR asciiword, asciihword, hword_asciipart, word, hword, hword_part, numword,
                                  numhword, hword_numpart
                WITH unaccent, simple;
        END IF;
    END
    $$
    """,
)


def preparer_base(connexion: Connection) -> None:
    """À appeler avant `Base.metadata.create_all` (la colonne `tsv` dépend de la configuration)."""
    for instruction in INSTRUCTIONS:
        connexion.execute(text(instruction))
