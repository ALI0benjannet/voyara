"""Pipeline du socle de collecte (lot 1) : contrôles → empreinte → file d'attente → publication → expiration.

Une offre collectée (`OffreNormalisee`, contrat commun) suit toujours le même chemin, quel que soit son
canal (partenaire, API, scraping) :

1. **contrôles de base** : invariants indispensables à la publication (champs propres au type, prix,
   validité, horaires). Une offre refusée devient `rejetee` avec un motif lisible, jamais une exception.
   Les contrôles métier fins (plausibilité des prix, villes…) sont ceux du lot 6 ;
2. **empreinte** : identité « métier » de l'offre (même vol, même hébergement…) pour repérer la même
   offre venue d'une autre source, ou déjà saisie à la main dans le catalogue → `doublon` ;
3. **file `offres_importees`** : une ligne par (source, identifiant externe), mise à jour à chaque collecte ;
4. **publication** (directe si la source est « de confiance », sinon après validation admin) : création
   ou mise à jour de la ligne du catalogue (stays, flights…) avec sa provenance et sa promotion ;
5. **expiration** : une offre dont `valide_jusqu_au` est passé est retirée (drapeau déjà utilisé par
   toutes les routes : `actif`, `disponible`, places à 0, statut) ; une promotion finie disparaît.
"""

import hashlib
import re
import unicodedata
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from app.collecte.contrat import OffreNormalisee
from app.collecte.modeles import OffreImportee, SourceDonneesModele
from app.collecte.qualite import ContexteQualite, controler_qualite
from app.lieux import completer_lieux, normaliser
from app.models import Activity, Aeroport, CarRental, Category, Flight, Stay, Transfer

MODELES = {"activite": Activity, "sejour": Stay, "vol": Flight, "voiture": CarRental, "transfert": Transfer}

# Champs de `details` indispensables pour créer la ligne du catalogue (colonnes NOT NULL sans défaut).
CHAMPS_REQUIS: dict[str, tuple[str, ...]] = {
    "activite": ("description", "duree", "localisation", "categorie"),
    "sejour": ("type", "description", "localisation", "capacite"),
    "vol": ("compagnie", "numero_vol", "aeroport_depart", "aeroport_arrivee", "ville_depart", "ville_arrivee",
            "depart_le", "arrivee_le"),
    "voiture": ("marque", "modele", "categorie", "transmission", "carburant", "nb_places", "agence", "localisation"),
    "transfert": ("depart", "arrivee", "type_vehicule", "capacite", "duree"),
}


@dataclass
class Bilan:
    """Compteurs d'un traitement, recopiés dans la ligne `collectes`."""

    lues: int = 0
    creees: int = 0
    mises_a_jour: int = 0
    en_attente: int = 0
    rejetees: int = 0
    doublons: int = 0
    expirees: int = 0


def maintenant() -> datetime:
    return datetime.now(UTC)


def _dt(valeur: Any) -> datetime | None:
    if valeur is None or isinstance(valeur, datetime):
        return valeur
    return datetime.fromisoformat(str(valeur))


# =========================================================================== 1. contrôles


def controler(offre: OffreNormalisee, instant: datetime) -> str | None:
    """Motif de rejet, ou None si l'offre peut entrer dans la file."""
    manquants = [c for c in CHAMPS_REQUIS[offre.type_offre] if offre.details.get(c) in (None, "")]
    if manquants:
        return f"champs manquants pour un(e) {offre.type_offre} : {', '.join(manquants)}"
    if offre.type_offre != "activite" and offre.prix_dt <= 0:
        return "prix nul ou négatif"
    if offre.valide_jusqu_au is not None and _aware(offre.valide_jusqu_au) <= instant:
        return f"offre déjà expirée ({offre.valide_jusqu_au.isoformat()})"
    if offre.type_offre == "vol":
        try:
            depart, arrivee = _dt(offre.details["depart_le"]), _dt(offre.details["arrivee_le"])
        except ValueError:
            return "horaires de vol illisibles (attendu : ISO 8601)"
        if arrivee <= depart:
            return "arrivée du vol avant ou à l'heure du départ"
    return None


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


