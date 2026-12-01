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


class ReponseItineraire(BaseModel):
    itineraire: Itineraire
    # Nom du planificateur qui a produit l'itinéraire (PlanificateurSimule tant que le solveur O2 n'est pas branché).
    planificateur: str
    temps_calcul_ms: int
    # Vrai si la solution a été assouplie pour respecter le budget ; `leviers` dans l'ordre d'application.
    assoupli: bool
    leviers: list[str] = Field(default_factory=list)
    # État de chaque source : activites, transport, hebergement.
    sources: dict[str, EtatSource] = Field(default_factory=dict)
