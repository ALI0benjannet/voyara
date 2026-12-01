"""Exemples annotés (dev et test) et comparaison champ par champ avec l'attendu.

Les règles de comparaison sont celles de `scripts/evaluer_nlu.py` (`CHAMPS`, `comparer`, `vide`),
importées et non recopiées : un champ est vert exactement quand l'évaluation le compte exact.
"""

import json
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.dl import chemins
from scripts.evaluer_nlu import CHAMPS, comparer, vide

JEUX = ("dev", "test")


def normaliser_texte(texte: str) -> str:
    return " ".join(unicodedata.normalize("NFC", texte).lower().split())


@lru_cache(maxsize=4)
def _charger(chemin: Path) -> tuple[dict[str, Any], ...]:
    if not chemin.exists():
        return ()
    lignes = [json.loads(l) for l in chemin.read_text(encoding="utf-8").splitlines() if l.strip()]
    return tuple(l for l in lignes if l.get("jeu") in JEUX)


def exemples(chemin: Path | None = None) -> dict[str, list[dict[str, Any]]]:
    """Demandes relues du jeu NLU (`nlu_demandes.jsonl`), en deux groupes : dev puis test."""
    sortie: dict[str, list[dict[str, Any]]] = {jeu: [] for jeu in JEUX}
    for d in sorted(_charger(chemin or chemins.DEMANDES_NLU), key=lambda d: (d["attendu"]["langue"], d["id"])):
        sortie[d["jeu"]].append({"id": d["id"], "jeu": d["jeu"], "langue": d["attendu"]["langue"],
                                 "texte": d["texte"], "date_reference": d["date_reference"],
                                 "attendu": d["attendu"]})
    return sortie


def trouver_exemple(texte: str, chemin: Path | None = None) -> dict[str, Any] | None:
    """Exemple annoté dont le texte est identique (casse et espaces ignorés), sinon None."""
    cle = normaliser_texte(texte)
    for d in _charger(chemin or chemins.DEMANDES_NLU):
        if normaliser_texte(d["texte"]) == cle:
            return d
    return None


def comparer_champs(predit: dict[str, Any], attendu: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Champs à afficher, dans l'ordre de l'évaluation : ceux qui sont remplis d'un côté ou de
    l'autre. Avec un attendu, `juste` = exactitude du champ selon `evaluer_nlu.comparer`."""
    lignes = []
    for nom, lire, type_champ in CHAMPS:
        valeur = lire(predit)
        if attendu is None:
            if not vide(valeur):
                lignes.append({"champ": nom, "predit": valeur, "attendu": None, "juste": None})
            continue
        valeur_attendue = lire(attendu)
        if vide(valeur) and vide(valeur_attendue):
            continue
        _, _, _, exact = comparer(type_champ, valeur, valeur_attendue)
        lignes.append({"champ": nom, "predit": valeur, "attendu": valeur_attendue, "juste": bool(exact)})
    return lignes
