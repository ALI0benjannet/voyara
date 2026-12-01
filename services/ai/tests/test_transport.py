"""Transport en direct (étape 5) : dérivation, cache 5 min, dégradation propre, post-contrôle, route.

Catalog simulé par httpx.MockTransport : aucun appel réseau réel.
"""

import asyncio
from datetime import date, datetime

import httpx
import pytest
from fastapi.testclient import TestClient

from app.clients.catalog import ClientCatalog
from app.database import get_db
from app.main import app
from app.nlu.schemas import DemandeVoyage
from app.transport.cache import CacheTTL
from app.transport.criteres import (AVERT_AUCUN_BESOIN, AVERT_PASSAGERS, CriteresTransfert, CriteresVol,
                                    RechercheTransport, aeroports_par_ville, date_retour, deriver_recherches)
from app.transport.service import ServiceTransport
from scripts.evaluer_transport import Controleur

AEROPORTS = {"Djerba": "DJE", "Tunis": "TUN", "Hammamet": "NBE", "Tozeur": "TOE"}
VOL = {"escales": 0, "aeroports_escale": [], "segments": [
    {"id": 1, "compagnie": "Tunisair Express", "numero_vol": "UG1", "aeroport_depart": "TUN",
     "aeroport_arrivee": "DJE", "ville_depart": "Tunis", "ville_arrivee": "Djerba",
     "depart_le": "2026-12-10T08:00:00+01:00", "arrivee_le": "2026-12-10T09:00:00+01:00", "duree_min": 60,
     "classe": "economy", "prix": 150.0, "places_disponibles": 10}],
    "aeroport_depart": "TUN", "aeroport_arrivee": "DJE", "depart_le": "2026-12-10T08:00:00+01:00",
    "arrivee_le": "2026-12-10T09:00:00+01:00", "duree_totale_min": 60, "attente_min": 0, "classe": "economy",
    "places_restantes": 10, "nb_passagers": 2, "prix_par_passager": 150.0, "prix_total": 300.0, "devise": "DT",
    "ecart_jours": 0}


def demande(**champs) -> DemandeVoyage:
    return DemandeVoyage(**({"destination": "Djerba", "ville_depart": "Tunis", "date_debut": date(2026, 12, 10),
                             "duree_jours": 4, "nb_adultes": 2, "nb_enfants": 1} | champs))


# --- Dérivation -----------------------------------------------------------------------

def test_derivation_vol_aller_retour_et_passagers():
    d = demande(besoins_transport={"vol": "oui"}, preferences_transport={"vol_direct": True, "priorite": "prix"})
    recherches, manquants, avert = deriver_recherches(d, AEROPORTS)
    assert manquants == [] and avert == []
    aller, retour = recherches
    assert (aller.cle, aller.criteres.origine, aller.criteres.destination, aller.criteres.date) == \
        ("vol_aller", "TUN", "DJE", date(2026, 12, 10))
    assert (retour.criteres.origine, retour.criteres.destination, retour.criteres.date) == \
        ("DJE", "TUN", date(2026, 12, 13))  # 4 jours = 3 nuits (convention d'équipe) : retour le 13
    assert aller.criteres.nb_passagers == 3 and aller.criteres.escales_max == 0 and aller.criteres.tri == "prix"


def test_derivation_nb_nuits_ville_etrangere_voiture_et_transferts():
    d = demande(destination="Hammamet", ville_depart="Paris", duree_jours=None, nb_nuits=5, nb_adultes=None,
                nb_enfants=None,
                nb_voyageurs=2, besoins_transport={"vol": "oui", "voiture": "oui", "transfert": "oui"},
                preferences_transport={"boite_auto": True})
    recherches, _, _ = deriver_recherches(d, AEROPORTS)
    par_cle = {r.cle: r.criteres for r in recherches}
    assert par_cle["vol_aller"].origine == "Paris" and par_cle["vol_aller"].destination == "NBE"
    assert par_cle["vol_retour"].date == date(2026, 12, 15)
    assert par_cle["voiture"].lieu_prise == "NBE" and par_cle["voiture"].transmission == "automatique"
    assert par_cle["voiture"].retour_le == datetime(2026, 12, 15, 10, 0) and par_cle["voiture"].nb_places == 2
    assert (par_cle["transfert_arrivee"].depart, par_cle["transfert_arrivee"].arrivee) == ("NBE", "Hammamet")
    assert par_cle["transfert_depart"].date_heure == datetime(2026, 12, 15, 10, 0)


