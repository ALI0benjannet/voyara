"""Nom et position des étapes (étape 9, frise et carte du site) : `app/itineraire/lieux_etapes.py`.

Tout vient des faits déjà chargés (candidats, offres de transport, POI des aéroports) : on vérifie
qu'aucun nom ni aucune position n'est inventé, et qu'une version enregistrée avant l'étape 9 reste
lisible.
"""

import asyncio
from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from agent_donnees import candidats, demande_avion_voiture
from itineraire_donnees import PLANIFICATEURS, SourceHebergementSimulee, source_complete

from app.agent.planification import id_offre
from app.itineraire.construction import (
    OptionsConstruction,
    construire,
    etapes,
    resume_hebergement,
)
from app.itineraire.lieux_etapes import (
    Position,
    SourceAeroports,
    aeroports_de,
    charger_aeroports,
    nommer_etapes,
)
from app.itineraire.modeles import Itineraire
from app.nlu.schemas import BesoinsTransport

SANS_HEBERGEMENT = OptionsConstruction(avec_hebergement=False)
DJE = Position("Aéroport de Djerba-Zarzis", 33.8750, 10.7755)
TUN = Position("Aéroport de Tunis-Carthage", 36.8510, 10.2272)
AEROPORTS = {"DJE": DJE, "TUN": TUN}


@pytest.fixture(params=PLANIFICATEURS, ids=[nom for nom, _ in PLANIFICATEURS])
def fabrique_planificateur(request):
    return request.param[1]


def _construire(fabrique, demande, aeroports=None):
    return asyncio.run(construire(demande, fabrique(), source_complete(demande), SourceHebergementSimulee(None),
                                  SANS_HEBERGEMENT, aeroports=aeroports))


def _par_type(itineraire: Itineraire, type_: str) -> list:
    return [e for e in etapes(itineraire) if e.type == type_]


def test_activites_portent_le_titre_et_la_position_du_candidat(fabrique_planificateur):
    demande = demande_avion_voiture()
    resultat = _construire(fabrique_planificateur, demande, AEROPORTS)
    par_id = {c["source_id"]: c for c in candidats(demande)}
    activites = _par_type(resultat.itineraire, "activite")
    assert activites, "le scénario doit placer au moins une activité"
    for e in activites:
        c = par_id[e.source_id]
        assert (e.nom, e.latitude, e.longitude) == (c["titre"], c["latitude"], c["longitude"])


def test_vols_nommes_et_places_a_l_aeroport_de_destination(fabrique_planificateur):
    resultat = _construire(fabrique_planificateur, demande_avion_voiture(), AEROPORTS)
    transport = resultat.itineraire.transport
    vols = {e.source_id: e for e in _par_type(resultat.itineraire, "vol")}
    aller, retour = vols[id_offre(transport["vol_aller"])], vols[id_offre(transport["vol_retour"])]
    seg_aller, seg_retour = transport["vol_aller"]["segments"][0], transport["vol_retour"]["segments"][0]
    assert aller.nom == f"{seg_aller['compagnie']} {seg_aller['numero_vol']} (TUN → DJE)"
    assert retour.nom == f"{seg_retour['compagnie']} {seg_retour['numero_vol']} (DJE → TUN)"
    # Aller : on atterrit à Djerba ; retour : on décolle de Djerba. Jamais l'aéroport de Tunis.
    for vol in (aller, retour):
        assert (vol.latitude, vol.longitude) == (DJE.latitude, DJE.longitude)


def test_location_de_voiture_nommee_par_l_agence(fabrique_planificateur):
    resultat = _construire(fabrique_planificateur, demande_avion_voiture(), AEROPORTS)
    voiture = resultat.itineraire.transport["voiture"]
    [prise] = _par_type(resultat.itineraire, "location_voiture")
    assert prise.nom == voiture["agence"]
    assert (prise.latitude, prise.longitude) == (DJE.latitude, DJE.longitude)


def test_transferts_nommes_par_le_vehicule():
    demande = demande_avion_voiture(besoins_transport=BesoinsTransport(vol="oui", voiture="non", transfert="oui"))
    resultat = _construire(PLANIFICATEURS[0][1], demande, AEROPORTS)
    transferts = _par_type(resultat.itineraire, "transfert")
    assert transferts, "le scénario sans voiture doit prévoir des transferts"
    for e in transferts:
        assert e.nom == "berline"
        assert (e.latitude, e.longitude) == (DJE.latitude, DJE.longitude)


