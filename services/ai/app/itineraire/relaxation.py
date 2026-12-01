"""Solution assouplie quand le budget est trop faible (étape 7, lot O1).

Au lieu d'une erreur, on applique des leviers dans un ordre fixe et on s'arrête dès que le budget
est respecté :

1. vol moins cher à la même date ;
2. vol à date ± 1 jour ;
3. transferts + taxi au lieu de la voiture (jamais si le voyageur a demandé une voiture) ;
4. moins d'activités payantes : d'abord celles sans `score` (des plus chères aux moins chères,
   tant que l'étape 6 et le solveur ne fournissent pas de score), puis celles au plus faible
   `score / coût`. Les activités gratuites restent.

Chaque levier appliqué produit un avertissement chiffré. Si rien ne suffit, la meilleure solution
trouvée est renvoyée avec un avertissement qui donne le dépassement restant : jamais d'exception.
Les leviers de transport (1 à 3) ne servent à rien si le budget n'inclut pas le transport : ils
ne sont alors pas appliqués.
"""

from dataclasses import dataclass, field, replace

from app.config import Settings, settings as settings_defaut
from app.itineraire.budget import (ChoixVoyage, Offre, calculer_budget, cout_activite, depassement,
                                   nb_personnes, plafond_budget)
from app.itineraire.modeles import Budget
from app.nlu.schemas import DemandeVoyage


@dataclass
class OptionsAssouplissement:
    """Alternatives disponibles (Top-3 de l'étape 6, ou candidats simulés en attendant).

    - `vols_aller`, `vols_retour` : options de `/internal/flights/search` avec `ecart_jours`
      (0 = date demandée) et `prix_total` ;
    - `transferts_sans_voiture` : transferts aéroport ↔ hébergement qui remplacent la voiture ;
    - `km_taxi_sans_voiture` : kilomètres en taxi sur place sans voiture ;
    - `mode_sans_voiture_possible` : faux si aucune alternative à la voiture n'a été trouvée.
    """

    vols_aller: list[Offre] = field(default_factory=list)
    vols_retour: list[Offre] = field(default_factory=list)
    transferts_sans_voiture: list[Offre] = field(default_factory=list)
    km_taxi_sans_voiture: float = 0.0
    mode_sans_voiture_possible: bool = True


@dataclass
class SolutionAssouplie:
    choix: ChoixVoyage
    budget: Budget
    respecte: bool
    leviers: list[str] = field(default_factory=list)  # leviers appliqués, dans l'ordre
    avertissements: list[str] = field(default_factory=list)


def _dt(montant: float) -> str:
    """Montant au format français : 1 234,50 DT."""
    return f"{montant:,.2f}".replace(",", " ").replace(".", ",") + " DT"


def _ecart(vol: Offre) -> int:
    return abs(int(vol.get("ecart_jours") or 0))


def _prix(vol: Offre | None) -> float:
    return float(vol["prix_total"]) if vol else 0.0


def _vol_moins_cher(actuel: Offre | None, options: list[Offre], ecart: int) -> Offre | None:
    """Option la moins chère à l'écart de date voulu, si elle coûte moins que le vol actuel."""
    if actuel is None:
        return None
    candidats = [o for o in options if _ecart(o) == ecart and _prix(o) < _prix(actuel)]
    return min(candidats, key=_prix) if candidats else None


def _ordre_retrait(activites: list[Offre], adultes: int, enfants: int) -> list[int]:
    """Indices des activités payantes, dans l'ordre où on les retire."""
    payantes = [(i, a, cout_activite(a, adultes, enfants)) for i, a in enumerate(activites)]
    payantes = [(i, a, c) for i, a, c in payantes if c > 0]
    sans_score = sorted((p for p in payantes if p[1].get("score") is None), key=lambda p: -p[2])
    avec_score = sorted((p for p in payantes if p[1].get("score") is not None),
                        key=lambda p: float(p[1]["score"]) / p[2])
    return [i for i, _, _ in sans_score + avec_score]


