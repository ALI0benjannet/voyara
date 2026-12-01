"""Module 3 : diversité MMR et raisons en fr / en / ar."""

import re

import pytest

from app.recommandation import criteres as cr
from app.recommandation.diversite import jaccard, mmr, similarite_activites
from app.recommandation.parametres import parametres_par_defaut
from app.recommandation.raisons import LANGUES, avec_li, generer_raisons, nombre

P = parametres_par_defaut()
SEUIL = P.criteres.mise_en_garde_seuil


def act(ident, themes, categorie, lat, lon, score):
    return {"id": ident, "score": score, "latitude": lat, "longitude": lon,
            "attributs": {"themes": themes, "categorie": categorie}}


# --- MMR --------------------------------------------------------------------------------------------

def test_jaccard():
    assert jaccard(["a", "b"], ["b", "c"]) == pytest.approx(1 / 3)
    assert jaccard([], []) == 0.0


def test_mmr_evite_cinq_plages_identiques():
    plages = [act(i, ["plage"], "Mer", 33.80 + i * 0.001, 10.90, 0.90 - i * 0.01) for i in range(5)]
    musee = act(10, ["culture"], "Culture", 33.87, 10.85, 0.80)
    desert = act(11, ["desert"], "Désert", 33.70, 10.70, 0.75)
    candidats = plages + [musee, desert]
    sim = lambda a, b: similarite_activites(a, b, P.mmr)  # noqa: E731
    # λ = 0,7 (valeur de l'étape 6) : mécanisme de diversité vérifié indépendamment du λ du service.
    retenus = [c["id"] for c, _ in mmr(candidats, lambda c: c["score"], sim, 5, 0.7)]
    assert retenus[0] == 0 and 10 in retenus and 11 in retenus
    assert sum(1 for i in retenus if i < 5) <= 3
    # λ = 1 : classement par score seul (cinq plages)
    assert [c["id"] for c, _ in mmr(candidats, lambda c: c["score"], sim, 5, 1.0)] == [0, 1, 2, 3, 4]


def test_mmr_k_superieur_au_nombre_de_candidats_et_liste_vide():
    assert len(mmr([act(1, [], None, None, None, 0.5)], lambda c: c["score"], lambda a, b: 0, 5, 0.7)) == 1
    assert mmr([], lambda c: 0, lambda a, b: 0, 5, 0.7) == []


def test_similarite_activites_bornee():
    a = act(1, ["plage"], "Mer", 33.8, 10.9, 0)
    assert similarite_activites(a, a, P.mmr) == pytest.approx(1.0)
    b = act(2, ["culture"], "Culture", 36.8, 10.1, 0)
    assert similarite_activites(a, b, P.mmr) == 0.0


# --- Raisons ----------------------------------------------------------------------------------------

def detail_type(**surcharges):
    comp = {"pertinence": cr.Composante(1.0, {"rrf": 0.03, "rang_recherche": 1}),
            "themes": cr.Composante(1.0, {"themes_communs": ["plage", "culture"]}),
            "prix": cr.Composante(1.0, {"prix": 20.0, "cible": 31.25, "ecart": -11.25}),
            "public": cr.Composante(1.0, {"type_voyage": "famille", "public": ["famille"], "adapte": True}),
            "distance": cr.Composante(0.8, {"distance_km": 1.3, "reference": "hebergement:Hôtel Test"}),
            "marche": cr.NA, "moment": cr.NA, "meteo": cr.NA, "note": cr.NA}
    comp.update(surcharges)
    return cr.agreger(comp, P.poids_activites)[1]


def verifier_forme(raisons):
    assert set(raisons) == set(LANGUES)
    nb = {len(v) for v in raisons.values()}
    assert len(nb) == 1 and 2 <= nb.pop() <= 3
    for lg, phrases in raisons.items():
        for phrase in phrases:
            assert phrase.strip() and "{" not in phrase and "}" not in phrase
        if lg == "ar":
            assert all(re.search("[؀-ۿ]", p) for p in phrases)


def test_raisons_dans_les_trois_langues_avec_les_faits():
    raisons = generer_raisons(detail_type(), "activite", SEUIL)
    verifier_forme(raisons)
    assert any("plage" in p for p in raisons["fr"]) and any("beach" in p for p in raisons["en"])
    assert any("الشاطئ" in p for p in raisons["ar"])


def test_mise_en_garde_marche_toujours_presente_quand_le_niveau_depasse():
    detail = detail_type(marche=cr.Composante(0.1, {"niveau": 3, "max": 1, "depasse": True}))
    raisons = generer_raisons(detail, "activite", SEUIL)
    verifier_forme(raisons)
    assert any("Attention" in p and "3/3" in p for p in raisons["fr"])
    assert any("Note:" in p for p in raisons["en"]) and any("تنبيه" in p for p in raisons["ar"])


def test_mise_en_garde_la_plus_couteuse_d_abord():
    detail = detail_type(prix=cr.Composante(0.05, {"prix": 85.0, "cible": 4.25, "ecart": 80.75}),
                         distance=cr.Composante(0.27, {"distance_km": 13.2, "reference": "centre:Djerba"}))
    raisons = generer_raisons(detail, "activite", SEUIL)
    assert any("au-dessus" in p for p in raisons["fr"])
    assert not any("km" in p for p in raisons["fr"])


def test_raisons_minimum_deux_meme_sans_critere_parlant():
    comp = {k: cr.NA for k in P.poids_activites}
    comp["pertinence"] = cr.Composante(0.5, {"rrf": 0.01, "rang_recherche": 9})
    raisons = generer_raisons(cr.agreger(comp, P.poids_activites)[1], "activite", SEUIL)
    verifier_forme(raisons)


def test_raisons_hebergement_prix_par_nuit_et_equipements_traduits():
    comp = {"pertinence": cr.Composante(1.0), "prix": cr.Composante(1.0, {"prix": 150.0, "cible": 180.0, "ecart": -30.0}),
            "profil": cr.Composante(1.0, {"equipements_adaptes": ["club enfants", "piscine"], "type_voyage": "famille"}),
            "distance": cr.NA, "etoiles": cr.Composante(0.8, {"etoiles": 4})}
    raisons = generer_raisons(cr.agreger(comp, P.poids_hebergements)[1], "hebergement", SEUIL)
    verifier_forme(raisons)
    assert any("la nuit" in p for p in raisons["fr"]) and any("kids club" in p for p in raisons["en"])
    assert any("نادي الأطفال" in p for p in raisons["ar"])


def test_nombres_et_preposition_arabe():
    assert nombre(3.45, "fr") == "3,5" and nombre(3.45, "en") == "3.5" and nombre(20.0, "ar") == "20"
    assert avec_li("العائلات") == "للعائلات" and avec_li("مجموعات") == "لـمجموعات"


def test_mise_en_garde_toujours_en_derniere_position():
    comp = {k: cr.NA for k in P.poids_hebergements}
    comp["pertinence"] = cr.Composante(1.0)
    comp["prix"] = cr.Composante(0.1, {"prix": 95.0, "cible": 7.2, "ecart": 87.8})
    raisons = generer_raisons(cr.agreger(comp, P.poids_hebergements)[1], "hebergement", SEUIL)
    verifier_forme(raisons)
    assert "au-dessus" in raisons["fr"][-1] and "above" in raisons["en"][-1]
