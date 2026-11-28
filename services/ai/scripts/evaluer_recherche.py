"""Évaluation de la recherche du module 2 (étape 5) : BM25 seul, vecteur seul, hybride (RRF).

Jeu : data/eval/recherche_requetes.jsonl (70 requêtes d'Ons sur les activités + 30 requêtes
hébergements / POI de l'étape 5). Index : `documents_index` complet (activités, hébergements, POI),
sans filtre — la requête seule doit retrouver le bon document parmi ~1 150.

Métriques : Recall@5, Recall@10, nDCG@10 (gains binaires), MRR (sur les 50 premiers), latence p50 / p95
par requête (encodage e5 + SQL, modèle déjà chargé). IC à 95 % par bootstrap (1 000 tirages des
requêtes, graine 2026) et bootstrap apparié des écarts de nDCG@10 entre méthodes.
Variante « activités seules » (filtre `sources=["activite"]`) : comparable à la validation DL d'Ons.

Usage (depuis services/ai, index construit par scripts/indexer.py) :
    ..\\..\\.venv\\Scripts\\python scripts\\evaluer_recherche.py
Sorties : docs/ia/resultats/recherche_hybride.{md,csv}, recherche_hybride_requetes.csv
"""

import csv
import json
import math
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import text  # noqa: E402

from app.database import SessionLocal  # noqa: E402
from app.dl import chemins  # noqa: E402
from app.recherche.encodeur import Encodeur  # noqa: E402
from app.recherche.moteur import MoteurRecherche  # noqa: E402
from app.recherche.schemas import Filtres  # noqa: E402

METHODES = ("bm25", "vecteur", "hybride")
PROFONDEUR = 50
TIRAGES = 1000
GRAINE = 2026
SORTIE = chemins.RESULTATS


# --- Métriques (gains binaires) ----------------------------------------------------

def rappel(classement: list[int], pertinents: set[int], k: int) -> float:
    return len(set(classement[:k]) & pertinents) / len(pertinents)


def ndcg(classement: list[int], pertinents: set[int], k: int = 10) -> float:
    dcg = sum(1 / math.log2(r + 1) for r, d in enumerate(classement[:k], 1) if d in pertinents)
    idcg = sum(1 / math.log2(r + 1) for r in range(1, min(len(pertinents), k) + 1))
    return dcg / idcg


def rang_premier(classement: list[int], pertinents: set[int]) -> int | None:
    return next((r for r, d in enumerate(classement, 1) if d in pertinents), None)


def metriques(classement: list[int], pertinents: set[int]) -> dict[str, float]:
    rang = rang_premier(classement, pertinents)
    return {"recall@5": rappel(classement, pertinents, 5), "recall@10": rappel(classement, pertinents, 10),
            "ndcg@10": ndcg(classement, pertinents), "mrr": 1 / rang if rang else 0.0}


def intervalle(valeurs: np.ndarray, tirages: np.ndarray) -> tuple[float, float]:
    moyennes = valeurs[tirages].mean(axis=1)
    return float(np.percentile(moyennes, 2.5)), float(np.percentile(moyennes, 97.5))


def centile(valeurs: list[float], q: float) -> float:
    return float(np.percentile(np.asarray(valeurs), q))


# --- Jeu de test → ids de documents_index ------------------------------------------

def charger_jeu(db) -> tuple[list[dict], list[str]]:
    lignes = db.execute(text("SELECT id, source, titre, attributs::json->>'osm' FROM documents_index")).all()
    cles = {}
    for ident, source, titre, osm in lignes:
        cles[f"{source}:{osm if source == 'poi' else titre}"] = ident
    requetes, absents = [], []
    for ligne in chemins.REQUETES_TEST.read_text(encoding="utf-8").splitlines():
        if not ligne.strip():
            continue
        q = json.loads(ligne)
        attendus = [f"activite:{t}" for t in q.get("pertinentes", [])] + q.get("pertinents_autres", [])
        absents += [c for c in attendus if c not in cles]
        q["ids"] = {cles[c] for c in attendus if c in cles}
        q["cible"] = q.get("cible", "activite")
        if q["ids"]:
            requetes.append(q)
    return requetes, absents


