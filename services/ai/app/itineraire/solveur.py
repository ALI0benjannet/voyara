"""Solveur de l'itinéraire (étape 7, lot O2) : OR-Tools CP-SAT et glouton de secours.

Les deux classes respectent l'interface `Planificateur` du lot A2 (`agent/planification.py`) :
`planifier(demande, contexte) -> Itineraire`. Elles remplacent `PlanificateurSimule` sans rien changer à
`construction.py` (lot O3), à l'endpoint `POST /api/ai/itineraire` ni à l'agent.

Méthode
-------
1. **Scénarios de transport.** Chaque combinaison vol aller × vol retour du Top-3 (au plus 9) et chaque
   mode de mobilité possible (voiture, transferts) forme un scénario : le vol choisi fixe la fenêtre du
   voyage (atterrissage + marge, décollage − marge). Pour la voiture et les transferts, l'option la moins
   chère est retenue (même effet sur le planning, coût plus faible : elle domine les autres). Une option
   imposée par une modification (`contexte.choix_imposes`) est toujours respectée.
2. **CP-SAT par scénario.** Variables binaires activité × jour × créneau (matin 9 h, après-midi 14 h 30,
   « journée » de 9 h pour les activités longues). Contraintes dures : un créneau au plus par activité,
   chaque activité au plus une fois, durée dans le créneau, `moment_ideal`, `niveau_marche_max`, fenêtre
   du voyage, aucune collision avec la logistique (vols, transferts, prise de voiture), budget total
   (plafond en DT). Objectif : Σ score − α × km − β × (jour le plus chargé − le moins chargé)
   − γ × coût du transport. Limite de temps totale : `limite_s` (2 s par défaut).
3. **Meilleur scénario**, puis itinéraire au contrat O1 avec le budget exact de `budget.calculer_budget`.

Si CP-SAT ne trouve rien à temps ou échoue, `PlanificateurCPSAT` se replie sur `PlanificateurGlouton`
(même entrée, même sortie). Si le budget est impossible même sans activité, le plan sans activité est
renvoyé : `construction.py` applique alors la solution assouplie du lot O1.

Les montants sont en millimes dans le modèle (entiers) ; le budget affiché est toujours recalculé par le
lot O1. Les déplacements sont comptés en aller-retour depuis l'hébergement (ou le centre des activités).
"""

import asyncio
import logging
import time as horloge
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from itertools import product
from typing import Any

from ortools.sat.python import cp_model

from app.agent.planification import ContextePlanification, id_offre, type_de_cle
from app.agent.simulation import distance_km
from app.config import Settings
from app.config import settings as settings_defaut
from app.itineraire.budget import (
    ChoixVoyage,
    calculer_budget,
    cout_activite,
    nb_personnes,
    plafond_budget,
)
from app.itineraire.modeles import MOMENTS, Creneau, Etape, Itineraire, Jour
from app.nlu.schemas import DUREE_PLANNING_MAX, DemandeVoyage

logger = logging.getLogger(__name__)

AVERT_REPLI_GLOUTON = "solveur CP-SAT sans solution dans le temps imparti : planning du glouton de secours"
AVERT_ACTIVITES_LONGUES = "activité(s) de plus de {h} h non planifiée(s) (excursions sur plusieurs jours) : {titres}"

# Créneaux d'activité : (heure de début, heure de fin au plus tard).
DEBUT_MATIN, FIN_MATIN = time(9, 0), time(12, 30)
DEBUT_APRES_MIDI, FIN_APRES_MIDI = time(14, 30), time(19, 30)
HEURE_DEJEUNER, HEURE_DINER = time(12, 30), time(19, 30)
DUREE_REPAS_MIN = 60
DUREE_PRISE_VOITURE_MIN = 30
DUREE_ACTIVITE_DEFAUT_MIN = 120
MICRO = 1_000_000  # unité monétaire du modèle : le millionième de dinar (coûts au km exacts)
POINTS = 1_000_000  # 1 point de score = 1 000 000 dans l'objectif entier


def _minutes(t: time) -> int:
    return t.hour * 60 + t.minute


