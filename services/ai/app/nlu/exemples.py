"""Exemples few-shot DYNAMIQUES du module 1 (sous-tâche few-shot, 02/12/2026).

Pour chaque demande, les k demandes du jeu DEV les plus proches (cosinus des vecteurs e5, préfixe
`query:` des deux côtés : la comparaison demande ↔ demande est symétrique) remplacent les 5 exemples
fixes de `prompt.IDS_EXEMPLES`. L'encodeur est celui de la recherche (étape 5, `app.state.encodeur`) :
aucune seconde copie d'e5 en mémoire.

Garde-fous :
- la réserve ne contient que des demandes du dev relues ; tout id ou texte présent dans le test ou la
  validation en est retiré (double contrôle, test_nlu_exemples le vérifie) ;
- `choisir` n'attend jamais : encodeur pas prêt, vecteurs de la réserve pas encore calculés ou erreur
  → `None`, et le prompt garde les exemples fixes (repli, jamais d'erreur 500) ;
- activé seulement si `NLU_EXEMPLES=dynamiques` (défaut : `fixes`).
"""

import logging
import threading
import time
from typing import Any

import numpy as np

from scripts import jeu_nlu

logger = logging.getLogger(__name__)

K_MIN, K_MAX = 3, 5


def reserve_dev() -> list[dict[str, Any]]:
    """Demandes du dev relues, triées par id, sans aucune demande (id ou texte) du test ou de la validation."""
    dev = jeu_nlu.demandes_du_jeu("dev")
    autres = (jeu_nlu.demandes_du_jeu("test", relues_seulement=False)
              + jeu_nlu.demandes_du_jeu("validation", relues_seulement=False))
    ids_interdits = {d["id"] for d in autres}
    textes_interdits = {d["texte"].strip() for d in autres}
    reserve = [d for d in dev if d["jeu"] == "dev" and d["id"] not in ids_interdits
               and d["texte"].strip() not in textes_interdits]
    return sorted(reserve, key=lambda d: d["id"])


class SelecteurExemples:
    """k plus proches demandes du dev pour une demande. `dernier` (ids, similarités, durée) sert à
    l'évaluation ; il n'est pas fiable sous appels concurrents et n'est jamais renvoyé au client."""

    def __init__(self, encodeur: Any, k: int = 3, reserve: list[dict[str, Any]] | None = None):
        if not K_MIN <= k <= K_MAX:
            raise ValueError(f"k doit être entre {K_MIN} et {K_MAX} (reçu {k})")
        self.encodeur = encodeur
        self.k = k
        self.reserve = reserve if reserve is not None else reserve_dev()
        if len(self.reserve) < k:
            raise ValueError("réserve d'exemples plus petite que k")
        self._matrice: np.ndarray | None = None
        self._verrou = threading.Lock()
        self._en_cours = False
        self.erreur: str | None = None
        self.dernier: dict[str, Any] | None = None

    @property
    def etat(self) -> str:
        if self._matrice is not None:
            return "pret"
        if self._en_cours:
            return "chargement"
        return "erreur" if self.erreur else "a_charger"

    def preparer(self) -> None:
        """Bloquant (scripts) : charge l'encodeur si besoin et calcule les vecteurs de la réserve."""
        with self._verrou:
            if self._matrice is not None:
                return
            self.encodeur.charger()
            debut = time.perf_counter()
            self._matrice = np.asarray(self.encodeur.encoder_requetes([d["texte"] for d in self.reserve]),
                                       dtype=np.float32)
            logger.info("Exemples dynamiques : %d demandes du dev encodées en %.1f s", len(self.reserve),
                        time.perf_counter() - debut)

    def prechauffer(self) -> str:
        """Prépare la réserve dans un thread (service) ; renvoie l'état courant."""
        with self._verrou:
            if self._matrice is not None or self._en_cours:
                return self.etat
            self._en_cours = True
        threading.Thread(target=self._preparer_en_fond, daemon=True, name="prechauffage-exemples").start()
        return self.etat

    def _preparer_en_fond(self) -> None:
        try:
            self.preparer()
            self.erreur = None
        except Exception as exc:  # noqa: BLE001 — rapporté par l'état ; la route garde les exemples fixes
            logger.exception("Exemples dynamiques : préparation impossible")
            self.erreur = str(exc)[:200]
        finally:
            self._en_cours = False

    def choisir(self, texte: str) -> list[dict[str, Any]] | None:
        """Les k demandes du dev les plus proches, de la moins proche à la plus proche (la plus proche
        juste avant la demande). `None` si l'encodeur ou la réserve n'est pas prêt : exemples fixes."""
        self.dernier = None
        if self._matrice is None or not getattr(self.encodeur, "est_pret", False):
            if self._matrice is None and not self._en_cours and not self.erreur:
                self.prechauffer()
            return None
        debut = time.perf_counter()
        requete = np.asarray(self.encodeur.encoder_requetes([texte])[0], dtype=np.float32)
        similarites = self._matrice @ requete
        cible = texte.strip()
        ordre = [i for i in np.argsort(-similarites, kind="stable") if self.reserve[i]["texte"].strip() != cible]
        choisis = ordre[:self.k][::-1]
        self.dernier = {"ids": [self.reserve[i]["id"] for i in choisis],
                        "similarites": [round(float(similarites[i]), 4) for i in choisis],
                        "duree_ms": round((time.perf_counter() - debut) * 1000, 1)}
        return [self.reserve[i] for i in choisis]


def creer_selecteur(settings: Any, encodeur: Any) -> SelecteurExemples | None:
    """Sélecteur du service : `None` (exemples fixes) sauf si `NLU_EXEMPLES=dynamiques`."""
    if getattr(settings, "NLU_EXEMPLES", "fixes") != "dynamiques":
        return None
    selecteur = SelecteurExemples(encodeur, settings.NLU_EXEMPLES_K)
    selecteur.prechauffer()  # thread : attend l'encodeur, puis encode la réserve ; le démarrage n'attend pas
    return selecteur
