"""Module 3 : critères du score, agrégation, budget et paramètres (fonctions pures)."""

import re

import pytest

from app.nlu.schemas import DemandeVoyage
from app.recommandation import criteres as cr
from app.recommandation.budget import calculer_budget
from app.recommandation.parametres import (CRITERES_ACTIVITES, Parametres, lire_parametres,
                                           parametres_par_defaut)

P = parametres_par_defaut()


def demande(**champs) -> DemandeVoyage:
    return DemandeVoyage(**champs)


# --- Paramètres -------------------------------------------------------------------------------------

def test_parametres_par_defaut_valides_et_normalises():
    assert set(P.poids_activites) == set(CRITERES_ACTIVITES)
    assert sum(P.poids_activites.values()) == pytest.approx(1.0)
    assert sum(P.poids_hebergements.values()) == pytest.approx(1.0)
    for type_ in ("vol", "voiture", "transfert"):
        for priorite in ("prix", "equilibre", "confort"):
            assert sum(P.transport.poids(type_, priorite).values()) == pytest.approx(1.0)


def test_parametres_refusent_un_critere_inconnu_ou_des_parts_fausses(tmp_path):
    brut = P.model_dump(by_alias=True)
    brut["poids_activites"]["popularite"] = 0.1
    with pytest.raises(ValueError):
        Parametres.model_validate(brut)
    brut = P.model_dump(by_alias=True)
    brut["budget"]["part_repas"] = 0.9
    with pytest.raises(ValueError):
        Parametres.model_validate(brut)


def test_sans_un_critere_met_son_poids_a_zero_sans_toucher_l_original():
    sans_meteo = P.sans("meteo")
    assert sans_meteo.poids_activites["meteo"] == 0 and P.poids_activites["meteo"] > 0


def test_lire_parametres_depuis_un_fichier(tmp_path):
    fichier = tmp_path / "p.toml"
    texte = open(lire_parametres.__globals__["FICHIER_DEFAUT"], encoding="utf-8").read()
    fichier.write_text(re.sub(r'^version = ".*"$', 'version = "essai"', texte, count=1, flags=re.M), encoding="utf-8")
    assert lire_parametres(fichier).version == "essai"


# --- Critères des activités --------------------------------------------------------------------------

def test_pertinence_normalisee_par_le_meilleur_et_repli_par_rang():
    assert cr.pertinence(0.02, 3, 0.04).valeur == pytest.approx(0.5)
    assert cr.pertinence(None, 1, None).valeur == pytest.approx(1.0)


def test_themes_non_applicable_sans_preference_et_proportion_sinon():
    assert cr.themes(["plage"], []).valeur is None
    assert cr.themes([], ["plage"]).valeur is None
    assert cr.themes(["plage"], ["plage", "culture"]).valeur == pytest.approx(0.5)
    assert cr.themes(["plage", "culture"], ["plage", "culture", "nature"]).valeur == 1.0
    assert cr.themes(["desert"], ["plage"]).valeur == 0.0


def test_public_amis_correspond_a_groupe_et_famille_avec_enfants():
    assert cr.public(["groupe"], demande(type_voyage="amis")).valeur == 1.0
    assert cr.public(["couple"], demande(type_voyage="famille")).valeur == 0.0
    assert cr.public(["enfants"], demande(type_voyage="famille", nb_adultes=2, nb_enfants=1)).valeur == 1.0
    assert cr.public(["famille"], demande()).valeur is None


def test_marche_penalite_forte_sans_exclusion_sauf_mobilite_reduite_et_niveau_3():
    d = demande(contraintes={"niveau_marche_max": 1})
    c, exclure = cr.marche(2, d, 0.1)
    assert (c.valeur, exclure, c.faits["depasse"]) == (0.1, False, True)
    assert cr.marche(1, d, 0.1)[0].valeur == 1.0
    reduite = demande(contraintes={"niveau_marche_max": 1, "mobilite_reduite": True})
    assert cr.marche(3, reduite, 0.1)[1] is True
    assert cr.marche(2, reduite, 0.1)[1] is False
    assert cr.marche(3, demande(), 0.1)[0].valeur is None
    assert cr.marche(3, demande(type_voyage="famille"), 0.1)[0].valeur == 0.5


def test_prix_ratio_sans_falaise():
    assert cr.prix(20, None).valeur is None
    assert cr.prix(20, 25).valeur == 1.0
    assert cr.prix(50, 25).valeur == pytest.approx(0.5)
    assert cr.prix(500, 25).valeur == pytest.approx(0.05)
    assert cr.prix(50, 25).faits["ecart"] == 25


def test_distance_decroit_et_non_applicable_sans_reference():
    assert cr.distance(0, 5, "centre:Djerba").valeur == 1.0
    assert cr.distance(5, 5, "centre:Djerba").valeur == pytest.approx(0.5)
    assert cr.distance(3, 5, None).valeur is None


def test_moment_selon_horaires_demandes_ou_enfants():
    soir = demande(contraintes={"horaires": "coucher du soleil"})
    assert cr.moment("soir", soir).valeur == 1.0
    assert cr.moment("indifferent", soir).valeur == 0.7
    assert cr.moment("matin", soir).valeur == 0.2
    assert cr.moment("soir", demande(type_voyage="famille")).valeur == 0.6
    assert cr.moment("soir", demande(type_voyage="couple")).valeur is None


