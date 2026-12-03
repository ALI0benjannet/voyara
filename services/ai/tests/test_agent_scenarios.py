"""Les 4 scénarios du guide, de bout en bout par la route SSE `POST /api/ai/agent/messages` (étape 8, lot A4).

**Boucle simulée déterministe** (`scripts.scenarios_agent.BoucleScenario`) en attendant la boucle A1 d'Ons :
aucun appel LLM, mais les VRAIS outils (NLU par règles, construction de l'étape 7, mémoire, modifications et
justifications du lot A2). Sources simulées (`itineraire_donnees.SourceParDemande` : activités de Djerba avec
les composantes réelles de l'étape 6, vols Tunis ↔ Djerba, voitures, transferts), planificateur simulé
(solveur O2 pas encore livré), base `voyara_ai` réelle en transaction annulée.

Pour chaque tour : fin sans erreur en 8 itérations au plus, aucune réservation (seul un lien), aucune valeur
inventée (chaque montant, horaire ou vol cité figure dans les résultats d'outils ou le texte du voyageur).
"""

import pytest
from agent_donnees import fabrique, planificateur
from app.agent import memoire as m
from app.agent.routes import fabrique_sessions
from app.main import app
from fastapi.testclient import TestClient
from itineraire_donnees import (
    SEJOURS_DJERBA,
    SourceHebergementSimulee,
    SourceParDemande,
)
from scripts.scenarios_agent import (
    SCENARIOS,
    BoucleScenario,
    Tour,
    controler,
    jouer,
    journal_outils,
    valeurs_inventees,
)
from voyara_common.limiter import limiter

client = TestClient(app)  # sans `with` : pas de lifespan (ni e5, ni Ollama)
PAR_CLE = {s.cle: s for s in SCENARIOS}


@pytest.fixture
def scene(db):
    """Sources, planificateur et sessions simulés ; journal des outils ; limiteur remis à zéro à chaque tour."""
    app.dependency_overrides[fabrique_sessions] = lambda: (lambda: fabrique(db))
    app.state.planificateur = planificateur()
    app.state.source_candidats = SourceParDemande()
    app.state.source_hebergement = SourceHebergementSimulee(SEJOURS_DJERBA[:3])
    app.state.llm = None
    with journal_outils() as journal:
        yield journal
    app.dependency_overrides.clear()
    for nom in ("boucle", "planificateur", "source_candidats", "source_hebergement", "llm"):
        if hasattr(app.state, nom):
            delattr(app.state, nom)
    limiter.reset()


def jouer_scenario(cle, journal):
    resultat = jouer(client, app, PAR_CLE[cle], journal, avant_tour=limiter.reset)
    for tour in resultat.tours:
        assert tour.controles["fin"], tour.evenements[-1]
        assert tour.controles["iterations_ok"], tour.controles["iterations"]
        assert tour.controles["aucune_reservation"]
        assert tour.controles["valeurs_inventees"] == [], (tour.texte_agent, tour.controles["valeurs_inventees"])
        assert tour.controles["outils_en_echec"] == [], [(a["nom"], a["message"]) for a in tour.appels]
    assert resultat.reussi
    # Les scripts de référence remplissent le critère « vraiment réussi » (outil clé + version) à chaque tour.
    assert resultat.vraiment == (True, [])
    return resultat


def _outil(tour, nom):
    return next(a for a in tour.appels if a["nom"] == nom)


# --------------------------------------------------------------------------- scénario 1 : planifier


