"""Encodeur multilingual-e5-base GELÉ, partagé par la recherche (étape 5) et la page « DL test ».

Choix du modèle : validation DL d'Ons (docs/ia/rapports/etape-dl-recherche.md) — e5-base gelé,
nDCG@10 0,796 sur 70 requêtes, contre 0,758 fine-tuné ; bge-m3 (0,827) écarté car 2 fois plus
lourd et plus lent sur CPU. Préfixes `passage:` / `query:`, vecteurs normalisés, cosinus.

Le modèle n'est chargé qu'une fois par processus (≈ 0,6 Go en bf16, 1,1 Go en float32) et en
arrière-plan : son chargement dépasse le délai de 30 s du gateway sur CPU.
"""

import logging
import threading
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import numpy as np

from app.dl import chemins

logger = logging.getLogger(__name__)

_modeles: dict[str, Any] = {}
_verrou_modeles = threading.Lock()


def source_e5() -> str:
    """Copie bf16 locale si elle existe, sinon float32 local, sinon le hub (même ordre que DL test)."""
    return next((str(d) for d in (chemins.E5_LOCAL_BF16, chemins.E5_LOCAL)
                 if (d / "model.safetensors").exists()), chemins.E5_HUB)


def nom_modele(source: str) -> str:
    """Nom court enregistré avec chaque embedding (`modele_embedding`) et dans l'empreinte."""
    return Path(source).name if Path(source).exists() else source


def charger_modele(source: str | Path):
    """SentenceTransformer sur CPU, mis en cache par chemin : une seule copie en mémoire."""
    cle = str(source)
    with _verrou_modeles:
        if cle not in _modeles:
            from sentence_transformers import SentenceTransformer

            debut = time.perf_counter()
            _modeles[cle] = SentenceTransformer(cle, device="cpu")
            logger.info("Modèle %s chargé en %.1f s", nom_modele(cle), time.perf_counter() - debut)
        return _modeles[cle]


class Encodeur:
    """Encode passages et requêtes ; état `a_charger` · `chargement` · `pret` · `erreur`."""

    def __init__(self, source: str | None = None,
                 chargeur: Callable[[str], Any] | None = None, taille_lot: int = 16):
        self.source = source or source_e5()
        self.nom = nom_modele(self.source)
        self._chargeur = chargeur or charger_modele
        self._taille_lot = taille_lot
        self._modele: Any = None
        self._verrou = threading.Lock()
        self._en_cours = False
        self.erreur: str | None = None

    @property
    def etat(self) -> str:
        if self._modele is not None:
            return "pret"
        if self._en_cours:
            return "chargement"
        return "erreur" if self.erreur else "a_charger"

    @property
    def est_pret(self) -> bool:
        return self._modele is not None

    def charger(self) -> None:
        """Chargement bloquant (scripts, indexation)."""
        with self._verrou:
            if self._modele is None:
                self._modele = self._chargeur(self.source)

    def prechauffer(self) -> str:
        """Charge le modèle dans un thread (routes) ; renvoie l'état courant."""
        with self._verrou:
            if self._modele is not None or self._en_cours:
                return self.etat
            self._en_cours = True
        threading.Thread(target=self._charger_en_fond, daemon=True, name="prechauffage-e5").start()
        return self.etat

    def _charger_en_fond(self) -> None:
        try:
            self.charger()
            self.erreur = None
        except Exception as exc:  # noqa: BLE001 — l'erreur est rapportée par l'état
            logger.exception("Échec du chargement de l'encodeur %s", self.nom)
            self.erreur = str(exc)[:200]
        finally:
            self._en_cours = False

    def encoder_passages(self, textes: Sequence[str]) -> np.ndarray:
        self.charger()
        return np.asarray(self._modele.encode([f"passage: {t}" for t in textes], normalize_embeddings=True,
                                              batch_size=self._taille_lot), dtype=np.float32)

    def encoder_requetes(self, textes: Sequence[str]) -> np.ndarray:
        """Préfixe `query:` pour chaque texte (comparaison symétrique demande ↔ demande, module 1)."""
        if self._modele is None:
            raise RuntimeError("encodeur non chargé")
        return np.asarray(self._modele.encode([f"query: {t}" for t in textes], normalize_embeddings=True,
                                              batch_size=self._taille_lot), dtype=np.float32)

    def encoder_requete(self, texte: str) -> np.ndarray:
        if self._modele is None:
            raise RuntimeError("encodeur non chargé")
        return np.asarray(self._modele.encode([f"query: {texte}"], normalize_embeddings=True)[0], dtype=np.float32)
