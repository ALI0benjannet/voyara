"""Critères du score explicable (module 3) : fonctions pures, une par critère.

Chaque critère renvoie une `Composante` : `valeur` dans [0, 1], ou `None` quand il ne s'applique pas
(aucune donnée : pas de préférence, pas de budget, pas d'avis...). Un critère non applicable est
retiré de la moyenne pondérée, il ne pénalise personne. `faits` garde les données utilisées (prix,
distance, niveau...), reprises par les raisons et par l'agent (étape 8) pour justifier un choix.

L'applicabilité se décide pour la DEMANDE (tous les candidats sont notés sur le même critère) ; un
candidat à qui manque l'attribut (tag absent) reçoit `None` sur ce critère seulement.
"""

from dataclasses import dataclass, field
from typing import Any

from app.nlu.schemas import DemandeVoyage


@dataclass
class Composante:
    valeur: float | None
    faits: dict[str, Any] = field(default_factory=dict)


NA = Composante(None)

# type_voyage (module 1) → valeurs de `public` du catalogue (pas de « amis » dans le catalogue).
PUBLIC_PAR_TYPE = {"famille": {"famille"}, "couple": {"couple"}, "solo": {"solo"}, "amis": {"groupe"},
                   "groupe": {"groupe"}}
# contraintes.horaires (module 1) → moment idéal du catalogue.
MOMENT_PAR_HORAIRE = {"matin": "matin", "lever du soleil": "matin", "sunrise": "matin", "soir": "soir",
                      "coucher du soleil": "soir", "sunset": "soir", "nuit": "soir"}


def _borner(x: float) -> float:
    return max(0.0, min(1.0, x))


def avec_enfants(demande: DemandeVoyage) -> bool:
    return bool(demande.nb_enfants) or (demande.type_voyage == "famille" and demande.nb_enfants is None)


# --- Activités ---------------------------------------------------------------------------------

def pertinence(rrf: float | None, rang: int, rrf_max: float | None) -> Composante:
    """RRF normalisé par le meilleur candidat ; en repli (BM25 ou vecteur seul), le rang en RRF."""
    score = rrf if rrf is not None else 1.0 / (60 + rang)
    maximum = rrf_max if rrf_max else 1.0 / 61
    return Composante(_borner(score / maximum), {"rrf": round(score, 6), "rang_recherche": rang})


def themes(themes_activite: list[str], preferences: list[str]) -> Composante:
    if not preferences:
        return NA
    if not themes_activite:
        return Composante(None, {"themes": []})
    communs = [t for t in preferences if t in themes_activite]
    return Composante(_borner(len(communs) / min(len(preferences), 2)), {"themes_communs": communs})


def public(public_activite: list[str], demande: DemandeVoyage) -> Composante:
    if demande.type_voyage is None:
        return NA
    if not public_activite:
        return Composante(None)
    cibles = set(PUBLIC_PAR_TYPE[demande.type_voyage])
    if demande.type_voyage == "famille" and demande.nb_enfants:
        cibles.add("enfants")
    adapte = bool(cibles & set(public_activite))
    return Composante(1.0 if adapte else 0.0, {"type_voyage": demande.type_voyage, "public": public_activite,
                                               "adapte": adapte})


def marche(niveau: int | None, demande: DemandeVoyage, penalite: float) -> tuple[Composante, bool]:
    """(composante, exclure). Les tags ne sont pas validés (0/117) : un niveau au-dessus du maximum
    demandé est fortement pénalisé (et signalé), mais exclu seulement si la mobilité est réduite et
    l'activité de niveau 3 (décision du 30/11/2026)."""
    c = demande.contraintes
    if c.mobilite_reduite and niveau == 3:
        return Composante(0.0, {"niveau": 3, "max": c.niveau_marche_max, "depasse": True}), True
    if c.niveau_marche_max is not None:
        if niveau is None:
            return Composante(None), False
        depasse = niveau > c.niveau_marche_max
        return Composante(penalite if depasse else 1.0,
                          {"niveau": niveau, "max": c.niveau_marche_max, "depasse": depasse}), False
    if avec_enfants(demande):
        if niveau is None:
            return Composante(None), False
        return Composante(0.5 if niveau == 3 else 1.0, {"niveau": niveau, "max": None, "depasse": niveau == 3}), False
    return NA, False


def prix(prix_unitaire: float | None, cible: float | None) -> Composante:
    """1 si le prix tient dans la cible, sinon cible / prix (jamais de falaise à 0 : un budget serré
    garde un classement du moins cher au plus cher)."""
    if cible is None:
        return NA
    if prix_unitaire is None:
        return Composante(None)
    valeur = 1.0 if prix_unitaire <= cible or prix_unitaire <= 0 else cible / prix_unitaire
    return Composante(_borner(valeur), {"prix": prix_unitaire, "cible": round(cible, 2),
                                        "ecart": round(prix_unitaire - cible, 2)})


def distance(distance_km: float | None, echelle_km: float, reference: str | None) -> Composante:
    if reference is None:
        return NA
    if distance_km is None:
        return Composante(None)
    return Composante(_borner(1.0 / (1.0 + distance_km / echelle_km)),
                      {"distance_km": round(distance_km, 1), "reference": reference})


