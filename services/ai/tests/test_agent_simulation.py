"""Corrections de `PlanificateurSimule` (lot A2), trouvées par les tests et l'appel réel de l'étape 7 (01/12/2026).

1. Un vol est placé à la date et à l'heure de son offre : le planning va du jour où part le vol aller au
   jour où part le vol retour (avant, un vol retour postérieur au dernier jour planifié était recalé en
   silence sur le dernier jour, à la même heure, suivi de repas).
2. Voiture « oui » et transfert « oui » : le transfert d'arrivée puis la prise de la voiture s'enchaînent
   (avant : tous deux à arrivée + 30 min, chevauchement trouvé par hypothesis).
"""

import asyncio
from datetime import date, datetime, timedelta

from agent_donnees import (
    DATE_DEBUT,
    PARAMETRES,
    TRANSFERT_ARRIVEE,
    TRANSFERT_DEPART,
    VOITURES,
    VOLS_ALLER,
    VOLS_RETOUR,
    candidats,
    demande_avion_voiture,
)
from app.agent.planification import ContextePlanification
from app.agent.simulation import PlanificateurSimule
from app.nlu.schemas import BesoinsTransport
from app.transport.classement import classer_offres
from itineraire_donnees import _decaler
from itineraire_proprietes import verifier_chevauchements, verifier_fenetre


def _options(demande, decalage_retour=0, transferts=False, voiture=True):
    p = PARAMETRES.transport
    retours = [_decaler(v, decalage_retour) for v in VOLS_RETOUR] if decalage_retour else VOLS_RETOUR
    options = {"vol_aller": classer_offres("vol", "vol_aller", VOLS_ALLER, demande, p),
               "vol_retour": classer_offres("vol", "vol_retour", retours, demande, p)}
    if voiture:
        options["voiture"] = classer_offres("voiture", "voiture", VOITURES, demande, p)
    if transferts:
        options["transfert_arrivee"] = classer_offres("transfert", "transfert_arrivee", TRANSFERT_ARRIVEE, demande, p)
        options["transfert_depart"] = classer_offres("transfert", "transfert_depart", TRANSFERT_DEPART, demande, p)
    return options


def _planifier(demande, options):
    contexte = ContextePlanification(candidats_activites=candidats(demande), options_transport=options)
    return asyncio.run(PlanificateurSimule(date_reference=DATE_DEBUT).planifier(demande, contexte))


def _vols(itineraire):
    return [(j.date, e) for j in itineraire.jours for c in j.creneaux for e in c.etapes if e.type == "vol"]


def _depart(offre):
    return datetime.fromisoformat(offre["depart_le"]).replace(tzinfo=None)


def test_vol_retour_apres_le_dernier_jour_n_est_plus_recale():
    # Séjour de 4 jours (10 → 13) mais vol retour le 14 (option à + 1 jour) : le planning va jusqu'au 14.
    demande = demande_avion_voiture()
    it = _planifier(demande, _options(demande, decalage_retour=1))
    retour = _depart(it.transport["vol_retour"])
    assert retour.date() == date(2026, 12, 14)
    assert it.jours[-1].date == date(2026, 12, 14)
    for jour, vol in _vols(it):
        offre = it.transport["vol_aller" if vol.source_id == it.transport["vol_aller"]["segments"][0]["id"] else "vol_retour"]
        assert (jour, vol.heure_debut) == (_depart(offre).date(), _depart(offre).time())
    verifier_fenetre(it)


def test_vol_retour_avant_le_dernier_jour_aucune_etape_apres():
    # Vol retour le 12 pour un séjour demandé jusqu'au 13 : rien n'est planifié après le décollage.
    demande = demande_avion_voiture()
    it = _planifier(demande, _options(demande, decalage_retour=-1))
    retour = _depart(it.transport["vol_retour"])
    assert it.jours[-1].date == retour.date() == date(2026, 12, 12)
    for jour in it.jours:
        for e in (e for c in jour.creneaux for e in c.etapes):
            if not (e.type == "vol" and e.source_id == it.transport["vol_retour"]["segments"][0]["id"]):
                assert datetime.combine(jour.date, e.heure_debut) < retour, f"{e.type} {e.source_id} après le vol"


def test_voiture_et_transfert_s_enchainent():
    demande = demande_avion_voiture(besoins_transport=BesoinsTransport(vol="oui", voiture="oui", transfert="oui"))
    it = _planifier(demande, _options(demande, transferts=True))
    premier = sorted((e for c in it.jours[0].creneaux for e in c.etapes), key=lambda e: e.heure_debut)
    transfert = next(e for e in premier if e.type == "transfert")
    voiture = next(e for e in premier if e.type == "location_voiture")
    debut_transfert = datetime.combine(DATE_DEBUT, transfert.heure_debut)
    assert datetime.combine(DATE_DEBUT, voiture.heure_debut) == debut_transfert + timedelta(minutes=transfert.duree_min)
    verifier_chevauchements(it)

