"""Valide (publie) les offres en attente d'une source, comme le bouton « Valider » de l'admin.

Même fonction que la route `POST /api/v1/collecte/offres-importees/{id}/valider` : une offre dont la
publication échoue (catégorie inconnue…) passe en « rejetee » avec son motif.

Usage (depuis services/catalog) :
    ..\\..\\.venv\\Scripts\\python scripts\\valider_offres.py --source "Traveltodo — hôtels en promotion (scraping)"
    ..\\..\\.venv\\Scripts\\python scripts\\valider_offres.py --toutes-scraping
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from sqlalchemy import select  # noqa: E402

from app.collecte.modeles import OffreImportee, SourceDonneesModele  # noqa: E402
from app.collecte.pipeline import publier  # noqa: E402
from app.database import SessionLocal  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    groupe = parser.add_mutually_exclusive_group(required=True)
    groupe.add_argument("--source", help="nom exact de la source")
    groupe.add_argument("--toutes-scraping", action="store_true", help="toutes les sources du canal scraping")
    args = parser.parse_args()
    with SessionLocal() as db:
        stmt = select(SourceDonneesModele)
        stmt = (stmt.where(SourceDonneesModele.nom == args.source) if args.source
                else stmt.where(SourceDonneesModele.canal == "scraping"))
        sources = list(db.scalars(stmt.order_by(SourceDonneesModele.id)))
        if not sources:
            sys.exit("Aucune source trouvée.")
        for source in sources:
            creees = maj = rejetees = 0
            for offre in db.scalars(select(OffreImportee).where(OffreImportee.source_id == source.id,
                                                                OffreImportee.etat == "en_attente")):
                with db.begin_nested():
                    cree = publier(db, offre)
                if offre.etat == "rejetee":
                    rejetees += 1
                elif cree:
                    creees += 1
                else:
                    maj += 1
            db.commit()
            print(f"{source.nom} : {creees} publiée(s), {maj} mise(s) à jour, {rejetees} rejetée(s)")


if __name__ == "__main__":
    main()
