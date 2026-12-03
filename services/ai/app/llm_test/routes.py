"""Routes publiques de la page TEMPORAIRE « LLM test » (`/api/ai/llm/*`, via le gateway).

Le gateway et le proxy Next coupent à 30 s, et Ollama seul peut dépasser 60 s sur ce poste :
`POST /llm/comprendre` lance le calcul en arrière-plan et rend un identifiant, la page interroge
`GET /llm/comprendre/{id}`. Tout passe par `comprendre()` du module 1, donc par
`ClientLLM.generer` ; chaque méthode LLM a un délai, au-delà duquel la réponse vient des règles.
L'ancien « aperçu des activités » (`POST /llm/activites`) est remplacé à l'étape 6 par la vraie
recommandation : la page appelle directement `POST /api/ai/recommander`.
"""

import logging
from datetime import date, datetime
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field, field_validator

from voyara_common.limiter import limiter

from app.config import settings
from app.llm_test import retours
from app.llm_test.comparaison import comparer_champs, exemples, trouver_exemple
from app.llm_test.resultats import resultats_nlu
from app.llm_test.taches import ERREUR, TERMINE, FilePleine, GestionnaireTaches
from app.nlu.extraction import comprendre
from app.nlu.routes import FUSEAU_TUNIS
from scripts import jeu_nlu

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/llm", tags=["Validation LLM (démo)"])

Methode = Literal["regles", "ollama", "hybride"]
# Nom de la méthode dans la page → nom dans le module 1 (« ollama » = LLM seul, schéma complet).
METHODE_NLU = {"regles": "regles", "ollama": "llm", "hybride": "hybride"}
TEXTE_PRECHAUFFAGE = "préchauffage : séjour à Sousse 3 jours"
PRECHAUFFAGE_VALABLE_S = 25 * 60  # inférieur au keep_alive de 30 min

_gestionnaire = GestionnaireTaches()


def gestionnaire(request: Request) -> GestionnaireTaches:
    return getattr(request.app.state, "llm_test_taches", None) or _gestionnaire


def delais() -> dict[str, float]:
    return {"ollama": settings.LLM_TEST_DELAI_OLLAMA_S, "hybride": settings.LLM_TEST_DELAI_HYBRIDE_S}


def reglages_route() -> dict[str, bool]:
    """Mêmes réglages que `POST /api/ai/comprendre` : la colonne « Hybride » montre ce que fait la
    route, et partage son cache de prompt dans Ollama (sinon chaque appel de la page l'invaliderait)."""
    return {"priorite_regles": settings.NLU_PRIORITE_REGLES, "schema_minimal": settings.NLU_SCHEMA_MINIMAL}


# --- Schémas ----------------------------------------------------------------------

