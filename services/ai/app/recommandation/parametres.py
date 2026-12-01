"""Paramètres du module 3, lus dans `parametres.toml` (ou `RECO_PARAMETRES_FICHIER`).

Le schéma est volontairement plat et validé : l'étape 10 (back-office) pourra le stocker en base et
le modifier depuis l'admin sans toucher au code du score. Un poids à 0 désactive un critère.
"""

import tomllib
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

FICHIER_DEFAUT = Path(__file__).with_name("parametres.toml")

CRITERES_ACTIVITES = ("pertinence", "themes", "prix", "public", "marche", "distance", "moment", "meteo", "note")
CRITERES_HEBERGEMENTS = ("pertinence", "prix", "profil", "distance", "etoiles")
PRIORITES = ("prix", "equilibre", "confort")
CRITERES_TRANSPORT = {"vol": ("prix", "duree", "escales", "horaires"),
                      "voiture": ("prix", "confort", "lieu"),
                      "transfert": ("prix", "duree", "confort")}


def _verifier_poids(poids: dict[str, float], attendus: tuple[str, ...], nom: str) -> dict[str, float]:
    if set(poids) != set(attendus):
        raise ValueError(f"{nom} : critères attendus {sorted(attendus)}, reçus {sorted(poids)}")
    if any(p < 0 for p in poids.values()) or sum(poids.values()) <= 0:
        raise ValueError(f"{nom} : poids positifs ou nuls, de somme > 0")
    return poids


class Budget(BaseModel):
    model_config = ConfigDict(extra="forbid")

    part_hebergement: float = Field(ge=0, le=1)
    part_repas: float = Field(ge=0, le=1)
    part_activites: float = Field(ge=0, le=1)
    part_deplacements: float = Field(ge=0, le=1)
    activites_par_jour: int = Field(ge=1, le=6)
    taux_change: dict[str, float]

    @model_validator(mode="after")
    def _parts(self) -> "Budget":
        total = self.part_hebergement + self.part_repas + self.part_activites + self.part_deplacements
        if abs(total - 1) > 1e-6:
            raise ValueError(f"les parts du budget doivent faire 1 (somme : {total})")
        return self


class Criteres(BaseModel):
    model_config = ConfigDict(extra="forbid")

    distance_echelle_km: float = Field(gt=0)
    marche_penalite: float = Field(ge=0, le=1)
    note_lissage_m: float = Field(ge=0)
    note_moyenne_a_priori: float = Field(ge=1, le=5)
    pluie_mm: float = Field(ge=0)
    pluie_code_wmo: int
    plage_temp_min: float
    mise_en_garde_seuil: float = Field(ge=0, le=1)


class Mmr(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    lambda_: float = Field(alias="lambda", ge=0, le=1)
    poids_themes: float = Field(ge=0)
    poids_categorie: float = Field(ge=0)
    poids_proximite: float = Field(ge=0)
    proximite_km: float = Field(gt=0)


class Recherche(BaseModel):
    model_config = ConfigDict(extra="forbid")

    candidats: int = Field(ge=5, le=50)


class Transport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nb_options: int = Field(ge=1, le=10)
    heure_depart_min: int = Field(ge=0, le=23)
    heure_arrivee_max: int = Field(ge=0, le=24)
    heure_retour_min: int = Field(ge=0, le=23)
    vol: dict[str, dict[str, float]]
    voiture: dict[str, dict[str, float]]
    transfert: dict[str, dict[str, float]]

    @model_validator(mode="after")
    def _poids(self) -> "Transport":
        for type_, attendus in CRITERES_TRANSPORT.items():
            table = getattr(self, type_)
            if set(table) != set(PRIORITES):
                raise ValueError(f"transport.{type_} : priorités attendues {PRIORITES}")
            for priorite, poids in table.items():
                _verifier_poids(poids, attendus, f"transport.{type_}.{priorite}")
        return self

    def poids(self, type_: str, priorite: str) -> dict[str, float]:
        return getattr(self, type_)[priorite]


class Parametres(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: str
    poids_activites: dict[str, float]
    poids_hebergements: dict[str, float]
    budget: Budget
    criteres: Criteres
    mmr: Mmr
    recherche: Recherche
    transport: Transport

    @field_validator("poids_activites")
    @classmethod
    def _poids_activites(cls, v: dict[str, float]) -> dict[str, float]:
        return _verifier_poids(v, CRITERES_ACTIVITES, "poids_activites")

    @field_validator("poids_hebergements")
    @classmethod
    def _poids_hebergements(cls, v: dict[str, float]) -> dict[str, float]:
        return _verifier_poids(v, CRITERES_HEBERGEMENTS, "poids_hebergements")

    def sans(self, critere: str) -> "Parametres":
        """Copie avec un critère désactivé (poids 0) dans les activités et les hébergements : ablation."""
        copie = self.model_copy(deep=True)
        for table in (copie.poids_activites, copie.poids_hebergements):
            if critere in table:
                table[critere] = 0.0
        return copie


def lire_parametres(chemin: str | Path | None = None) -> Parametres:
    with open(chemin or FICHIER_DEFAUT, "rb") as fichier:
        return Parametres.model_validate(tomllib.load(fichier))


@lru_cache
def parametres_par_defaut() -> Parametres:
    return lire_parametres()
