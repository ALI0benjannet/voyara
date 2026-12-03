"""Critère « vraiment réussi » des scénarios de l'agent (fixé le 03/12/2026, avant la mesure avec Groq).

Fonction pure : aucun service, aucun LLM.
"""

from scripts.scenarios_agent import OUTILS_CLES, SCENARIOS, vraiment_reussi

PLANIFIER = (["analyser_demande", "construire_itineraire", "proposer_reservation"], 1)


def test_un_critere_par_tour_de_chaque_scenario():
    assert {s.cle: len(s.tours) for s in SCENARIOS} == {cle: len(t) for cle, t in OUTILS_CLES.items()}


def test_planifier_reussi():
    assert vraiment_reussi("planifier", True, [PLANIFIER]) == (True, [])


def test_reussi_affiche_mais_aucun_outil():
    """Le cas visé : le LLM répond poliment sans appeler d'outil, le « réussi » affiché passe."""
    ok, motifs = vraiment_reussi("planifier", True, [([], 0)])
    assert not ok and motifs == ["tour 1 : construire_itineraire non appelé"]


def test_outil_appele_sans_version():
    ok, motifs = vraiment_reussi("planifier", True, [(["analyser_demande", "construire_itineraire"], 0)])
    assert not ok and motifs == ["tour 1 : aucune version d'itinéraire créée"]


def test_modifier_echoue_au_deuxieme_tour():
    ok, motifs = vraiment_reussi("modifier", True, [PLANIFIER, (["analyser_demande"], 0)])
    assert not ok and motifs == ["tour 2 : modifier_itineraire non appelé"]


def test_justifier_n_exige_pas_de_version():
    tours = [PLANIFIER, (["justifier_choix"], 0), (["justifier_choix"], 0)]
    assert vraiment_reussi("justifier", True, tours) == (True, [])


def test_transport_complet_et_reussi_affiche_faux():
    tours = [PLANIFIER, (["analyser_demande", "construire_itineraire"], 1), (["modifier_itineraire"], 1)]
    assert vraiment_reussi("transport", True, tours) == (True, [])
    ok, motifs = vraiment_reussi("transport", False, tours)
    assert not ok and motifs == ["« réussi » affiché faux"]


def test_tours_manquants():
    ok, motifs = vraiment_reussi("modifier", True, [PLANIFIER])
    assert not ok and "1 tour(s) joué(s) sur 2" in motifs