def test_meteo_pluie_favorise_l_interieur_et_froid_penalise_la_plage():
    pluie = cr.ResumeMeteo("Djerba", 4, 2, 24.0)
    assert cr.meteo(True, [], pluie, 20).valeur == pytest.approx(0.8)
    assert cr.meteo(False, [], pluie, 20).valeur == pytest.approx(0.6)
    beau_froid = cr.ResumeMeteo("Djerba", 3, 0, 17.0)
    assert cr.meteo(False, ["plage"], beau_froid, 20).valeur == pytest.approx(0.6)
    assert cr.meteo(False, ["culture"], beau_froid, 20).valeur == 1.0
    assert cr.meteo(False, [], None, 20).valeur is None


def test_note_lissage_bayesien():
    sans_avis = cr.note(None, 5, 4.0)
    assert sans_avis.valeur == pytest.approx(0.75) and sans_avis.faits["nb_avis"] == 0
    un_avis = cr.note({"moyenne": 1.0, "nb_avis": 1}, 5, 4.0)  # (1 + 20) / 6 = 3,5
    assert un_avis.valeur == pytest.approx(0.625)
    beaucoup = cr.note({"moyenne": 5.0, "nb_avis": 95}, 5, 4.0)  # (475 + 20) / 100 = 4,95
    assert beaucoup.valeur == pytest.approx(0.9875)


# --- Hébergements -----------------------------------------------------------------------------------

def test_exclusions_hebergement_faits_du_catalogue():
    famille = demande(nb_adultes=2, nb_enfants=2)
    assert cr.exclusion_hebergement({"capacite": 2}, famille, 4) == "capacite"
    assert cr.exclusion_hebergement({"capacite": 4, "equipements": ["spa", "adultes uniquement"]}, famille, 4) \
        == "adultes_uniquement"
    assert cr.exclusion_hebergement({"capacite": 2, "equipements": ["adultes uniquement"]},
                                    demande(nb_adultes=2), 2) is None


def test_profil_et_etoiles():
    famille = demande(type_voyage="famille")
    assert cr.profil(["piscine", "club enfants", "wifi"], famille).valeur == 1.0
    assert cr.profil(["spa", "adultes uniquement"], famille).valeur == 0.0
    assert cr.profil(["wifi"], demande()).valeur is None
    assert cr.etoiles(4).valeur == pytest.approx(0.8) and cr.etoiles(None).valeur is None


# --- Agrégation -------------------------------------------------------------------------------------

def test_agreger_renormalise_sur_les_criteres_applicables():
    comp = {"a": cr.Composante(1.0), "b": cr.Composante(0.0), "c": cr.Composante(None)}
    score, detail = cr.agreger(comp, {"a": 0.3, "b": 0.1, "c": 0.6})
    assert score == pytest.approx(0.75)
    assert detail["a"]["poids"] == pytest.approx(0.75) and detail["c"]["poids"] == 0.0
    assert sum(d["contribution"] for d in detail.values()) == pytest.approx(score, abs=1e-3)


def test_agreger_ignore_un_critere_a_poids_nul():
    score, _ = cr.agreger({"a": cr.Composante(1.0), "b": cr.Composante(0.0)}, {"a": 0.5, "b": 0.0})
    assert score == 1.0


# --- Budget -----------------------------------------------------------------------------------------

def test_budget_restant_et_cibles():
    d = demande(duree_jours=3, nb_nuits=3, budget_montant=1200, budget_devise="TND", nb_adultes=2)
    b = calculer_budget(d, P.budget)
    assert b.restant_dt == 1200 and b.cible_nuit_dt == pytest.approx(1200 * 0.45 / 3)
    assert b.cible_activite_dt == pytest.approx(1200 * 0.25 / (3 * 2 * 2))


def test_budget_deduit_le_transport_seulement_s_il_est_inclus():
    d = demande(duree_jours=4, budget_montant=1200, budget_devise="TND", nb_adultes=2, budget_inclut_transport=True)
    assert calculer_budget(d, P.budget, transport_dt=752).restant_dt == pytest.approx(448)
    d2 = d.model_copy(update={"budget_inclut_transport": False})
    assert calculer_budget(d2, P.budget, transport_dt=752).restant_dt == 1200


def test_budget_devise_convertie_avec_avertissement_et_sans_budget():
    d = demande(duree_jours=2, budget_montant=100, budget_devise="EUR")
    b = calculer_budget(d, P.budget)
    assert b.total_dt == pytest.approx(340) and any("taux indicatif" in a for a in b.avertissements)
    assert calculer_budget(demande(duree_jours=2), P.budget).cible_activite_dt is None
    assert calculer_budget(demande(budget_illimite=True), P.budget).cible_nuit_dt is None


def test_budget_transport_superieur_au_budget():
    d = demande(duree_jours=2, budget_montant=300, budget_devise="TND", budget_inclut_transport=True)
    b = calculer_budget(d, P.budget, transport_dt=500)
    assert b.restant_dt == 0 and b.avertissements
