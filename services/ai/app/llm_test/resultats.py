"""Résultats mesurés du module 1 (étape 4), lus dans `docs/ia/resultats/nlu_*`.

Le CSV donne les scores par champ et, en fin de fichier, le F1 macro, le F1 transport et leurs
IC 95 %. L'effectif, la latence moyenne et les conditions API ne sont que dans le Markdown du
même nom (tableau « Scores »), produit lui aussi par `scripts/evaluer_nlu.py`. Aucun chiffre
n'est recalculé ni inventé : un fichier absent donne une ligne « non mesuré ».
"""

import re
from pathlib import Path
from typing import Any

from app.dl import chemins
from app.dl.resultats import lire_csv

# (méthode, jeu, fichier sans extension) — « Ollama seul » n'a été mesuré que sur l'échantillon de 30.
RUNS: tuple[tuple[str, str, str], ...] = (
    ("regles", "test_ech30", "nlu_regles_test_ech30"),
    ("ollama", "test_ech30", "nlu_ollama_test_ech30"),
    ("hybride", "test_ech30", "nlu_hybride_test_ech30"),
    ("regles", "test", "nlu_regles_test"),
    ("ollama", "test", "nlu_ollama_test"),
    ("hybride", "test", "nlu_hybride_test"),
)

_NOMBRE = re.compile(r"-?\d+(?:\.\d+)?")


def _cellules(ligne: str) -> list[str]:
    return [c.strip().replace("**", "").strip() for c in ligne.strip().strip("|").split("|")]


def _nombre(texte: str) -> float | None:
    m = _NOMBRE.search(texte)
    return float(m.group()) if m else None


def _intervalle(texte: str) -> list[float] | None:
    valeurs = [float(v) for v in _NOMBRE.findall(texte)]
    return valeurs[:2] if len(valeurs) >= 2 else None


def lire_markdown(chemin: Path) -> dict[str, Any] | None:
    """Scores globaux d'un rapport `nlu_*.md` (None si le fichier est absent)."""
    if not chemin.exists():
        return None
    sortie: dict[str, Any] = {"n": None, "f1_macro": None, "ic_macro": None, "f1_transport": None,
                              "ic_transport": None, "latence_s": None, "conditions_api": None}
    api: dict[str, Any] = {}
    for ligne in chemin.read_text(encoding="utf-8").splitlines():
        if not ligne.startswith("|"):
            continue
        cellules = _cellules(ligne)
        if len(cellules) < 2:
            continue
        libelle, valeur = cellules[0], cellules[1]
        if libelle == "Demandes évaluées":
            sortie["n"] = int(_nombre(valeur) or 0) or None
        elif libelle.startswith("F1 macro (champs"):
            sortie["f1_macro"] = _nombre(valeur)
        elif libelle.startswith("F1 transport macro (8"):
            sortie["f1_transport"] = _nombre(valeur)
        elif libelle.startswith("IC 95 % du F1 macro"):
            sortie["ic_macro"] = _intervalle(valeur)
        elif libelle.startswith("IC 95 % du F1 transport"):
            sortie["ic_transport"] = _intervalle(valeur)
        elif libelle == "Latence moyenne":
            sortie["latence_s"] = _nombre(valeur)
        elif libelle.startswith("Demandes au-delà de"):
            m = re.match(r"\s*(\d+)\s*/\s*(\d+)", valeur)
            api["delai_s"] = _nombre(libelle)
            if m:
                api["depassements"], api["total"] = int(m.group(1)), int(m.group(2))
        elif libelle == "F1 macro en conditions API":
            api["f1_macro"] = _nombre(valeur)
        elif libelle == "F1 transport macro en conditions API":
            api["f1_transport"] = _nombre(valeur)
    if api:
        sortie["conditions_api"] = api
    return sortie


SYNTHESE_CSV = {"f1_macro": "f1_macro", "f1_transport_macro": "f1_transport",
                "ic95_f1_macro": "ic_macro", "ic95_f1_transport_macro": "ic_transport"}


def lire_csv_nlu(chemin: Path) -> dict[str, Any] | None:
    """Scores par champ et synthèse (F1 macro, transport, IC 95 %) d'un `nlu_*.csv`."""
    lignes = lire_csv(chemin.name, chemin.parent)
    if not lignes:
        return None
    par_champ, synthese = [], {}
    for l in lignes:
        cle = l.get("champ")
        if cle in SYNTHESE_CSV:
            valeur = l.get("transport")
            synthese[SYNTHESE_CSV[cle]] = _intervalle(valeur) if isinstance(valeur, str) else valeur
        elif cle and l.get("support") is not None:
            par_champ.append({"champ": cle, "support": l["support"], "f1": l["f1"],
                              "dans_macro": l["dans_macro"] == "True"})
    return {"synthese": synthese, "par_champ": par_champ}


def resultats_nlu(dossier: Path | None = None) -> dict[str, Any]:
    dossier = dossier or chemins.RESULTATS
    lignes, par_champ = [], {}
    for methode, jeu, nom in RUNS:
        csv_ = lire_csv_nlu(dossier / f"{nom}.csv")
        md = lire_markdown(dossier / f"{nom}.md")
        ligne: dict[str, Any] = {"methode": methode, "jeu": jeu, "fichier": f"{nom}.csv",
                                 "mesure": csv_ is not None}
        if csv_ is not None:
            ligne |= {"f1_macro": None, "ic_macro": None, "f1_transport": None, "ic_transport": None}
            ligne |= csv_["synthese"]
            ligne |= {k: (md or {}).get(k) for k in ("n", "latence_s", "conditions_api")}
            if jeu == "test_ech30":
                par_champ[methode] = csv_["par_champ"]
        lignes.append(ligne)
    return {"lignes": lignes, "par_champ_ech30": par_champ}
