"""Budget restant du voyageur et cibles de prix (module 3).

Budget total (dans la devise dite, converti en DT par un taux indicatif) − transport (Top 1 de
chaque recherche, si `budget_inclut_transport`) = budget restant, réparti en parts fixes
(hébergement, repas, activités, déplacements) en attendant le solveur de l'étape 7, qui ventilera
le budget réel. Les prix viennent de catalog ; ce module ne fait que des divisions.
"""

from dataclasses import asdict, dataclass, field
from typing import Any

from app.nlu.schemas import DemandeVoyage
from app.recommandation.parametres import Budget as ParametresBudget


@dataclass
class EtatBudget:
    total_dt: float | None = None
    devise: str | None = None
    taux: float | None = None
    transport_dt: float = 0.0
    transport_deduit: bool = False
    restant_dt: float | None = None
    nb_personnes: int = 1
    nb_nuits: int = 1
    nb_jours: int = 1
    cible_activite_dt: float | None = None   # par personne et par activité
    cible_nuit_dt: float | None = None       # par nuit, pour tout le groupe
    illimite: bool = False
    avertissements: list[str] = field(default_factory=list)

    def vers_dict(self) -> dict[str, Any]:
        return {k: (round(v, 2) if isinstance(v, float) else v) for k, v in asdict(self).items()
                if k != "avertissements"}


def nombre_personnes(demande: DemandeVoyage) -> int:
    if demande.nb_adultes is not None:
        return demande.nb_adultes + (demande.nb_enfants or 0)
    return demande.nb_voyageurs or 1


def calculer_budget(demande: DemandeVoyage, parametres: ParametresBudget,
                    transport_dt: float = 0.0) -> EtatBudget:
    """`transport_dt` : somme des Top 1 transport (vols aller + retour, voiture, transferts), en DT."""
    jours = demande.duree_jours or (demande.nb_nuits + 1 if demande.nb_nuits else None) or 1
    nuits = demande.nb_nuits if demande.nb_nuits is not None else max(jours, 1)
    etat = EtatBudget(nb_personnes=nombre_personnes(demande), nb_nuits=max(nuits, 1), nb_jours=jours,
                      illimite=demande.budget_illimite)
    if demande.budget_illimite or demande.budget_montant is None:
        return etat
    devise = demande.budget_devise or "TND"
    taux = parametres.taux_change.get(devise)
    if taux is None:
        etat.avertissements.append(f"devise {devise} sans taux de change : budget ignoré")
        return etat
    if devise != "TND":
        etat.avertissements.append(f"budget converti en DT au taux indicatif 1 {devise} = {taux} DT")
    etat.total_dt, etat.devise, etat.taux = demande.budget_montant * taux, devise, taux
    restant = etat.total_dt
    if demande.budget_inclut_transport and transport_dt > 0:
        restant -= transport_dt
        etat.transport_dt, etat.transport_deduit = transport_dt, True
    if restant <= 0:
        etat.avertissements.append("le transport dépasse le budget : aucun reste pour le séjour")
        restant = 0.0
    etat.restant_dt = restant
    etat.cible_nuit_dt = restant * parametres.part_hebergement / etat.nb_nuits
    nb_activites = etat.nb_jours * parametres.activites_par_jour
    etat.cible_activite_dt = restant * parametres.part_activites / (nb_activites * etat.nb_personnes)
    return etat
