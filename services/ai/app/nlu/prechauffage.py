"""Préchauffage d'Ollama au démarrage du service `ai` (pistes NLU, prérequis de l'étape 9).

Sur ce poste, un premier appel prend 30 à 100 s : le modèle est chargé en mémoire et Ollama
construit le cache du prompt. Un appel coupé par le délai de 25 s de la route ne construit pas ce
cache (étape 4, série 1). Les premières demandes de l'accueil finissaient donc toutes sur les règles.
Le préchauffage lance, en arrière-plan, **un appel hybride complet** sur un texte neutre, avec le
même prompt et le même schéma que `POST /api/ai/comprendre`, et un délai long. Ensuite,
`OLLAMA_KEEP_ALIVE` garde le modèle chargé entre deux appels.

Garde-fous :
- jamais d'appel à Claude : préchauffage seulement en mode `ollama`, ou `auto` sans clé Anthropic ;
- Ollama injoignable : rien n'est lancé (le service démarre normalement) ;
- le démarrage n'attend jamais le préchauffage (tâche `asyncio`, annulée à l'arrêt).
"""

import asyncio
import logging
import time
from datetime import date
from typing import Any

from app.nlu.extraction import comprendre

logger = logging.getLogger(__name__)

TEXTE_PRECHAUFFAGE = "préchauffage : séjour à Sousse 3 jours"


def cible_ollama(client_llm: Any) -> bool:
    """Vrai si un appel du client irait vers Ollama, et jamais vers Claude (appel payant) ni vers Groq
    (rien à charger, et le quota gratuit ne doit pas servir à préchauffer)."""
    mode = getattr(client_llm, "mode", None)
    if mode == "ollama":
        return True
    if mode != "auto" or getattr(getattr(client_llm, "claude", None), "cle_presente", True):
        return False
    groq = getattr(client_llm, "groq", None)
    return groq is None or not groq.cle_presente


async def prechauffer(client_llm: Any, delai_s: float, etat: dict[str, Any], priorite_regles: bool = False,
                      schema_minimal: bool = False, selecteur: Any = None) -> None:
    """Un appel hybride neutre. `etat` (dans `app.state`) suit : `en_cours`, puis `pret`, `repli`,
    `ignore` ou `injoignable`, avec la durée. Ne lève jamais (sauf annulation à l'arrêt).
    `priorite_regles` et `schema_minimal` : ceux de la route, pour construire le cache du même prompt."""
    if client_llm is None or not cible_ollama(client_llm):
        etat.update(statut="ignore", raison="fournisseur autre qu'Ollama (aucun appel payant)")
        logger.info("Préchauffage ignoré : %s", etat["raison"])
        return
    if not await client_llm.ollama.est_joignable():
        etat.update(statut="injoignable")
        logger.warning("Préchauffage ignoré : Ollama injoignable (%s)", client_llm.ollama.url)
        return
    etat.update(statut="en_cours")
    debut = time.perf_counter()
    try:
        reponse = await comprendre(TEXTE_PRECHAUFFAGE, date.today(), client_llm=client_llm,
                                   methode="hybride", delai_s=delai_s, priorite_regles=priorite_regles,
                                   schema_minimal=schema_minimal, selecteur=selecteur)
    except Exception:  # noqa: BLE001 — `comprendre` ne lève pas ; garde-fou du démarrage
        logger.exception("Préchauffage : erreur inattendue")
        reponse = None
    duree = round(time.perf_counter() - debut, 1)
    statut = "pret" if reponse is not None and reponse.methode == "hybride" else "repli"
    etat.update(statut=statut, duree_s=duree)
    logger.info("Préchauffage d'Ollama : %s en %.1f s", statut, duree)


def lancer_prechauffage(app: Any, settings: Any) -> asyncio.Task | None:
    """Crée la tâche de préchauffage si `NLU_PRECHAUFFAGE` ; l'état est dans `app.state.prechauffage`."""
    app.state.prechauffage = {"statut": "desactive"}
    if not settings.NLU_PRECHAUFFAGE:
        return None
    return asyncio.create_task(
        prechauffer(getattr(app.state, "llm", None), settings.NLU_DELAI_PRECHAUFFAGE_S, app.state.prechauffage,
                    priorite_regles=getattr(settings, "NLU_PRIORITE_REGLES", False),
                    schema_minimal=getattr(settings, "NLU_SCHEMA_MINIMAL", False),
                    selecteur=getattr(app.state, "selecteur_exemples", None)),
        name="prechauffage-ollama")
