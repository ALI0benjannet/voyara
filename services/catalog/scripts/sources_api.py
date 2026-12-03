"""Enregistre les sources API décrites dans `app/collecte/sources/api/*.json` (lot 2) — sans rien collecter.

Une source existante (même nom) est mise à jour (configuration, preuve, fréquence, actif) : le script se
rejoue. Chaque fichier est validé avec les règles de la route admin (`SourceEcriture` : aucun secret) et par
l'aiguilleur du canal « api » (clé `connecteur`, configuration Duffel ou API partenaire, fréquences
cohérentes). Aucun appel à Duffel ni à un partenaire : pour un essai réel, voir
`scripts/essai_connecteur_duffel.py --confirmer`.

Usage (depuis services/catalog, Postgres démarré) :
    ..\\..\\.venv\\Scripts\\python scripts\\sources_api.py
"""

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from sqlalchemy import select

from app.collecte.connecteurs.aiguilleur import verifier_source
from app.collecte.contrat import SourceDonneesSimple
from app.collecte.migration import appliquer
from app.collecte.modeles import SourceDonneesModele
from app.collecte.routes import SourceEcriture

DOSSIER = Path(__file__).resolve().parent.parent / "app" / "collecte" / "sources" / "api"


def lire(fichier: Path) -> SourceEcriture:
    """Fichier de source validé (route admin + aiguilleur), sans toucher à la base."""
    corps = SourceEcriture(**json.loads(fichier.read_text(encoding="utf-8")))
    if corps.canal != "api":
        raise ValueError(f"{fichier.name} : canal « {corps.canal} » (attendu : api)")
    verifier_source(SourceDonneesSimple(id=1, nom=corps.nom, canal=corps.canal, configuration=corps.configuration),
                    frequence_min=corps.frequence_min)
    return corps


def enregistrer(db, fichier: Path) -> SourceDonneesModele:
    corps = lire(fichier)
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
    from app.database import SessionLocal, engine

    with engine.begin() as connexion:
        appliquer(connexion)
    with SessionLocal() as db:
        for fichier in sorted(DOSSIER.glob("*.json")):
            enregistrer(db, fichier)
        db.commit()


if __name__ == "__main__":
    main()
