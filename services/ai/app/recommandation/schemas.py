"""Schémas de `POST /api/ai/recommander` et `POST /api/ai/recommander/reformuler` (module 3)."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.nlu.schemas import DemandeVoyage

LangueAffichage = Literal["fr", "en", "ar"]


class RequeteRecommander(BaseModel):
    model_config = ConfigDict(extra="forbid")

    demande: DemandeVoyage
    k_activites: int = Field(5, ge=1, le=10)
    k_hebergements: int = Field(5, ge=0, le=10)
    # Top 3 vols / voiture / transferts pour les besoins « oui » de la demande (appels catalog en direct).
    transport: bool = True
    # Langue des titres ; les raisons sont toujours renvoyées en fr, en et ar.
    langue: LangueAffichage | None = None


class Recommandation(BaseModel):
    rang: int
    source: Literal["activite", "hebergement"]
    source_id: int
    titre: str
    ville: str | None
    type: str | None = None
    prix: float | None
    devise: str = "DT"
    latitude: float | None = None
    longitude: float | None = None
    # Page du site où le voyageur réserve lui-même : l'agent propose, il ne réserve jamais.
    lien: str | None
    score: float
    composantes: dict[str, dict[str, Any]]
    raisons: dict[str, list[str]]
    rang_recherche: int
    redondance_mmr: float
    attributs: dict[str, Any] = Field(default_factory=dict)


class ReponseRecommander(BaseModel):
    requetes: dict[str, str]
    activites: list[Recommandation]
    hebergements: list[Recommandation]
    transport: list[dict[str, Any]]
    budget: dict[str, Any]
    meteo: dict[str, Any] | None
    exclus: dict[str, int]
    nb_candidats: dict[str, int]
    mode_recherche: str
    avertissements: list[str]
    parametres_version: str
    latence_ms: int


class RequeteReformuler(BaseModel):
    model_config = ConfigDict(extra="forbid")

    langue: LangueAffichage
    phrases: list[str] = Field(..., min_length=1, max_length=6)

    @field_validator("phrases")
    @classmethod
    def _phrases_courtes(cls, valeurs: list[str]) -> list[str]:
        for p in valeurs:
            if not p.strip() or len(p) > 300:
                raise ValueError("phrase vide ou trop longue (300 caractères au plus)")
        return valeurs


class ReponseReformuler(BaseModel):
    langue: LangueAffichage
    phrases: list[str]
    # true : la reformulation a échoué, dépassé le délai ou changé un fait → phrases d'origine.
    repli: bool
    motif: str | None = None
    provider: str | None = None
    latence_ms: int