def executer(moteur: MoteurRecherche, db, requetes: list[dict], filtres: Filtres) -> dict[str, list[dict]]:
    sorties = {m: [] for m in METHODES}
    for m in METHODES:  # préchauffage : premier encodage et caches SQL hors mesure
        moteur.rechercher(db, requetes[0]["requete"], filtres, PROFONDEUR, m, scores_complets=False)
    for q in requetes:
        for m in METHODES:
            debut = time.perf_counter()
            r = moteur.rechercher(db, q["requete"], filtres, PROFONDEUR, m, scores_complets=False)
            latence = (time.perf_counter() - debut) * 1000
            classement = _ids_index(db, r)
            sorties[m].append({"id": q["id"], "langue": q["langue"], "cible": q["cible"], "latence_ms": latence,
                               "rang": rang_premier(classement, q["ids"]), **metriques(classement, q["ids"])})
    return sorties


_cache_ids: dict[tuple[str, int], int] = {}


def _ids_index(db, reponse: dict) -> list[int]:
    """(source, source_id) des résultats → id de documents_index (clé du jeu de test)."""
    if not _cache_ids:
        for ident, source, source_id in db.execute(text("SELECT id, source, source_id FROM documents_index")):
            _cache_ids[(source, source_id)] = ident
    return [_cache_ids[(x["source"], x["source_id"])] for x in reponse["resultats"]]


# --- Agrégation et rapport ----------------------------------------------------------

NOMS_METRIQUES = ("recall@5", "recall@10", "ndcg@10", "mrr")


def resumer(lignes: list[dict], tirages: np.ndarray | None) -> dict[str, float]:
    sortie = {"n": len(lignes)}
    for nom in NOMS_METRIQUES:
        valeurs = np.array([l[nom] for l in lignes])
        sortie[nom] = float(valeurs.mean())
        if tirages is not None:
            sortie[f"{nom}_ic"] = intervalle(valeurs, tirages)
    latences = [l["latence_ms"] for l in lignes]
    sortie["p50_ms"], sortie["p95_ms"] = centile(latences, 50), centile(latences, 95)
    return sortie


def f3(x: float) -> str:
    return f"{x:.3f}".replace(".", ",")


def tableau_global(resultats: dict[str, list[dict]], titre: str, rng) -> tuple[list[str], dict[str, dict]]:
    n = len(resultats["hybride"])
    tirages = rng.integers(0, n, size=(TIRAGES, n))
    resumes = {m: resumer(resultats[m], tirages) for m in METHODES}
    md = [f"### {titre} ({n} requêtes)", "",
          "| Méthode | Recall@5 | Recall@10 | nDCG@10 [IC 95 %] | MRR | p50 | p95 |",
          "|---|---:|---:|---:|---:|---:|---:|"]
    for m in METHODES:
        r = resumes[m]
        bas, haut = r["ndcg@10_ic"]
        md.append(f"| {m} | {f3(r['recall@5'])} | {f3(r['recall@10'])} | **{f3(r['ndcg@10'])}** "
                  f"[{f3(bas)} ; {f3(haut)}] | {f3(r['mrr'])} | {r['p50_ms']:.0f} ms | {r['p95_ms']:.0f} ms |")
    md += ["", "Écarts appariés de nDCG@10 (bootstrap, mêmes requêtes tirées pour les deux méthodes) :", "",
           "| Écart | Moyenne | IC 95 % | Tirages où l'écart > 0 |", "|---|---:|---:|---:|"]
    for a, b in (("hybride", "vecteur"), ("vecteur", "bm25"), ("hybride", "bm25")):
        diff = np.array([x["ndcg@10"] - y["ndcg@10"] for x, y in zip(resultats[a], resultats[b], strict=True)])
        moyennes = diff[tirages].mean(axis=1)
        md.append(f"| {a} − {b} | {f3(diff.mean())} | [{f3(np.percentile(moyennes, 2.5))} ; "
                  f"{f3(np.percentile(moyennes, 97.5))}] | {(moyennes > 0).mean() * 100:.1f} % |")
    return md, resumes


