"""Calibrage des contrôles de qualité (lot 6) sur les offres déjà collectées — en LECTURE SEULE.

Rejoue chaque contrôle de `app/collecte/qualite.py` (y compris ceux désactivés dans `qualite_seuils.toml` :
ville inconnue, promotion sans date de fin) sur les offres de `offres_importees`, à leur date de collecte, et
dit combien chacun en rejetterait, avec des exemples de motifs. Aucune écriture : la transaction est ouverte en
`READ ONLY` (PostgreSQL refuse toute modification).

À lancer sur un poste qui a des données de collecte réelles (celui d'Ons) avant d'activer un contrôle :

    cd services\\catalog
    ..\\..\\.venv\\Scripts\\python scripts\\controles_qualite.py --rejouer [--csv chemin.csv]
"""

import argparse
import csv
import os
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from pydantic import ValidationError
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.collecte.contrat import OffreNormalisee
from app.collecte.modeles import OffreImportee, SourceDonneesModele
from app.collecte.qualite import CONTROLES, ContexteQualite, est_actif, tous_les_motifs


def rejouer(db: Session, contexte: ContexteQualite | None = None) -> dict:
    """Effet de chaque contrôle sur les offres importées. Ne modifie rien."""
    contexte = contexte or ContexteQualite.charger(db)
    par_controle: Counter = Counter()
    exemples: dict[str, list[str]] = defaultdict(list)
    par_source: Counter = Counter()
    lues = illisibles = refusees = 0
    for ligne, nom_source in db.execute(select(OffreImportee, SourceDonneesModele.nom).join(
            SourceDonneesModele, SourceDonneesModele.id == OffreImportee.source_id).order_by(OffreImportee.id)):
        lues += 1
        try:
            offre = OffreNormalisee.model_validate(ligne.donnees)
        except ValidationError:
            illisibles += 1
            continue
        refus = tous_les_motifs(contexte, offre, offre.collecte_le, forcer=True)
        refusees += bool(refus)
        for nom, motif in refus:
            par_controle[nom] += 1
            par_source[(nom_source, nom)] += 1
            if len(exemples[nom]) < 3:
                exemples[nom].append(f"{offre.titre[:40]} → {motif}")
    return {"lues": lues, "illisibles": illisibles, "refusees": refusees, "par_controle": par_controle,
            "par_source": par_source, "exemples": exemples,
            "actifs": {nom: est_actif(contexte, inter) for nom, _, inter in CONTROLES}}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--rejouer", action="store_true", help="rejouer les contrôles (lecture seule)")
    parser.add_argument("--csv", type=Path, help="écrire le détail par source et par contrôle")
    args = parser.parse_args()
    if not args.rejouer:
        parser.print_help()
        return 2

    from app.database import engine

    with engine.connect() as connexion:
        connexion.execute(text("SET TRANSACTION READ ONLY"))
        with Session(bind=connexion) as db:
            r = rejouer(db)
        connexion.rollback()

    print(f"Offres importées relues : {r['lues']} (illisibles : {r['illisibles']}) ; "
          f"refusées par au moins un contrôle : {r['refusees']}")
    for nom, _, _ in CONTROLES:
        etat = "actif" if r["actifs"][nom] else "DÉSACTIVÉ"
        print(f"  {nom:<15} {etat:<10} {r['par_controle'][nom]:>5} offre(s)")
        for exemple in r["exemples"].get(nom, []):
            print(f"      ex. {exemple}")
    if args.csv:
        with open(args.csv, "w", encoding="utf-8", newline="") as f:
            ecrivain = csv.writer(f)
            ecrivain.writerow(["source", "controle", "actif", "offres_refusees"])
            for (source, nom), n in sorted(r["par_source"].items()):
                ecrivain.writerow([source, nom, r["actifs"][nom], n])
        print(f"Détail : {args.csv}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
