"""Exécution des outils `modifier_itineraire` et `justifier_choix` (étape 8, lot A2).

Le contrat (arguments, `ResultatOutil`) est celui de `outils.py` (lot A1) ; ce module ne fait que
relier ces outils à la mémoire, aux modifications et aux justifications.

État de conversation attendu dans `ContexteOutils.etat` : `conversation_id` (posé par la boucle ou
l'endpoint A3). Dépendances lues dans `ContexteOutils.state` :
- `planificateur` : solveur O2 ; à défaut, `PlanificateurSimule` (avertissement dans l'itinéraire) ;
- `source_candidats` : étapes 5 et 6 (`SourceCandidatsReelle`) ; à défaut, aucun nouveau candidat.
"""

from typing import Any

from app.agent.justification import JustificationImpossible, justifier
from app.agent.memoire import ConversationIntrouvable, derniere_version
from app.agent.modifications import (
    AucunItineraire,
    ConsigneNonReconnue,
    ModificationImpossible,
    modifier_itineraire,
    resumer_changements,
)
from app.agent.outils import (
    ArgsJustifierChoix,
    ArgsModifierItineraire,
    ContexteOutils,
    ResultatOutil,
)
from app.agent.simulation import PlanificateurSimule
from app.itineraire.lieux_etapes import aeroports_de

_SANS_CONVERSATION = "Aucune conversation en cours : impossible de retrouver l'itinéraire."


def _conversation(ctx: ContexteOutils) -> Any:
    return ctx.etat.get("conversation_id")


async def executer_modification(args: ArgsModifierItineraire, ctx: ContexteOutils) -> ResultatOutil:
    nom = "modifier_itineraire"
    conversation_id = _conversation(ctx)
    if conversation_id is None:
        return ResultatOutil(outil=nom, statut="arguments_invalides", message=_SANS_CONVERSATION)
    planificateur = getattr(ctx.state, "planificateur", None) or PlanificateurSimule(ctx.date_reference)
    source = getattr(ctx.state, "source_candidats", None)
    try:
        r = await modifier_itineraire(ctx.session, conversation_id, args.consigne, planificateur, source,
                                      aeroports=aeroports_de(ctx.state))
    except (ConsigneNonReconnue, AucunItineraire, ConversationIntrouvable) as exc:
        return ResultatOutil(outil=nom, statut="arguments_invalides", message=str(exc) or _SANS_CONVERSATION)
    except ModificationImpossible as exc:
        # Consigne comprise mais sans effet possible : réponse normale, à transmettre au voyageur.
        return ResultatOutil(outil=nom, statut="ok", donnees={"modifie": False, "motif": str(exc)}, message=str(exc))
    ctx.etat["itineraire"] = r.nouvelle.itineraire
    ctx.etat["version"] = r.nouvelle.numero
    return ResultatOutil(outil=nom, statut="ok", donnees={
        "modifie": True, "modification": r.consigne.type, "version": r.nouvelle.numero,
        "version_precedente": r.precedente.numero, "notes": r.notes,
        "changements": resumer_changements(r.changements, r.precedente.contexte, r.nouvelle.contexte),
        "budget": r.nouvelle.itineraire.budget.model_dump(mode="json"),
        "avertissements": r.nouvelle.itineraire.avertissements,
    })


async def executer_justification(args: ArgsJustifierChoix, ctx: ContexteOutils) -> ResultatOutil:
    nom = "justifier_choix"
    conversation_id = _conversation(ctx)
    if conversation_id is None:
        return ResultatOutil(outil=nom, statut="arguments_invalides", message=_SANS_CONVERSATION)
    try:
        with ctx.session() as db:
            version = derniere_version(db, conversation_id)
    except ConversationIntrouvable:
        return ResultatOutil(outil=nom, statut="arguments_invalides", message=_SANS_CONVERSATION)
    if version is None:
        return ResultatOutil(outil=nom, statut="arguments_invalides",
                             message="Aucun itinéraire dans cette conversation : rien à justifier.")
    try:
        j = justifier(version, args.type, args.identifiant)
    except JustificationImpossible as exc:
        return ResultatOutil(outil=nom, statut="arguments_invalides", message=str(exc))
    return ResultatOutil(outil=nom, statut="ok", donnees=j.vers_dict(ctx.langue or "fr"))
