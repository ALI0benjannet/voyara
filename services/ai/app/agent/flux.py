"""Interface entre la boucle agentique (lot A1) et l'endpoint en streaming (lot A3).

La boucle (Ons, `boucle.py`) est un générateur asynchrone qui produit des événements au fil du tour :
du texte de l'agent, le début et la fin de chaque appel d'outil, puis la fin du tour. L'endpoint SSE
(`routes.py`) les relaie au site client dès qu'ils arrivent, enregistre les messages et détecte
lui-même les nouvelles versions d'itinéraire (base `voyara_ai`, lot A2) : la boucle n'a pas à
connaître le format SSE ni la mémoire.

Tant que la boucle réelle n'est pas livrée, `simulation.BoucleSimulee` rejoue un scénario fixe en
appelant les VRAIS outils (tests uniquement).
"""

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.agent.outils import ContexteOutils
from app.llm.base import Message


@dataclass(frozen=True)
class Texte:
    """Un morceau de la réponse de l'agent (texte intermédiaire ou final)."""

    morceau: str


@dataclass(frozen=True)
class OutilDebut:
    nom: str
    arguments: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class OutilFin:
    nom: str
    statut: str  # statut de `ResultatOutil` : ok, indisponible, arguments_invalides, erreur
    duree_ms: int = 0
    resume: str | None = None  # message court de l'outil, enregistré dans `messages`


@dataclass(frozen=True)
class Fin:
    """Fin du tour : `texte` est la réponse complète de l'agent (enregistrée comme message)."""

    texte: str
    nb_iterations: int = 0


Evenement = Texte | OutilDebut | OutilFin | Fin


class BoucleAgent(Protocol):
    """Contrat proposé au lot A1 (à valider avec Ons).

    `messages` : historique de la conversation (voyageur et agent), le dernier étant la question en
    cours. `ctx.etat["conversation_id"]` est déjà posé : les outils de mémoire (A2) s'en servent.
    La boucle termine toujours par un `Fin` ; une exception est transformée en événement `erreur`
    par l'endpoint."""

    def executer(self, messages: list[Message], ctx: ContexteOutils) -> AsyncIterator[Evenement]: ...
