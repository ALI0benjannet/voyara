"""Critères de recherche transport (module 2, étape 5) et leur dérivation depuis une `DemandeVoyage`.

Le transport n'est jamais indexé : ces critères deviennent des appels directs aux routes 2-bis de
catalog. Conventions de dérivation (sans LLM) :
- passagers = `nb_adultes + nb_enfants`, sinon `nb_voyageurs`, sinon 1 (avec un avertissement) ;
- aller = `date_debut` ; retour = le dernier jour du séjour, convention d'équipe « N jours = N − 1 nuits »
  (01/12/2026, commune à l'étape 5, au budget O1 et aux planificateurs) : `date_debut + duree_jours − 1`
  dès que `duree_jours` est connu, sinon `date_debut + nb_nuits`. `duree_jours` est prioritaire parce que
  le module 1 (`normalisation.completer_duree`) remplit `nb_nuits = duree_jours` (« 4 jours » → 4 nuits) ;
  limite connue : « 4 nuits » (compris 4 j / 4 n par le module 1) donne donc 3 nuits ;
- vol : origine = `ville_depart`, destination = aéroport le plus proche de la destination
  (l'aéroport d'Enfidha pour Hammamet) ; `vol_direct` → `escales_max = 0` ;
- voiture : prise à l'aéroport si un vol est demandé, sinon en ville, à 10 h le jour d'arrivée,
  retour à 10 h le dernier jour ; `boite_auto` → `transmission = automatique` ;
- transferts : aéroport → ville à 12 h le jour d'arrivée, ville → aéroport à 10 h le dernier jour.
Les horaires fins (atterrissage, décollage) relèvent du solveur de l'étape 7.
"""

from datetime import date, datetime, time, timedelta
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.collecte import distance_km
from app.nlu.schemas import DemandeVoyage
from app.villes import VILLES, trouver_ville

TypeTransport = Literal["vol", "voiture", "transfert"]
DISTANCE_MAX_AEROPORT_KM = 120.0
HEURE_PRISE_VOITURE = time(10, 0)
HEURE_TRANSFERT_ARRIVEE = time(12, 0)
HEURE_TRANSFERT_DEPART = time(10, 0)

AVERT_PASSAGERS = "nombre de voyageurs inconnu : recherche pour 1 personne"
AVERT_AUCUN_BESOIN = "aucun besoin de transport exprimé (vol, voiture ou transfert)"


class CriteresVol(BaseModel):
    model_config = ConfigDict(extra="forbid")

    origine: str = Field(..., min_length=2, max_length=100)
    destination: str = Field(..., min_length=2, max_length=100)
    date: date
    tolerance_jours: int = Field(0, ge=0, le=3)
    nb_passagers: int = Field(1, ge=1, le=9)
    classe: Literal["economy", "business"] | None = None
    escales_max: int = Field(1, ge=0, le=1)
    tri: Literal["pertinence", "prix", "depart", "duree"] = "pertinence"


