"""Les 5 propriétés de l'itinéraire (étape 7, lot O3), vérifiables pour TOUT `Planificateur`.

Partagées par `test_itineraire_proprietes.py` (demandes générées par hypothesis) et
`test_itineraire_reference.py` (cas de référence du guide). Chaque fonction lève `AssertionError`
avec un message qui dit quelle étape viole quelle propriété.

1. budget : montant soumis au budget ≤ plafond ; sinon avertissement « budget insuffisant même
   assoupli » ET plus aucune activité payante (la relaxation a épuisé ses leviers) ;
2. aucun chevauchement horaire entre les étapes d'une même journée ;
3. chaque activité au plus une fois, et jamais une activité exclue ;
4. distances cohérentes : ≥ 0, et entre deux activités successives géolocalisées (sans déplacement
   enregistré entre elles), au moins la distance à vol d'oiseau et au plus un détour borné ;
5. aucune activité hors de la fenêtre [atterrissage + marge ; décollage − marge] ;
6. chaque vol est placé à la date et à l'heure de son offre, et aucune étape ne commence après le vol
   retour (ajoutée le 01/12/2026 après l'appel réel : un vol retour était recalé sur un autre jour).
"""

import math
from datetime import date, datetime, timedelta
from itertools import pairwise
from typing import Any

from app.agent.planification import ContextePlanification, id_offre
from app.agent.simulation import distance_km
from app.config import settings
from app.itineraire.budget import plafond_budget
from app.itineraire.construction import PREFIXE_INSUFFISANT
from app.itineraire.modeles import MOMENTS, Itineraire
from app.nlu.schemas import DemandeVoyage

TYPES_ACTIVITE = ("activite", "detente")
# Distance routière ≤ DETOUR_MAX × vol d'oiseau + DETOUR_FIXE_KM (le solveur O2 peut utiliser des
# distances routières ; la simulation, le vol d'oiseau). Arrondi des distances : 0,1 km.
DETOUR_MAX = 3.0
DETOUR_FIXE_KM = 1.0
ARRONDI_KM = 0.1


def marge_vol_min() -> int:
    """Marge vol ↔ activité : celle du solveur s'il en déclare une, sinon celle de la simulation."""
    return int(getattr(settings, "ITINERAIRE_MARGE_VOL_MIN", settings.AGENT_SIMULATION_MARGE_VOL_MIN))


def _etapes_datees(itineraire: Itineraire) -> list[tuple[date, Any]]:
    sortie = []
    for jour in itineraire.jours:
        for creneau in sorted(jour.creneaux, key=lambda c: MOMENTS.index(c.moment)):
            for etape in sorted(creneau.etapes, key=lambda e: e.heure_debut):
                sortie.append((jour.date, etape))
    return sorted(sortie, key=lambda p: (p[0], p[1].heure_debut))


def _horodatage(valeur: str | None) -> datetime | None:
    return datetime.fromisoformat(valeur).replace(tzinfo=None) if valeur else None


# --------------------------------------------------------------------------- 1. budget


def verifier_budget(itineraire: Itineraire, demande: DemandeVoyage) -> None:
    plafond, _ = plafond_budget(demande)
    if plafond is None:
        return
    montant = itineraire.budget.montant_soumis_au_budget
    if montant <= plafond + 0.01:
        return
    assert any(a.startswith(PREFIXE_INSUFFISANT) for a in itineraire.avertissements), (
        f"budget dépassé ({montant:.2f} > {plafond:.2f} DT) sans avertissement « {PREFIXE_INSUFFISANT} »")
    payantes = [e.source_id for _, e in _etapes_datees(itineraire) if e.type in TYPES_ACTIVITE and e.cout_estime_dt > 0]
    assert not payantes, f"budget dépassé alors qu'il reste des activités payantes : {payantes}"


def verifier_budget_strict(itineraire: Itineraire, demande: DemandeVoyage) -> None:
    plafond, _ = plafond_budget(demande)
    assert plafond is not None
    montant = itineraire.budget.montant_soumis_au_budget
    assert montant <= plafond + 0.01, f"total {montant:.2f} DT > budget {plafond:.2f} DT"


# --------------------------------------------------------------------------- 2. horaires


def verifier_chevauchements(itineraire: Itineraire) -> None:
    for jour in itineraire.jours:
        etapes = sorted((e for c in jour.creneaux for e in c.etapes), key=lambda e: e.heure_debut)
        for a, b in pairwise(etapes):
            fin_a = datetime.combine(jour.date, a.heure_debut) + timedelta(minutes=a.duree_min)
            assert fin_a <= datetime.combine(jour.date, b.heure_debut), (
                f"{jour.date} : {a.type} {a.source_id} ({a.heure_debut}, {a.duree_min} min) chevauche "
                f"{b.type} {b.source_id} ({b.heure_debut})")