DUREE_MAX_MATIN = _minutes(FIN_MATIN) - _minutes(DEBUT_MATIN)                  # 210 min
DUREE_MAX_APRES_MIDI = _minutes(FIN_APRES_MIDI) - _minutes(DEBUT_APRES_MIDI)   # 300 min
DUREE_MAX_JOURNEE = _minutes(FIN_APRES_MIDI) - _minutes(DEBUT_MATIN)           # 630 min


@dataclass
class Parametres:
    """Pondérations de l'objectif (en points de score) et limite de temps."""

    alpha_km: float = 0.01            # par km parcouru
    beta_equilibre: float = 0.2       # par activité d'écart entre le jour le plus et le moins chargé
    gamma_transport_dt: float = 0.001  # par DT de transport
    limite_s: float = 2.0


# ====================================================================== scénarios de transport


def _horodatage(valeur: str | None) -> datetime | None:
    return datetime.fromisoformat(valeur).replace(tzinfo=None) if valeur else None  # heure locale


def _prix(offre: dict[str, Any] | None) -> float:
    return float((offre or {}).get("prix_total") or 0.0)


@dataclass
class Scenario:
    """Un choix de transport et tout ce qu'il implique : jours du voyage, fenêtre, logistique."""

    transport: dict[str, dict[str, Any]]
    jours: list[date] = field(default_factory=list)
    plus_tot: datetime | None = None
    plus_tard: datetime | None = None
    logistique: list[tuple[str, str, dict[str, Any], datetime, int]] = field(default_factory=list)

    @property
    def voiture(self) -> dict[str, Any] | None:
        return next((o for c, o in self.transport.items() if type_de_cle(c) == "voiture"), None)

    @property
    def transferts(self) -> list[dict[str, Any]]:
        return [o for c, o in sorted(self.transport.items()) if type_de_cle(c) == "transfert"]

    def cout_transport(self) -> float:
        return sum(_prix(o) for o in self.transport.values())

    def occupe(self, debut: datetime, fin: datetime) -> bool:
        """Vrai si [debut, fin[ chevauche une étape de logistique (vol, transfert, prise de voiture)."""
        return any(debut < h + timedelta(minutes=d) and h < fin for _, _, _, h, d in self.logistique)


def _options(contexte: ContextePlanification, cle: str) -> list[dict[str, Any]]:
    options = [o for o in contexte.options_transport.get(cle, []) if o.get("offre")]
    impose = contexte.choix_imposes.get(cle)
    if impose is not None:
        options = [o for o in options if id_offre(o["offre"]) == impose]
    return options


def scenarios(demande: DemandeVoyage, contexte: ContextePlanification, config: Settings,
              debut_defaut: date) -> list[Scenario]:
    """Tous les scénarios de transport à évaluer (au plus 9 vols × 2 modes)."""
    besoins = demande.besoins_transport
    cles = sorted(contexte.options_transport)
    autorise = {"vol": besoins.vol != "non", "voiture": besoins.voiture != "non", "transfert": besoins.transfert != "non"}

    def par_type(t: str) -> list[str]:
        return [c for c in cles if type_de_cle(c) == t and autorise[t] and _options(contexte, c)]

    cles_vol = par_type("vol")
    allers = [o["offre"] for o in _options(contexte, "vol_aller")] if "vol_aller" in cles_vol else [None]
    retours = [o["offre"] for o in _options(contexte, "vol_retour")] if "vol_retour" in cles_vol else [None]
    autres_vols = {c: min((o["offre"] for o in _options(contexte, c)), key=_prix)
                   for c in cles_vol if c not in ("vol_aller", "vol_retour")}

    # Mobilité : une demande explicite (« oui ») est toujours respectée ; sinon le solveur choisit.
    cles_voiture, cles_transfert = par_type("voiture"), par_type("transfert")
    voiture = {c: min((o["offre"] for o in _options(contexte, c)), key=_prix) for c in cles_voiture}
    transferts = {c: min((o["offre"] for o in _options(contexte, c)), key=_prix) for c in cles_transfert}
    doit_v, doit_t = besoins.voiture == "oui" and voiture, besoins.transfert == "oui" and transferts
    if doit_v or doit_t:
        modes = [(voiture if doit_v else {}) | (transferts if doit_t else {})]
    else:
        modes = [m for m in (voiture, transferts) if m] or [{}]

    sortie = []
    for aller, retour, mobilite in product(allers, retours, modes):
        transport = dict(autres_vols) | dict(mobilite)
        if aller:
            transport["vol_aller"] = aller
        if retour:
            transport["vol_retour"] = retour
        s = _completer(Scenario(transport=transport), demande, config, debut_defaut)
        if s.jours:
            sortie.append(s)
    return sortie


