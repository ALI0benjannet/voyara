"""Ce dont l'agent a besoin pour (re)planifier un itinéraire (étape 8, lot A2).

Deux interfaces injectables séparent la mémoire et les modifications des modules qui calculent :

- `Planificateur` : construit un `Itineraire` (contrat O1) à partir d'une demande et d'un contexte.
  En production, le solveur CP-SAT du lot O2 ; en attendant, `simulation.PlanificateurSimule`.
- `SourceCandidats` : fournit des activités classées (étape 6) et le Top-3 d'un transport (étape 6,
  `transport/classement.py`). `SourceCandidatsReelle` appelle ces modules ; les tests utilisent
  `simulation.SourceCandidatsSimulee`.

Remplacer l'une ou l'autre ne change ni `memoire.py`, ni `modifications.py`, ni `justification.py`.

`ContextePlanification` est enregistré avec chaque version d'itinéraire : il garde les candidats avec
leurs composantes de score réelles et les options de transport, ce qui permet de replanifier
(modifications) et d'expliquer (justifications) sans toucher au contrat `Itineraire`.
"""

from collections.abc import Callable
from contextlib import AbstractContextManager
from typing import Any, Literal, Protocol

from pydantic import BaseModel, Field

from app.itineraire.modeles import Itineraire
from app.nlu.schemas import DemandeVoyage

TypeTransport = Literal["vol", "voiture", "transfert"]


class ContextePlanification(BaseModel):
    """Entrées de la planification, enregistrées avec chaque version.

    - `candidats_activites` : activités au format `Recommandation` de l'étape 6 (`source_id`, `titre`,
      `prix`, `score`, `composantes`, `raisons`, `attributs` dont `niveau_marche`, coordonnées…) ;
    - `hebergement` : hébergement retenu, même format, ou None ;
    - `options_transport` : par clé de recherche (`vol_aller`, `vol_retour`, `voiture`,
      `transfert_arrivee`, `transfert_depart`), les options classées par `classer_offres`
      (`rang`, `score`, `composantes`, `raisons`, `offre`) ;
    - `choix_imposes` : par clé, l'identifiant de l'offre que le planificateur DOIT retenir (posé par
      une modification, ex. « un vol plus tôt ») ; une clé absente laisse le choix au planificateur ;
    - `exclus` : `source_id` des activités que le planificateur ne doit pas placer.
    """

    candidats_activites: list[dict[str, Any]] = Field(default_factory=list)
    hebergement: dict[str, Any] | None = None
    options_transport: dict[str, list[dict[str, Any]]] = Field(default_factory=dict)
    choix_imposes: dict[str, int] = Field(default_factory=dict)
    exclus: list[int] = Field(default_factory=list)

    def candidat(self, source_id: int) -> dict[str, Any] | None:
        return next((c for c in self.candidats_activites if c.get("source_id") == source_id), None)

    def candidats_placables(self) -> list[dict[str, Any]]:
        return [c for c in self.candidats_activites if c.get("source_id") not in self.exclus]


class Planificateur(Protocol):
    """Construit l'itinéraire. Doit respecter la demande (dont `niveau_marche_max`, besoins de
    transport), `contexte.exclus` et `contexte.choix_imposes`, et placer dans `Itineraire.transport`
    chaque offre retenue sous sa clé (`vol_aller`, `voiture`…), au format des routes catalog."""

    async def planifier(self, demande: DemandeVoyage, contexte: ContextePlanification) -> Itineraire: ...


class SourceCandidats(Protocol):
    async def activites(self, demande: DemandeVoyage, k: int) -> list[dict[str, Any]]:
        """Activités classées pour la demande (format `Recommandation` de l'étape 6)."""
        ...

    async def transport(self, demande: DemandeVoyage, types: list[TypeTransport]) -> dict[str, list[dict[str, Any]]]:
        """Top-3 classé de chaque recherche de transport dérivée de la demande, par clé."""
        ...


# --------------------------------------------------------------------------- offres


def id_offre(offre: dict[str, Any] | None) -> int | None:
    """Identifiant d'une offre catalog : `id`, ou celui du premier tronçon pour un vol (les offres de
    vol de `/internal/flights/search` n'ont pas d'`id` propre, seulement leurs `segments`)."""
    if not offre:
        return None
    if offre.get("id") is not None:
        return int(offre["id"])
    segments = offre.get("segments") or []
    if segments and segments[0].get("id") is not None:
        return int(segments[0]["id"])
    return None


def nom_offre(offre: dict[str, Any] | None) -> str | None:
    """Compagnie (vol : celle du premier tronçon), agence de location ou type de véhicule."""
    if not offre:
        return None
    segments = offre.get("segments") or []
    return (offre.get("compagnie") or (segments[0].get("compagnie") if segments else None)
            or offre.get("agence") or offre.get("type_vehicule"))


def type_de_cle(cle: str) -> TypeTransport:
    if cle.startswith("vol"):
        return "vol"
    if cle.startswith("voiture"):
        return "voiture"
    return "transfert"


# --------------------------------------------------------------------------- source réelle


class SourceCandidatsReelle:
    """Étapes 5 et 6 réelles : `Recommandeur` (activités) et service transport + `classer_transport`.

    Construite au démarrage du service à partir de `app.state` ; aucune logique dupliquée."""

    def __init__(self, recommandeur: Any, fabrique_session: Callable[[], AbstractContextManager]):
        self.recommandeur = recommandeur
        self.fabrique_session = fabrique_session

    async def activites(self, demande: DemandeVoyage, k: int) -> list[dict[str, Any]]:
        from app.transport.routes import aeroports_connus

        with self.fabrique_session() as db:
            resultat = await self.recommandeur.recommander(db, demande, aeroports_connus(db), k_activites=k,
                                                           k_hebergements=0, avec_transport=False)
        return list(resultat["activites"])

    async def transport(self, demande: DemandeVoyage, types: list[TypeTransport]) -> dict[str, list[dict[str, Any]]]:
        from app.transport.classement import classer_transport
        from app.transport.criteres import RequeteTransport
        from app.transport.routes import executer_transport

        if self.recommandeur.transport is None:
            return {}
        with self.fabrique_session() as db:
            reponse = await executer_transport(self.recommandeur.transport, db,
                                               RequeteTransport(demande=demande, types=list(types)))
        classement = classer_transport(reponse.recherches, demande, self.recommandeur.parametres.transport)
        return {c["cle"]: c["options"] for c in classement if c["options"]}
