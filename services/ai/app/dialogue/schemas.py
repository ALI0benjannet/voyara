"""Contrat du dialogue guidé (étape 9) : `POST /api/ai/planifier/tour`."""

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.nlu.schemas import DemandeVoyage

Format = Literal["lieu", "date", "curseur", "compteurs", "choix_unique", "choix_multiple", "texte_libre"]


class ErreurDialogue(ValueError):
    """Tour refusé (alternance non respectée, réponse invalide) → 409."""


class EtatDialogue(BaseModel):
    """État renvoyé tel quel par le site à chaque tour (le serveur ne garde rien)."""

    model_config = ConfigDict(extra="forbid")

    poses: list[str] = Field(default_factory=list, max_length=8)      # champs demandés, dans l'ordre
    formats: list[str] = Field(default_factory=list, max_length=8)    # format de chaque question posée
    repondus: list[str] = Field(default_factory=list, max_length=8)   # répondus « sans préférence »
    incompris: list[str] = Field(default_factory=list, max_length=8)  # réponses non comprises
    termine: bool = False


class ReponseClient(BaseModel):
    """Réponse à la question en attente : clic(s), valeur(s) ou texte libre (le texte est toujours accepté)."""

    model_config = ConfigDict(extra="forbid")

    champ: str
    choix: list[str] | None = Field(None, max_length=12)
    nombre: float | None = Field(None, gt=0, le=1_000_000)
    adultes: int | None = Field(None, ge=1, le=50)
    enfants: int | None = Field(None, ge=0, le=50)
    ville: str | None = Field(None, max_length=80)
    date_choisie: date | None = None
    sans_limite: bool = False
    texte: str | None = Field(None, max_length=500)


class RequeteTour(BaseModel):
    model_config = ConfigDict(extra="forbid")

    texte: str | None = Field(None, max_length=2000)  # premier tour : la demande libre
    destination_choisie: str | None = Field(None, max_length=80)  # premier tour : ville choisie dans le sélecteur
    demande: DemandeVoyage | None = None  # tours suivants : la demande renvoyée au tour précédent
    etat: EtatDialogue = Field(default_factory=EtatDialogue)
    reponse: ReponseClient | None = None
    date_reference: date | None = None


class Question(BaseModel):
    champ: str
    format: Format
    variante: int  # 0 ou 1 : tournure de la question (traduite par le site)
    texte: str     # tournure française (Swagger, tests, agent)
    choix: list[str] = Field(default_factory=list)       # identifiants (traduits par le site)
    bornes: dict[str, Any] = Field(default_factory=dict)  # curseur / compteurs : min, max, pas, défaut
    numero: int    # 1, 2, 3 ou 4
    maximum: int   # nombre maximal de questions
    reposee: bool = False  # réponse précédente non comprise : même question, autre forme


class LigneRecapitulatif(BaseModel):
    champ: str
    valeur: Any
    par_defaut: bool = False  # valeur choisie par Voyara faute de réponse : le voyageur peut la corriger


class ReponseTour(BaseModel):
    demande: DemandeVoyage
    etat: EtatDialogue
    question: Question | None
    termine: bool
    recapitulatif: list[LigneRecapitulatif] = Field(default_factory=list)
    par_defaut: list[str] = Field(default_factory=list)
    methodes: list[str] = Field(default_factory=list)  # « regles » / « hybride » pour les réponses libres