def test_scenario_1_planifier(scene, db):
    r = jouer_scenario("planifier", scene)
    (tour,) = r.tours
    assert tour.controles["outils"] == ["analyser_demande", "construire_itineraire", "proposer_reservation"]
    assert [v["version"] for v in tour.versions] == [1]
    version = tour.versions[0]
    assert version["origine"] == "construction" and version["version_precedente"] == 0
    itin = version["itineraire"]
    assert itin["demande"]["destination"] == "Djerba" and itin["demande"]["type_voyage"] == "famille"
    assert len(itin["jours"]) == 3
    assert sum(e["type"] == "activite" for j in itin["jours"] for c in j["creneaux"] for e in c["etapes"]) > 0
    # Ordre des événements : conversation, outils, version juste après construire_itineraire, fin.
    ordre = [n if n != "outil" else f"{d['etat']}:{d['nom']}" for n, d in tour.evenements if n != "texte"]
    assert ordre == ["conversation", "debut:analyser_demande", "fin:analyser_demande",
                     "debut:construire_itineraire", "fin:construire_itineraire", "itineraire_mis_a_jour",
                     "debut:proposer_reservation", "fin:proposer_reservation", "fin"]
    # Réponse construite à partir des résultats : total et hébergement repris tels quels.
    construction = _outil(tour, "construire_itineraire")["donnees"]
    assert f"{construction['budget']['total']:.2f} DT" in tour.texte_agent
    assert construction["hebergement"]["titre"] in tour.texte_agent
    # Persisté : la conversation relue par la route GET a la version 1.
    lue = client.get(f"/api/ai/agent/conversations/{r.conversation_id}").json()
    assert lue["version"] == 1 and lue["itineraire"] == itin


# --------------------------------------------------------------------------- scénario 2 : modifier


def test_scenario_2_moins_marcher(scene, db):
    r = jouer_scenario("modifier", scene)
    tour = r.tours[1]
    assert tour.controles["outils"] == ["modifier_itineraire"]
    assert [v["version"] for v in tour.versions] == [2]
    v1, v2 = m.version(db, r.conversation_id, 1), m.version(db, r.conversation_id, 2)
    assert v2.origine == "modification" and v1 is not None  # l'ancienne version reste consultable
    assert v2.itineraire.demande.contraintes.niveau_marche_max < (v1.itineraire.demande.contraintes.niveau_marche_max
                                                                 or 4)
    changements = _outil(tour, "modifier_itineraire")["donnees"]["changements"]
    retirees = [e["titre"] for e in changements["etapes"] if e["nature"] == "retiree"]
    assert retirees, "aucune activité remplacée"
    for titre in retirees:
        assert titre in tour.texte_agent  # les changements sont listés au voyageur
    assert "version 2" in tour.texte_agent


# --------------------------------------------------------------------------- scénario 3 : justifier


def test_scenario_3_justifier_activite_et_vol(scene, db):
    r = jouer_scenario("justifier", scene)
    activite, vol = r.tours[1], r.tours[2]
    for tour, type_ in ((activite, "activite"), (vol, "vol")):
        assert tour.controles["outils"] == ["justifier_choix"] and tour.versions == []
        justification = _outil(tour, "justifier_choix")["donnees"]
        assert justification["type"] == type_ and justification["composantes"]
        for phrase in justification["phrases"]["fr"]:
            assert phrase in tour.texte_agent  # réponse construite à partir de justifier_choix
    # Le vol justifié est bien celui de l'itinéraire.
    v = m.derniere_version(db, r.conversation_id)
    assert _outil(vol, "justifier_choix")["donnees"]["identifiant"] == v.itineraire.transport["vol_aller"][
        "segments"][0]["id"]


# --------------------------------------------------------------------------- scénario 4 : transport