@pytest.mark.parametrize("duree_jours, nb_nuits, retour", [
    (4, None, date(2026, 12, 13)),   # séjour de 4 jours, du 10 au 13 : retour le dernier jour
    (4, 4, date(2026, 12, 13)),      # sortie du module 1 pour « 4 jours » (nuits = jours) : duree_jours prioritaire
    (4, 3, date(2026, 12, 13)),
    (1, None, date(2026, 12, 10)),   # aller-retour dans la journée
    (None, 5, date(2026, 12, 15)),   # nuits seules : retour après N nuits
    (None, None, None),
])
def test_date_retour_convention_n_jours_n_moins_1_nuits(duree_jours, nb_nuits, retour):
    assert date_retour(demande(duree_jours=duree_jours, nb_nuits=nb_nuits)) == retour


def test_derivation_champs_manquants_et_avertissements():
    _, manquants, _ = deriver_recherches(demande(ville_depart=None, date_debut=None,
                                                 besoins_transport={"vol": "oui"}), AEROPORTS)
    assert manquants == ["ville_depart", "date_debut"]
    _, manquants, _ = deriver_recherches(demande(duree_jours=None, besoins_transport={"voiture": "oui"}), AEROPORTS)
    assert manquants == ["duree_jours"]
    recherches, _, avert = deriver_recherches(demande(nb_adultes=None, nb_enfants=None), AEROPORTS)
    assert recherches == [] and avert == [AVERT_PASSAGERS, AVERT_AUCUN_BESOIN]
    # Types explicites : cherchés même si le besoin n'a pas été exprimé
    recherches, _, _ = deriver_recherches(demande(), AEROPORTS, types=["transfert"])
    assert [r.cle for r in recherches] == ["transfert_arrivee", "transfert_depart"]


def test_aeroport_le_plus_proche_des_villes():
    pois = [{"iata": "DJE", "latitude": 33.875, "longitude": 10.774},
            {"iata": "NBE", "latitude": 36.077, "longitude": 10.439},
            {"iata": "TUN", "latitude": 36.852, "longitude": 10.232}]
    villes = aeroports_par_ville(pois)
    assert villes["Djerba"] == "DJE" and villes["Hammamet"] == "NBE" and villes["Tunis"] == "TUN"
    assert "Tozeur" not in villes  # > 120 km de tout aéroport connu


# --- Cache ------------------------------------------------------------------------------

def test_cache_ttl_expiration_et_taille():
    temps = [0.0]
    cache = CacheTTL(duree_s=300, max_entrees=2, horloge=lambda: temps[0])
    cache.ecrire("a", 1)
    temps[0] = 299.9
    assert cache.lire("a") == 1
    temps[0] = 300.0
    assert cache.lire("a") is None
    for cle in ("b", "c", "d"):
        cache.ecrire(cle, cle)
    assert len(cache) == 2 and cache.lire("b") is None and cache.lire("d") == "d"


# --- Service ----------------------------------------------------------------------------

def service(gerer, delai_s=8.0, horloge=None) -> tuple[ServiceTransport, list]:
    appels = []

    async def enregistrer(requete):
        appels.append(requete)
        reponse = gerer(requete)
        return await reponse if asyncio.iscoroutine(reponse) else reponse

    catalog = ClientCatalog("http://catalog.test", transport=httpx.MockTransport(enregistrer))
    cache = CacheTTL(horloge=horloge) if horloge else CacheTTL()
    return ServiceTransport(catalog, cache, delai_s), appels


RECHERCHE_VOL = RechercheTransport(cle="vol_1", type="vol", criteres=CriteresVol(
    origine="TUN", destination="DJE", date=date(2026, 12, 10), nb_passagers=2))


@pytest.mark.anyio
async def test_offres_de_catalog_telles_quelles_avec_lien_et_cache():
    temps = [0.0]
    srv, appels = service(lambda r: httpx.Response(200, json={"items": [VOL], "total": 1}), horloge=lambda: temps[0])
    r = await srv.executer_une(RECHERCHE_VOL)
    assert r.statut == "ok" and r.source == "catalog" and r.offres == [VOL | {"lien": "/flights"}]
    assert appels[0].url.params["nb_passagers"] == "2" and appels[0].url.params["size"] == "5"
    assert (await srv.executer_une(RECHERCHE_VOL)).source == "cache" and len(appels) == 1
    temps[0] = 301
    assert (await srv.executer_une(RECHERCHE_VOL)).source == "catalog" and len(appels) == 2