def _completer(s: Scenario, demande: DemandeVoyage, config: Settings, debut_defaut: date) -> Scenario:
    """Jours, fenêtre et logistique d'un scénario (mêmes règles que la simulation du lot A2)."""
    aller, retour = s.transport.get("vol_aller"), s.transport.get("vol_retour")
    arrivee = _horodatage(aller.get("arrivee_le")) if aller else None
    depart_aller = _horodatage(aller.get("depart_le")) if aller else None
    depart = _horodatage(retour.get("depart_le")) if retour else None
    nb_jours = min(demande.duree_jours or ((demande.nb_nuits or 0) + 1) or 3, DUREE_PLANNING_MAX)
    debut = demande.date_debut or debut_defaut
    premier = depart_aller.date() if depart_aller else (arrivee.date() if arrivee else debut)
    dernier = depart.date() if depart else premier + timedelta(days=nb_jours - 1)
    if dernier < premier or (arrivee and depart and depart <= arrivee):
        return s  # vol retour avant l'aller : scénario impossible (aucun jour)
    s.jours = [premier + timedelta(days=i) for i in range(min((dernier - premier).days + 1, DUREE_PLANNING_MAX + 1))]
    marge = timedelta(minutes=config.AGENT_SIMULATION_MARGE_VOL_MIN)

    fin_logistique = None
    if aller and arrivee:
        s.logistique.append(("vol", "catalog.vol", aller, depart_aller, int(aller.get("duree_totale_min") or 0)))
        heure = arrivee + timedelta(minutes=30)
        for t in s.transferts[:1]:
            s.logistique.append(("transfert", "catalog.transfert", t, heure, int(t.get("duree_min") or 0)))
            heure += timedelta(minutes=int(t.get("duree_min") or 0))
        if s.voiture:
            s.logistique.append(("location_voiture", "catalog.voiture", s.voiture, heure, DUREE_PRISE_VOITURE_MIN))
            heure += timedelta(minutes=DUREE_PRISE_VOITURE_MIN)
        fin_logistique = heure
        s.plus_tot = max(arrivee + marge, fin_logistique)
    if retour and depart:
        if s.transferts[1:2]:
            t = s.transferts[1]
            s.logistique.append(("transfert", "catalog.transfert", t, depart - timedelta(minutes=150),
                                 int(t.get("duree_min") or 0)))
        s.logistique.append(("vol", "catalog.vol", retour, depart, int(retour.get("duree_totale_min") or 0)))
        s.plus_tard = depart - marge
    return s


# ====================================================================== placements possibles


@dataclass(frozen=True)
class Placement:
    candidat: int       # index dans la liste des candidats
    jour: int           # index dans scenario.jours
    creneau: str        # matin · apres_midi · journee
    heure: time
    duree: int


def duree(candidat: dict[str, Any]) -> int:
    return int((candidat.get("attributs") or {}).get("duree_min") or DUREE_ACTIVITE_DEFAUT_MIN)


def _dans_fenetre(s: Scenario, jour: date, heure: time, minutes: int) -> bool:
    debut = datetime.combine(jour, heure)
    fin = debut + timedelta(minutes=minutes)
    return ((s.plus_tot is None or debut >= s.plus_tot) and (s.plus_tard is None or fin <= s.plus_tard)
            and not s.occupe(debut, fin))


def placements(s: Scenario, candidats: list[dict[str, Any]]) -> list[Placement]:
    sortie = []
    for i, c in enumerate(candidats):
        d = duree(c)
        moment = (c.get("attributs") or {}).get("moment_ideal")
        options: list[tuple[str, time]] = []
        if d <= DUREE_MAX_MATIN and moment in (None, "indifferent", "matin"):
            options.append(("matin", DEBUT_MATIN))
        if d <= DUREE_MAX_APRES_MIDI and moment in (None, "indifferent", "apres_midi"):
            options.append(("apres_midi", DEBUT_APRES_MIDI))
        if d <= DUREE_MAX_APRES_MIDI and moment == "soir":  # finit à 19 h 30, avant le dîner
            options.append(("apres_midi", time(*divmod(_minutes(FIN_APRES_MIDI) - d, 60))))
        if DUREE_MAX_APRES_MIDI < d <= DUREE_MAX_JOURNEE and moment in (None, "indifferent", "matin"):
            options.append(("journee", DEBUT_MATIN))
        for j, jour in enumerate(s.jours):
            for creneau, heure in options:
                if _dans_fenetre(s, jour, heure, d):
                    sortie.append(Placement(i, j, creneau, heure, d))
    return sortie


