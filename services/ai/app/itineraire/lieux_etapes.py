"""Nom et position de chaque étape (étape 9) : la frise et la carte du site client.

Le planificateur (solveur O2 ou simulation) ne garde que `source` et `source_id` sur une étape. Ce
module complète l'itinéraire **après** la planification, sans rien recalculer, avec des faits déjà
chargés :

- activité : `titre`, `latitude`, `longitude` du candidat (recommandation, étape 6) ;
- vol : compagnie, numéro et aéroports (`Tunisair TU660 (TUN → DJE)`), position de l'aéroport côté
  destination (arrivée pour l'aller, départ pour le retour) ;
- transfert : type de véhicule, position de l'aéroport (arrivée ou départ du voyage) ;
- location de voiture : agence, position de l'aéroport de prise en charge s'il est connu ;
- repas, détente, trajet : rien (le site les nomme dans la langue du voyageur).

Les positions des aéroports viennent des POI `aeroport` du service (`pois`, étape 2-bis), chargées une
fois. Une information absente laisse le champ à None : aucun nom ni aucune position n'est inventé.
Ces champs sont enregistrés avec les versions de l'agent (lot A2) : la frise reste complète après
une modification.
"""

import logging
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select

from app.agent.planification import ContextePlanification, id_offre, nom_offre
from app.itineraire.modeles import Etape, Itineraire

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Position:
    nom: str
    latitude: float
    longitude: float


# Code IATA → position de l'aéroport.
Aeroports = dict[str, Position]


def charger_aeroports(fabrique_session: Callable[[], AbstractContextManager]) -> Aeroports:
    """Aéroports connus du service (POI `aeroport` avec un code IATA). Base indisponible → {}."""
    from app.models import Poi

    try:
        with fabrique_session() as db:
            pois = db.scalars(select(Poi).where(Poi.type == "aeroport")).all()
    except Exception as exc:  # noqa: BLE001 — la frise s'affiche sans carte des aéroports
        logger.warning("Aéroports introuvables (%s) : vols sans position", type(exc).__name__)
        return {}
    return {str(p.tags["iata"]).upper(): Position(p.nom, p.latitude, p.longitude)
            for p in pois if (p.tags or {}).get("iata")}


class SourceAeroports:
    """Charge les aéroports à la première demande, puis les garde (ils ne changent pas en cours de route)."""

    def __init__(self, fabrique_session: Callable[[], AbstractContextManager]) -> None:
        self._fabrique = fabrique_session
        self._aeroports: Aeroports | None = None

    def positions(self) -> Aeroports:
        if not self._aeroports:  # vide : on retentera (base pas encore remplie au démarrage)
            self._aeroports = charger_aeroports(self._fabrique)
        return self._aeroports


def _segments(offre: dict[str, Any]) -> list[dict[str, Any]]:
    return offre.get("segments") or [offre]


def _nom_vol(offre: dict[str, Any]) -> str | None:
    segments = _segments(offre)
    numeros = " + ".join(s["numero_vol"] for s in segments if s.get("numero_vol"))
    depart = offre.get("aeroport_depart") or segments[0].get("aeroport_depart")
    arrivee = offre.get("aeroport_arrivee") or segments[-1].get("aeroport_arrivee")
    morceaux = [m for m in (nom_offre(offre), numeros) if m]
    if not morceaux:
        return None
    trajet = f" ({depart} → {arrivee})" if depart and arrivee else ""
    return " ".join(morceaux) + trajet


def _aeroport_destination(transport: dict[str, Any], aeroports: Aeroports, retour: bool) -> Position | None:
    """Aéroport du lieu de séjour : arrivée du vol aller, sinon départ du vol retour."""
    aller, vol_retour = transport.get("vol_aller"), transport.get("vol_retour")
    codes = []
    if aller:
        codes.append(aller.get("aeroport_arrivee") or _segments(aller)[-1].get("aeroport_arrivee"))
    if vol_retour:
        codes.append(vol_retour.get("aeroport_depart") or _segments(vol_retour)[0].get("aeroport_depart"))
    if retour:
        codes.reverse()
    for code in codes:
        if code and str(code).upper() in aeroports:
            return aeroports[str(code).upper()]
    return None


def _offre_de(etape: Etape, transport: dict[str, Any], prefixe: str) -> tuple[str, dict[str, Any]] | None:
    for cle, offre in transport.items():
        if cle.startswith(prefixe) and offre and id_offre(offre) == etape.source_id:
            return cle, offre
    return None


def _completer(etape: Etape, contexte: ContextePlanification | None, transport: dict[str, Any],
               aeroports: Aeroports) -> dict[str, Any]:
    """Champs `nom`, `latitude`, `longitude` à poser sur l'étape (vide si rien n'est connu)."""
    position: Position | None = None
    nom: str | None = None
    if etape.type == "activite" and contexte is not None and etape.source_id is not None:
        candidat = contexte.candidat(etape.source_id) or {}
        nom = candidat.get("titre")
        if candidat.get("latitude") is not None and candidat.get("longitude") is not None:
            return {"nom": nom, "latitude": float(candidat["latitude"]), "longitude": float(candidat["longitude"])}
    elif etape.type == "vol" and (trouve := _offre_de(etape, transport, "vol")):
        cle, offre = trouve
        nom = _nom_vol(offre)
        position = _aeroport_destination(transport, aeroports, retour=cle == "vol_retour")
    elif etape.type == "transfert" and (trouve := _offre_de(etape, transport, "transfert")):
        cle, offre = trouve
        nom = nom_offre(offre)
        position = _aeroport_destination(transport, aeroports, retour=cle == "transfert_depart")
    elif etape.type == "location_voiture" and (trouve := _offre_de(etape, transport, "voiture")):
        _, offre = trouve
        nom = nom_offre(offre)
        code = str(offre.get("aeroport") or "").upper()
        position = aeroports.get(code) or _aeroport_destination(transport, aeroports, retour=False)
    sortie: dict[str, Any] = {"nom": nom}
    if position is not None:
        sortie |= {"latitude": position.latitude, "longitude": position.longitude}
    return sortie


def nommer_etapes(itineraire: Itineraire, contexte: ContextePlanification | None,
                  aeroports: Aeroports | None = None) -> Itineraire:
    """Copie de l'itinéraire où chaque étape porte, si on les connaît, son nom et sa position."""
    aeroports = aeroports or {}
    jours = []
    for jour in itineraire.jours:
        creneaux = []
        for creneau in jour.creneaux:
            etapes = [e.model_copy(update={k: v for k, v in _completer(e, contexte, itineraire.transport,
                                                                        aeroports).items() if v is not None})
                      for e in creneau.etapes]
            creneaux.append(creneau.model_copy(update={"etapes": etapes}))
        jours.append(jour.model_copy(update={"creneaux": creneaux}))
    return itineraire.model_copy(update={"jours": jours})


def aeroports_de(etat: Any) -> Aeroports:
    """Aéroports de `app.state.aeroports` (`SourceAeroports`), ou {} s'il n'y en a pas (tests, scripts)."""
    source = getattr(etat, "aeroports", None)
    return source.positions() if source is not None else {}
