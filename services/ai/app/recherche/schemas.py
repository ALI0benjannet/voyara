"""Schémas de `POST /api/ai/rechercher` (module 2, étape 5)."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models import SOURCES_DOCUMENT
from app.nlu.schemas import DemandeVoyage
from app.recherche.texte import ville_canonique

Source = Literal["activite", "hebergement", "poi"]
Mode = Literal["hybride", "bm25", "vecteur"]
LangueAffichage = Literal["fr", "en", "ar"]

assert set(Source.__args__) == set(SOURCES_DOCUMENT)  # type: ignore[attr-defined]


class Filtres(BaseModel):
    """Filtres durs, appliqués dans SQL avant tout classement."""

    model_config = ConfigDict(extra="forbid")

    villes: list[str] = Field(default_factory=list, max_length=29)
    latitude: float | None = Field(None, ge=-90, le=90)
    longitude: float | None = Field(None, ge=-180, le=180)
    rayon_km: float | None = Field(None, gt=0, le=500)
    # Un document sans prix connu (la plupart des POI) n'est pas exclu : il garde `prix: null`.
    prix_max: float | None = Field(None, ge=0)
    sources: list[Source] = Field(default_factory=list)
    types: list[str] = Field(default_factory=list, max_length=20)

    @field_validator("villes")
    @classmethod
    def _villes_connues(cls, valeurs: list[str]) -> list[str]:
        sortie = []
        for nom in valeurs:
            ville = ville_canonique(nom)
            if ville is None:
                raise ValueError(f"ville hors des 29 villes couvertes : {nom!r}")
            if ville not in sortie:
                sortie.append(ville)
        return sortie

    @model_validator(mode="after")
    def _point_coherent(self) -> "Filtres":
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("latitude et longitude vont ensemble")
        if self.rayon_km is not None and self.latitude is None and len(self.villes) != 1:
            raise ValueError("rayon_km demande un point (latitude, longitude) ou une seule ville")
        return self


class RequeteRecherche(BaseModel):
    """Soit un texte libre, soit une `DemandeVoyage` (sortie de `POST /api/ai/comprendre`)."""

    model_config = ConfigDict(extra="forbid")

    texte: str | None = Field(None, min_length=1, max_length=500)
    demande: DemandeVoyage | None = None
    filtres: Filtres = Field(default_factory=Filtres)
    k: int = Field(10, ge=1, le=50)
    mode: Mode = "hybride"
    # Langue des titres renvoyés ; par défaut celle de la demande, sinon le français.
    langue: LangueAffichage | None = None

    @model_validator(mode="after")
    def _texte_ou_demande(self) -> "RequeteRecherche":
        if (self.texte is None) == (self.demande is None):
            raise ValueError("fournir soit `texte`, soit `demande` (exactement l'un des deux)")
        if self.texte is not None and not self.texte.strip():
            raise ValueError("texte vide")
        return self


class Scores(BaseModel):
    """Scores partiels (explicabilité) : chaque moteur, son rang, puis la fusion."""

    bm25: float | None
    rang_bm25: int | None
    cosinus: float | None
    rang_vecteur: int | None
    rrf: float | None


class Resultat(BaseModel):
    rang: int
    source: Source
    source_id: int
    type: str | None
    titre: str
    ville: str | None
    latitude: float | None
    longitude: float | None
    prix: float | None
    devise: str = "DT"
    distance_km: float | None = None
    # Page du site où le voyageur réserve lui-même (l'agent ne réserve jamais) ; None pour un POI.
    lien: str | None
    scores: Scores
    attributs: dict[str, Any] = Field(default_factory=dict)


class ReponseRecherche(BaseModel):
    requete: str
    mode_demande: Mode
    mode_effectif: Mode
    filtres: Filtres
    candidats: dict[str, int]
    resultats: list[Resultat]
    avertissements: list[str] = Field(default_factory=list)
    modele: str
    latence_ms: int
