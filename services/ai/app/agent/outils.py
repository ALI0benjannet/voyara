"""Contrat des 9 outils de l'agent (étape 8, lot A1) et implémentation des outils disponibles.

Chaque outil a :
- des **arguments** décrits par un modèle Pydantic, dont le JSON Schema est proposé au LLM
  (`definitions_llm`) ;
- une **réponse** toujours enveloppée dans `ResultatOutil` (statut, données, message) : un outil ne
  lève jamais d'exception vers la boucle, le LLM reçoit une erreur lisible et peut corriger.

Les outils appellent les modules existants **sans dupliquer leur logique** :

| Outil                  | Module appelé                                   | État         |
|------------------------|-------------------------------------------------|--------------|
| analyser_demande       | étape 4 — `nlu.extraction.comprendre`           | disponible   |
| rechercher             | étape 5 — `recherche.routes.executer_recherche` | disponible   |
| rechercher_transport   | étape 5 — `transport.routes.executer_transport` | disponible   |
| recommander            | étape 6 — recommandation Top-5 / Top-3          | à brancher   |
| construire_itineraire  | étape 7 — `outils_itineraire.executer_construction` (O3 + A2) | disponible |
| modifier_itineraire    | lot A2 — `outils_memoire.executer_modification` | disponible   |
| justifier_choix        | lot A2 — `outils_memoire.executer_justification`| disponible   |
| obtenir_meteo          | étape 1 — `meteo.obtenir_meteo`                 | disponible   |
| proposer_reservation   | site client — lien vers la page de l'offre      | disponible   |

Un outil « à brancher » répond `statut = "indisponible"` avec un message clair : brancher son module
plus tard ne change ni ses arguments ni le format de sa réponse.

Les outils partagent l'état de la conversation (`ContexteOutils.etat`) : la dernière demande comprise
par `analyser_demande` sert ensuite à `rechercher` et `rechercher_transport` sans que le LLM ait à
recopier tout le JSON (moins de tokens, moins d'erreurs de recopie).
"""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.llm.base import Outil
from app.nlu.schemas import DemandeVoyage

logger = logging.getLogger(__name__)

StatutOutil = Literal["ok", "indisponible", "arguments_invalides", "erreur"]
TypeOffre = Literal["activite", "hebergement", "vol", "voiture", "transfert"]

# Pages du site où le voyageur réserve lui-même (mêmes chemins que le module 2).
PAGES_RESERVATION: dict[str, str] = {"hebergement": "/stays", "vol": "/flights", "voiture": "/car-rentals",
                                     "transfert": "/transfers"}


# =========================================================================== enveloppe et contexte


class ResultatOutil(BaseModel):
    """Réponse de tout outil, renvoyée au LLM puis journalisée."""

    outil: str
    statut: StatutOutil
    donnees: dict[str, Any] | None = None
    message: str | None = None
    duree_ms: int = 0


@dataclass
class ContexteOutils:
    """Ce dont les outils ont besoin, sans dépendre de FastAPI : testable avec des doublures.

    - `state` : l'`app.state` du service (llm, recherche, transport…) ;
    - `session` : fabrique de sessions SQLAlchemy (`SessionLocal` en production) ;
    - `etat` : mémoire de la conversation partagée par les outils (dernière demande, itinéraire…).
    """

    state: Any
    session: Callable[[], AbstractContextManager]
    date_reference: date
    langue: Literal["fr", "en", "ar"] | None = None
    methode_nlu: Literal["regles", "hybride"] = "hybride"
    delai_nlu_s: float | None = None
    etat: dict[str, Any] = field(default_factory=dict)

    @property
    def demande(self) -> DemandeVoyage | None:
        return self.etat.get("demande")


Executeur = Callable[[BaseModel, ContexteOutils], Awaitable[ResultatOutil]]


@dataclass(frozen=True)
class DefinitionOutil:
    nom: str
    description: str
    arguments: type[BaseModel]
    executer: Executeur
    disponible: bool = True
    # Module qui fournira l'outil s'il n'est pas encore disponible (message au LLM et au rapport).
    module_attendu: str | None = None


# =========================================================================== arguments (contrat)


class _Arguments(BaseModel):
    # Un champ inattendu est refusé : le LLM reçoit `arguments_invalides` et corrige son appel.
    model_config = ConfigDict(extra="forbid")


class ArgsAnalyserDemande(_Arguments):
    texte: str = Field(..., min_length=1, max_length=2000,
                       description="Demande du voyageur, telle qu'il l'a écrite (fr, en, ar ou darija).")