def test_aucune_position_inventee_sans_aeroports(fabrique_planificateur):
    resultat = _construire(fabrique_planificateur, demande_avion_voiture(), None)
    for e in etapes(resultat.itineraire):
        if e.type in ("vol", "location_voiture", "transfert"):
            assert e.nom and e.latitude is None and e.longitude is None
        if e.type in ("repas", "detente", "trajet"):
            assert (e.nom, e.latitude, e.longitude) == (None, None, None)


def test_activite_sans_coordonnees_garde_son_nom_seulement(fabrique_planificateur):
    resultat = _construire(fabrique_planificateur, demande_avion_voiture(), AEROPORTS)
    contexte = resultat.contexte.model_copy(update={"candidats_activites": [
        c | {"latitude": None, "longitude": None} for c in resultat.contexte.candidats_activites]})
    brut = resultat.itineraire.model_copy(deep=True)
    for e in etapes(brut):
        e.__dict__.update(nom=None, latitude=None, longitude=None)
    for e in _par_type(nommer_etapes(brut, contexte, AEROPORTS), "activite"):
        assert e.nom and e.latitude is None and e.longitude is None


def test_activite_inconnue_du_contexte_sans_nom():
    resultat = _construire(PLANIFICATEURS[0][1], demande_avion_voiture(), AEROPORTS)
    vide = resultat.contexte.model_copy(update={"candidats_activites": []})
    brut = resultat.itineraire.model_copy(deep=True)
    for e in etapes(brut):
        e.__dict__.update(nom=None, latitude=None, longitude=None)
    for e in _par_type(nommer_etapes(brut, vide, AEROPORTS), "activite"):
        assert (e.nom, e.latitude, e.longitude) == (None, None, None)


def test_version_enregistree_avant_l_etape_9_reste_lisible():
    resultat = _construire(PLANIFICATEURS[0][1], demande_avion_voiture(), AEROPORTS)
    ancien = resultat.itineraire.model_dump(mode="json")
    for jour in ancien["jours"]:
        for creneau in jour["creneaux"]:
            for etape in creneau["etapes"]:
                for champ in ("nom", "latitude", "longitude"):
                    etape.pop(champ)
    relu = Itineraire.model_validate(ancien)
    assert all(e.nom is None for e in etapes(relu))
    assert relu.budget == resultat.itineraire.budget


def test_hebergement_resume_avec_sa_position():
    h = {"source_id": 900, "titre": "Dar Djerba", "prix": 120.0, "attributs": {"capacite": 4}, "lien": "/stays/900",
         "latitude": 33.81, "longitude": 10.85}
    assert resume_hebergement(h) | {} == {"source_id": 900, "titre": "Dar Djerba", "prix_nuit": 120.0, "capacite": 4,
                                          "lien": "/stays/900", "latitude": 33.81, "longitude": 10.85}
    assert resume_hebergement({"titre": "Sans position"})["latitude"] is None


# --------------------------------------------------------------------------- aéroports (POI)


def _fabrique(pois, erreur: Exception | None = None):
    @contextmanager
    def session():
        if erreur:
            raise erreur
        yield SimpleNamespace(scalars=lambda _requete: SimpleNamespace(all=lambda: pois))

    return session


def _poi(nom, iata, lat, lon):
    return SimpleNamespace(nom=nom, tags={"iata": iata} if iata else {}, latitude=lat, longitude=lon)


def test_charger_aeroports_par_code_iata():
    pois = [_poi("Djerba-Zarzis", "dje", 33.875, 10.7755), _poi("Aérodrome sans code", None, 34.0, 9.0)]
    assert charger_aeroports(_fabrique(pois)) == {"DJE": Position("Djerba-Zarzis", 33.875, 10.7755)}


def test_base_indisponible_aucun_aeroport():
    assert charger_aeroports(_fabrique([], RuntimeError("base arrêtée"))) == {}


def test_source_aeroports_garde_le_resultat_et_retente_si_vide():
    appels = []
    pois: list = []

    @contextmanager
    def session():
        appels.append(1)
        yield SimpleNamespace(scalars=lambda _r: SimpleNamespace(all=lambda: list(pois)))

    source = SourceAeroports(session)
    assert source.positions() == {} and len(appels) == 1
    pois.append(_poi("Djerba-Zarzis", "DJE", 33.875, 10.7755))
    assert "DJE" in source.positions() and len(appels) == 2  # vide au démarrage : on retente
    source.positions()
    assert len(appels) == 2  # puis gardé
    assert aeroports_de(SimpleNamespace(aeroports=source)) == source.positions()
    assert aeroports_de(SimpleNamespace()) == {}
