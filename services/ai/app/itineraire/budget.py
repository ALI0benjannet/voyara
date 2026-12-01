"""Budget ventilé en 7 postes (étape 7, lot O1).

Calcul pur, sans I/O : les offres sont des dictionnaires au format des routes internes de catalog
(`/internal/flights/search`, `/car-rentals/search`, `/transfers/search`, `/stays/export`,
`/activities/export`) et des POI du service ai. Les paramètres (forfait repas, carburant, taxi)
viennent de `app.config`, jamais du code.

Chaque poste est arrondi au centime, puis `total` = somme des postes arrondis : l'égalité
« somme des 7 postes = total » est donc exacte par construction.
"""

import math
from dataclasses import dataclass, field
from typing import Any

from app.config import Settings, settings as settings_defaut
from app.itineraire.modeles import POSTES_BUDGET, Budget
from app.nlu.schemas import DemandeVoyage

Offre = dict[str, Any]

# Nombre de voyageurs supposé quand la demande ne le dit pas.
_VOYAGEURS_PAR_TYPE = {"solo": 1, "couple": 2}
_VOYAGEURS_PAR_DEFAUT = 2


@dataclass
class ChoixVoyage:
    """Ce qui a été retenu pour un voyage (sortie du solveur ou d'une modification de l'agent).

    - `vol_aller`, `vol_retour` : options de `/internal/flights/search` (`prix_total` pour tout le groupe) ;
    - `voiture` : option de `/internal/car-rentals/search` (`prix_total` sur la durée) ;
    - `transferts` : options de `/internal/transfers/search` (`prix_total` par véhicule) ;
    - `sejour` : hébergement de `/internal/stays/export` (`prix_nuit`, `capacite`) ;
    - `activites` : activités (`prix`, `prix_enfant` facultatif, `score` facultatif) ;
    - `repas` : un élément par repas (POI restaurant avec `prix_moyen`, ou `{}` pour le forfait) ;
    - `km_voiture` : kilomètres parcourus avec la voiture de location ;
    - `km_taxi` : kilomètres parcourus en taxi sur place (ignorés s'il y a une voiture).
    """

    vol_aller: Offre | None = None
    vol_retour: Offre | None = None
    voiture: Offre | None = None
    transferts: list[Offre] = field(default_factory=list)
    sejour: Offre | None = None
    activites: list[Offre] = field(default_factory=list)
    repas: list[Offre] = field(default_factory=list)
    km_voiture: float = 0.0
    km_taxi: float = 0.0


def _arrondi(montant: float) -> float:
    return round(montant, 2)


# --- Voyageurs et durée -------------------------------------------------------------

def nb_personnes(demande: DemandeVoyage) -> tuple[int, int, list[str]]:
    """(adultes, enfants, avertissements). Un nombre supposé est toujours signalé."""
    enfants = demande.nb_enfants or 0
    if demande.nb_adultes is not None:
        return demande.nb_adultes, enfants, []
    if demande.nb_voyageurs is not None:
        return max(demande.nb_voyageurs - enfants, 1), enfants, []
    suppose = _VOYAGEURS_PAR_TYPE.get(demande.type_voyage or "", _VOYAGEURS_PAR_DEFAUT)
    return suppose, enfants, [f"nombre de voyageurs non précisé : {suppose} adulte(s) supposé(s)"]


def nb_nuits(demande: DemandeVoyage) -> int:
    """Convention d'équipe « N jours = N − 1 nuits » (01/12/2026), commune avec `transport.criteres.date_retour` :
    `duree_jours` prioritaire, car le module 1 remplit `nb_nuits = duree_jours` (« 4 jours » → 4 nuits)."""
    if demande.duree_jours is not None:
        return max(demande.duree_jours - 1, 0)
    if demande.nb_nuits is not None:
        return demande.nb_nuits
    return 0


# --- Un calcul par poste ------------------------------------------------------------

def _prix_vol(vol: Offre | None, passagers: int) -> float:
    if not vol:
        return 0.0
    if vol.get("prix_total") is not None:
        return float(vol["prix_total"])
    return float(vol["prix_par_passager"]) * passagers


def cout_vols(aller: Offre | None, retour: Offre | None, passagers: int = 1) -> float:
    """Aller + retour, pour tous les passagers (catalog renvoie déjà le `prix_total` du groupe)."""
    return _arrondi(_prix_vol(aller, passagers) + _prix_vol(retour, passagers))


def cout_transferts(transferts: list[Offre]) -> float:
    """Somme des transferts ; le prix catalog est par véhicule, de capacité déjà suffisante."""
    return _arrondi(sum(float(t["prix_total"]) for t in transferts))


def cout_location_voiture(voiture: Offre | None, km: float, config: Settings = settings_defaut) -> float:
    """Location sur la durée + carburant (km × consommation × prix du litre)."""
    if not voiture:
        return 0.0
    carburant = max(km, 0.0) * config.ITINERAIRE_VOITURE_CONSO_L_100KM / 100 \
        * config.ITINERAIRE_CARBURANT_PRIX_LITRE_DT
    return _arrondi(float(voiture["prix_total"]) + carburant)


