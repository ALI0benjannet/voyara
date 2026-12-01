"""Route publique du module 2 : `POST /api/ai/rechercher` (via le gateway)."""

import asyncio
import logging

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from voyara_common.auth import TokenIdentity, get_optional_identity
from voyara_common.limiter import limiter

from app.database import get_db
from app.recherche.demande import langue_affichage, texte_depuis_demande, villes_depuis_demande
from app.recherche.schemas import ReponseRecherche, RequeteRecherche

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Recherche (module 2)"])


@router.post("/rechercher", response_model=ReponseRecherche)
@limiter.limit("30/minute")
async def rechercher(
    request: Request,
    corps: RequeteRecherche,
    db: Session = Depends(get_db),
    identite: TokenIdentity | None = Depends(get_optional_identity),
) -> ReponseRecherche:
    """Activités, hébergements et POI pertinents : filtres durs puis BM25 + cosinus e5 fusionnés
    par RRF, avec les scores partiels de chaque résultat. Accepte un texte libre **ou** une
    `DemandeVoyage` (sortie de `POST /api/ai/comprendre`). Sans LLM.

    Tant que le modèle e5 se charge (> 30 s sur CPU), la réponse vient de BM25 seul
    (`mode_effectif = "bm25"` et un avertissement) : jamais de 504."""
    reponse = await executer_recherche(request.app.state.recherche, db, corps)
    logger.info("Recherche : mode=%s effectif=%s resultats=%d latence=%d ms utilisateur=%s", corps.mode,
                reponse.mode_effectif, len(reponse.resultats), reponse.latence_ms,
                identite.user_id if identite else "anonyme")
    return reponse


async def executer_recherche(moteur, db: Session, corps: RequeteRecherche) -> ReponseRecherche:
    """Logique de la route, partagée avec l'outil `rechercher` de l'agent (étape 8) : la demande
    donne le texte, les villes et la langue ; le moteur hybride fait le reste."""
    filtres = corps.filtres
    if corps.demande is not None:
        texte = texte_depuis_demande(corps.demande)
        if not filtres.villes and filtres.latitude is None:
            filtres = filtres.model_copy(update={"villes": villes_depuis_demande(corps.demande)})
        langue = corps.langue or langue_affichage(corps.demande)
    else:
        texte, langue = corps.texte.strip(), corps.langue or "fr"
    resultat = await asyncio.to_thread(moteur.rechercher, db, texte, filtres, corps.k, corps.mode, langue)
    return ReponseRecherche(filtres=filtres, **resultat)