class ArgsRechercher(_Arguments):
    texte: str | None = Field(None, min_length=1, max_length=500,
                              description="Texte libre à chercher. Vide : la dernière demande analysée est utilisée.")
    villes: list[str] = Field(default_factory=list, max_length=5, description="Villes où chercher (ex. Djerba).")
    sources: list[Literal["activite", "hebergement", "poi"]] = Field(
        default_factory=list, description="Types de lieux ; vide = tous.")
    prix_max: float | None = Field(None, ge=0, description="Prix maximum en DT.")
    k: int = Field(5, ge=1, le=10, description="Nombre de résultats.")


class ArgsRechercherTransport(_Arguments):
    types: list[Literal["vol", "voiture", "transfert"]] | None = Field(
        None, description="Types à chercher pour la dernière demande ; vide = ceux que le voyageur a demandés.")
    vols: list[dict[str, Any]] = Field(default_factory=list, max_length=4, description=(
        "Critères explicites de vol : origine, destination, date (AAAA-MM-JJ), nb_passagers, classe."))
    voitures: list[dict[str, Any]] = Field(default_factory=list, max_length=2, description=(
        "Critères explicites de location : lieu_prise, prise_le, retour_le (ISO 8601), nb_places."))
    transferts: list[dict[str, Any]] = Field(default_factory=list, max_length=4, description=(
        "Critères explicites de transfert : depart, arrivee, date_heure (ISO 8601), nb_passagers, bagages."))
    nb_offres: int = Field(3, ge=1, le=10, description="Offres par recherche.")


class ArgsRecommander(_Arguments):
    sources: list[Literal["activite", "hebergement"]] = Field(default_factory=list)
    inclure_transport: bool = Field(True, description="Ajouter le Top-3 de chaque type de transport demandé.")
    k: int = Field(5, ge=1, le=10)


class ArgsConstruireItineraire(_Arguments):
    utiliser_recommandations: bool = Field(True, description="Partir des dernières recommandations.")


class ArgsModifierItineraire(_Arguments):
    consigne: str = Field(..., min_length=1, max_length=500, description=(
        "Modification demandée, ex. « moins marcher », « pas de voiture », « un vol plus tôt »."))


class ArgsJustifierChoix(_Arguments):
    type: TypeOffre
    identifiant: int = Field(..., ge=1, description="Identifiant de l'élément dans l'itinéraire ou les résultats.")


class ArgsObtenirMeteo(_Arguments):
    ville: str = Field(..., min_length=2, max_length=100)
    date_debut: date | None = Field(None, description="Premier jour (AAAA-MM-JJ) ; vide = aujourd'hui.")
    nb_jours: int = Field(3, ge=1, le=7)


class ArgsProposerReservation(_Arguments):
    type: TypeOffre
    identifiant: int = Field(..., ge=1, description="Identifiant de l'offre (source_id ou id de l'offre).")


# =========================================================================== utilitaires


def _ok(nom: str, donnees: dict[str, Any], message: str | None = None) -> ResultatOutil:
    return ResultatOutil(outil=nom, statut="ok", donnees=donnees, message=message)


def _sans_demande(nom: str) -> ResultatOutil:
    return ResultatOutil(outil=nom, statut="arguments_invalides",
                         message="Aucune demande analysée : appeler d'abord analyser_demande, ou fournir des critères.")


# =========================================================================== outils disponibles


async def _analyser_demande(args: ArgsAnalyserDemande, ctx: ContexteOutils) -> ResultatOutil:
    from app.nlu.extraction import comprendre

    reponse = await comprendre(args.texte, ctx.date_reference, client_llm=getattr(ctx.state, "llm", None),
                               methode=ctx.methode_nlu, delai_s=ctx.delai_nlu_s,
                               selecteur=getattr(ctx.state, "selecteur_exemples", None))
    ctx.etat["demande"] = reponse.demande
    if ctx.langue is None and reponse.demande.langue in ("fr", "en", "ar"):
        ctx.langue = reponse.demande.langue
    return _ok("analyser_demande", {
        "demande": reponse.demande.model_dump(mode="json", exclude_none=True),
        "champs_manquants": reponse.champs_manquants,
        "question_clarification": reponse.question_clarification,
        "methode": reponse.methode,
    })