# =========================================================================== 2. empreinte


MOTS_VIDES_HEBERGEMENT = {"hotel", "hotels", "le", "la", "les", "l", "the", "et", "and", "by", "residence"}


def nom_hebergement(nom: str | None, ville: str | None = None) -> str:
    """Forme comparable d'un nom d'hébergement d'une source à l'autre : « HOTEL MARHABA CLUB », « Marhaba
    Club » et « Hôtel Marhaba Club Sousse » (à Sousse) → « marhabaclub »."""
    sans_accents = unicodedata.normalize("NFKD", nom or "").encode("ascii", "ignore").decode().lower()
    mots = [m for m in re.split(r"[^a-z0-9]+", sans_accents) if m and m not in MOTS_VIDES_HEBERGEMENT]
    ville_n = normaliser(ville)
    if ville_n and len(mots) > 1 and "".join(mots[-len(ville_n.split()):]) == ville_n:
        mots = mots[:-1]  # la ville en fin de nom
    if ville_n and len(mots) > 1 and normaliser(mots[-1]) == ville_n:
        mots = mots[:-1]
    return "".join(mots)


def cle_metier(offre: OffreNormalisee) -> str:
    """Ce qui fait qu'une offre est « la même » d'une source à l'autre."""
    d, ville = offre.details, normaliser(offre.ville)
    if offre.type_offre == "vol":
        return f"vol|{normaliser(d.get('numero_vol'))}|{str(d.get('depart_le'))[:16]}"
    if offre.type_offre == "voiture":
        return f"voiture|{normaliser(d.get('agence'))}|{normaliser(d.get('marque'))}|{normaliser(d.get('modele'))}|{ville}"
    if offre.type_offre == "transfert":
        return f"transfert|{normaliser(d.get('depart'))}|{normaliser(d.get('arrivee'))}|{normaliser(d.get('type_vehicule'))}"
    if offre.type_offre == "sejour":
        return f"sejour|{nom_hebergement(offre.titre, offre.ville)}|{ville}"
    return f"{offre.type_offre}|{normaliser(offre.titre)}|{ville}"


def empreinte(offre: OffreNormalisee) -> str:
    return hashlib.sha256(cle_metier(offre).encode("utf-8")).hexdigest()


def doublon_existant(db: Session, offre: OffreNormalisee, emp: str) -> str | None:
    """La même offre est-elle déjà publiée par une AUTRE source, ou saisie à la main dans le catalogue ?"""
    autre = db.scalar(select(OffreImportee.id).where(
        OffreImportee.empreinte == emp, OffreImportee.etat == "publiee", OffreImportee.source_id != offre.source_id))
    if autre is not None:
        return f"déjà publiée par une autre source (offre importée n° {autre})"
    d = offre.details
    if offre.type_offre == "vol":
        manuel = db.scalar(select(Flight.id).where(
            Flight.numero_vol == d["numero_vol"], Flight.depart_le == _dt(d["depart_le"]).replace(tzinfo=None),
            or_(Flight.source_id.is_(None), Flight.source_id != offre.source_id)))
        if manuel is not None:
            return f"vol déjà présent dans le catalogue (n° {manuel})"
    if offre.type_offre == "sejour":
        cle, ville = nom_hebergement(offre.titre, offre.ville), normaliser(offre.ville)
        for sid, nom, lieu in db.execute(select(Stay.id, Stay.nom, Stay.localisation).where(
                or_(Stay.source_id.is_(None), Stay.source_id != offre.source_id))):
            if nom_hebergement(nom, offre.ville) == cle and (not ville or ville in normaliser(lieu)):
                return f"hébergement déjà présent dans le catalogue (n° {sid} : {nom})"
    return None


# =========================================================================== 3. file d'attente


