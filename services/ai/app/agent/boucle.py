"""Boucle agentique (étape 8, lot A1, partie 2).

Respecte le contrat `flux.BoucleAgent` du lot A3 : `executer(messages, ctx)` est un générateur
asynchrone qui produit des `Texte`, `OutilDebut`, `OutilFin` puis toujours un `Fin`. L'endpoint SSE
relaie ces événements, enregistre les messages et détecte les nouvelles versions d'itinéraire.

Déroulement d'un tour :
1. le LLM (couche d'Ali, `ClientLLM.generer` : Claude ou Ollama) reçoit l'historique, le prompt système
   et les outils disponibles (`outils.definitions_llm`) ;
2. s'il demande des outils, chacun est exécuté par `outils.executer_outil` (jamais d'exception) et son
   résultat est renvoyé au LLM ; on recommence ;
3. dès qu'il répond sans outil, c'est la réponse finale.

Garde-fous : `AGENT_MAX_ITERATIONS` appels LLM par tour (8, guide), budget de jetons par tour, au plus
`AGENT_MAX_OUTILS_PAR_REPONSE` outils par réponse, résultats d'outils tronqués. Au-delà, un dernier appel
sans outil demande au LLM de conclure avec ce qu'il a. Chaque appel d'outil est journalisé.

Historique : la couche LLM ne transporte que des messages texte (`user` / `assistant`). Les appels et
résultats d'outils sont donc rejoués en texte (« Résultat de l'outil … : {json} »), ce qui marche à
l'identique avec Claude et Ollama.
"""

import json
import logging
from collections.abc import AsyncIterator
from typing import Any

from app.agent.flux import Evenement, Fin, OutilDebut, OutilFin, Texte
from app.agent.outils import (
    ContexteOutils,
    ResultatOutil,
    definitions_llm,
    executer_outil,
)
from app.agent.prompt import prompt_systeme
from app.config import Settings
from app.config import settings as settings_defaut
from app.llm.base import LLMRefus, Message

logger = logging.getLogger(__name__)

CONSIGNE_CONCLURE = ("Tu as atteint la limite d'appels d'outils pour ce tour. Réponds maintenant au voyageur "
                     "avec les seules informations obtenues ci-dessus, sans appeler d'outil et sans rien inventer.")
REPONSE_REFUS = {
    "fr": "Je ne peux pas répondre à cette demande. Je peux en revanche vous aider à préparer un voyage en Tunisie.",
    "en": "I can't help with that request, but I can help you plan a trip to Tunisia.",
    "ar": "لا يمكنني الإجابة عن هذا الطلب، لكن يمكنني مساعدتك في التخطيط لرحلة إلى تونس.",
}


def _json(valeur: Any) -> str:
    return json.dumps(valeur, ensure_ascii=False, default=str)


def resultat_pour_llm(r: ResultatOutil, max_car: int) -> str:
    """Résultat d'un outil tel que le LLM le relit : statut, message, données (tronquées)."""
    corps = {"statut": r.statut}
    if r.message:
        corps["message"] = r.message
    if r.donnees is not None:
        corps["donnees"] = r.donnees
    texte = _json(corps)
    if len(texte) > max_car:
        texte = texte[:max_car] + " …[résultat tronqué]"
    return f"Résultat de l'outil {r.outil} : {texte}"


class BoucleLLM:
    """Boucle agentique réelle, branchée sur la couche LLM du service (`app.state.llm`)."""

    def __init__(self, client_llm: Any | None = None, config: Settings = settings_defaut):
        self.client_llm = client_llm
        self.config = config

    async def executer(self, messages: list[Message], ctx: ContexteOutils) -> AsyncIterator[Evenement]:
        cfg = self.config
        llm = self.client_llm or getattr(ctx.state, "llm", None)
        if llm is None:
            raise RuntimeError("couche LLM absente (app.state.llm)")
        systeme = prompt_systeme(ctx.date_reference, ctx.langue)
        outils = definitions_llm()
        historique = list(messages)
        textes: list[str] = []
        jetons = 0

        for iteration in range(1, cfg.AGENT_MAX_ITERATIONS + 1):
            dernier = iteration == cfg.AGENT_MAX_ITERATIONS or jetons >= cfg.AGENT_BUDGET_TOKENS_TOUR
            if dernier and iteration > 1:
                historique.append(Message("user", CONSIGNE_CONCLURE))
            try:
                reponse = await llm.generer(historique, systeme=systeme, outils=None if dernier else outils,
                                            max_tokens=cfg.AGENT_MAX_TOKENS_REPONSE, usage="agent")
            except LLMRefus:
                # Refus de sécurité du fournisseur : jamais de bascule, une réponse polie et fin du tour.
                texte = REPONSE_REFUS.get(ctx.langue or "fr", REPONSE_REFUS["fr"])
                yield Texte(texte)
                yield Fin("".join(textes + [texte]), iteration)
                return
            jetons += (reponse.tokens_entree or 0) + (reponse.tokens_sortie or 0)
            texte = (reponse.texte or "").strip()
            if texte:
                textes.append(texte if not textes else "\n\n" + texte)
                yield Texte(textes[-1])

            appels = [] if dernier else list(reponse.appels_outils or [])
            if not appels:
                logger.info("Agent : tour terminé en %d itération(s), %d jetons (%s)", iteration, jetons,
                            reponse.provider)
                yield Fin("".join(textes), iteration)
                return

            if len(appels) > cfg.AGENT_MAX_OUTILS_PAR_REPONSE:
                logger.warning("Agent : %d outils demandés, %d exécutés", len(appels), cfg.AGENT_MAX_OUTILS_PAR_REPONSE)
                appels = appels[:cfg.AGENT_MAX_OUTILS_PAR_REPONSE]
            demande = "; ".join(f"{a.nom}({_json(a.arguments)})" for a in appels)
            historique.append(Message("assistant", (texte + "\n" if texte else "") + f"J'appelle : {demande}"))
            resultats = []
            for appel in appels:
                yield OutilDebut(appel.nom, dict(appel.arguments or {}))
                r = await executer_outil(appel.nom, appel.arguments, ctx)
                logger.info("Agent : outil %s → %s en %d ms", appel.nom, r.statut, r.duree_ms)
                yield OutilFin(appel.nom, r.statut, r.duree_ms, r.message)
                resultats.append(resultat_pour_llm(r, cfg.AGENT_RESULTAT_OUTIL_MAX_CAR))
            historique.append(Message("user", "\n\n".join(resultats)))

        # Inatteignable : la dernière itération est toujours sans outil.
        yield Fin("".join(textes), cfg.AGENT_MAX_ITERATIONS)  # pragma: no cover
