"""Corps de requête et de réponse de `POST /api/ai/itineraire` (étape 7, lot O3)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.itineraire.modeles import Itineraire
from app.nlu.schemas import DemandeVoyage

EtatSource = Literal["ok", "indisponible", "aucun_resultat", "non_demande"]


class RequeteItineraire(BaseModel):
    model_config = ConfigDict(extra="forbid")

    demande: DemandeVoyage
    # Activités candidates demandées à la recommandation (étape 6), parmi lesquelles le planificateur choisit.
    k_activites: int = Field(10, ge=1, le=30)
    # Faux : aucun vol, voiture ni transfert, même si la demande en contient.
    avec_transport: bool = True
    # Faux : aucun hébergement (ni dans le planning, ni dans le budget).
    avec_hebergement: bool = True
    # Hébergements demandés à la recommandation : le mieux classé compatible avec le groupe et le budget est retenu.
    k_hebergements: int = Field(3, ge=1, le=10)


class HebergementRetenu(BaseModel):
    source_id: int | None = None
    titre: str | None = None
    prix_nuit: float | None = None
    capacite: int | None = None
    lien: str | None = None
    # Étape 9 : position sur la carte du site (None si inconnue).
    latitude: float | None = None
    longitude: float | None = None


class OffreTransportRetenue(BaseModel):
    cle: str  # vol_aller, vol_retour, voiture, transfert_arrivee, transfert_depart
    type: Literal["vol", "voiture", "transfert"]
    id: int | None = None
    nom: str | None = None  # compagnie (vol), agence (voiture) ou type de véhicule (transfert)
    numero_vol: str | None = None  # « UG101 », ou « TU660 + TU702 » avec une correspondance
    categorie: str | None = None
    depart_le: str | None = None
    arrivee_le: str | None = None
    prix_total: float | None = None


class ReponseItineraire(BaseModel):
    itineraire: Itineraire
    # Hébergement retenu (None : aucun, ou non demandé) et offres de transport retenues, avec leur nom.
    hebergement: HebergementRetenu | None = None
    offres_transport: list[OffreTransportRetenue] = Field(default_factory=list)
    # Nom du planificateur qui a produit l'itinéraire (PlanificateurSimule tant que le solveur O2 n'est pas branché).
    planificateur: str
    temps_calcul_ms: int
    # Vrai si la solution a été assouplie pour respecter le budget ; `leviers` dans l'ordre d'application.
    assoupli: bool
    leviers: list[str] = Field(default_factory=list)
    # État de chaque source : activites, transport, hebergement.
    sources: dict[str, EtatSource] = Field(default_factory=dict)