def traiter(db: Session, source: SourceDonneesModele, offres: list[OffreNormalisee],
            collecte_id: int | None = None, instant: datetime | None = None) -> Bilan:
    """Fait entrer une liste d'offres dans la file, puis publie celles d'une source de confiance."""
    instant = instant or maintenant()
    bilan = Bilan(lues=len(offres))
    contexte = ContexteQualite.charger(db)  # contrôles de qualité du lot 6 (référentiels chargés une fois)
    for offre in offres:
        if offre.source_id != source.id:
            raise ValueError(f"offre de la source {offre.source_id} traitée avec la source {source.id}")
        emp = empreinte(offre)
        ligne = db.scalar(select(OffreImportee).where(OffreImportee.source_id == source.id,
                                                      OffreImportee.ref_externe == offre.ref_externe))
        if ligne is None:
            ligne = OffreImportee(source_id=source.id, ref_externe=offre.ref_externe, type_offre=offre.type_offre)
            db.add(ligne)
        ligne.collecte_id, ligne.donnees, ligne.empreinte = collecte_id, offre.model_dump(mode="json"), emp
        ligne.motif_rejet = None

        motif = controler(offre, instant) or controler_qualite(contexte, offre, instant)
        if motif:
            ligne.etat, ligne.motif_rejet = "rejetee", motif
            bilan.rejetees += 1
            continue
        motif = doublon_existant(db, offre, emp)
        if motif:
            ligne.etat, ligne.motif_rejet = "doublon", motif
            bilan.doublons += 1
            continue
        deja_publiee = ligne.etat == "publiee"
        if source.confiance == "auto" or deja_publiee:
            # Une offre déjà validée reste publiée : sa mise à jour (prix, places, promo) est appliquée.
            cree = publier(db, ligne, offre)
            bilan.creees += cree
            bilan.mises_a_jour += not cree
        else:
            ligne.etat = "en_attente"
            bilan.en_attente += 1
    db.flush()
    return bilan


# =========================================================================== 4. publication


def _colonnes(db: Session, offre: OffreNormalisee) -> dict[str, Any]:
    """Colonnes de la table du catalogue pour ce type d'offre (hors provenance)."""
    d = offre.details
    if offre.type_offre == "sejour":
        return {"nom": offre.titre, "type": d["type"], "description": d["description"],
                "localisation": d["localisation"], "capacite": int(d["capacite"]), "prix_nuit": offre.prix_dt,
                "etoiles": d.get("etoiles"), "latitude": d.get("latitude"), "longitude": d.get("longitude"),
                "equipements": d.get("equipements"), "photos": d.get("photos"), "actif": True}
    if offre.type_offre == "vol":
        places = int(d.get("places_disponibles") or 0)
        return {"compagnie": d["compagnie"], "numero_vol": d["numero_vol"],
                "aeroport_depart": d["aeroport_depart"].upper(), "aeroport_arrivee": d["aeroport_arrivee"].upper(),
                "ville_depart": d["ville_depart"], "ville_arrivee": d["ville_arrivee"],
                "depart_le": _dt(d["depart_le"]).replace(tzinfo=None), "arrivee_le": _dt(d["arrivee_le"]).replace(tzinfo=None),
                "classe": d.get("classe") or "economy", "prix": offre.prix_dt, "places_disponibles": places,
                "places_totales": int(d.get("places_totales") or places)}
    if offre.type_offre == "voiture":
        return {"marque": d["marque"], "modele": d["modele"], "categorie": d["categorie"],
                "transmission": d["transmission"], "carburant": d["carburant"], "nb_places": int(d["nb_places"]),
                "agence": d["agence"], "localisation": d["localisation"], "prix_jour": offre.prix_dt,
                "ville": d.get("ville") or offre.ville, "aeroport": d.get("aeroport"), "photos": d.get("photos"),
                "disponible": True}
    if offre.type_offre == "transfert":
        return {"depart": d["depart"], "arrivee": d["arrivee"], "type_vehicule": d["type_vehicule"],
                "capacite": int(d["capacite"]), "bagages": int(d.get("bagages") or 0), "duree": int(d["duree"]),
                "prix": offre.prix_dt, "description": d.get("description"), "actif": True}
    categorie = db.scalar(select(Category).where(Category.nom == d["categorie"]))
    if categorie is None:
        raise ValueError(f"catégorie inconnue : {d['categorie']}")
    return {"titre": offre.titre, "description": d["description"], "prix": offre.prix_dt, "duree": int(d["duree"]),
            "localisation": d["localisation"], "latitude": d.get("latitude"), "longitude": d.get("longitude"),
            "photos": d.get("photos"), "category_id": categorie.id, "statut": "publiee"}