def unites_hebergement(sejour: Offre, personnes: int) -> int:
    """Nombre d'unités (chambres, villas…) nécessaires pour loger tout le groupe."""
    capacite = sejour.get("capacite") or 0
    if capacite <= 0:
        return 1
    return max(math.ceil(personnes / capacite), 1)


def cout_hebergement(sejour: Offre | None, nuits: int, personnes: int) -> float:
    """prix_nuit × nuits × unités nécessaires pour la capacité du groupe."""
    if not sejour or nuits <= 0:
        return 0.0
    return _arrondi(float(sejour["prix_nuit"]) * nuits * unites_hebergement(sejour, personnes))


def cout_restaurants(repas: list[Offre], personnes: int, config: Settings = settings_defaut) -> float:
    """Par repas : prix_moyen du POI s'il est connu, sinon forfait ; × nombre de personnes."""
    total = 0.0
    for r in repas:
        prix = r.get("prix_moyen")
        total += (float(prix) if prix is not None else config.ITINERAIRE_REPAS_FORFAIT_DT) * personnes
    return _arrondi(total)


def cout_activite(activite: Offre, adultes: int, enfants: int) -> float:
    prix = float(activite.get("prix") or 0.0)
    prix_enfant = activite.get("prix_enfant")
    prix_enfant = float(prix_enfant) if prix_enfant is not None else prix
    return prix * adultes + prix_enfant * enfants


def cout_activites(activites: list[Offre], adultes: int, enfants: int) -> float:
    """prix × adultes + (prix_enfant, sinon prix) × enfants, pour chaque activité."""
    return _arrondi(sum(cout_activite(a, adultes, enfants) for a in activites))


def cout_deplacements(km_taxi: float, avec_voiture: bool, personnes: int,
                      config: Settings = settings_defaut) -> float:
    """Taxi sur place, seulement sans voiture de location : km × tarif × nombre de taxis."""
    if avec_voiture or km_taxi <= 0:
        return 0.0
    taxis = max(math.ceil(personnes / config.ITINERAIRE_TAXI_PLACES), 1)
    return _arrondi(km_taxi * config.ITINERAIRE_TAXI_DT_PAR_KM * taxis)


# --- Budget complet -----------------------------------------------------------------

def calculer_budget(demande: DemandeVoyage, choix: ChoixVoyage,
                    config: Settings = settings_defaut) -> tuple[Budget, list[str]]:
    """Budget ventilé du choix + avertissements (voyageurs supposés, plusieurs unités…)."""
    adultes, enfants, avertissements = nb_personnes(demande)
    personnes = adultes + enfants
    nuits = nb_nuits(demande)

    if choix.sejour and nuits > 0 and unites_hebergement(choix.sejour, personnes) > 1:
        unites = unites_hebergement(choix.sejour, personnes)
        avertissements.append(f"hébergement de capacité {choix.sejour.get('capacite')} : "
                              f"{unites} unités comptées pour {personnes} personnes")

    postes = {
        "vols": cout_vols(choix.vol_aller, choix.vol_retour, personnes),
        "transferts": cout_transferts(choix.transferts),
        "location_voiture": cout_location_voiture(choix.voiture, choix.km_voiture, config),
        "hebergement": cout_hebergement(choix.sejour, nuits, personnes),
        "restaurants": cout_restaurants(choix.repas, personnes, config),
        "activites": cout_activites(choix.activites, adultes, enfants),
        "deplacements": cout_deplacements(choix.km_taxi, choix.voiture is not None, personnes, config),
    }
    total = _arrondi(sum(postes[p] for p in POSTES_BUDGET))
    budget = Budget(**postes, total=total, transport_inclus=demande.budget_inclut_transport)
    return budget, avertissements


def plafond_budget(demande: DemandeVoyage) -> tuple[float | None, list[str]]:
    """Montant maximal en DT, ou None si aucune contrainte applicable (illimité, absent, ou
    devise étrangère : aucune conversion n'est inventée)."""
    if demande.budget_illimite or demande.budget_montant is None:
        return None, []
    if demande.budget_devise not in (None, "TND"):
        return None, [f"budget en {demande.budget_devise} : non converti en DT, contrainte de budget non appliquée"]
    return float(demande.budget_montant), []


def depassement(budget: Budget, demande: DemandeVoyage) -> float:
    """Montant au-dessus du plafond (0 si le budget est respecté ou sans plafond)."""
    plafond, _ = plafond_budget(demande)
    if plafond is None:
        return 0.0
    return _arrondi(max(budget.montant_soumis_au_budget - plafond, 0.0))


def respecte_budget(budget: Budget, demande: DemandeVoyage) -> bool:
    return depassement(budget, demande) <= 0.0