def assouplir(demande: DemandeVoyage, choix: ChoixVoyage,
              options: OptionsAssouplissement | None = None,
              config: Settings = settings_defaut) -> SolutionAssouplie:
    options = options or OptionsAssouplissement()
    plafond, avertissements = plafond_budget(demande)
    budget, avert_budget = calculer_budget(demande, choix, config)
    leviers: list[str] = []

    def finir() -> SolutionAssouplie:
        reste = depassement(budget, demande)
        sortie = avertissements + [a for a in avert_budget if a not in avertissements]
        if reste > 0:
            sortie.append(f"budget insuffisant même assoupli : {_dt(reste)} au-dessus du budget de "
                          f"{_dt(plafond or 0.0)}")
        return SolutionAssouplie(choix=choix, budget=budget, respecte=reste <= 0, leviers=leviers,
                                 avertissements=sortie)

    def essayer(nouveau: ChoixVoyage, levier: str, message: str) -> bool:
        """Retient `nouveau` s'il coûte moins cher ; renvoie True si le budget est alors respecté."""
        nonlocal choix, budget, avert_budget
        nouveau_budget, nouveaux_avert = calculer_budget(demande, nouveau, config)
        gain = budget.montant_soumis_au_budget - nouveau_budget.montant_soumis_au_budget
        if gain <= 0:
            return False
        choix, budget, avert_budget = nouveau, nouveau_budget, nouveaux_avert
        if levier not in leviers:
            leviers.append(levier)
        avertissements.append(f"Budget de {_dt(plafond or 0.0)} dépassé : {message} (−{_dt(gain)}).")
        return depassement(budget, demande) <= 0

    if depassement(budget, demande) <= 0:
        return finir()

    if demande.budget_inclut_transport:
        # Levier 1 puis 2 : vol moins cher à la même date, puis à ± 1 jour.
        for ecart, levier, libelle in ((0, "vol_moins_cher", "option moins chère à la même date"),
                                       (1, "vol_date_decalee", "option moins chère à ± 1 jour")):
            aller = _vol_moins_cher(choix.vol_aller, options.vols_aller, ecart)
            retour = _vol_moins_cher(choix.vol_retour, options.vols_retour, ecart)
            if aller or retour:
                quoi = " et ".join(n for n, v in (("vol aller", aller), ("vol retour", retour)) if v)
                nouveau = replace(choix, vol_aller=aller or choix.vol_aller,
                                  vol_retour=retour or choix.vol_retour)
                if essayer(nouveau, levier, f"{quoi} remplacé(s) par une {libelle}"):
                    return finir()

        # Levier 3 : transferts + taxi au lieu de la voiture, sauf voiture demandée explicitement.
        if (choix.voiture is not None and options.mode_sans_voiture_possible
                and demande.besoins_transport.voiture != "oui"):
            nouveau = replace(choix, voiture=None, km_voiture=0.0,
                              transferts=list(options.transferts_sans_voiture),
                              km_taxi=options.km_taxi_sans_voiture)
            if essayer(nouveau, "transferts_au_lieu_voiture",
                       "transferts et taxi au lieu de la voiture de location"):
                return finir()

    # Levier 4 : retirer des activités payantes, une à une, jusqu'à respecter le budget.
    adultes, enfants, _ = nb_personnes(demande)
    initiales = list(choix.activites)
    restantes = list(initiales)
    for indice in _ordre_retrait(initiales, adultes, enfants):
        activite = initiales[indice]
        restantes = [a for a in restantes if a is not activite]
        nom = activite.get("titre") or activite.get("nom") or f"activité {activite.get('id', indice)}"
        if essayer(replace(choix, activites=list(restantes)), "moins_activites_payantes",
                   f"« {nom} » retirée du programme"):
            return finir()

    return finir()
