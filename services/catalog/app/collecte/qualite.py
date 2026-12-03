"""Contrôles de qualité de la collecte (lot 6), appelés par le pipeline du lot 1 après ses contrôles de base.

Le pipeline (`pipeline.controler`) vérifie déjà les champs requis, le prix > 0, les offres déjà expirées et
l'ordre des horaires de vol ; le contrat refuse déjà une promotion ≥ prix ou datée sans prix. Ce module ajoute :

- **promotion** : remise aberrante (> `remise_max`), promotion au-delà de la validité de l'offre, promotion
  sans date de fin (réglable, désactivé par défaut : les sources de scraping n'en donnent pas) ;
- **lieux** : aéroports absents du référentiel `aeroports` (vols ; voitures si `details.aeroport`), ville
  inconnue (réglable, désactivé par défaut tant que les données réelles n'ont pas été rejouées) ;
- **dates** : validité trop lointaine, date de collecte dans le futur, départ de vol trop lointain, durée de vol
  aberrante (calculée avec les fuseaux du référentiel). Les séjours n'ont pas de dates de séjour : seules la
  validité et la promotion les concernent ;
- **prix aberrants** : bornes par type d'offre.

Seuils et activations : `qualite_seuils.toml`. Une offre refusée reçoit un motif lisible (état « rejetee »),
jamais une exception. `tous_les_motifs` applique chaque contrôle séparément (mesure de leur effet).
"""

import json
import tomllib
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.collecte.contrat import OffreNormalisee
from app.lieux import normaliser, ville_de_localisation
from app.models import Activity, Aeroport, CarRental, Flight, Stay, Transfer

DOSSIER = Path(__file__).resolve().parent
FICHIER_SEUILS = DOSSIER / "qualite_seuils.toml"
FICHIER_VILLES = DOSSIER / "referentiel_villes.json"
FUSEAU_TUNIS = ZoneInfo("Africa/Tunis")
NOMS_TYPES = {"sejour": "séjour", "activite": "activité", "vol": "vol", "voiture": "voiture", "transfert": "transfert"}


def charger_seuils(chemin: Path = FICHIER_SEUILS) -> dict[str, Any]:
    with open(chemin, "rb") as f:
        return tomllib.load(f)


def villes_du_referentiel(chemin: Path = FICHIER_VILLES) -> set[str]:
    contenu = json.loads(chemin.read_text(encoding="utf-8"))
    return {normaliser(v) for cle, liste in contenu.items() if not cle.startswith("_") for v in liste}


@dataclass
class ContexteQualite:
    """Référentiels et seuils, chargés une fois par collecte (`traiter`)."""

    seuils: dict[str, Any]
    fuseaux: dict[str, str | None] = field(default_factory=dict)  # code IATA → fuseau IANA
    villes: set[str] = field(default_factory=set)  # noms normalisés

    @classmethod
    def charger(cls, db: Session, seuils: dict[str, Any] | None = None) -> "ContexteQualite":
        seuils = seuils if seuils is not None else charger_seuils()
        aeroports = list(db.execute(select(Aeroport.code_iata, Aeroport.ville, Aeroport.fuseau)))
        villes = villes_du_referentiel() | {normaliser(v) for _, v, _ in aeroports if v}
        for colonne in (CarRental.ville, Transfer.ville_depart, Transfer.ville_arrivee, Flight.ville_depart,
                        Flight.ville_arrivee):
            villes |= {normaliser(v) for v in db.scalars(select(colonne).distinct()) if v}
        for colonne in (Stay.localisation, Activity.localisation):
            villes |= {normaliser(ville_de_localisation(v)) for v in db.scalars(select(colonne).distinct()) if v}
        villes.discard("")
        return cls(seuils=seuils, fuseaux={c.upper(): f for c, _, f in aeroports}, villes=villes)


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _date_tunis(dt: datetime) -> date:
    return _aware(dt).astimezone(FUSEAU_TUNIS).date()


def _dt(valeur: Any) -> datetime:
    return valeur if isinstance(valeur, datetime) else datetime.fromisoformat(str(valeur))


def _fmt(d: date) -> str:
    return d.strftime("%d/%m/%Y")


# =========================================================================== contrôles


def controle_remise(ctx: ContexteQualite, offre: OffreNormalisee, _instant: datetime) -> str | None:
    if offre.prix_promo_dt is None or offre.prix_dt <= 0:
        return None
    remise, maximum = 1 - offre.prix_promo_dt / offre.prix_dt, ctx.seuils["promotion"]["remise_max"]
    if remise > maximum + 1e-9:
        return f"remise de {remise * 100:.0f} % au-delà du maximum ({maximum * 100:.0f} %)"
    return None


def controle_promo_validite(_ctx: ContexteQualite, offre: OffreNormalisee, _instant: datetime) -> str | None:
    if offre.prix_promo_dt is None or offre.valide_jusqu_au is None:
        return None
    fin_validite = _date_tunis(offre.valide_jusqu_au)
    for nom, jour in (("début", offre.promo_debut), ("fin", offre.promo_fin)):
        if jour is not None and jour > fin_validite:
            return (f"promotion ({nom} le {_fmt(jour)}) après la fin de validité de l'offre "
                    f"({_fmt(fin_validite)})")
    return None


def controle_promo_sans_fin(_ctx: ContexteQualite, offre: OffreNormalisee, _instant: datetime) -> str | None:
    if offre.prix_promo_dt is not None and offre.promo_fin is None:
        return "promotion sans date de fin"
    return None


