"""Fusion RRF, idf BM25 et normalisation du texte (fonctions pures, étape 5)."""

import math

import pytest

from app.recherche.moteur import fusion_rrf, idf_bm25
from app.recherche.texte import normaliser_fts


def test_formule_rrf():
    fusion = dict(fusion_rrf({"bm25": [10, 20, 30], "vecteur": [20, 40]}, k=60))
    assert fusion[20] == pytest.approx(1 / 62 + 1 / 61)
    assert fusion[10] == pytest.approx(1 / 61)
    assert fusion[40] == pytest.approx(1 / 62)
    assert fusion[30] == pytest.approx(1 / 63)


def test_ordre_rrf_et_document_dans_une_seule_liste():
    ordre = [i for i, _ in fusion_rrf({"bm25": [10, 20, 30], "vecteur": [20, 40]}, k=60)]
    assert ordre[0] == 20  # présent dans les deux listes
    assert set(ordre) == {10, 20, 30, 40}


def test_egalite_departagee_par_meilleur_rang_puis_id():
    # 1 (rangs 1 et 3) et 3 (rangs 3 et 1) : même score, même meilleur rang → plus petit id d'abord ;
    # 2 (rangs 2 et 2) : 2/62 < 1/61 + 1/63, un document classé 1er une fois passe devant.
    ordre = [i for i, _ in fusion_rrf({"a": [1, 2, 3], "b": [3, 2, 1]}, k=60)]
    assert ordre == [1, 3, 2]
    scores = dict(fusion_rrf({"a": [1, 2, 3], "b": [3, 2, 1]}, k=60))
    assert scores[1] == pytest.approx(scores[3])


def test_k_attenue_l_avantage_du_premier_rang():
    for k in (1, 60):
        s = dict(fusion_rrf({"a": [1, 2]}, k=k))
        assert s[1] / s[2] == pytest.approx((k + 2) / (k + 1))
    assert dict(fusion_rrf({"a": [1, 2]}, k=1))[1] / dict(fusion_rrf({"a": [1, 2]}, k=1))[2] > 1.4


def test_listes_vides():
    assert fusion_rrf({"bm25": [], "vecteur": []}) == []


def test_idf_bm25_positif_et_decroissant():
    assert idf_bm25(1000, 1) == pytest.approx(math.log(1 + 999.5 / 1.5))
    assert idf_bm25(1000, 1000) > 0  # idf de Lucene : jamais négatif
    assert idf_bm25(1000, 1) > idf_bm25(1000, 10) > idf_bm25(1000, 500)


def test_normalisation_arabe_et_apostrophes():
    assert normaliser_fts("مُتْحَفُ") == "متحف"  # diacritiques retirés
    assert normaliser_fts("أحمد إلى آخر") == "احمد الي اخر"  # formes de l'alif, alif maqsura
    assert normaliser_fts("مـــدينة") == "مدينه"  # tatweel retiré, ta marbuta unifiée
    assert normaliser_fts("L'Île  de   Djerba") == "l île de djerba"
