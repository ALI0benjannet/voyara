"""Route publique des modules 4 et 5 : `POST /api/ai/itineraire` (étape 7, lot O3)."""

import logging

from fastapi import APIRouter, Depends, HTTPException, Request, status
from voyara_common.auth import TokenIdentity, get_optional_identity
from voyara_common.limiter import limiter

from app.agent.simulation import PlanificateurSimule
from app.itineraire.construction import (
    OptionsConstruction,
    SourceIndisponible,
    construire,
    resume_hebergement,
    resume_transport,
)
from app.itineraire.lieux_etapes import aeroports_de
from app.itineraire.schemas import ReponseItineraire, RequeteItineraire

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Itinéraire et budget (modules 4 et 5)"])


@router.post("/itineraire", response_model=ReponseItineraire)
@limiter.limit("10/minute")
async def construire_itineraire(
    request: Request,
    corps: RequeteItineraire,
    identite: TokenIdentity | None = Depends(get_optional_identity),
) -> ReponseItineraire:
    """Demande de voyage → planning jour par jour (matin, midi, après-midi, soir), transport et budget
    ventilé en 7 postes. Ouvert aux visiteurs anonymes ; un token invalide → 401.

    Les candidats viennent des étapes 5 et 6, le planning du planificateur (`app.state.planificateur` :
    solveur O2, ou simulation en attendant), le budget du lot O1. Un budget trop faible donne une
    solution assouplie avec avertissement, jamais une erreur ; transport ou hébergement indisponibles
    → itinéraire sans eux, avec avertissement ; activités indisponibles → 503."""
    etat = request.app.state
    planificateur = getattr(etat, "planificateur", None) or PlanificateurSimule()
    options = OptionsConstruction(k_activites=corps.k_activites, avec_transport=corps.avec_transport,
                                  avec_hebergement=corps.avec_hebergement, k_hebergements=corps.k_hebergements)
    try:
        resultat = await construire(corps.demande, planificateur, getattr(etat, "source_candidats", None),
                                    getattr(etat, "source_hebergement", None), options,
                                    aeroports=aeroports_de(etat))
    except SourceIndisponible as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    logger.info("Itinéraire : %s, %d jour(s), %d ms, assoupli=%s, sources=%s, utilisateur=%s", resultat.planificateur,
                len(resultat.itineraire.jours), resultat.temps_calcul_ms, resultat.assoupli, resultat.sources,
                identite.user_id if identite else "anonyme")
    return ReponseItineraire(itineraire=resultat.itineraire,
                             hebergement=resume_hebergement(resultat.contexte.hebergement),
                             offres_transport=resume_transport(resultat.itineraire.transport),
                             planificateur=resultat.planificateur,
                             temps_calcul_ms=resultat.temps_calcul_ms, assoupli=resultat.assoupli,
                             leviers=resultat.leviers, sources=resultat.sources)
