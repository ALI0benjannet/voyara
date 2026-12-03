"""Enregistre les sources de scraping décrites dans `app/collecte/sources/*.json`, et peut les lancer.

Une source existante (même nom) est mise à jour (configuration, preuve, fréquence) : le script se rejoue.
Les offres vont dans la file d'attente (confiance « manuelle ») : l'admin les valide avant publication.

Usage (depuis services/catalog, Postgres démarré) :
    ..\\..\\.venv\\Scripts\\python scripts\\sources_scraping.py              # enregistre seulement
    ..\\..\\.venv\\Scripts\\python scripts\\sources_scraping.py --lancer     # enregistre puis collecte
"""

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from sqlalchemy import func, select  # noqa: E402

from app.collecte.migration import appliquer  # noqa: E402
from app.collecte.modeles import OffreImportee, SourceDonneesModele  # noqa: E402
from app.collecte.planificateur import executer_source  # noqa: E402
from app.collecte.routes import SourceEcriture  # noqa: E402
from app.collecte.scraping import ConnecteurScraping, verifier_configuration  # noqa: E402
from app.database import SessionLocal, engine  # noqa: E402

DOSSIER = Path(__file__).resolve().parent.parent / "app" / "collecte" / "sources"


def enregistrer(db, fichier: Path) -> SourceDonneesModele:
    corps = SourceEcriture(**json.loads(fichier.read_text(encoding="utf-8")))  # mêmes règles que la route admin
    verifier_configuration(corps.configuration)
    source = db.scalar(select(SourceDonneesModele).where(SourceDonneesModele.nom == corps.nom))
    if source is None:
        source = SourceDonneesModele(**corps.model_dump())
        db.add(source)
        print(f"+ source créée : {corps.nom}")
    else:
        for champ, valeur in corps.model_dump().items():
            setattr(source, champ, valeur)
        print(f"= source mise à jour : {corps.nom} (n° {source.id})")
    db.flush()
    return source


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--lancer", action="store_true", help="collecter tout de suite (requêtes réelles, 5 s entre deux)")
    args = parser.parse_args()
    with engine.begin() as connexion:
        appliquer(connexion)
    with SessionLocal() as db:
        sources = [enregistrer(db, f) for f in sorted(DOSSIER.glob("*.json"))]
        db.commit()
        if not args.lancer:
            return
        connecteur = ConnecteurScraping()
        for source in sources:
            print(f"Collecte de « {source.nom} »…")
            collecte = executer_source(db, source, connecteur=connecteur)
            db.commit()
            print(f"  statut {collecte.statut} · lues {collecte.lues} · en attente {collecte.en_attente} · "
                  f"créées {collecte.creees} · mises à jour {collecte.mises_a_jour} · rejetées {collecte.rejetees} · "
                  f"doublons {collecte.doublons}" + (f" · erreur : {collecte.erreur}" if collecte.erreur else ""))
            print(f"  requêtes : {len(connecteur.requetes)} → " + ", ".join(connecteur.requetes))
            print(f"  durée : {(collecte.fin - collecte.debut).total_seconds():.1f} s")
            file = db.scalar(select(func.count()).select_from(OffreImportee).where(
                OffreImportee.source_id == source.id, OffreImportee.etat == "en_attente"))
            print(f"  file d'attente de la source : {file} offre(s) à valider par l'admin")


if __name__ == "__main__":
    main()
