"""Indicateurs de qualité et de fraîcheur de la collecte (lot 6) → CSV dans `docs/ia/resultats/collecte_*.csv`.

Deux modes, sans aucun appel réseau :

- `--base` : indicateurs des vraies données, en LECTURE SEULE (`SET TRANSACTION READ ONLY`). À lancer sur un
  poste qui a des collectes réelles (celui d'Ons) ;
- `--demo` : scénario de 7 jours simulés joué dans une TRANSACTION ANNULÉE de `voyara_catalog` (comme les
  tests), avec des réponses enregistrées et des sources construites ; les comptes des tables touchées sont
  vérifiés identiques avant et après (voir `scripts/demo_qualite.py`).

Usage (depuis services/catalog, Postgres démarré) :
    ..\\..\\.venv\\Scripts\\python scripts\\indicateurs_collecte.py --demo
    ..\\..\\.venv\\Scripts\\python scripts\\indicateurs_collecte.py --base [--fenetre-jours 7] [--sortie dossier]
"""

import argparse
import csv
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.collecte.indicateurs import MODELES, _actif, _aware, _heures, calculer
from app.collecte.modeles import Collecte, SourceDonneesModele

RESULTATS = Path(__file__).resolve().parents[3] / "docs" / "ia" / "resultats"
TYPES = {"activities": "activite", "stays": "sejour", "flights": "vol", "car_rentals": "voiture",
         "transfers": "transfert"}
COLONNES_SOURCES = ("source_id", "nom", "canal", "actif", "confiance", "frequence_min", "derniere_collecte",
                    "dernier_statut", "derniere_reussie", "age_derniere_reussie_h", "en_retard", "motif_retard",
                    "collectes", "collectes_en_erreur", "lues", "rejetees", "doublons", "taux_rejet", "taux_doublons",
                    "offres_publiees", "age_moyen_offres_h", "age_median_offres_h", "age_max_offres_h",
                    "offres_expirees", "doublons_entre_canaux", "motifs_rejet")


def ecrire(chemin: Path, colonnes: list[str] | tuple[str, ...], lignes: list[dict[str, Any]]) -> None:
    with open(chemin, "w", encoding="utf-8", newline="") as f:
        ecrivain = csv.DictWriter(f, fieldnames=list(colonnes))
        ecrivain.writeheader()
        ecrivain.writerows(lignes)


def lignes_collectes(db: Session, instant: datetime, fenetre_jours: int,
                     source_ids: set[int] | None = None) -> list[dict[str, Any]]:
    debut = instant - timedelta(days=fenetre_jours)
    requete = (select(Collecte, SourceDonneesModele)
               .join(SourceDonneesModele, SourceDonneesModele.id == Collecte.source_id)
               .where(Collecte.debut > debut, Collecte.debut <= instant).order_by(Collecte.debut, Collecte.id))
    if source_ids is not None:
        requete = requete.where(Collecte.source_id.in_(source_ids))
    lignes = []
    for c, s in db.execute(requete):
        lignes.append({"source": s.nom, "canal": s.canal, "debut": _aware(c.debut).isoformat(), "statut": c.statut,
                       "lues": c.lues, "creees": c.creees, "mises_a_jour": c.mises_a_jour,
                       "en_attente": c.en_attente, "rejetees": c.rejetees, "doublons": c.doublons,
                       "erreur": (c.erreur or "")[:200]})
    return lignes


def lignes_ages(db: Session, instant: datetime, source_ids: set[int] | None = None) -> list[dict[str, Any]]:
    noms = {s.id: (s.nom, s.canal) for s in db.scalars(select(SourceDonneesModele))
            if source_ids is None or s.id in source_ids}
    lignes = []
    for modele in MODELES:
        for source_id, collecte_le in db.execute(select(modele.source_id, modele.collecte_le).where(
                modele.source_id.in_(noms), modele.collecte_le.is_not(None), _actif(modele))):
            nom, canal = noms[source_id]
            lignes.append({"source": nom, "canal": canal, "type_offre": TYPES[modele.__tablename__],
                           "age_h": _heures(instant - _aware(collecte_le))})
    return lignes


def exporter(db: Session, instant: datetime, fenetre_jours: int, sortie: Path,
             source_ids: set[int] | None = None) -> dict[str, Any]:
    """Écrit les CSV tirés de la base (sources, doublons entre canaux, collectes, âges) ; renvoie les
    indicateurs et, dans `_motifs_pipeline`, les motifs des offres rejetées (CSV des motifs écrit par l'appelant)."""
    sortie.mkdir(parents=True, exist_ok=True)
    resultat = calculer(db, instant, fenetre_jours, source_ids)
    sources = []
    motifs = []
    for s in resultat["sources"]:
        ligne = {c: s[c] for c in COLONNES_SOURCES if c != "motifs_rejet"}
        ligne["motifs_rejet"] = " ; ".join(f"{m['famille']} ({m['offres']})" for m in s["motifs_rejet"])
        sources.append(ligne)
        motifs += [{"source": s["nom"], "canal": s["canal"], "origine": "pipeline", "famille": m["famille"],
                    "offres": m["offres"]} for m in s["motifs_rejet"]]
    ecrire(sortie / "collecte_sources.csv", COLONNES_SOURCES, sources)
    ecrire(sortie / "collecte_doublons_canaux.csv", ("canal_a", "canal_b", "offres_communes"),
           resultat["doublons_entre_canaux"])
    ecrire(sortie / "collecte_collectes.csv", ("source", "canal", "debut", "statut", "lues", "creees",
                                               "mises_a_jour", "en_attente", "rejetees", "doublons", "erreur"),
           lignes_collectes(db, instant, fenetre_jours, source_ids))
    ecrire(sortie / "collecte_offres_age.csv", ("source", "canal", "type_offre", "age_h"),
           lignes_ages(db, instant, source_ids))
    resultat["_motifs_pipeline"] = motifs
    return resultat


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--base", action="store_true", help="vraies données, lecture seule")
    mode.add_argument("--demo", action="store_true", help="scénario simulé, transaction annulée")
    parser.add_argument("--fenetre-jours", type=int, default=7)
    parser.add_argument("--sortie", type=Path, default=RESULTATS)
    args = parser.parse_args()

    from app.database import engine

    if args.demo:
        from scripts.demo_qualite import jouer_demo

        jouer_demo(engine, args.sortie)
        return 0

    with engine.connect() as connexion:
        connexion.execute(text("SET TRANSACTION READ ONLY"))
        with Session(bind=connexion) as db:
            resultat = exporter(db, datetime.now(UTC), args.fenetre_jours, args.sortie)
            ecrire(args.sortie / "collecte_motifs.csv", ("source", "canal", "origine", "famille", "offres"),
                   resultat["_motifs_pipeline"])
        connexion.rollback()
    r = resultat["resume"]
    print(f"{r['sources']} source(s), {r['collectes']} collecte(s) sur {args.fenetre_jours} j, "
          f"taux de rejet {r['taux_rejet']}, en retard : {', '.join(r['sources_en_retard']) or 'aucune'}")
    print(f"CSV écrits dans {args.sortie}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