def repas_possibles(s: Scenario) -> dict[tuple[int, str], bool]:
    """(jour, midi|soir) → le repas tient dans la fenêtre et ne heurte pas la logistique."""
    return {(j, m): _dans_fenetre(s, jour, h, DUREE_REPAS_MIN)
            for j, jour in enumerate(s.jours) for m, h in (("midi", HEURE_DEJEUNER), ("soir", HEURE_DINER))}


# ====================================================================== coûts et objectif


@dataclass
class Plan:
    scenario: Scenario
    places: list[Placement]
    methode: str
    statut: str = "optimal"
    objectif: float = 0.0


def _point_depart(contexte: ContextePlanification, candidats: list[dict[str, Any]]) -> dict[str, float] | None:
    h = contexte.hebergement or {}
    if h.get("latitude") is not None and h.get("longitude") is not None:
        return {"latitude": h["latitude"], "longitude": h["longitude"]}
    geo = [c for c in candidats if c.get("latitude") is not None and c.get("longitude") is not None]
    if not geo:
        return None
    return {"latitude": sum(c["latitude"] for c in geo) / len(geo), "longitude": sum(c["longitude"] for c in geo) / len(geo)}


def km_aller_retour(base: dict[str, float] | None, candidat: dict[str, Any]) -> float:
    d = distance_km(base, candidat) if base else None
    return 2 * d if d else 0.0


def km10(base: dict[str, float] | None, candidat: dict[str, Any]) -> int:
    """Aller-retour en dixièmes de km, arrondi une seule fois : utilisé par le modèle ET par le budget."""
    return round(km_aller_retour(base, candidat) * 10)


def choix_voyage(demande: DemandeVoyage, contexte: ContextePlanification, plan: Plan,
                 candidats: list[dict[str, Any]], base: dict[str, float] | None) -> ChoixVoyage:
    s = plan.scenario
    repas = repas_possibles(s)
    journees = {p.jour for p in plan.places if p.creneau == "journee"}
    nb_repas = sum(1 for (j, m), ok in repas.items() if ok and not (m == "midi" and j in journees))
    # Même arrondi que le modèle CP-SAT (0,1 km par activité) : budget du modèle = budget affiché.
    km = round(sum(km10(base, candidats[p.candidat]) for p in plan.places) / 10, 1)
    sejour = None
    if contexte.hebergement:
        h = contexte.hebergement
        sejour = {"prix_nuit": h.get("prix") or 0.0, "capacite": (h.get("attributs") or {}).get("capacite")}
    vols = {c: o for c, o in s.transport.items() if type_de_cle(c) == "vol"}
    return ChoixVoyage(vol_aller=vols.pop("vol_aller", None), vol_retour=vols.pop("vol_retour", None),
                       voiture=s.voiture, transferts=s.transferts, sejour=sejour,
                       activites=[{"titre": candidats[p.candidat].get("titre"), "prix": candidats[p.candidat].get("prix") or 0.0}
                                  for p in plan.places],
                       repas=[{}] * nb_repas, km_voiture=km if s.voiture else 0.0, km_taxi=0.0 if s.voiture else km)


def cout_transport(s: Scenario, km_10: int, config: Settings) -> float:
    """Coût réel du transport : vols, transferts, voiture ET carburant (selon les km parcourus)."""
    carburant = 0.0
    if s.voiture:
        carburant = km_10 / 10 * config.ITINERAIRE_VOITURE_CONSO_L_100KM / 100 * config.ITINERAIRE_CARBURANT_PRIX_LITRE_DT
    return s.cout_transport() + carburant