# --------------------------------------------------------------------------- 3. unicité


def verifier_unicite(itineraire: Itineraire, contexte: ContextePlanification | None = None) -> None:
    ids = [e.source_id for _, e in _etapes_datees(itineraire) if e.type == "activite" and e.source_id is not None]
    doublons = sorted({i for i in ids if ids.count(i) > 1})
    assert not doublons, f"activités placées plusieurs fois : {doublons}"
    if contexte is not None:
        exclues = sorted(set(ids) & set(contexte.exclus))
        assert not exclues, f"activités exclues placées : {exclues}"


# --------------------------------------------------------------------------- 4. distances


def verifier_distances(itineraire: Itineraire, contexte: ContextePlanification) -> None:
    precedent: dict[str, Any] | None = None
    deplacement_entre = False
    for jour, etape in _etapes_datees(itineraire):
        d = etape.distance_depuis_precedent_km
        if d is not None:
            assert d >= 0 and math.isfinite(d), f"{jour} : distance invalide {d} pour {etape.type} {etape.source_id}"
        candidat = contexte.candidat(etape.source_id) if etape.type in TYPES_ACTIVITE and etape.source_id else None
        if candidat is None or candidat.get("latitude") is None:
            deplacement_entre = deplacement_entre or d is not None
            continue
        if precedent is not None and d is not None and not deplacement_entre:
            oiseau = distance_km(precedent, candidat) or 0.0
            assert d >= oiseau - ARRONDI_KM, (
                f"{jour} : {d} km depuis l'activité {precedent['source_id']} vers {etape.source_id}, "
                f"moins que le vol d'oiseau ({oiseau} km)")
            assert d <= DETOUR_MAX * oiseau + DETOUR_FIXE_KM, (
                f"{jour} : {d} km pour {oiseau} km à vol d'oiseau ({precedent['source_id']} → {etape.source_id})")
        precedent, deplacement_entre = candidat, False


# --------------------------------------------------------------------------- 5. fenêtre


def verifier_fenetre(itineraire: Itineraire, marge_min: int | None = None) -> None:
    marge = timedelta(minutes=marge_vol_min() if marge_min is None else marge_min)
    arrivee = _horodatage((itineraire.transport.get("vol_aller") or {}).get("arrivee_le"))
    depart = _horodatage((itineraire.transport.get("vol_retour") or {}).get("depart_le"))
    for jour, etape in _etapes_datees(itineraire):
        if etape.type not in TYPES_ACTIVITE:
            continue
        debut = datetime.combine(jour, etape.heure_debut)
        fin = debut + timedelta(minutes=etape.duree_min)
        if arrivee is not None:
            assert debut >= arrivee + marge, (
                f"activité {etape.source_id} à {debut} avant l'atterrissage ({arrivee}) + {marge}")
        if depart is not None:
            assert fin <= depart - marge, (
                f"activité {etape.source_id} finit à {fin}, après le décollage ({depart}) − {marge}")


# --------------------------------------------------------------------------- 6. vols


def verifier_vols(itineraire: Itineraire) -> None:
    offres = {id_offre(o): (cle, o) for cle, o in itineraire.transport.items() if cle.startswith("vol")}
    for jour, etape in _etapes_datees(itineraire):
        if etape.type != "vol":
            continue
        assert etape.source_id in offres, f"vol {etape.source_id} absent de itineraire.transport"
        cle, offre = offres[etape.source_id]
        attendu = _horodatage(offre["depart_le"])
        place = datetime.combine(jour, etape.heure_debut)
        assert place == attendu, f"{cle} {etape.source_id} placé le {place}, offre au départ du {attendu}"
    depart = _horodatage((itineraire.transport.get("vol_retour") or {}).get("depart_le"))
    if depart is None:
        return
    id_retour = id_offre(itineraire.transport["vol_retour"])
    for jour, etape in _etapes_datees(itineraire):
        if etape.type == "vol" and etape.source_id == id_retour:
            continue
        debut = datetime.combine(jour, etape.heure_debut)
        assert debut < depart, f"{etape.type} {etape.source_id} le {debut}, après le vol retour ({depart})"


def verifier_tout(itineraire: Itineraire, demande: DemandeVoyage, contexte: ContextePlanification) -> None:
    verifier_budget(itineraire, demande)
    verifier_chevauchements(itineraire)
    verifier_unicite(itineraire, contexte)
    verifier_distances(itineraire, contexte)
    verifier_fenetre(itineraire)
    verifier_vols(itineraire)