class RequeteLLM(BaseModel):
    texte: str = Field(..., min_length=1, max_length=2000)
    methode: Methode

    @field_validator("texte")
    @classmethod
    def _non_vide(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("texte vide")
        return v.strip()


Besoin = Literal["oui", "non", "indifferent"]


class DemandeEditable(BaseModel):
    """Champs de la demande que la page affiche et laisse corriger (format `attendu` du jeu)."""
    model_config = ConfigDict(extra="ignore")

    destination: str | None = Field(None, max_length=60)
    autres_villes: list[str] = Field(default_factory=list, max_length=10)
    duree_jours: int | None = Field(None, ge=1, le=90)
    budget_montant: float | None = Field(None, ge=0, le=1_000_000)
    nb_voyageurs: int | None = Field(None, ge=1, le=60)
    nb_adultes: int | None = Field(None, ge=0, le=60)
    nb_enfants: int | None = Field(None, ge=0, le=60)
    type_voyage: Literal["famille", "couple", "solo", "amis", "groupe"] | None = None
    preferences: list[Literal[jeu_nlu.THEMES]] = Field(default_factory=list)  # type: ignore[valid-type]
    activites_souhaitees: list[str] = Field(default_factory=list, max_length=15)
    ville_depart: str | None = Field(None, max_length=60)
    vol: Besoin = "indifferent"
    voiture: Besoin = "indifferent"
    transfert: Besoin = "indifferent"


class RequeteSignalement(BaseModel):
    texte: str = Field(..., min_length=1, max_length=2000)
    methode: Methode
    sortie: DemandeEditable
    correction: DemandeEditable
    commentaire: str | None = Field(None, max_length=500)


# --- Mise en forme d'un résultat ------------------------------------------------------

def _resultat(reponse, methode: str, exemple: dict[str, Any] | None) -> dict[str, Any]:
    predit = reponse.demande.vers_attendu()
    methode_eff = reponse.methode
    return {
        "reponse": reponse.model_dump(mode="json"),
        "predit": predit,
        "repli": methode_eff != METHODE_NLU[methode],
        # La route /api/ai/comprendre coupe le LLM à 25 s : signalé quand l'hybride a été plus long.
        "au_dela_delai_api": methode == "hybride" and methode_eff == "hybride"
                             and reponse.latence_ms > settings.NLU_DELAI_LLM_S * 1000,
        "delai_api_s": settings.NLU_DELAI_LLM_S,
        "comparaison": comparer_champs(predit, exemple["attendu"] if exemple else None),
        "exemple": {"id": exemple["id"], "jeu": exemple["jeu"]} if exemple else None,
    }


def _date_reference(exemple: dict[str, Any] | None) -> date:
    # Un exemple annoté est compris à sa date de référence (dates relatives), comme à l'évaluation.
    return date.fromisoformat(exemple["date_reference"]) if exemple else datetime.now(FUSEAU_TUNIS).date()


# --- Routes ----------------------------------------------------------------------

@router.get("/exemples")
def lister_exemples():
    """Demandes relues du jeu NLU : dev (peut servir à corriger les règles) et test (démonstration)."""
    return exemples()


@router.get("/resultats")
def resultats():
    """Scores mesurés à l'étape 4 (docs/ia/resultats/nlu_*.md et .csv)."""
    return resultats_nlu()


@router.post("/prechauffer")
@limiter.limit("10/minute")
async def prechauffer(request: Request):
    """Charge le modèle Ollama (appel hybride neutre, `keep_alive`) ; répond tout de suite :
    `pret`, `chargement`, `erreur`, `injoignable` ou `indisponible`."""
    client = getattr(request.app.state, "llm", None)
    ollama = getattr(client, "ollama", None)
    if client is None or ollama is None:
        return {"ollama": "indisponible", "modele": None}
    g = gestionnaire(request)
    precedent = getattr(request.app.state, "llm_test_prechauffage", None)
    tache = g.obtenir(precedent) if precedent else None
    if tache is not None and tache.etat not in (TERMINE, ERREUR):
        return {"ollama": "chargement", "modele": ollama.modele}
    if tache is not None and tache.etat == TERMINE and (tache.resultat or {}).get("ok") \
            and g.horloge() - (tache.fin or 0) < PRECHAUFFAGE_VALABLE_S:
        return {"ollama": "pret", "modele": ollama.modele}
    if not await ollama.est_joignable():
        return {"ollama": "injoignable", "modele": ollama.modele}

    async def travail():
        rep = await comprendre(TEXTE_PRECHAUFFAGE, datetime.now(FUSEAU_TUNIS).date(), client_llm=client,
                               methode="hybride", delai_s=settings.LLM_TEST_DELAI_PRECHAUFFAGE_S,
                               selecteur=getattr(request.app.state, "selecteur_exemples", None), **reglages_route())
        logger.info("LLM test : préchauffage %s en %d ms", rep.methode, rep.latence_ms)
        return {"ok": rep.methode == "hybride", "latence_ms": rep.latence_ms}

    try:
        nouvelle = g.lancer("prechauffage", travail)
    except FilePleine:
        return {"ollama": "chargement", "modele": ollama.modele}
    request.app.state.llm_test_prechauffage = nouvelle.id
    precedente_ratee = tache is not None and not (tache.resultat or {}).get("ok")
    return {"ollama": "chargement", "modele": ollama.modele, "relance": precedente_ratee}


@router.post("/comprendre")
@limiter.limit("20/minute")
async def lancer_comprendre(request: Request, corps: RequeteLLM):
    """Lance une méthode ; les règles répondent tout de suite, les méthodes LLM en arrière-plan."""
    g = gestionnaire(request)
    client = getattr(request.app.state, "llm", None)
    exemple = trouver_exemple(corps.texte)
    reference = _date_reference(exemple)

    async def travail():
        rep = await comprendre(corps.texte, reference, client_llm=client, methode=METHODE_NLU[corps.methode],
                               delai_s=delais().get(corps.methode),
                               selecteur=getattr(request.app.state, "selecteur_exemples", None), **reglages_route())
        return _resultat(rep, corps.methode, exemple)

    if corps.methode == "regles":
        return g.vue(await g.executer_maintenant("regles", travail))
    try:
        tache = g.lancer(corps.methode, travail)
    except FilePleine:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Trop de calculs LLM en attente, réessayez.")
    return g.vue(tache) | {"delai_s": delais()[corps.methode]}


@router.get("/comprendre/{identifiant}")
@limiter.limit("120/minute")
def etat_comprendre(request: Request, identifiant: str):
    tache = gestionnaire(request).obtenir(identifiant)
    if tache is None or tache.methode == "prechauffage":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Calcul inconnu ou expiré.")
    return gestionnaire(request).vue(tache)


@router.post("/signaler", status_code=status.HTTP_201_CREATED)
@limiter.limit("10/minute")
def signaler(request: Request, corps: RequeteSignalement):
    """Enregistre une erreur signalée (futur jeu de validation). Refusé pour un texte du jeu test."""
    exemple = trouver_exemple(corps.texte)
    if exemple is not None and exemple["jeu"] == "test":
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "Texte du jeu test : il ne doit pas alimenter le jeu de validation.")
    sortie, correction = corps.sortie.model_dump(), corps.correction.model_dump()
    if not retours.champs_corriges(sortie, correction) and not (corps.commentaire or "").strip():
        raise HTTPException(422, "Aucune correction ni commentaire.")
    fichier = getattr(request.app.state, "llm_test_retours", None)
    ligne = retours.enregistrer(corps.texte, corps.methode, sortie, correction, corps.commentaire,
                                exemple["id"] if exemple else None, fichier)
    return {"enregistre": True, "champs_corriges": ligne["champs_corriges"]}