async def _rechercher(args: ArgsRechercher, ctx: ContexteOutils) -> ResultatOutil:
    from app.recherche.routes import executer_recherche
    from app.recherche.schemas import Filtres, RequeteRecherche

    if args.texte is None and ctx.demande is None:
        return _sans_demande("rechercher")
    filtres = Filtres(villes=args.villes, sources=args.sources, prix_max=args.prix_max)
    corps = RequeteRecherche(texte=args.texte, demande=None if args.texte else ctx.demande,
                             filtres=filtres, k=args.k, langue=ctx.langue)
    with ctx.session() as db:
        reponse = await executer_recherche(ctx.state.recherche, db, corps)
    resultats = [{
        "source": r.source, "source_id": r.source_id, "titre": r.titre, "ville": r.ville, "type": r.type,
        "prix_dt": r.prix, "lien": r.lien, "score": r.scores.rrf if r.scores.rrf is not None else r.scores.cosinus,
    } for r in reponse.resultats]
    ctx.etat["derniers_resultats"] = resultats
    return _ok("rechercher", {"resultats": resultats, "mode": reponse.mode_effectif},
               "; ".join(reponse.avertissements) or None)


async def _rechercher_transport(args: ArgsRechercherTransport, ctx: ContexteOutils) -> ResultatOutil:
    from app.transport.criteres import RequeteTransport
    from app.transport.routes import executer_transport

    explicites = bool(args.vols or args.voitures or args.transferts)
    if not explicites and ctx.demande is None:
        return _sans_demande("rechercher_transport")
    corps = RequeteTransport(demande=ctx.demande, types=args.types, vols=args.vols, voitures=args.voitures,
                             transferts=args.transferts, nb_offres=args.nb_offres)
    with ctx.session() as db:
        reponse = await executer_transport(ctx.state.transport, db, corps)
    recherches = [r.model_dump(mode="json", exclude={"rejets_controle"}) for r in reponse.recherches]
    ctx.etat["dernier_transport"] = recherches
    return _ok("rechercher_transport", {"recherches": recherches, "champs_manquants": reponse.champs_manquants},
               "; ".join(reponse.avertissements) or None)


async def _obtenir_meteo(args: ArgsObtenirMeteo, ctx: ContexteOutils) -> ResultatOutil:
    from app.meteo import MeteoIndisponible, obtenir_meteo

    debut = args.date_debut or ctx.date_reference

    def _lire() -> list:
        with ctx.session() as db:
            return obtenir_meteo(db, args.ville, debut, args.nb_jours)

    try:
        jours = await asyncio.to_thread(_lire)
    except MeteoIndisponible as exc:
        return ResultatOutil(outil="obtenir_meteo", statut="indisponible", message=str(exc))
    return _ok("obtenir_meteo", {"ville": jours[0].ville if jours else args.ville, "jours": [{
        "date": j.date.isoformat(), "temp_min": j.temp_min, "temp_max": j.temp_max,
        "precipitations_mm": j.precipitations, "code_meteo": j.code_meteo, "perime": j.perime,
    } for j in jours]})


async def _proposer_reservation(args: ArgsProposerReservation, ctx: ContexteOutils) -> ResultatOutil:
    """Renvoie seulement le lien de la page où le voyageur réserve lui-même : ne crée rien."""
    lien = f"/activities/{args.identifiant}" if args.type == "activite" else PAGES_RESERVATION[args.type]
    return _ok("proposer_reservation", {"type": args.type, "identifiant": args.identifiant, "lien": lien},
               "Lien vers la page de réservation : le voyageur réserve et paie lui-même sur le site.")


async def _modifier_itineraire(args: ArgsModifierItineraire, ctx: ContexteOutils) -> ResultatOutil:
    from app.agent.outils_memoire import executer_modification  # lot A2 : mémoire et versions

    return await executer_modification(args, ctx)


async def _construire_itineraire(args: ArgsConstruireItineraire, ctx: ContexteOutils) -> ResultatOutil:
    from app.agent.outils_itineraire import executer_construction  # étape 7 (O3) + mémoire (A2), branché par A4

    return await executer_construction(args, ctx)


async def _justifier_choix(args: ArgsJustifierChoix, ctx: ContexteOutils) -> ResultatOutil:
    from app.agent.outils_memoire import executer_justification  # lot A2 : composantes enregistrées

    return await executer_justification(args, ctx)


async def _indisponible(args: BaseModel, ctx: ContexteOutils) -> ResultatOutil:  # pragma: no cover — remplacé
    raise NotImplementedError


# =========================================================================== registre