@pytest.mark.anyio
@pytest.mark.parametrize("reponse, statut", [
    (httpx.Response(503), "indisponible"),
    (httpx.Response(404, json={"detail": "Lieu inconnu : Atlantis"}), "lieu_inconnu"),
    (httpx.Response(422, json={"detail": "x"}), "requete_invalide"),
    (httpx.Response(200, json={"items": [], "total": 0}), "vide"),
])
async def test_degradation_propre(reponse, statut):
    srv, _ = service(lambda r: reponse)
    r = await srv.executer_une(RECHERCHE_VOL)
    assert r.statut == statut and r.offres == [] and r.avertissement
    if statut != "vide":
        assert len(srv.cache) == 0  # une erreur n'est jamais mise en cache


@pytest.mark.anyio
async def test_catalog_lent_coupe_par_le_delai():
    async def lent(_):
        await asyncio.sleep(1)
        return httpx.Response(200, json={"items": [VOL], "total": 1})

    srv, _ = service(lent, delai_s=0.05)
    r = await srv.executer_une(RECHERCHE_VOL)
    assert r.statut == "indisponible" and r.offres == [] and "non vérifiés" in r.avertissement


@pytest.mark.anyio
async def test_post_controle_ecarte_une_offre_hors_filtres():
    trop_plein = VOL | {"places_restantes": 1}
    srv, _ = service(lambda r: httpx.Response(200, json={"items": [VOL, trop_plein], "total": 2}))
    r = await srv.executer_une(RECHERCHE_VOL)
    assert len(r.offres) == 1 and r.rejets_controle == 1


@pytest.mark.anyio
async def test_recherches_en_parallele_independantes():
    def gerer(requete):
        if requete.url.path == "/internal/transfers/search":
            return httpx.Response(503)
        return httpx.Response(200, json={"items": [VOL], "total": 1})

    srv, _ = service(gerer)
    transfert = RechercheTransport(cle="transfert_1", type="transfert", criteres=CriteresTransfert(
        depart="DJE", arrivee="Djerba", date_heure=datetime(2026, 12, 10, 12)))
    vol, tr = await srv.executer([RECHERCHE_VOL, transfert])
    assert vol.statut == "ok" and tr.statut == "indisponible"


# --- Contrôleur de l'évaluation : il doit détecter une offre fautive --------------------

def test_controleur_independant_detecte_les_erreurs():
    c = Controleur([{"code_iata": "TUN", "ville": "Tunis"}, {"code_iata": "DJE", "ville": "Djerba"}])
    criteres = {"origine": "Tunis", "destination": "DJE", "date": "2026-12-10", "nb_passagers": 2,
                "tolerance_jours": 0, "escales_max": 0}
    assert c.vol(criteres, VOL) == []
    assert "places" in c.vol(criteres | {"nb_passagers": 11}, VOL | {"nb_passagers": 11, "prix_total": 1650.0})
    assert any(e.startswith("date") for e in c.vol(criteres | {"date": "2026-12-12"}, VOL))
    assert any(e.startswith("destination") for e in c.vol(criteres | {"destination": "TUN"}, VOL))
    assert "prix total" in c.vol(criteres, VOL | {"prix_total": 299.0})
    assert "classe" in c.vol(criteres | {"classe": "business"}, VOL)


# --- Route --------------------------------------------------------------------------------

def test_route_transport(db):
    srv, _ = service(lambda r: httpx.Response(200, json={"items": [VOL], "total": 1}))
    app.state.transport = srv
    app.dependency_overrides[get_db] = lambda: db
    try:
        client = TestClient(app)
        corps = {"demande": {"destination": "Djerba", "ville_depart": "Tunis", "date_debut": "2026-12-10",
                             "duree_jours": 4, "nb_adultes": 2, "besoins_transport": {"vol": "oui"}}}
        r = client.post("/api/ai/transport/rechercher", json=corps)
        assert r.status_code == 200
        reponse = r.json()
        assert [x["cle"] for x in reponse["recherches"]] == ["vol_aller", "vol_retour"]
        assert reponse["recherches"][0]["offres"][0]["lien"] == "/flights"
        assert client.post("/api/ai/transport/rechercher", json={}).status_code == 422
        r = client.post("/api/ai/transport/rechercher", json={"vols": [{"origine": "TUN", "destination": "DJE",
                                                                         "date": "2026-12-10", "nb_passagers": 10}]})
        assert r.status_code == 422  # au plus 9 passagers, comme catalog
    finally:
        del app.state.transport
        app.dependency_overrides.pop(get_db, None)
