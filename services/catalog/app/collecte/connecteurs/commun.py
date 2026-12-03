"""Outils communs aux connecteurs du lot 2 : résultat détaillé, appel HTTP avec traduction des erreurs,
conversion des devises en DT, lecture de chemins pointés, configuration en modèle Pydantic.

**Résultat détaillé.** Le contrat (`Connecteur.collecter() -> list[OffreNormalisee]`) est conservé tel quel.
Chaque connecteur du lot 2 offre en plus `collecter_detaille()`, qui renvoie aussi les éléments écartés
(`Rejet` : indice, référence, motif) et le nombre de requêtes : le pipeline du lot 1 peut l'appeler pour
remplir `collectes.rejetees`, et le lot 6 pour ses indicateurs (taux de rejet par source).
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, TypeVar
from zoneinfo import ZoneInfo

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.collecte.contrat import OffreNormalisee
from app.collecte.erreurs import (
    AuthentificationRefusee,
    ConfigurationInvalide,
    DelaiDepasse,
    QuotaAtteint,
    ReponseInvalide,
    RequeteRefusee,
    SourceIndisponible,
)

logger = logging.getLogger(__name__)

FUSEAU_TUNIS = ZoneInfo("Africa/Tunis")
Modele = TypeVar("Modele", bound=BaseModel)


def maintenant_tunis() -> datetime:
    """Heure de collecte, avec fuseau (point 2 du commit du lot 1 : jamais de date sans fuseau à l'expiration)."""
    return datetime.now(FUSEAU_TUNIS)


@dataclass(frozen=True)
class Rejet:
    """Élément reçu mais écarté : sa position dans la réponse, sa référence si elle est lisible, le motif."""

    indice: int | None
    ref_externe: str | None
    motif: str


@dataclass
class ResultatConnecteur:
    offres: list[OffreNormalisee] = field(default_factory=list)
    rejets: list[Rejet] = field(default_factory=list)
    requetes: int = 0
    avertissements: list[str] = field(default_factory=list)  # ex. pagination coupée par max_pages

    @property
    def nb_rejets(self) -> int:
        return len(self.rejets)


def verifier_tous_rejetes(resultat: ResultatConnecteur, nom_source: str) -> None:
    """Des éléments reçus, tous invalides : la source est inutilisable, la collecte échoue."""
    if resultat.rejets and not resultat.offres:
        premier = resultat.rejets[0]
        raise ReponseInvalide(f"{nom_source} : les {len(resultat.rejets)} éléments reçus sont tous invalides "
                              f"(premier motif : {premier.motif})")


class TauxChange(BaseModel):
    """Taux de conversion vers le dinar, à une date fixée (taux de référence BCT), recopiés dans chaque offre."""

    model_config = ConfigDict(extra="forbid")

    date: date
    source: str = Field(..., min_length=1)
    taux: dict[str, float]  # 1 unité de la devise = `taux` DT

    def en_dt(self, montant: float, devise: str) -> float:
        devise = devise.upper()
        if devise == "TND":
            return round(montant, 3)
        valeur = self.taux.get(devise)
        if valeur is None or valeur <= 0:
            raise ValueError(f"devise {devise} absente des taux de change ({self.source}, {self.date})")
        return round(montant * valeur, 3)


def lire_configuration(modele: type[Modele], source: Any) -> Modele:
    """`source.configuration` validée par `modele` ; toute erreur devient `ConfigurationInvalide`."""
    try:
        return modele.model_validate(source.configuration or {})
    except ValidationError as exc:
        raise ConfigurationInvalide(f"configuration de la source « {source.nom} » invalide : "
                                    f"{motif_validation(exc)}") from None


def motif_validation(exc: ValidationError) -> str:
    """Erreurs Pydantic en une ligne lisible : « champ : message ; … »."""
    morceaux = []
    for erreur in exc.errors()[:3]:
        champ = ".".join(str(x) for x in erreur.get("loc", ())) or "objet"
        message = str(erreur.get("msg", "")).removeprefix("Value error, ")
        morceaux.append(f"{champ} : {message}")
    return " ; ".join(morceaux)


def lire_chemin(objet: Any, chemin: str) -> Any:
    """Valeur au chemin pointé (`a.b.0.c`) ; `None` si un maillon manque. Chemin vide : l'objet lui-même."""
    valeur = objet
    for maillon in [m for m in chemin.split(".") if m]:
        if isinstance(valeur, dict):
            valeur = valeur.get(maillon)
        elif isinstance(valeur, list) and maillon.isdigit() and int(maillon) < len(valeur):
            valeur = valeur[int(maillon)]
        else:
            return None
        if valeur is None:
            return None
    return valeur


def _detail_erreur(reponse: httpx.Response) -> str:
    """Titre et message d'erreur renvoyés par la source (format Duffel `errors[]`, sinon `detail`/`message`)."""
    try:
        corps = reponse.json()
    except ValueError:
        return ""
    if isinstance(corps, dict):
        erreurs = corps.get("errors")
        if isinstance(erreurs, list) and erreurs and isinstance(erreurs[0], dict):
            e = erreurs[0]
            texte = " — ".join(str(e[k]) for k in ("title", "message") if e.get(k))
            requete = lire_chemin(corps, "meta.request_id")
            return texte + (f" (requête {requete})" if requete else "")
        for cle in ("detail", "message", "error"):
            if isinstance(corps.get(cle), str):
                return corps[cle]
    return ""


def appeler(client: httpx.Client, nom_source: str, methode: str, url: str, **options: Any) -> Any:
    """Requête HTTP + traduction de chaque échec en `ErreurCollecte`. Renvoie le JSON décodé.

    Aucun nouvel essai automatique : Duffel déconseille de réessayer après 500/502, et le prochain passage du
    planificateur relance la collecte. Les messages ne reprennent jamais les en-têtes (donc jamais la clé)."""
    try:
        reponse = client.request(methode, url, **options)
    except httpx.TimeoutException:
        raise DelaiDepasse(f"{nom_source} : pas de réponse dans le délai") from None
    except httpx.TransportError as exc:
        raise SourceIndisponible(f"{nom_source} : connexion impossible ({type(exc).__name__})") from None

    statut = reponse.status_code
    detail = _detail_erreur(reponse) if statut >= 400 else ""
    suffixe = f" : {detail}" if detail else ""
    if statut in (401, 403):
        raise AuthentificationRefusee(f"{nom_source} : clé refusée (HTTP {statut}){suffixe}")
    if statut == 429:
        reprise = reponse.headers.get("ratelimit-reset") or reponse.headers.get("retry-after")
        raise QuotaAtteint(f"{nom_source} : quota de requêtes atteint (HTTP 429)"
                           + (f", reprise annoncée : {reprise}" if reprise else "") + suffixe, reprise)
    if statut >= 500:
        raise SourceIndisponible(f"{nom_source} : erreur du serveur (HTTP {statut}){suffixe}")
    if statut >= 400:
        raise RequeteRefusee(f"{nom_source} : requête refusée (HTTP {statut}){suffixe}")
    try:
        return reponse.json()
    except ValueError:
        raise ReponseInvalide(f"{nom_source} : la réponse n'est pas du JSON (HTTP {statut})") from None


def creer_client(transport: httpx.BaseTransport | None, delai_s: float,
                 entetes: dict[str, str]) -> httpx.Client:
    return httpx.Client(transport=transport, timeout=delai_s, headers=entetes)


Attendre = Callable[[float], None]