def objectif(plan: Plan, candidats: list[dict[str, Any]], base: dict[str, float] | None, p: Parametres,
             config: Settings = settings_defaut) -> float:
    """Même fonction que le modèle CP-SAT, calculée sur un plan (comparaison équitable des méthodes)."""
    s = plan.scenario
    total = sum(float(candidats[pl.candidat].get("score") or 0.0) for pl in plan.places)
    km_10 = sum(km10(base, candidats[pl.candidat]) for pl in plan.places)
    charge = [sum(1 for pl in plan.places if pl.jour == j) for j in range(len(s.jours))]
    return round(total - p.alpha_km * km_10 / 10 - p.beta_equilibre * (max(charge) - min(charge))
                 - p.gamma_transport_dt * cout_transport(s, km_10, config), 4)


def _respecte(demande, contexte, plan, candidats, base, config) -> bool:
    plafond, _ = plafond_budget(demande)
    if plafond is None:
        return True
    budget, _ = calculer_budget(demande, choix_voyage(demande, contexte, plan, candidats, base), config)
    return budget.montant_soumis_au_budget <= plafond + 0.005


# ====================================================================== CP-SAT d'un scénario


def _cpsat(s: Scenario, demande: DemandeVoyage, contexte: ContextePlanification, candidats: list[dict[str, Any]],
           base: dict[str, float] | None, p: Parametres, config: Settings, limite_s: float,
           gratuites_seulement: bool = False) -> Plan | None:
    """`gratuites_seulement` : budget prouvé impossible — on ne place plus que les activités gratuites,
    sans contrainte de budget (même règle que le levier « moins d'activités payantes » du lot O1)."""
    m = cp_model.CpModel()
    adultes, enfants, _ = nb_personnes(demande)
    places = placements(s, candidats)
    if gratuites_seulement:
        places = [pl for pl in places if cout_activite(candidats[pl.candidat], adultes, enfants) == 0]
    x = [m.new_bool_var(f"x{k}") for k in range(len(places))]
    personnes = adultes + enfants
    n = len(s.jours)

    for i in range(len(candidats)):
        m.add_at_most_one(x[k] for k, pl in enumerate(places) if pl.candidat == i)
    journee = [m.new_bool_var(f"journee{j}") for j in range(n)]
    for j in range(n):
        du_jour = [(pl, xv) for pl, xv in zip(places, x) if pl.jour == j]
        jour_long = [xv for pl, xv in du_jour if pl.creneau == "journee"]
        m.add(sum(xv for pl, xv in du_jour if pl.creneau == "matin") + sum(jour_long) <= 1)
        m.add(sum(xv for pl, xv in du_jour if pl.creneau == "apres_midi") + sum(jour_long) <= 1)
        m.add(journee[j] == sum(jour_long))

    # Budget (millimes) : transport + hébergement + repas + activités + déplacements.
    km10s = [km10(base, candidats[pl.candidat]) for pl in places]
    km_total = sum(d * xv for d, xv in zip(km10s, x))
    repas = repas_possibles(s)
    forfait = round(config.ITINERAIRE_REPAS_FORFAIT_DT * personnes * MICRO)
    nb_repas = sum(1 for ok in repas.values() if ok) - sum(journee[j] for j in range(n) if repas[(j, "midi")])
    cout_activites = sum(round(cout_activite(candidats[pl.candidat], adultes, enfants) * MICRO) * xv
                         for pl, xv in zip(places, x))
    if s.voiture:
        par_km10 = config.ITINERAIRE_VOITURE_CONSO_L_100KM / 100 * config.ITINERAIRE_CARBURANT_PRIX_LITRE_DT * MICRO / 10
        cout_km_transport, cout_km_place = round(par_km10) * km_total, 0
    else:
        taxis = max(-(-personnes // config.ITINERAIRE_TAXI_PLACES), 1)
        par_km10 = config.ITINERAIRE_TAXI_DT_PAR_KM * taxis * MICRO / 10
        cout_km_transport, cout_km_place = 0, round(par_km10) * km_total
    plafond, _ = plafond_budget(demande)
    if plafond is not None and not gratuites_seulement:
        vide = Plan(s, [], "cp-sat")
        fixe, _ = calculer_budget(demande, choix_voyage(demande, contexte, vide, candidats, base), config)
        # Budget à vide, sans les repas (comptés par le modèle selon les « journées ») :
        base_mm = round(fixe.montant_soumis_au_budget * MICRO) - forfait * sum(1 for ok in repas.values() if ok)
        variable = cout_activites + cout_km_place + forfait * nb_repas
        if demande.budget_inclut_transport:
            variable = variable + cout_km_transport
        m.add(base_mm + variable <= round((plafond - 0.03) * MICRO))

    charge = [sum(xv for pl, xv in zip(places, x) if pl.jour == j) for j in range(n)]
    plus, moins = m.new_int_var(0, 2, "plus"), m.new_int_var(0, 2, "moins")
    for c in charge:
        m.add(plus >= c)
        m.add(moins <= c)
    gain = sum(round(float(candidats[pl.candidat].get("score") or 0.0) * POINTS) * xv for pl, xv in zip(places, x))
    # Transport : vols, voiture et transferts sont fixés par le scénario ; seul le carburant varie (km).
    carburant_km10 = (config.ITINERAIRE_VOITURE_CONSO_L_100KM / 100 * config.ITINERAIRE_CARBURANT_PRIX_LITRE_DT / 10
                      if s.voiture else 0.0)
    m.maximize(gain - round((p.alpha_km / 10 + p.gamma_transport_dt * carburant_km10) * POINTS) * km_total
               - round(p.beta_equilibre * POINTS) * (plus - moins))

    solveur = cp_model.CpSolver()
    solveur.parameters.max_time_in_seconds = max(limite_s, 0.05)
    solveur.parameters.num_search_workers = 1  # déterministe et léger sur un petit poste
    solveur.parameters.random_seed = 42
    statut = solveur.solve(m)
    if statut == cp_model.INFEASIBLE and not gratuites_seulement:
        # Prouvé impossible (budget trop faible même sans activité) : ce n'est pas un échec du solveur.
        # On garde les activités gratuites ; construction.py signalera le dépassement.
        return _cpsat(s, demande, contexte, candidats, base, p, config, limite_s, gratuites_seulement=True)
    if statut not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return None  # rien trouvé à temps : le glouton prend le relais
    plan = Plan(s, [pl for pl, xv in zip(places, x) if solveur.value(xv)], "cp-sat",
                "budget_insuffisant" if gratuites_seulement else
                "optimal" if statut == cp_model.OPTIMAL else "faisable")
    plan.objectif = objectif(plan, candidats, base, p, config)
    return plan


# ====================================================================== glouton d'un scénario


def _glouton(s: Scenario, demande, contexte, candidats, base, p: Parametres, config: Settings) -> Plan:
    plan = Plan(s, [], "glouton", "heuristique")
    pris: set[tuple[int, str]] = set()
    possibles = placements(s, candidats)
    if not _respecte(demande, contexte, plan, candidats, base, config):
        # Budget impossible même sans activité : seules les activités gratuites (même règle que le CP-SAT).
        adultes, enfants, _ = nb_personnes(demande)
        possibles = [pl for pl in possibles if cout_activite(candidats[pl.candidat], adultes, enfants) == 0]
        plan.statut = "budget_insuffisant"
    for i in sorted(range(len(candidats)), key=lambda i: (-(candidats[i].get("score") or 0.0), candidats[i].get("prix") or 0)):
        charge = {j: sum(1 for pl in plan.places if pl.jour == j) for j in range(len(s.jours))}
        for pl in sorted((pl for pl in possibles if pl.candidat == i), key=lambda pl: (charge[pl.jour], pl.jour, pl.heure)):
            cles = {(pl.jour, "matin"), (pl.jour, "apres_midi")} if pl.creneau == "journee" else {(pl.jour, pl.creneau)}
            if cles & pris:
                continue
            essai = Plan(s, plan.places + [pl], "glouton")
            if plan.statut != "budget_insuffisant" and not _respecte(demande, contexte, essai, candidats, base, config):
                continue
            plan.places.append(pl)
            pris |= cles
            break
    plan.objectif = objectif(plan, candidats, base, p, config)
    return plan


# ====================================================================== itinéraire


def construire(demande: DemandeVoyage, contexte: ContextePlanification, plan: Plan, candidats: list[dict[str, Any]],
               base: dict[str, float] | None, config: Settings, avertissements: list[str]) -> Itineraire:
    s = plan.scenario
    adultes, enfants, _ = nb_personnes(demande)
    par_jour: dict[date, list[Etape]] = {j: [] for j in s.jours}
    for type_, source, offre, heure, d in s.logistique:
        jour = heure.date() if heure.date() in par_jour else s.jours[0]
        par_jour[jour].append(Etape(type=type_, source=source, source_id=id_offre(offre), heure_debut=heure.time(),
                                    duree_min=d, cout_estime_dt=_prix(offre)))
    journees = {p.jour for p in plan.places if p.creneau == "journee"}
    cout_repas = round(config.ITINERAIRE_REPAS_FORFAIT_DT * (adultes + enfants), 2)
    for (j, m), ok in repas_possibles(s).items():
        if ok and not (m == "midi" and j in journees):
            par_jour[s.jours[j]].append(Etape(type="repas", source="forfait", source_id=None,
                                             heure_debut=HEURE_DEJEUNER if m == "midi" else HEURE_DINER,
                                             duree_min=DUREE_REPAS_MIN, cout_estime_dt=cout_repas))
    for pl in plan.places:
        c = candidats[pl.candidat]
        raisons = list((c.get("raisons") or {}).get("fr", []))[:2] + [f"placé par le solveur ({plan.methode})"]
        par_jour[s.jours[pl.jour]].append(Etape(
            type="activite", source="catalog.activite", source_id=c["source_id"], heure_debut=pl.heure,
            duree_min=pl.duree, cout_estime_dt=round(cout_activite(c, adultes, enfants), 2), raisons=raisons))

    # Distances entre activités successives (comme la simulation : vérifiées par les tests de propriétés).
    precedent = None
    par_id = {c["source_id"]: c for c in candidats}
    jours = []
    for jour in s.jours:
        etapes = sorted(par_jour[jour], key=lambda e: e.heure_debut)
        for e in etapes:
            if e.type == "activite":
                c = par_id[e.source_id]
                e.distance_depuis_precedent_km = distance_km(precedent, c) if precedent else None
                precedent = c
        par_moment: dict[str, list[Etape]] = {}
        for e in etapes:
            moment = "matin" if e.heure_debut < time(12, 0) else "midi" if e.heure_debut < time(14, 0) \
                else "apres_midi" if e.heure_debut < time(18, 0) else "soir"
            par_moment.setdefault(moment, []).append(e)
        jours.append(Jour(date=jour, creneaux=[Creneau(moment=m, etapes=par_moment[m]) for m in MOMENTS if m in par_moment]))

    budget, avert_budget = calculer_budget(demande, choix_voyage(demande, contexte, plan, candidats, base), config)
    return Itineraire(demande=demande, jours=jours, transport=dict(s.transport), budget=budget,
                      score_global=round(sum(float(candidats[p.candidat].get("score") or 0.0) for p in plan.places), 4),
                      avertissements=list(dict.fromkeys(avertissements + avert_budget)))


# ====================================================================== planificateurs


class _Base:
    methode = "?"
    # Le budget est une contrainte du planificateur lui-même : construction.py n'a pas à retirer
    # d'activités après coup (à la différence de PlanificateurSimule).
    respecte_budget = True

    def __init__(self, date_reference: date | None = None, config: Settings = settings_defaut,
                 parametres: Parametres | None = None):
        self.date_reference = date_reference
        self.config = config
        self.parametres = parametres or Parametres()
        # Dernière résolution (comparaison, journaux) : méthode, statut, objectif, temps, scénarios.
        self.derniere_resolution: dict[str, Any] = {}

    def _preparer(self, demande, contexte):
        maximum = demande.contraintes.niveau_marche_max
        longues = [c for c in contexte.candidats_placables() if duree(c) > DUREE_MAX_JOURNEE]
        candidats = [c for c in contexte.candidats_placables()
                     if duree(c) <= DUREE_MAX_JOURNEE
                     and (maximum is None or (c.get("attributs") or {}).get("niveau_marche") is None
                          or c["attributs"]["niveau_marche"] <= maximum)]
        avertissements = []
        if longues:
            avertissements.append(AVERT_ACTIVITES_LONGUES.format(h=DUREE_MAX_JOURNEE // 60,
                                                                 titres=", ".join(str(c.get("titre")) for c in longues[:3])))
        return candidats, _point_depart(contexte, candidats), avertissements

    def _choisir(self, plans: list[Plan], demande, contexte, candidats, base) -> Plan:
        faisables = [pl for pl in plans if _respecte(demande, contexte, pl, candidats, base, self.config)]
        if faisables:
            return max(faisables, key=lambda pl: (pl.objectif, -pl.scenario.cout_transport()))
        # Budget impossible partout : on ne garde que les activités gratuites (levier « moins d'activités
        # payantes » du lot O1), dans le scénario le moins cher ; construction.py signale le dépassement.
        adultes, enfants, _ = nb_personnes(demande)
        gratuits = [Plan(pl.scenario, [p for p in pl.places if cout_activite(candidats[p.candidat], adultes, enfants) == 0],
                         pl.methode, "budget_insuffisant") for pl in plans]
        for pl in gratuits:
            pl.objectif = objectif(pl, candidats, base, self.parametres, self.config)

        def cout(pl: Plan) -> float:
            return calculer_budget(demande, choix_voyage(demande, contexte, pl, candidats, base),
                                   self.config)[0].montant_soumis_au_budget
        return min(gratuits, key=lambda pl: (round(cout(pl), 2), -pl.objectif))

    async def planifier(self, demande: DemandeVoyage, contexte: ContextePlanification) -> Itineraire:
        return await asyncio.to_thread(self.planifier_sync, demande, contexte)


class PlanificateurGlouton(_Base):
    """Glouton : activités par score décroissant, chacune au jour le moins chargé compatible."""

    methode = "glouton"

    def planifier_sync(self, demande: DemandeVoyage, contexte: ContextePlanification) -> Itineraire:
        debut = horloge.perf_counter()
        candidats, base, avertissements = self._preparer(demande, contexte)
        liste = scenarios(demande, contexte, self.config, self.date_reference or date.today())
        plans = [_glouton(s, demande, contexte, candidats, base, self.parametres, self.config) for s in liste]
        plan = self._choisir(plans, demande, contexte, candidats, base)
        self.derniere_resolution = {"methode": "glouton", "statut": plan.statut, "objectif": plan.objectif,
                                    "temps_ms": round((horloge.perf_counter() - debut) * 1000), "scenarios": len(liste)}
        return construire(demande, contexte, plan, candidats, base, self.config, avertissements)


class PlanificateurCPSAT(_Base):
    """Solveur OR-Tools CP-SAT ; repli automatique sur le glouton s'il ne trouve rien à temps."""

    methode = "cp-sat"

    def planifier_sync(self, demande: DemandeVoyage, contexte: ContextePlanification) -> Itineraire:
        debut = horloge.perf_counter()
        candidats, base, avertissements = self._preparer(demande, contexte)
        liste = scenarios(demande, contexte, self.config, self.date_reference or date.today())
        plans, statuts = [], set()
        try:
            for k, s in enumerate(liste):
                restant = self.parametres.limite_s - (horloge.perf_counter() - debut)
                if restant <= 0:
                    break
                plan = _cpsat(s, demande, contexte, candidats, base, self.parametres, self.config,
                              restant / (len(liste) - k))
                if plan is not None:
                    plans.append(plan)
                    statuts.add(plan.statut)
        except Exception:
            logger.exception("CP-SAT en échec : glouton de secours")
            plans = []
        if not plans:
            glouton = PlanificateurGlouton(self.date_reference, self.config, self.parametres)
            itineraire = glouton.planifier_sync(demande, contexte)
            itineraire.avertissements = [AVERT_REPLI_GLOUTON, *itineraire.avertissements]
            self.derniere_resolution = glouton.derniere_resolution | {"repli": True}
            return itineraire
        plan = self._choisir(plans, demande, contexte, candidats, base)
        self.derniere_resolution = {
            "methode": "cp-sat", "statut": plan.statut if plan.statut == "budget_insuffisant"
            else ("optimal" if statuts == {"optimal"} else "faisable"),
            "objectif": plan.objectif, "temps_ms": round((horloge.perf_counter() - debut) * 1000),
            "scenarios": len(liste)}
        return construire(demande, contexte, plan, candidats, base, self.config, avertissements)
