"""Contrat de l'itinéraire (étape 7, lot O1) : `Itineraire`, `Jour`, `Creneau`, `Etape`, `Budget`.

Contrat commun du niveau 4, utilisé par le solveur (lot O2), l'endpoint `POST /api/ai/itineraire`
(lot O3) et les versions d'itinéraire de l'agent (lot A2). Le JSON produit est exactement celui
du §5 de plan-optimisation-agent.pdf : les aides ajoutées ici sont des propriétés Python, jamais
sérialisées.

Montants en dinars tunisiens (DT). Les faits (prix, horaires, places) viennent des routes
internes de catalog et des POI : ces modèles ne font que les porter.
"""

from datetime import date, time
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.nlu.schemas import DemandeVoyage

TypeEtape = Literal["activite", "repas", "detente", "trajet", "vol", "transfert", "location_voiture"]
Moment = Literal["matin", "midi", "apres_midi", "soir"]

# Ordre chronologique des créneaux d'une journée (pour le solveur et l'affichage).
MOMENTS: tuple[str, ...] = ("matin", "midi", "apres_midi", "soir")

# Postes du budget, dans l'ordre de la présentation (Vols / Transferts / Location voiture /
# Hébergement / Restaurants / Activités / Déplacements).
POSTES_BUDGET: tuple[str, ...] = ("vols", "transferts", "location_voiture", "hebergement",
                                  "restaurants", "activites", "deplacements")
# Postes « transport » : affichés à part et exclus de la contrainte si le budget ne les inclut pas.
POSTES_TRANSPORT: tuple[str, ...] = ("vols", "transferts", "location_voiture")

# Écart toléré entre `total` et la somme des postes (arrondis au centime).
TOLERANCE_TOTAL_DT = 0.01


class Etape(BaseModel):
    """Une étape datée du planning : activité, repas, trajet, vol, transfert…"""

    model_config = ConfigDict(extra="forbid")

    type: TypeEtape
    # Origine de l'étape, ex. « catalog.activite », « catalog.vol », « poi », « forfait ».
    source: str = Field(..., min_length=1)
    source_id: int | None = None
    heure_debut: time
    duree_min: int = Field(..., ge=0)
    cout_estime_dt: float = Field(..., ge=0)
    distance_depuis_precedent_km: float | None = Field(None, ge=0)
    raisons: list[str] = Field(default_factory=list)
    # Étape 9 (frise et carte du site) : posés après la planification par `lieux_etapes.nommer_etapes`,
    # à partir des candidats et des offres de transport. None : inconnu (jamais inventé). Les versions
    # enregistrées avant l'étape 9 n'ont pas ces champs et restent lisibles.
    nom: str | None = Field(None, max_length=300)
    latitude: float | None = Field(None, ge=-90, le=90)
    longitude: float | None = Field(None, ge=-180, le=180)


class Creneau(BaseModel):
    model_config = ConfigDict(extra="forbid")

    moment: Moment
    etapes: list[Etape] = Field(default_factory=list)


class Jour(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date: date
    creneaux: list[Creneau] = Field(default_factory=list)

    @field_validator("creneaux")
    @classmethod
    def _moments_uniques(cls, creneaux: list[Creneau]) -> list[Creneau]:
        moments = [c.moment for c in creneaux]
        if len(moments) != len(set(moments)):
            raise ValueError("chaque moment (matin, midi, apres_midi, soir) apparaît au plus une fois par jour")
        return creneaux


class Budget(BaseModel):
    """Budget ventilé en 7 postes + total, en DT. `total` est toujours la somme des 7 postes
    (transport compris) ; `transport_inclus` dit si le transport compte dans la contrainte."""

    model_config = ConfigDict(extra="forbid")

    vols: float = Field(0.0, ge=0)
    transferts: float = Field(0.0, ge=0)
    location_voiture: float = Field(0.0, ge=0)
    hebergement: float = Field(0.0, ge=0)
    restaurants: float = Field(0.0, ge=0)
    activites: float = Field(0.0, ge=0)
    deplacements: float = Field(0.0, ge=0)
    total: float = Field(0.0, ge=0)
    transport_inclus: bool = False

    @model_validator(mode="after")
    def _total_coherent(self) -> "Budget":
        somme = sum(getattr(self, poste) for poste in POSTES_BUDGET)
        if abs(somme - self.total) > TOLERANCE_TOTAL_DT:
            raise ValueError(f"total ({self.total:.2f} DT) différent de la somme des postes ({somme:.2f} DT)")
        return self

    @property
    def transport(self) -> float:
        """Vols + transferts + location de voiture."""
        return round(sum(getattr(self, poste) for poste in POSTES_TRANSPORT), 2)

    @property
    def montant_soumis_au_budget(self) -> float:
        """Montant comparé au budget du voyageur : le total, ou le total hors transport si le
        budget annoncé n'inclut pas le transport. Les déplacements sur place y restent."""
        if self.transport_inclus:
            return round(self.total, 2)
        return round(self.total - self.transport, 2)


class Itineraire(BaseModel):
    model_config = ConfigDict(extra="forbid")

    demande: DemandeVoyage
    jours: list[Jour] = Field(default_factory=list)
    # Options de transport retenues (vols, voiture ou transferts), au format des routes catalog.
    transport: dict[str, Any] = Field(default_factory=dict)
    budget: Budget
    score_global: float = 0.0
    avertissements: list[str] = Field(default_factory=list)
