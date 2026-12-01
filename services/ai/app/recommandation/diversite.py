"""Diversité des recommandations : re-classement MMR (Maximal Marginal Relevance).

À chaque tour, on retient le candidat qui maximise λ·score − (1 − λ)·max(similarité avec les déjà
retenus). λ = 1 : classement par score seul ; λ plus petit : plus de diversité (évite « cinq plages
identiques »). La similarité est explicable, sans embedding : thèmes communs (Jaccard), même
catégorie, même lieu (moins de `proximite_km`).
"""

from collections.abc import Callable, Sequence
from typing import Any, TypeVar

from app.collecte import distance_km
from app.recommandation.parametres import Mmr

T = TypeVar("T")


def jaccard(a: Sequence[str], b: Sequence[str]) -> float:
    sa, sb = set(a), set(b)
    return len(sa & sb) / len(sa | sb) if sa | sb else 0.0


def proches(a: dict[str, Any], b: dict[str, Any], seuil_km: float) -> bool:
    if None in (a.get("latitude"), a.get("longitude"), b.get("latitude"), b.get("longitude")):
        return False
    return distance_km(a["latitude"], a["longitude"], b["latitude"], b["longitude"]) < seuil_km


def similarite_activites(a: dict[str, Any], b: dict[str, Any], p: Mmr) -> float:
    total = p.poids_themes + p.poids_categorie + p.poids_proximite
    if total <= 0:
        return 0.0
    ta, tb = a.get("attributs", {}), b.get("attributs", {})
    s = (p.poids_themes * jaccard(ta.get("themes") or [], tb.get("themes") or [])
         + p.poids_categorie * float(bool(ta.get("categorie")) and ta.get("categorie") == tb.get("categorie"))
         + p.poids_proximite * float(proches(a, b, p.proximite_km)))
    return s / total


def similarite_hebergements(a: dict[str, Any], b: dict[str, Any], p: Mmr) -> float:
    return 0.5 * float(bool(a.get("type")) and a.get("type") == b.get("type")) \
        + 0.5 * float(proches(a, b, p.proximite_km))


def mmr(candidats: list[T], score: Callable[[T], float], similarite: Callable[[T, T], float],
        k: int, lambda_: float) -> list[tuple[T, float]]:
    """(candidat, pénalité de redondance) dans l'ordre MMR, k au plus. Égalité : ordre d'entrée."""
    restants = list(candidats)
    retenus: list[tuple[T, float]] = []
    while restants and len(retenus) < k:
        indice, valeur_max, redondance_max = 0, float("-inf"), 0.0
        for i, c in enumerate(restants):
            redondance = max((similarite(c, r) for r, _ in retenus), default=0.0)
            valeur = lambda_ * score(c) - (1 - lambda_) * redondance
            if valeur > valeur_max:
                indice, valeur_max, redondance_max = i, valeur, redondance
        retenus.append((restants.pop(indice), round(redondance_max, 3)))
    return retenus