def test_scenario_4_vol_et_voiture_puis_transferts(scene, db):
    r = jouer_scenario("transport", scene)
    ajout, transferts = r.tours[1], r.tours[2]
    assert ajout.controles["outils"] == ["analyser_demande", "construire_itineraire"]
    assert [v["version"] for v in ajout.versions] == [2]
    v1, v2, v3 = (m.version(db, r.conversation_id, n) for n in (1, 2, 3))
    assert v1.itineraire.transport == {}
    assert {"vol_aller", "vol_retour", "voiture"} <= set(v2.itineraire.transport)
    assert v2.itineraire.budget.vols > 0 and v2.itineraire.budget.location_voiture > 0
    assert v2.itineraire.budget.total != v1.itineraire.budget.total  # budget recalculé
    for offre in _outil(ajout, "construire_itineraire")["donnees"]["offres_transport"]:
        assert offre["nom"] in ajout.texte_agent

    assert transferts.controles["outils"] == ["modifier_itineraire"]
    assert [v["version"] for v in transferts.versions] == [3]
    t3 = v3.itineraire.transport
    assert "voiture" not in t3 and any(c.startswith("transfert") for c in t3)
    assert v3.itineraire.budget.location_voiture == 0 and v3.itineraire.budget.transferts > 0
    assert v3.itineraire.budget.total != v2.itineraire.budget.total
    total = next(b for b in _outil(transferts, "modifier_itineraire")["donnees"]["changements"]["budget"]
                 if b["poste"] == "total")
    assert f"{total['avant']:.2f} DT → {total['apres']:.2f} DT" in transferts.texte_agent


# --------------------------------------------------------------------------- les contrôles eux-mêmes


def test_controle_detecte_une_valeur_inventee(scene, db):
    """Une réponse qui cite un prix et un vol absents des résultats d'outils est refusée."""
    tour = Tour("3 jours à Djerba en famille", [
        ("outil", "analyser_demande", {"texte": "3 jours à Djerba en famille"}), ("outil", "construire_itineraire", {}),
        "Total : 999.99 DT, vol TU999 à 06:15."])
    scenario = type(PAR_CLE["planifier"])("invente", "invente", [tour])
    r = jouer(client, app, scenario, scene, avant_tour=limiter.reset)
    assert sorted(r.tours[0].controles["valeurs_inventees"]) == ["heure 06:15", "nombre 999.99", "vol TU999"]
    assert not r.reussi


def test_boucle_s_arrete_toujours_en_8_iterations(scene, db):
    """Un script qui voudrait appeler 20 outils est coupé : 8 itérations au plus, et le tour finit par `fin`."""
    tour = Tour("Bonjour", [("outil", "obtenir_meteo", {"ville": "Djerba"})] * 20 + ["Fini."])
    scenario = type(PAR_CLE["planifier"])("boucle", "boucle", [tour])
    r = jouer(client, app, scenario, scene, avant_tour=limiter.reset)
    controles = r.tours[0].controles
    assert controles["fin"] and controles["iterations"] == 8 and controles["nb_outils"] == 7


def test_proposer_reservation_ne_renvoie_qu_un_lien(scene, db):
    r = jouer_scenario("planifier", scene)
    reservation = _outil(r.tours[0], "proposer_reservation")
    assert set(reservation["donnees"]) == {"type", "identifiant", "lien"}
    assert reservation["donnees"]["lien"] == "/stays" and "réserve et paie lui-même" in reservation["message"]


def test_valeurs_inventees_formats():
    faits = {"nombres": {1442.39, 3.0}, "heures": {"07:00"}, "vols": {"UG101"}, "dates": {"2026-12-10"}}
    assert valeurs_inventees("UG101 le 2026-12-10 à 07:00, 1 442,39 DT pour 3 jours", faits) == []
    assert valeurs_inventees("UG102 le 2026-12-11 à 08:00, 1 500 DT", faits) == [
        "vol UG102", "date 2026-12-11", "heure 08:00", "nombre 1500"]


def test_boucle_scenario_respecte_le_contrat_boucle_agent():
    """`BoucleScenario` a la même interface que la boucle A1 attendue (`flux.BoucleAgent.executer`)."""
    import inspect

    from app.agent.flux import BoucleAgent

    assert list(inspect.signature(BoucleScenario.executer).parameters) == \
        list(inspect.signature(BoucleAgent.executer).parameters)
    assert controler  # importé : les contrôles sont partagés avec scripts/scenario_demo.py
