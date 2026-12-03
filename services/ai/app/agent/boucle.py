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

Correctifs après le premier essai avec un vrai LLM (03/12/2026, `qwen2.5:3b` sur le poste d'Ali) :
- **appels écrits en texte** : un petit modèle imite le format rejoué et écrit
  « J'appelle : rechercher({...}) » au lieu d'appeler l'outil ; ces appels sont lus et exécutés pour de vrai,
  et la ligne est retirée du texte montré au voyageur ;
- **chaînage déterministe** : dès qu'`analyser_demande` connaît la destination et qu'aucun itinéraire
  n'existe, la boucle appelle elle-même `construire_itineraire` (durée, voyageurs et budget manquants
  reçoivent les valeurs par défaut du dialogue guidé, annoncées au voyageur). Le modèle demandait le budget
  au lieu de construire, ou dépassait le délai de 170 s avant de le faire : un appel LLM de moins par tour.
"""

import json
import logging
import re
from collections.abc import AsyncIterator
from typing import Any

from app.agent.flux import Evenement, Fin, OutilDebut, OutilFin, Texte
from app.agent.outils import (
    OUTILS,
    ContexteOutils,
    ResultatOutil,
    definitions_llm,
    executer_outil,
)
from app.agent.prompt import prompt_systeme
from app.config import Settings
from app.config import settings as settings_defaut
from app.llm.base import AppelOutil, LLMRefus, Message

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


_ECRIT = re.compile(r"(?:J'appelle\s*:\s*)?\b(" + "|".join(map(re.escape, OUTILS)) + r")\s*\(")


def appels_ecrits(texte: str) -> tuple[list[AppelOutil], str]:
    """« J'appelle : rechercher({"villes": [...]}) » écrit en texte → (appels réels, texte sans ces appels).

    Seuls les noms d'outils connus suivis d'un objet JSON valide sont retenus : une phrase ordinaire qui
    contient un nom d'outil n'est jamais exécutée."""
    appels: list[AppelOutil] = []
    morceaux: list[tuple[int, int]] = []
    decodeur = json.JSONDecoder()
    for m in _ECRIT.finditer(texte):
        debut_json = m.end()
        while debut_json < len(texte) and texte[debut_json].isspace():
            debut_json += 1
        try:
            arguments, fin = decodeur.raw_decode(texte, debut_json) if texte[debut_json:debut_json + 1] == "{" \
                else ({}, debut_json)
        except ValueError:
            continue
        if not isinstance(arguments, dict):
            continue
        fin_appel = fin
        while fin_appel < len(texte) and texte[fin_appel].isspace():
            fin_appel += 1
        if texte[fin_appel:fin_appel + 1] != ")":
            continue
        appels.append(AppelOutil(id=f"ecrit_{len(appels) + 1}", nom=m.group(1), arguments=arguments))
        morceaux.append((m.start(), fin_appel + 1))
    for debut, fin in reversed(morceaux):
        texte = texte[:debut] + texte[fin:]
    texte = re.sub(r"J'appelle\s*:\s*[;\s]*", "", texte) if appels else texte
    return appels, re.sub(r"\n{3,}", "\n\n", texte).strip()


def _a_un_itineraire(ctx: ContexteOutils) -> bool:
    if ctx.etat.get("itineraire") is not None:
        return True
    conversation_id = ctx.etat.get("conversation_id")
    if not conversation_id:
        return False
    from app.agent.memoire import derniere_version

    try:
        with ctx.session() as db:
            return derniere_version(db, conversation_id) is not None
    except Exception:  # noqa: BLE001 — base indisponible : on laisse le LLM décider
        return True


def preparer_construction(ctx: ContexteOutils) -> list[str] | None:
    """Faut-il construire tout de suite ? Oui si la destination est connue et qu'aucun itinéraire n'existe.
    Complète alors la demande (durée, voyageurs, budget) et renvoie les champs mis par défaut."""
    from app.dialogue.moteur import valeurs_par_defaut

    demande = ctx.demande
    if demande is None or demande.hors_sujet or demande.destination is None or _a_un_itineraire(ctx):
        return None
    if demande.besoins_transport.vol == "oui" and (demande.ville_depart is None or demande.date_debut is None):
        return None  # pas de vol sans ville de départ ni date : le LLM pose la question
    ctx.etat["demande"], par_defaut = valeurs_par_defaut(demande)
    return par_defaut


NOTE_DEFAUTS = ("Valeurs supposées faute de précision (à annoncer au voyageur, qui peut les corriger) : {champs}. "
                "Présente maintenant l'itinéraire construit ci-dessus.")
LIBELLES_DEFAUTS = {"duree": "3 jours", "voyageurs": "2 adultes", "budget": "budget libre"}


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
            appels = [] if dernier else list(reponse.appels_outils or [])
            if not appels and not dernier and texte:
                ecrits, texte = appels_ecrits(texte)
                if ecrits:
                    logger.info("Agent : %d appel(s) d'outil écrit(s) en texte, exécuté(s)", len(ecrits))
                    appels = ecrits
            if texte:
                textes.append(texte if not textes else "\n\n" + texte)
                yield Texte(textes[-1])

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
                if appel.nom == "analyser_demande" and r.statut == "ok" \
                        and "construire_itineraire" not in [a.nom for a in appels]:
                    par_defaut = preparer_construction(ctx)
                    if par_defaut is not None:  # chaînage : construire sans attendre le LLM
                        args = {"utiliser_recommandations": True}
                        yield OutilDebut("construire_itineraire", args)
                        c = await executer_outil("construire_itineraire", args, ctx)
                        logger.info("Agent : construction enchaînée → %s en %d ms", c.statut, c.duree_ms)
                        yield OutilFin("construire_itineraire", c.statut, c.duree_ms, c.message)
                        resultats.append(resultat_pour_llm(c, cfg.AGENT_RESULTAT_OUTIL_MAX_CAR))
                        if par_defaut and c.statut == "ok":
                            resultats.append(NOTE_DEFAUTS.format(
                                champs=", ".join(LIBELLES_DEFAUTS[p] for p in par_defaut)))
            historique.append(Message("user", "\n\n".join(resultats)))

        # Inatteignable : la dernière itération est toujours sans outil.
        yield Fin("".join(textes), cfg.AGENT_MAX_ITERATIONS)  # pragma: no cover