OUTILS: dict[str, DefinitionOutil] = {d.nom: d for d in [
    DefinitionOutil(
        "analyser_demande",
        "Comprend la demande de voyage (destination, durée, budget, voyageurs, préférences, transport) "
        "et la mémorise pour les autres outils. À appeler en premier pour toute nouvelle demande.",
        ArgsAnalyserDemande, _analyser_demande),
    DefinitionOutil(
        "rechercher",
        "Cherche des activités, hébergements et lieux (POI) correspondant à la dernière demande ou à un "
        "texte libre. Renvoie titres, villes, prix en DT et liens réels du catalogue.",
        ArgsRechercher, _rechercher),
    DefinitionOutil(
        "rechercher_transport",
        "Cherche en direct des vols, voitures de location ou transferts disponibles (prix, horaires, "
        "places réels). Utilise la dernière demande ou des critères explicites.",
        ArgsRechercherTransport, _rechercher_transport),
    DefinitionOutil(
        "recommander",
        "Classe les meilleures activités et hébergements (Top-5) et le Top-3 de chaque transport, avec "
        "les raisons de chaque choix.",
        ArgsRecommander, _indisponible, disponible=False, module_attendu="étape 6 (recommandation)"),
    DefinitionOutil(
        "construire_itineraire",
        "Construit l'itinéraire jour par jour sous contraintes (budget, horaires, distances, transport) "
        "et renvoie le planning et le budget ventilé.",
        ArgsConstruireItineraire, _construire_itineraire),
    DefinitionOutil(
        "modifier_itineraire",
        "Modifie le dernier itinéraire selon une consigne (moins marcher, pas de voiture, vol plus tôt…) "
        "et liste les changements.",
        ArgsModifierItineraire, _modifier_itineraire),
    DefinitionOutil(
        "justifier_choix",
        "Explique pourquoi un élément a été choisi, à partir des composantes réelles de son score "
        "(budget, distance, thème, durée, escales…).",
        ArgsJustifierChoix, _justifier_choix),
    DefinitionOutil(
        "obtenir_meteo",
        "Prévisions météo journalières d'une ville (jusqu'à 7 jours) : températures et pluie.",
        ArgsObtenirMeteo, _obtenir_meteo),
    DefinitionOutil(
        "proposer_reservation",
        "Donne le lien de la page du site où le voyageur peut réserver une offre lui-même. Ne réserve et "
        "ne paie jamais.",
        ArgsProposerReservation, _proposer_reservation),
]}

assert len(OUTILS) == 9


def definitions_llm(seulement_disponibles: bool = True) -> list[Outil]:
    """Outils proposés au LLM (format de la couche LLM d'Ali), avec le JSON Schema de leurs arguments.
    Par défaut, un outil pas encore branché n'est pas proposé : le LLM ne peut pas le choisir."""
    return [Outil(d.nom, d.description, d.arguments.model_json_schema())
            for d in OUTILS.values() if d.disponible or not seulement_disponibles]


async def executer_outil(nom: str, arguments: dict[str, Any] | None, ctx: ContexteOutils) -> ResultatOutil:
    """Valide les arguments puis exécute l'outil. Ne lève jamais : toute erreur devient un
    `ResultatOutil` lisible par le LLM, avec la durée d'exécution."""
    debut = time.perf_counter()
    definition = OUTILS.get(nom)
    if definition is None:
        resultat = ResultatOutil(outil=nom, statut="arguments_invalides",
                                 message=f"Outil inconnu. Outils possibles : {', '.join(OUTILS)}.")
    elif not definition.disponible:
        resultat = ResultatOutil(outil=nom, statut="indisponible",
                                 message=f"Outil pas encore disponible (fourni par {definition.module_attendu}).")
    else:
        try:
            args = definition.arguments.model_validate(arguments or {})
        except ValidationError as exc:
            erreurs = "; ".join(f"{'.'.join(map(str, e['loc'])) or 'arguments'} : {e['msg']}" for e in exc.errors())
            resultat = ResultatOutil(outil=nom, statut="arguments_invalides", message=erreurs[:500])
        else:
            try:
                resultat = await definition.executer(args, ctx)
            except ValidationError as exc:  # critères explicites mal formés (vols, voitures…)
                resultat = ResultatOutil(outil=nom, statut="arguments_invalides", message=str(exc)[:500])
            except Exception as exc:  # noqa: BLE001 — la boucle doit toujours recevoir une réponse
                logger.exception("Outil %s en échec", nom)
                resultat = ResultatOutil(outil=nom, statut="erreur",
                                         message=f"Erreur interne de l'outil ({type(exc).__name__}).")
    resultat.duree_ms = round((time.perf_counter() - debut) * 1000)
    return resultat
