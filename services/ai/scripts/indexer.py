"""Indexation de `documents_index` (étape 5) : activités, hébergements (catalog) et POI.

Incrémental par empreinte : seuls les textes modifiés sont réencodés par e5 ; les documents
disparus du catalogue sont supprimés. Le transport n'est jamais indexé.

Prérequis : postgres-ai (:5435) et catalog (:8002) démarrés, INTERNAL_API_KEY identique.

Usage (depuis services/ai) :
    ..\\..\\.venv\\Scripts\\python scripts\\indexer.py                 # incrémental
    ..\\..\\.venv\\Scripts\\python scripts\\indexer.py --complet       # réencode tout (mesure < 2 min)
    ..\\..\\.venv\\Scripts\\python scripts\\indexer.py --sources poi   # une seule source
"""

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.clients.catalog import ClientCatalog  # noqa: E402
from app.config import settings  # noqa: E402
from app.database import Base, SessionLocal, engine  # noqa: E402
from app.recherche.encodeur import Encodeur  # noqa: E402
from app.recherche.indexation import reindexer  # noqa: E402
from app.recherche.sql import preparer_base  # noqa: E402

SOURCES = ("activite", "hebergement", "poi")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--complet", action="store_true", help="réencode tous les documents")
    parser.add_argument("--sources", default=",".join(SOURCES), help="activite,hebergement,poi")
    args = parser.parse_args()
    sources = tuple(s.strip() for s in args.sources.split(",") if s.strip())
    if not sources or any(s not in SOURCES for s in sources):
        parser.error(f"sources possibles : {', '.join(SOURCES)}")

    with engine.begin() as connexion:
        preparer_base(connexion)
    Base.metadata.create_all(bind=engine)

    encodeur = Encodeur()
    debut = time.perf_counter()
    encodeur.charger()
    chargement = time.perf_counter() - debut
    print(f"Modèle : {encodeur.nom} (chargé en {chargement:.1f} s)")

    catalog = ClientCatalog(settings.CATALOG_SERVICE_URL, settings.CATALOG_TIMEOUT_S)
    with SessionLocal() as db:
        rapport = asyncio.run(reindexer(catalog, db, encodeur, sources, args.complet))
    print(json.dumps(rapport.vers_dict(), ensure_ascii=False, indent=2))
    print(f"Indexation {'complète' if args.complet else 'incrémentale'} : {rapport.duree_totale_s:.1f} s "
          f"(hors chargement du modèle) · {rapport.encodes} encodé(s), {rapport.metadonnees_maj} métadonnées, "
          f"{rapport.inchanges} inchangé(s), {rapport.supprimes} supprimé(s)")


if __name__ == "__main__":
    main()
