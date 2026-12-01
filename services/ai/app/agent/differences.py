"""Différence entre deux versions d'itinéraire (étape 8, lot A2).

Calcul pur sur le contrat O1. Le résultat est exactement la différence entre les deux versions :
appliquer `retirees` puis `ajoutees` au multiensemble des étapes de la version A donne celui de la
version B, et chaque `deplacee` / `modifiee` relie une étape de A à la même étape dans B.

Identité d'une étape : `(type, source, source_id)`. Les repas au forfait n'ont pas de `source_id` :
plusieurs étapes peuvent avoir la même identité ; elles sont appariées dans l'ordre chronologique.
"""

from collections import defaultdict
from datetime import date, time
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.agent.planification import id_offre, nom_offre
from app.itineraire.modeles import MOMENTS, POSTES_BUDGET, Etape, Itineraire
from app.nlu.schemas import DemandeVoyage

# Écart en dessous duquel deux montants sont égaux (arrondis au centime du budget O1).
_EPSILON_DT = 0.005


class Position(BaseModel):
    date: date
    moment: str
    heure_debut: time
    duree_min: int
    cout_estime_dt: float
    distance_depuis_precedent_km: float | None = None


class ChangementEtape(BaseModel):
    nature: Literal["ajoutee", "retiree", "deplacee", "modifiee"]
    type: str
    source: str
    source_id: int | None
    avant: Position | None = None
    apres: Position | None = None


class ChangementTransport(BaseModel):
    cle: str  # vol_aller, vol_retour, voiture, transfert_arrivee…
    avant: dict[str, Any] | None = None  # offre retenue (résumé), None si absente
    apres: dict[str, Any] | None = None


class ChangementBudget(BaseModel):
    poste: str  # l'un des 7 postes, ou « total »
    avant: float
    apres: float
    ecart: float


class ChangementDemande(BaseModel):
    champ: str  # chemin pointé, ex. « contraintes.niveau_marche_max »
    avant: Any = None
    apres: Any = None


class Changements(BaseModel):
    etapes: list[ChangementEtape] = Field(default_factory=list)
    transport: list[ChangementTransport] = Field(default_factory=list)
    budget: list[ChangementBudget] = Field(default_factory=list)
    demande: list[ChangementDemande] = Field(default_factory=list)

    @property
    def vide(self) -> bool:
        return not (self.etapes or self.transport or self.budget or self.demande)

    def par_nature(self, nature: str) -> list[ChangementEtape]:
        return [c for c in self.etapes if c.nature == nature]


# --------------------------------------------------------------------------- étapes


Cle = tuple[str, str, int | None]


def cle_etape(etape: Etape) -> Cle:
    return (etape.type, etape.source, etape.source_id)


def etapes_positionnees(itineraire: Itineraire) -> list[tuple[Cle, Position]]:
    """Toutes les étapes, dans l'ordre chronologique (jour, moment, heure)."""
    sortie = []
    for jour in itineraire.jours:
        for creneau in jour.creneaux:
            for e in creneau.etapes:
                sortie.append((cle_etape(e), Position(
                    date=jour.date, moment=creneau.moment, heure_debut=e.heure_debut, duree_min=e.duree_min,
                    cout_estime_dt=e.cout_estime_dt, distance_depuis_precedent_km=e.distance_depuis_precedent_km)))
    sortie.sort(key=lambda kp: (kp[1].date, MOMENTS.index(kp[1].moment), kp[1].heure_debut))
    return sortie


def _meme_place(a: Position, b: Position) -> bool:
    return (a.date, a.moment, a.heure_debut) == (b.date, b.moment, b.heure_debut)


def _meme_contenu(a: Position, b: Position) -> bool:
    return (a.duree_min == b.duree_min and abs(a.cout_estime_dt - b.cout_estime_dt) < _EPSILON_DT
            and a.distance_depuis_precedent_km == b.distance_depuis_precedent_km)


