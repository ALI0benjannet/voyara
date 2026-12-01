"""Contrat commun de la collecte des offres (lot 1, à publier le J1 ; plan-collecte-offres.pdf, annexe).

Tous les connecteurs (lot 2 : API officielles, lot 3 : flux des partenaires, lot 4 : scraping autorisé)
renvoient le même objet, `OffreNormalisee`. C'est ce contrat qui permet aux lots d'avancer en parallèle :
le pipeline du lot 1 (normalisation, contrôles, déduplication, file `offres_importees`, publication) ne
connaît que lui.

Les champs sont exactement ceux de l'annexe. Ajouts de ce fichier, validés en équipe :
- les champs optionnels ont la valeur par défaut `None` (un connecteur peut les omettre) ;
- `extra="forbid"` : un champ mal orthographié par un connecteur est refusé au lieu d'être ignoré ;
- validations des seuls invariants qui rendent l'objet incohérent (identifiants vides, prix négatifs,
  promotion supérieure ou égale au prix, fin de promotion avant le début, dates de promotion sans prix).
  Les règles métier (prix > 0 et plausible par type, promotion obligatoirement datée, ville connue…)
  relèvent des contrôles du lot 6, qui rejettent une offre avec un motif au lieu d'une exception ;
- `SourceDonnees`, cité par l'annexe sans définition : une interface minimale que le modèle SQLAlchemy
  `sources_donnees` du lot 1 satisfera tel quel.
"""

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Literal, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field, model_validator

TypeOffre = Literal["sejour", "vol", "voiture", "transfert", "activite"]
Canal = Literal["partenaire", "api", "scraping"]


class OffreNormalisee(BaseModel):
    """Une offre, d'où qu'elle vienne, dans la forme commune attendue par le pipeline du lot 1."""

    model_config = ConfigDict(extra="forbid")

    type_offre: TypeOffre
    source_id: int = Field(..., ge=1)
    ref_externe: str = Field(..., min_length=1)  # identifiant de l'offre chez la source
    source_url: str | None = None
    titre: str = Field(..., min_length=1)
    ville: str | None = None
    prix_dt: float = Field(..., ge=0)  # converti en dinars tunisiens ; 0 permis (activités gratuites)
    prix_promo_dt: float | None = Field(None, ge=0)
    promo_debut: date | None = None
    promo_fin: date | None = None
    valide_jusqu_au: datetime | None = None
    details: dict[str, Any] = Field(default_factory=dict)  # champs propres au type (horaires, étoiles, places…)
    collecte_le: datetime

    @model_validator(mode="after")
    def _promotion_coherente(self) -> "OffreNormalisee":
        if self.prix_promo_dt is not None and self.prix_promo_dt >= self.prix_dt:
            raise ValueError(f"prix promo ({self.prix_promo_dt} DT) supérieur ou égal au prix normal "
                             f"({self.prix_dt} DT)")
        if self.promo_debut and self.promo_fin and self.promo_fin < self.promo_debut:
            raise ValueError(f"fin de promotion ({self.promo_fin}) avant son début ({self.promo_debut})")
        if self.prix_promo_dt is None and (self.promo_debut or self.promo_fin):
            raise ValueError("dates de promotion sans prix promo")
        return self


@runtime_checkable
class SourceDonnees(Protocol):
    """Source de données vue par un connecteur (registre `sources_donnees` du lot 1).

    `configuration` décrit la source sans aucun secret : URL, correspondance des champs, et **le nom** de la
    variable d'environnement qui porte la clé (ex. `{"cle_env": "PARTENAIRE_X_CLE"}`), jamais la clé
    elle-même. Le modèle SQLAlchemy du lot 1 satisfait cette interface s'il expose ces quatre attributs."""

    id: int
    nom: str
    canal: Canal
    configuration: dict[str, Any]


@dataclass(frozen=True)
class SourceDonneesSimple:
    """Implémentation minimale de `SourceDonnees`, pour les tests et les connecteurs avant le lot 1."""

    id: int
    nom: str
    canal: Canal
    configuration: dict[str, Any] = field(default_factory=dict)


class Connecteur(Protocol):
    """Un connecteur par canal : lit la source et renvoie des offres normalisées."""

    canal: Canal

    def collecter(self, source: SourceDonnees) -> list[OffreNormalisee]: ...
