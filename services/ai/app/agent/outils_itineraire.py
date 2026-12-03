"""Exécution de l'outil `construire_itineraire` (étape 8, lot A4 ; contrat du lot A1).

Le contrat (arguments, `ResultatOutil`) est celui de `outils.py` (lot A1) ; ce module ne fait que relier
l'outil aux modules existants, sans dupliquer leur logique :

- la construction complète de l'étape 7 (`itineraire.construction.construire`, lot O3) : candidats des
  étapes 5 et 6, choix de l'hébergement, planificateur (solveur O2, ou `PlanificateurSimule` en
  attendant), budget et solution assouplie du lot O1 ;
- la mémoire du lot A2 : la version est enregistrée (`origine = "construction"`) et, s'il existait déjà
  un itinéraire, la différence avec la version précédente est calculée (`differences`).

Demande utilisée : celle que `analyser_demande` a posée pendant le tour (`ctx.etat["demande"]`), sinon
celle de la dernière version de la conversation (une reconstruction sans nouvelle analyse).

Dépendances lues dans `ContexteOutils.state` : `planificateur`, `source_candidats`, `source_hebergement`
(posées au démarrage du service, `main.py`).
"""

from typing import Any

from app.agent.differences import differences
from app.agent.memoire import (
    ConversationIntrouvable,
    VersionPerimee,
    derniere_version,
    enregistrer_version,
)
from app.agent.modifications import resumer_changements
from app.agent.outils import ArgsConstruireItineraire, ContexteOutils, ResultatOutil
from app.agent.simulation import PlanificateurSimule
from app.itineraire.construction import (
    SourceIndisponible,
    construire,
    etapes,
    resume_hebergement,
    resume_transport,
)
from app.itineraire.lieux_etapes import aeroports_de

NOM = "construire_itineraire"
_SANS_CONVERSATION = "Aucune conversation en cours : impossible d'enregistrer l'itinéraire."
_SANS_DEMANDE = ("Aucune demande analysée dans cette conversation : appeler d'abord analyser_demande avec le "
                 "texte du voyageur.")


def _jours(itineraire: Any, contexte: Any) -> list[dict[str, Any]]:
    """Planning résumé pour le LLM : par jour, les étapes avec leur heure, leur coût et le nom des activités."""
    sortie = []
    for jour in itineraire.jours:
        lignes = []
        for creneau in jour.creneaux:
            for e in creneau.etapes:
                ligne = {"moment": creneau.moment, "heure": e.heure_debut.strftime("%H:%M"), "type": e.type,
                         "source_id": e.source_id, "duree_min": e.duree_min, "cout_estime_dt": e.cout_estime_dt}
                if e.type == "activite":
                    candidat = contexte.candidat(e.source_id) or {}
                    ligne |= {"titre": candidat.get("titre"), "lien": candidat.get("lien")}
                lignes.append(ligne)
        sortie.append({"date": jour.date.isoformat(), "etapes": lignes})
    return sortie


async def executer_construction(args: ArgsConstruireItineraire, ctx: ContexteOutils) -> ResultatOutil:
    conversation_id = ctx.etat.get("conversation_id")
    if conversation_id is None:
        return ResultatOutil(outil=NOM, statut="arguments_invalides", message=_SANS_CONVERSATION)
    try:
        with ctx.session() as db:
            precedente = derniere_version(db, conversation_id)
    except ConversationIntrouvable:
        return ResultatOutil(outil=NOM, statut="arguments_invalides", message=_SANS_CONVERSATION)

    demande = ctx.demande or (precedente.itineraire.demande if precedente else None)
    if demande is None:
        return ResultatOutil(outil=NOM, statut="arguments_invalides", message=_SANS_DEMANDE)
    if demande.destination is None:
        return ResultatOutil(outil=NOM, statut="arguments_invalides",
                             message="Destination inconnue : demander au voyageur où il veut aller.")

    # `utiliser_recommandations` : les candidats viennent toujours de la recommandation (étape 6) via
    # `source_candidats` ; l'argument est gardé tel quel dans le contrat A1.
    etat = ctx.state
    planificateur = getattr(etat, "planificateur", None) or PlanificateurSimule(ctx.date_reference)
    try:
        r = await construire(demande, planificateur, getattr(etat, "source_candidats", None),
                             getattr(etat, "source_hebergement", None), aeroports=aeroports_de(etat))
    except SourceIndisponible as exc:
        return ResultatOutil(outil=NOM, statut="indisponible", message=str(exc))

    changements = differences(precedente.itineraire, r.itineraire) if precedente else None
    try:
        with ctx.session() as db:
            version = enregistrer_version(
                db, conversation_id, r.itineraire, r.contexte, "construction",
                changements=changements.model_dump(mode="json") if changements else None,
                base_numero=precedente.numero if precedente else 0)
    except VersionPerimee:
        return ResultatOutil(outil=NOM, statut="erreur", message=(
            "L'itinéraire a été modifié pendant le calcul : relancer construire_itineraire."))

    ctx.etat["itineraire"] = version.itineraire
    ctx.etat["version"] = version.numero
    it = version.itineraire
    donnees = {
        "version": version.numero,
        "version_precedente": precedente.numero if precedente else None,
        "planificateur": r.planificateur,
        "temps_calcul_ms": r.temps_calcul_ms,
        "assoupli": r.assoupli,
        "leviers": r.leviers,
        "sources": r.sources,
        "hebergement": resume_hebergement(r.contexte.hebergement),
        "offres_transport": resume_transport(it.transport),
        "budget": it.budget.model_dump(mode="json"),
        "jours": _jours(it, r.contexte),
        "avertissements": it.avertissements,
    }
    if changements is not None:
        donnees["changements"] = resumer_changements(changements, precedente.contexte, r.contexte)
    nb_activites = sum(e.type == "activite" for e in etapes(it))
    message = (f"Itinéraire version {version.numero} : {len(it.jours)} jour(s), {nb_activites} activité(s), "
               f"total {it.budget.total:.2f} DT.")
    return ResultatOutil(outil=NOM, statut="ok", donnees=donnees, message=message)
