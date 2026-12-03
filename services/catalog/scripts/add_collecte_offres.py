"""Socle de collecte des offres (lot 1) — migration idempotente d'une base existante.

Ajoute les tables `sources_donnees`, `collectes`, `offres_importees` et, sur `activities`, `stays`,
`flights`, `car_rentals` et `transfers`, les colonnes de provenance et de promotion (`source_id`,
`ref_externe`, `source_url`, `collecte_le`, `valide_jusqu_au`, `prix_promo`, `promo_debut`, `promo_fin`).
Aucune donnée existante n'est modifiée ; tout passe dans une transaction. Le service l'applique aussi au
démarrage (AUTO_CREATE_TABLES) : ce script sert pour une base gérée à la main. Faire un `pg_dump` avant
reste la règle (voir RUN.md).

Usage (depuis services/catalog) :
    ..\\..\\.venv\\Scripts\\python scripts\\add_collecte_offres.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from app.collecte.migration import TABLES_OFFRES, appliquer, instructions  # noqa: E402
from app.database import engine  # noqa: E402


def main() -> None:
    with engine.begin() as connexion:
        appliquer(connexion)
    print(f"Socle de collecte en place : 3 tables, {len(instructions())} instructions idempotentes "
          f"sur {len(TABLES_OFFRES)} tables d'offres.")


if __name__ == "__main__":
    main()