class CriteresVoiture(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lieu_prise: str = Field(..., min_length=2, max_length=100)
    lieu_retour: str | None = Field(None, min_length=2, max_length=100)
    prise_le: datetime
    retour_le: datetime
    nb_places: int = Field(1, ge=1, le=9)
    transmission: Literal["manuelle", "automatique"] | None = None
    categorie: Literal["economique", "compacte", "suv", "van"] | None = None

    @model_validator(mode="after")
    def _retour_apres_prise(self) -> "CriteresVoiture":
        if self.retour_le <= self.prise_le:
            raise ValueError("retour_le doit être postérieur à prise_le")
        return self


class CriteresTransfert(BaseModel):
    model_config = ConfigDict(extra="forbid")

    depart: str = Field(..., min_length=2, max_length=100)
    arrivee: str = Field(..., min_length=2, max_length=100)
    date_heure: datetime
    nb_passagers: int = Field(1, ge=1, le=30)
    bagages: int = Field(0, ge=0, le=30)


class RechercheTransport(BaseModel):
    """Une recherche à exécuter : `cle` lisible (vol_aller, voiture, transfert_arrivee...)."""

    cle: str
    type: TypeTransport
    criteres: CriteresVol | CriteresVoiture | CriteresTransfert


class RequeteTransport(BaseModel):
    """Une `DemandeVoyage` (critères déduits) et/ou des critères explicites par type."""

    model_config = ConfigDict(extra="forbid")

    demande: DemandeVoyage | None = None
    # Types à chercher pour la demande ; par défaut ceux dont le besoin vaut « oui ».
    types: list[TypeTransport] | None = None
    vols: list[CriteresVol] = Field(default_factory=list, max_length=4)
    voitures: list[CriteresVoiture] = Field(default_factory=list, max_length=2)
    transferts: list[CriteresTransfert] = Field(default_factory=list, max_length=4)
    nb_offres: int = Field(5, ge=1, le=20)

    @model_validator(mode="after")
    def _au_moins_un_critere(self) -> "RequeteTransport":
        if self.demande is None and not (self.vols or self.voitures or self.transferts):
            raise ValueError("fournir une `demande` ou des critères explicites (vols, voitures, transferts)")
        return self


class ResultatRechercheTransport(BaseModel):
    cle: str
    type: TypeTransport
    criteres: dict[str, Any]
    # ok · vide · lieu_inconnu · indisponible · requete_invalide
    statut: str
    source: Literal["catalog", "cache"] | None = None
    total: int = 0
    offres: list[dict[str, Any]] = Field(default_factory=list)
    avertissement: str | None = None
    rejets_controle: int = 0  # offres écartées par le post-contrôle (attendu : 0)


class ReponseTransport(BaseModel):
    recherches: list[ResultatRechercheTransport]
    champs_manquants: list[str] = Field(default_factory=list)
    avertissements: list[str] = Field(default_factory=list)
    latence_ms: int


# --- Dérivation ------------------------------------------------------------------------

def aeroports_par_ville(aeroports: list[dict[str, Any]],
                        max_km: float = DISTANCE_MAX_AEROPORT_KM) -> dict[str, str]:
    """Code IATA de l'aéroport le plus proche de chacune des 29 villes (POI `aeroport` de l'étape 2-bis :
    `{"iata", "latitude", "longitude"}`), à `max_km` au plus."""
    sortie = {}
    for ville in VILLES:
        distances = [(distance_km(ville.latitude, ville.longitude, a["latitude"], a["longitude"]), a["iata"])
                     for a in aeroports if a.get("iata")]
        if distances:
            d, code = min(distances)
            if d <= max_km:
                sortie[ville.nom] = code
    return sortie


def nombre_passagers(demande: DemandeVoyage) -> tuple[int, str | None]:
    if demande.nb_adultes is not None:
        return demande.nb_adultes + (demande.nb_enfants or 0), None
    if demande.nb_voyageurs is not None:
        return demande.nb_voyageurs, None
    return 1, AVERT_PASSAGERS


def date_retour(demande: DemandeVoyage) -> date | None:
    if demande.date_debut is None:
        return None
    if demande.duree_jours is not None:  # N jours = N − 1 nuits : retour le dernier jour (docstring du module)
        return demande.date_debut + timedelta(days=max(demande.duree_jours - 1, 0))
    if demande.nb_nuits is not None:
        return demande.date_debut + timedelta(days=demande.nb_nuits)
    return None


def _lieu_ville(nom: str, aeroports: dict[str, str]) -> str:
    """Pour une ville couverte, l'aéroport le plus proche ; sinon le nom tel quel (Paris, Lyon...)."""
    try:
        return aeroports.get(trouver_ville(nom).nom, nom)
    except ValueError:
        return nom


def deriver_recherches(demande: DemandeVoyage, aeroports: dict[str, str],
                       types: list[str] | None = None,
                       ) -> tuple[list[RechercheTransport], list[str], list[str]]:
    """(recherches, champs manquants, avertissements) pour une demande. Un critère manquant ne
    produit jamais d'offre : il est signalé, l'agent posera la question."""
    passagers, avert = nombre_passagers(demande)
    avertissements = [avert] if avert else []
    if types is None:
        besoins = demande.besoins_transport
        types = [t for t in ("vol", "voiture", "transfert") if getattr(besoins, t) == "oui"]
        if not types:
            avertissements.append(AVERT_AUCUN_BESOIN)
    manquants: list[str] = []
    aller, retour = demande.date_debut, date_retour(demande)
    dest = demande.destination
    aeroport_dest = aeroports.get(dest) if dest else None
    pref = demande.preferences_transport
    recherches: list[RechercheTransport] = []

    def manque(*champs: str) -> None:
        manquants.extend(c for c in champs if c not in manquants)

    if "vol" in types:
        if not demande.ville_depart:
            manque("ville_depart")
        if not dest:
            manque("destination")
        if not aller:
            manque("date_debut")
        if demande.ville_depart and dest and aller:
            origine = _lieu_ville(demande.ville_depart, aeroports)
            arrivee = aeroport_dest or dest
            communs = {"nb_passagers": min(passagers, 9), "escales_max": 0 if pref.vol_direct else 1,
                       "tri": "prix" if pref.priorite == "prix" else "pertinence"}
            recherches.append(RechercheTransport(cle="vol_aller", type="vol", criteres=CriteresVol(
                origine=origine, destination=arrivee, date=aller, **communs)))
            if retour is not None:
                recherches.append(RechercheTransport(cle="vol_retour", type="vol", criteres=CriteresVol(
                    origine=arrivee, destination=origine, date=retour, **communs)))

    if "voiture" in types:
        if not dest:
            manque("destination")
        if not aller:
            manque("date_debut")
        if aller and retour is None:
            manque("duree_jours")
        if dest and aller and retour is not None:
            lieu = aeroport_dest if ("vol" in types and aeroport_dest) else dest
            fin = retour if retour > aller else aller + timedelta(days=1)
            recherches.append(RechercheTransport(cle="voiture", type="voiture", criteres=CriteresVoiture(
                lieu_prise=lieu, prise_le=datetime.combine(aller, HEURE_PRISE_VOITURE),
                retour_le=datetime.combine(fin, HEURE_PRISE_VOITURE), nb_places=min(passagers, 9),
                transmission="automatique" if pref.boite_auto else None)))

    if "transfert" in types:
        if not dest:
            manque("destination")
        if not aller:
            manque("date_debut")
        if dest and aller:
            if aeroport_dest is None:
                avertissements.append(f"aucun aéroport à moins de {DISTANCE_MAX_AEROPORT_KM:.0f} km de {dest} : "
                                      "pas de transfert aéroport")
            else:
                recherches.append(RechercheTransport(cle="transfert_arrivee", type="transfert",
                                                     criteres=CriteresTransfert(
                    depart=aeroport_dest, arrivee=dest, date_heure=datetime.combine(aller, HEURE_TRANSFERT_ARRIVEE),
                    nb_passagers=min(passagers, 30), bagages=min(passagers, 30))))
                if retour is not None:
                    recherches.append(RechercheTransport(cle="transfert_depart", type="transfert",
                                                         criteres=CriteresTransfert(
                        depart=dest, arrivee=aeroport_dest,
                        date_heure=datetime.combine(retour, HEURE_TRANSFERT_DEPART),
                        nb_passagers=min(passagers, 30), bagages=min(passagers, 30))))
    return recherches, manquants, avertissements


def recherches_explicites(requete: RequeteTransport) -> list[RechercheTransport]:
    sortie = [RechercheTransport(cle=f"vol_{i}", type="vol", criteres=c) for i, c in enumerate(requete.vols, 1)]
    sortie += [RechercheTransport(cle=f"voiture_{i}", type="voiture", criteres=c)
               for i, c in enumerate(requete.voitures, 1)]
    sortie += [RechercheTransport(cle=f"transfert_{i}", type="transfert", criteres=c)
               for i, c in enumerate(requete.transferts, 1)]
    return sortie
