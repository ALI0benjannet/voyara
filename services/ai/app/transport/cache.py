"""Cache court en mémoire (5 min) des recherches transport.

Prix et places changent : 5 minutes évitent de rappeler catalog à chaque tour de conversation sans
servir des données vieilles. Seules les réponses réussies sont gardées (une panne n'est jamais
mise en cache). Le prix définitif est toujours celui du tunnel de réservation du site.
"""

import threading
import time
from collections.abc import Callable
from typing import Any


class CacheTTL:
    def __init__(self, duree_s: float = 300.0, max_entrees: int = 256,
                 horloge: Callable[[], float] = time.monotonic):
        self.duree_s = duree_s
        self.max_entrees = max_entrees
        self._horloge = horloge
        self._entrees: dict[Any, tuple[float, Any]] = {}
        self._verrou = threading.Lock()

    def lire(self, cle: Any) -> Any | None:
        with self._verrou:
            entree = self._entrees.get(cle)
            if entree is None:
                return None
            expire_le, valeur = entree
            if self._horloge() >= expire_le:
                del self._entrees[cle]
                return None
            return valeur

    def ecrire(self, cle: Any, valeur: Any) -> None:
        with self._verrou:
            maintenant = self._horloge()
            if len(self._entrees) >= self.max_entrees:
                self._entrees = {c: e for c, e in self._entrees.items() if e[0] > maintenant}
                while len(self._entrees) >= self.max_entrees:  # les plus anciennes d'abord
                    self._entrees.pop(next(iter(self._entrees)))
            self._entrees[cle] = (maintenant + self.duree_s, valeur)

    def vider(self) -> None:
        with self._verrou:
            self._entrees.clear()

    def __len__(self) -> int:
        return len(self._entrees)