def controle_aeroports(ctx: ContexteQualite, offre: OffreNormalisee, _instant: datetime) -> str | None:
    d = offre.details
    if offre.type_offre == "vol":
        codes = [d.get("aeroport_depart"), d.get("aeroport_arrivee")]
    elif offre.type_offre == "voiture" and d.get("aeroport"):
        codes = [d.get("aeroport")]
    else:
        return None
    inconnus = [str(c).upper() for c in codes if c and str(c).upper() not in ctx.fuseaux]
    if inconnus:
        return f"aéroport inconnu du référentiel : {', '.join(inconnus)}"
    return None


def controle_ville(ctx: ContexteQualite, offre: OffreNormalisee, _instant: datetime) -> str | None:
    if offre.ville and normaliser(offre.ville) not in ctx.villes:
        return f"ville inconnue : {offre.ville}"
    return None


def controle_dates(ctx: ContexteQualite, offre: OffreNormalisee, instant: datetime) -> str | None:
    s = ctx.seuils["dates"]
    if _aware(offre.collecte_le) > instant + timedelta(minutes=s["tolerance_collecte_future_min"]):
        return f"date de collecte dans le futur ({offre.collecte_le.isoformat()})"
    horizon = s["horizon_validite_jours"]
    if offre.valide_jusqu_au is not None and _aware(offre.valide_jusqu_au) > (
            _aware(offre.collecte_le) + timedelta(days=horizon)):
        return f"validité au-delà de {horizon} jours après la collecte ({_fmt(_date_tunis(offre.valide_jusqu_au))})"
    return None


def controle_vol(ctx: ContexteQualite, offre: OffreNormalisee, instant: datetime) -> str | None:
    if offre.type_offre != "vol":
        return None
    s, d = ctx.seuils["dates"], offre.details
    try:
        depart, arrivee = _dt(d["depart_le"]), _dt(d["arrivee_le"])
    except (KeyError, ValueError):
        return None  # déjà refusé par les contrôles de base du pipeline
    fuseau_dep = ctx.fuseaux.get(str(d.get("aeroport_depart", "")).upper())
    fuseau_arr = ctx.fuseaux.get(str(d.get("aeroport_arrivee", "")).upper())
    if not (fuseau_dep and fuseau_arr):
        return None  # aéroport inconnu : motif donné par controle_aeroports
    depart_abs = depart.replace(tzinfo=ZoneInfo(fuseau_dep)) if depart.tzinfo is None else depart
    arrivee_abs = arrivee.replace(tzinfo=ZoneInfo(fuseau_arr)) if arrivee.tzinfo is None else arrivee
    if depart_abs > instant + timedelta(days=s["vol_depart_max_jours"]):
        return f"départ au-delà de {s['vol_depart_max_jours']} jours ({_fmt(depart.date())})"
    duree_min = (arrivee_abs - depart_abs).total_seconds() / 60
    if duree_min < s["vol_duree_min_min"] or duree_min > s["vol_duree_max_h"] * 60:
        return f"durée de vol aberrante ({int(duree_min // 60)} h {int(duree_min % 60):02d})"
    return None


def controle_prix(ctx: ContexteQualite, offre: OffreNormalisee, _instant: datetime) -> str | None:
    bornes = ctx.seuils["prix"].get(offre.type_offre)
    if not bornes:
        return None
    if not bornes["min"] <= offre.prix_dt <= bornes["max"]:
        return (f"prix de {offre.prix_dt:g} DT hors des bornes pour un(e) {NOMS_TYPES[offre.type_offre]} "
                f"({bornes['min']:g}–{bornes['max']:g} DT {bornes['unite']})")
    return None


Controle = Callable[[ContexteQualite, OffreNormalisee, datetime], str | None]

# (nom, contrôle, interrupteur dans le TOML ou None si toujours actif), dans l'ordre d'application
CONTROLES: tuple[tuple[str, Controle, tuple[str, str] | None], ...] = (
    ("dates", controle_dates, None),
    ("aeroports", controle_aeroports, None),
    ("vol", controle_vol, None),
    ("prix", controle_prix, None),
    ("remise", controle_remise, None),
    ("promo_validite", controle_promo_validite, None),
    ("promo_sans_fin", controle_promo_sans_fin, ("promotion", "exiger_date_fin")),
    ("ville", controle_ville, ("villes", "actif")),
)


def est_actif(ctx: ContexteQualite, interrupteur: tuple[str, str] | None) -> bool:
    return interrupteur is None or bool(ctx.seuils.get(interrupteur[0], {}).get(interrupteur[1], False))


def controler_qualite(ctx: ContexteQualite, offre: OffreNormalisee, instant: datetime) -> str | None:
    """Premier motif de rejet parmi les contrôles actifs, ou None."""
    for _nom, controle, interrupteur in CONTROLES:
        if est_actif(ctx, interrupteur):
            motif = controle(ctx, offre, instant)
            if motif:
                return motif
    return None


def tous_les_motifs(ctx: ContexteQualite, offre: OffreNormalisee, instant: datetime,
                    forcer: bool = True) -> list[tuple[str, str]]:
    """Chaque contrôle appliqué séparément (y compris désactivés si `forcer`) : (nom, motif) des refus.
    Sert à mesurer l'effet de chaque contrôle (`scripts/controles_qualite.py`, démo du lot 6)."""
    refus = []
    for nom, controle, interrupteur in CONTROLES:
        if forcer or est_actif(ctx, interrupteur):
            motif = controle(ctx, offre, instant)
            if motif:
                refus.append((nom, motif))
    return refus