def tableau_groupes(resultats: dict[str, list[dict]], champ: str, titre: str) -> list[str]:
    groupes = sorted({l[champ] for l in resultats["hybride"]})
    md = [f"### nDCG@10 par {titre}", "", "| Méthode | " + " | ".join(
        f"{g} ({sum(l[champ] == g for l in resultats['hybride'])})" for g in groupes) + " |",
          "|---|" + "---:|" * len(groupes)]
    for m in METHODES:
        cellules = [f3(statistics.mean(l["ndcg@10"] for l in resultats[m] if l[champ] == g)) for g in groupes]
        md.append(f"| {m} | " + " | ".join(cellules) + " |")
    return md


def main() -> None:
    encodeur = Encodeur()
    encodeur.charger()
    moteur = MoteurRecherche(encodeur)
    rng = np.random.default_rng(GRAINE)
    with SessionLocal() as db:
        requetes, absents = charger_jeu(db)
        nb_docs = dict(db.execute(text("SELECT source, count(*) FROM documents_index GROUP BY source")).all())
        print(f"{len(requetes)} requêtes évaluées · index : {nb_docs} · clés absentes de l'index : {absents}")
        complet = executer(moteur, db, requetes, Filtres())
        activites = [q for q in requetes if q["cible"] == "activite"]
        seules = executer(moteur, db, activites, Filtres(sources=["activite"]))

    SORTIE.mkdir(parents=True, exist_ok=True)
    md_complet, resumes = tableau_global(complet, "Index complet, sans filtre", rng)
    md_seules, resumes_seules = tableau_global(seules, "Activités seules (filtre sources=activite, "
                                                       "comparable à la validation DL)", rng)
    entete = [
        "# Recherche hybride — module 2 (étape 5)", "",
        f"> Généré le {datetime.now():%Y-%m-%d %H:%M} par `services/ai/scripts/evaluer_recherche.py`.",
        f"> Modèle : `{encodeur.nom}` (e5-base gelé) · RRF k = {moteur.rrf_k} · {moteur.nb_candidats} candidats "
        f"par moteur · index : {nb_docs} · profondeur {PROFONDEUR} (MRR) · bootstrap {TIRAGES} tirages, "
        f"graine {GRAINE}.",
        "> Latence : encodage de la requête sur CPU + SQL (BM25 dans PostgreSQL, HNSW pgvector), modèle chargé.",
        "",
    ]
    if absents:
        entete += [f"Clés du jeu absentes de l'index : {', '.join(absents)}", ""]
    md = entete + md_complet + [""] + tableau_groupes(complet, "langue", "langue (index complet)") + [""] \
        + tableau_groupes(complet, "cible", "type de document cherché (index complet)") + [""] + md_seules + [""] \
        + tableau_groupes(seules, "langue", "langue (activités seules)") + [""]
    (SORTIE / "recherche_hybride.md").write_text("\n".join(md), encoding="utf-8", newline="\n")

    with (SORTIE / "recherche_hybride.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["perimetre", "methode", "n", *NOMS_METRIQUES, "ndcg@10_ic_bas", "ndcg@10_ic_haut", "p50_ms",
                    "p95_ms"])
        for perimetre, res in (("index_complet", resumes), ("activites_seules", resumes_seules)):
            for m in METHODES:
                r = res[m]
                w.writerow([perimetre, m, r["n"], *(round(r[n], 4) for n in NOMS_METRIQUES),
                            round(r["ndcg@10_ic"][0], 4), round(r["ndcg@10_ic"][1], 4), round(r["p50_ms"], 1),
                            round(r["p95_ms"], 1)])
    with (SORTIE / "recherche_hybride_requetes.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "langue", "cible", *(f"rang_{m}" for m in METHODES), *(f"ndcg_{m}" for m in METHODES)])
        for lignes in zip(*(complet[m] for m in METHODES), strict=True):
            w.writerow([lignes[0]["id"], lignes[0]["langue"], lignes[0]["cible"],
                        *(l["rang"] or "" for l in lignes), *(round(l["ndcg@10"], 4) for l in lignes)])
    print("\n".join(md))


if __name__ == "__main__":
    main()