def differences_etapes(avant: Itineraire, apres: Itineraire) -> list[ChangementEtape]:
    groupes_a: dict[Cle, list[Position]] = defaultdict(list)
    groupes_b: dict[Cle, list[Position]] = defaultdict(list)
    for cle, pos in etapes_positionnees(avant):
        groupes_a[cle].append(pos)
    for cle, pos in etapes_positionnees(apres):
        groupes_b[cle].append(pos)

    changements: list[ChangementEtape] = []
    for cle in list(groupes_a) + [c for c in groupes_b if c not in groupes_a]:
        a, b = groupes_a.get(cle, []), groupes_b.get(cle, [])
        restants_b = list(b)
        non_apparies_a = []
        # 1) mêmes positions : inchangées (ou « modifiee » si durée, coût ou distance ont changé) ;
        for pos_a in a:
            jumelle = next((p for p in restants_b if _meme_place(p, pos_a)), None)
            if jumelle is None:
                non_apparies_a.append(pos_a)
                continue
            restants_b.remove(jumelle)
            if not _meme_contenu(pos_a, jumelle):
                changements.append(ChangementEtape(nature="modifiee", type=cle[0], source=cle[1], source_id=cle[2],
                                                   avant=pos_a, apres=jumelle))
        # 2) puis appariement chronologique des autres : déplacées ; le surplus est ajouté ou retiré.
        for pos_a, pos_b in zip(non_apparies_a, restants_b):
            changements.append(ChangementEtape(nature="deplacee", type=cle[0], source=cle[1], source_id=cle[2],
                                               avant=pos_a, apres=pos_b))
        for pos_a in non_apparies_a[len(restants_b):]:
            changements.append(ChangementEtape(nature="retiree", type=cle[0], source=cle[1], source_id=cle[2],
                                               avant=pos_a))
        for pos_b in restants_b[len(non_apparies_a):]:
            changements.append(ChangementEtape(nature="ajoutee", type=cle[0], source=cle[1], source_id=cle[2],
                                               apres=pos_b))
    ordre = {"retiree": 0, "ajoutee": 1, "deplacee": 2, "modifiee": 3}
    changements.sort(key=lambda c: (ordre[c.nature], str((c.avant or c.apres).date),
                                    MOMENTS.index((c.avant or c.apres).moment)))
    return changements


# --------------------------------------------------------------------------- transport, budget, demande


def resume_offre(offre: dict[str, Any] | None) -> dict[str, Any] | None:
    """Les faits utiles d'une offre retenue, repris tels quels de catalog (aucune valeur calculée)."""
    if not offre:
        return None
    cles = ("compagnie", "depart_le", "arrivee_le", "escales", "prix_total", "categorie", "agence",
            "type_vehicule", "nb_jours", "duree_min", "duree_totale_min")
    resume = {"id": id_offre(offre), "nom": nom_offre(offre)} | {k: offre[k] for k in cles if offre.get(k) is not None}
    segments = offre.get("segments") or []
    if segments:
        resume["numeros_vol"] = [s.get("numero_vol") for s in segments if s.get("numero_vol")]
    return resume


def differences_transport(avant: Itineraire, apres: Itineraire) -> list[ChangementTransport]:
    changements = []
    for cle in sorted(set(avant.transport) | set(apres.transport)):
        a, b = avant.transport.get(cle), apres.transport.get(cle)
        if id_offre(a) != id_offre(b) or (a is None) != (b is None):
            changements.append(ChangementTransport(cle=cle, avant=resume_offre(a), apres=resume_offre(b)))
    return changements


def differences_budget(avant: Itineraire, apres: Itineraire) -> list[ChangementBudget]:
    changements = []
    for poste in (*POSTES_BUDGET, "total"):
        a, b = getattr(avant.budget, poste), getattr(apres.budget, poste)
        if abs(a - b) >= _EPSILON_DT:
            changements.append(ChangementBudget(poste=poste, avant=a, apres=b, ecart=round(b - a, 2)))
    return changements


def _aplatir(valeur: Any, prefixe: str = "") -> dict[str, Any]:
    if isinstance(valeur, dict):
        sortie: dict[str, Any] = {}
        for k, v in valeur.items():
            sortie |= _aplatir(v, f"{prefixe}{k}.")
        return sortie
    return {prefixe.rstrip("."): valeur}


def differences_demande(avant: DemandeVoyage, apres: DemandeVoyage) -> list[ChangementDemande]:
    a, b = _aplatir(avant.model_dump(mode="json")), _aplatir(apres.model_dump(mode="json"))
    return [ChangementDemande(champ=k, avant=a.get(k), apres=b.get(k))
            for k in sorted(set(a) | set(b)) if a.get(k) != b.get(k)]


def differences(avant: Itineraire, apres: Itineraire) -> Changements:
    return Changements(etapes=differences_etapes(avant, apres), transport=differences_transport(avant, apres),
                       budget=differences_budget(avant, apres), demande=differences_demande(avant.demande, apres.demande))
