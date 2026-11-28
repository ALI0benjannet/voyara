"""Calculs en arrière-plan pour la page « LLM test ».

Un appel Ollama dépasse souvent 30 s sur ce poste (délai du gateway et du proxy Next) : la page
lance un calcul (`POST`, réponse immédiate avec un identifiant) puis interroge son état (`GET`).
Les tâches vivent en mémoire (perdues au redémarrage du service : acceptable pour une démo).

Un seul appel au LLM à la fois : sur CPU, deux appels Ollama simultanés se ralentissent l'un
l'autre et finiraient tous deux au-delà de leur délai.
"""

import asyncio
import logging
import secrets
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)

EN_ATTENTE, EN_COURS, TERMINE, ERREUR = "en_attente", "en_cours", "termine", "erreur"


class FilePleine(Exception):
    """Trop de calculs LLM en attente (la route répond 429)."""


@dataclass
class Tache:
    id: str
    methode: str
    cree: float
    llm: bool
    etat: str = EN_ATTENTE
    debut: float | None = None
    fin: float | None = None
    resultat: Any = None
    erreur: str | None = None

    def vue(self, maintenant: float) -> dict[str, Any]:
        fin = self.fin if self.fin is not None else maintenant
        return {"id": self.id, "methode": self.methode, "etat": self.etat,
                "ecoule_ms": round((fin - self.cree) * 1000),
                "attente_ms": round(((self.debut or fin) - self.cree) * 1000),
                "resultat": self.resultat, "erreur": self.erreur}


@dataclass
class GestionnaireTaches:
    max_en_attente: int = 4
    duree_vie_s: float = 900.0
    horloge: Callable[[], float] = time.monotonic
    _taches: dict[str, Tache] = field(default_factory=dict)
    _en_vol: set[asyncio.Task] = field(default_factory=set)
    _verrous: dict[int, asyncio.Lock] = field(default_factory=dict)

    def verrou_llm(self) -> asyncio.Lock:
        """Verrou propre à la boucle courante (une boucle par session de test)."""
        boucle = asyncio.get_running_loop()
        return self._verrous.setdefault(id(boucle), asyncio.Lock())

    def _purger(self) -> None:
        limite = self.horloge() - self.duree_vie_s
        for cle in [c for c, t in self._taches.items() if t.fin is not None and t.fin < limite]:
            del self._taches[cle]

    def en_attente(self) -> int:
        return sum(1 for t in self._taches.values() if t.llm and t.etat in (EN_ATTENTE, EN_COURS))

    def lancer(self, methode: str, travail: Callable[[], Awaitable[Any]], llm: bool = True) -> Tache:
        """Crée la tâche et la lance en arrière-plan ; lève `FilePleine` au-delà de la limite."""
        self._purger()
        if llm and self.en_attente() >= self.max_en_attente:
            raise FilePleine
        tache = Tache(secrets.token_urlsafe(9), methode, self.horloge(), llm)
        self._taches[tache.id] = tache
        execution = asyncio.create_task(self._executer(tache, travail))
        self._en_vol.add(execution)  # référence forte : une tâche asyncio non référencée peut disparaître
        execution.add_done_callback(self._en_vol.discard)
        return tache

    async def executer_maintenant(self, methode: str, travail: Callable[[], Awaitable[Any]]) -> Tache:
        """Calcul rapide (règles) : exécuté pendant la requête, rendu déjà terminé."""
        self._purger()
        tache = Tache(secrets.token_urlsafe(9), methode, self.horloge(), llm=False)
        self._taches[tache.id] = tache
        await self._executer(tache, travail)
        return tache

    async def _executer(self, tache: Tache, travail: Callable[[], Awaitable[Any]]) -> None:
        try:
            if tache.llm:
                async with self.verrou_llm():
                    tache.etat, tache.debut = EN_COURS, self.horloge()
                    tache.resultat = await travail()
            else:
                tache.etat, tache.debut = EN_COURS, self.horloge()
                tache.resultat = await travail()
            tache.etat = TERMINE
        except Exception as exc:  # noqa: BLE001 — l'erreur est rendue par GET, jamais une 500
            logger.exception("LLM test : échec du calcul %s", tache.methode)
            tache.etat, tache.erreur = ERREUR, f"{type(exc).__name__} : {str(exc)[:200]}"
        finally:
            tache.fin = self.horloge()

    def obtenir(self, identifiant: str) -> Tache | None:
        self._purger()
        return self._taches.get(identifiant)

    def vue(self, tache: Tache) -> dict[str, Any]:
        return tache.vue(self.horloge())