def moment(moment_ideal: str | None, demande: DemandeVoyage) -> Composante:
    voulu = MOMENT_PAR_HORAIRE.get((demande.contraintes.horaires or "").lower())
    if voulu is not None:
        if moment_ideal is None:
            return Composante(None)
        if moment_ideal == voulu:
            return Composante(1.0, {"moment": moment_ideal, "voulu": voulu, "accord": True})
        valeur = 0.7 if moment_ideal == "indifferent" else 0.2
        return Composante(valeur, {"moment": moment_ideal, "voulu": voulu, "accord": False})
    if avec_enfants(demande):
        if moment_ideal is None:
            return Composante(None)
        return Composante(0.6 if moment_ideal == "soir" else 1.0,
                          {"moment": moment_ideal, "voulu": None, "accord": moment_ideal != "soir"})
    return NA


@dataclass(frozen=True)
class ResumeMeteo:
    ville: str
    nb_jours: int
    jours_pluie: int
    temp_max_moyenne: float | None
    perime: bool = False

    @property
    def part_pluie(self) -> float:
        return self.jours_pluie / self.nb_jours if self.nb_jours else 0.0


def meteo(interieur: bool | None, themes_activite: list[str], resume: ResumeMeteo | None,
          plage_temp_min: float) -> Composante:
    if resume is None:
        return NA
    if interieur is None:
        return Composante(None)
    p = resume.part_pluie
    valeur = 0.6 + 0.4 * p if interieur else 1.0 - 0.8 * p
    froid = (not interieur and resume.temp_max_moyenne is not None and resume.temp_max_moyenne < plage_temp_min
             and bool({"plage", "nautique"} & set(themes_activite)))
    if froid:
        valeur *= 0.6
    return Composante(_borner(valeur), {"interieur": interieur, "jours_pluie": resume.jours_pluie,
                                        "nb_jours": resume.nb_jours, "temp_max": resume.temp_max_moyenne,
                                        "froid_pour_la_plage": froid})


def note(stats: dict[str, Any] | None, m: float, moyenne_globale: float) -> Composante:
    """Lissage bayésien (v·R + m·C) / (v + m), ramené dans [0, 1] par (x − 1) / 4. `stats` absent
    (activité sans avis) → C seul. L'appelant rend le critère non applicable s'il n'existe aucun avis."""
    v = (stats or {}).get("nb_avis", 0)
    r = (stats or {}).get("moyenne", moyenne_globale)
    lisse = (v * r + m * moyenne_globale) / (v + m) if (v + m) else moyenne_globale
    return Composante(_borner((lisse - 1) / 4), {"moyenne": round(r, 2) if v else None, "nb_avis": v,
                                                  "note_lissee": round(lisse, 2)})


# --- Hébergements -------------------------------------------------------------------------------

def exclusion_hebergement(attributs: dict[str, Any], demande: DemandeVoyage, nb_personnes: int) -> str | None:
    """Faits du catalogue : capacité insuffisante, « adultes uniquement » avec des enfants."""
    capacite = attributs.get("capacite")
    if capacite is not None and capacite < nb_personnes:
        return "capacite"
    equipements = [e.lower() for e in attributs.get("equipements") or []]
    if demande.nb_enfants and any("adultes uniquement" in e for e in equipements):
        return "adultes_uniquement"
    return None


EQUIPEMENTS_PROFIL = {
    "famille": ("club enfants", "chambres familiales", "chambre familiale", "piscine", "plage"),
    "couple": ("spa", "vue mer", "terrasse", "adultes uniquement", "thalasso", "restaurant gastronomique"),
    "solo": ("petit-déjeuner", "wifi", "terrasse commune", "vélos"),
    "amis": ("cuisine équipée", "piscine", "balcon", "terrasse"),
    "groupe": ("cuisine équipée", "parking", "piscine"),
}


def profil(equipements: list[str], demande: DemandeVoyage) -> Composante:
    if demande.type_voyage is None:
        return NA
    voulus = EQUIPEMENTS_PROFIL[demande.type_voyage]
    presents = [e for e in equipements if any(v in e.lower() for v in voulus)]
    valeur = _borner(len(presents) / 2)
    if demande.type_voyage == "famille" and any("adultes uniquement" in e.lower() for e in equipements):
        valeur = 0.0
    return Composante(valeur, {"equipements_adaptes": presents, "type_voyage": demande.type_voyage})


def etoiles(nb: int | None) -> Composante:
    if not nb:
        return Composante(None)
    return Composante(_borner(nb / 5), {"etoiles": nb})


# --- Agrégation ---------------------------------------------------------------------------------

def agreger(composantes: dict[str, Composante], poids: dict[str, float]) -> tuple[float, dict[str, dict]]:
    """Moyenne pondérée sur les critères applicables (poids > 0 et valeur connue) : (score, détail).
    Le détail donne, par critère, valeur, poids normalisé et contribution au score."""
    actifs = {k: c for k, c in composantes.items() if c.valeur is not None and poids.get(k, 0) > 0}
    somme = sum(poids[k] for k in actifs)
    detail: dict[str, dict] = {}
    score = 0.0
    for nom, c in composantes.items():
        if nom in actifs and somme > 0:
            w = poids[nom] / somme
            score += w * c.valeur
            detail[nom] = {"valeur": round(c.valeur, 3), "poids": round(w, 3),
                           "contribution": round(w * c.valeur, 3), "faits": c.faits}
        else:
            detail[nom] = {"valeur": None, "poids": 0.0, "contribution": 0.0, "faits": c.faits}
    return round(score, 4), detail
