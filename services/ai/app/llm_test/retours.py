"""Erreurs signalées pendant la démonstration → `data/eval/retours_demo.jsonl` (ajout en fin).

Ces retours alimenteront le futur jeu de VALIDATION du module 1 ; ils n'entrent jamais dans le
jeu test (la route refuse un texte du jeu test). Aucune donnée personnelle : ni IP, ni compte, ni
navigateur ; les adresses e-mail et numéros de téléphone écrits dans le texte sont masqués.
"""

import json
import re
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.dl import chemins

FICHIER_RETOURS = chemins.RACINE_AI / "data" / "eval" / "retours_demo.jsonl"

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# 8 chiffres ou plus, avec séparateurs éventuels (les montants et durées en ont moins).
_TELEPHONE = re.compile(r"(?<!\w)\+?\d(?:[\s.-]?\d){7,}(?!\w)")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}|\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}")
_verrou = threading.Lock()


def _telephone(m: re.Match) -> str:
    return m.group() if _DATE.fullmatch(m.group()) else "[téléphone]"


def masquer(valeur: Any) -> Any:
    """Masque e-mails et téléphones dans toutes les chaînes (listes et objets compris) ; les
    dates (2026-11-28, 28/11/2026) ne sont pas des téléphones."""
    if isinstance(valeur, str):
        return _TELEPHONE.sub(_telephone, _EMAIL.sub("[email]", valeur))
    if isinstance(valeur, list):
        return [masquer(v) for v in valeur]
    if isinstance(valeur, dict):
        return {k: masquer(v) for k, v in valeur.items()}
    return valeur


def champs_corriges(sortie: dict[str, Any], correction: dict[str, Any]) -> list[str]:
    return sorted(k for k, v in correction.items() if sortie.get(k) != v)


def enregistrer(texte: str, methode: str, sortie: dict[str, Any], correction: dict[str, Any],
                commentaire: str | None, exemple_dev: str | None, fichier: Path | None = None) -> dict[str, Any]:
    ligne = {
        "horodatage": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": "llm-test",
        "texte": masquer(texte),
        "methode": methode,
        "exemple_dev": exemple_dev,
        "sortie": masquer(sortie),
        "correction": masquer(correction),
        "champs_corriges": champs_corriges(sortie, correction),
        "commentaire": masquer(commentaire) if commentaire else None,
    }
    fichier = fichier or FICHIER_RETOURS
    with _verrou:
        fichier.parent.mkdir(parents=True, exist_ok=True)
        with fichier.open("a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(ligne, ensure_ascii=False) + "\n")
    return ligne