def publier(db: Session, ligne: OffreImportee, offre: OffreNormalisee | None = None) -> bool:
    """Crée ou met à jour la ligne du catalogue ; True si elle a été créée. Une catégorie inconnue
    (activité) rejette l'offre avec un motif au lieu de lever."""
    offre = offre or OffreNormalisee.model_validate(ligne.donnees)
    modele = MODELES[offre.type_offre]
    try:
        colonnes = _colonnes(db, offre)
    except ValueError as exc:
        ligne.etat, ligne.motif_rejet = "rejetee", str(exc)
        return False
    if offre.type_offre == "activite":
        # Flux des partenaires (lot 3) : l'activité d'un prestataire lui est rattachée (« Mes activités »).
        source = db.get(SourceDonneesModele, offre.source_id)
        if source is not None and source.prestataire_id is not None:
            colonnes["prestataire_id"] = source.prestataire_id
    colonnes |= {"source_id": offre.source_id, "ref_externe": offre.ref_externe, "source_url": offre.source_url,
                 "collecte_le": offre.collecte_le, "valide_jusqu_au": offre.valide_jusqu_au,
                 "prix_promo": offre.prix_promo_dt, "promo_debut": offre.promo_debut, "promo_fin": offre.promo_fin}
    existante = db.scalar(select(modele).where(modele.source_id == offre.source_id,
                                               modele.ref_externe == offre.ref_externe))
    cree = existante is None
    cible = modele() if cree else existante
    for nom, valeur in colonnes.items():
        setattr(cible, nom, valeur)
    if offre.type_offre in ("voiture", "transfert"):
        completer_lieux(cible, list(db.scalars(select(Aeroport))))  # ville / aéroport déduits si absents
    if cree:
        db.add(cible)
    db.flush()
    ligne.etat, ligne.offre_id, ligne.motif_rejet = "publiee", cible.id, None
    return cree


def rejeter(ligne: OffreImportee, motif: str) -> None:
    ligne.etat, ligne.motif_rejet = "rejetee", motif


# =========================================================================== 5. expiration


def expirer(db: Session, instant: datetime | None = None) -> int:
    """Retire les offres arrivées à `valide_jusqu_au` et efface les promotions finies.
    Renvoie le nombre d'offres retirées (les promotions effacées ne comptent pas)."""
    instant = instant or maintenant()
    aujourd_hui: date = instant.date()
    retraits = {
        Stay: {"actif": False}, Transfer: {"actif": False}, CarRental: {"disponible": False},
        Flight: {"places_disponibles": 0}, Activity: {"statut": "expiree"},
    }
    actifs = {
        Stay: Stay.actif.is_(True), Transfer: Transfer.actif.is_(True), CarRental: CarRental.disponible.is_(True),
        Flight: Flight.places_disponibles > 0, Activity: Activity.statut == "publiee",
    }
    total = 0
    for modele, valeurs in retraits.items():
        r = db.execute(update(modele).where(modele.valide_jusqu_au.is_not(None), modele.valide_jusqu_au <= instant,
                                            actifs[modele]).values(**valeurs))
        total += r.rowcount or 0
        db.execute(update(modele).where(modele.promo_fin.is_not(None), modele.promo_fin < aujourd_hui)
                   .values(prix_promo=None, promo_debut=None, promo_fin=None))
    db.flush()
    return total
