"""Banc Groq : règles de décision et rythme, testés AVANT toute mesure (aucun appel réseau ni LLM)."""

import pytest

from scripts import banc_groq as bg

REFERENCE = {"nom": "banc-qwen2.5-3b", "modele": "qwen2.5:3b", "f1_api": 0.8507, "p50": 9785, "p95": 11984}


def passage(modele, f1, p50, p95, replis=0, n=29):
    return {"nom": f"groq-{modele}", "modele": modele, "n": n, "replis": replis, "f1_api": f1, "p50": p50, "p95": p95}


def test_choix_du_modele_groq_regle_du_banc():
    retenu, trace = bg.choisir_groq([
        passage("openai/gpt-oss-20b", 0.845, 900, 1500),
        passage("openai/gpt-oss-120b", 0.850, 1400, 2500),
        passage("qwen/qwen3.8-27b", 0.870, 1200, 2000, replis=3),  # 10,3 % de replis : écarté
    ])
    # meilleur F1 éligible 0,850 ; à 0,01 près : 20b (0,845) et 120b → la plus petite p50
    assert retenu["modele"] == "openai/gpt-oss-20b"
    assert any("écarté" in t and "qwen" in t for t in trace)


def test_aucun_groq_eligible():
    retenu, trace = bg.choisir_groq([passage("openai/gpt-oss-20b", 0.9, 900, 1500, replis=5)])
    assert retenu is None and "Ollama reste par défaut" in trace[-1]


@pytest.mark.parametrize("f1, p95, attendu", [
    (0.8407, 4999, True),    # exactement à 0,01 sous la référence : accepté
    (0.8406, 1000, False),   # juste sous le seuil
    (0.900, 5000, True),     # p95 = 5 s : accepté (≤)
    (0.900, 5001, False),    # trop lent
])
def test_recommandation(f1, p95, attendu):
    ok, trace = bg.recommander(passage("openai/gpt-oss-20b", f1, 800, p95), REFERENCE)
    assert ok is attendu
    assert trace[-1].startswith("→ Groq" if attendu else "→ Ollama")


def test_recommandation_sans_groq():
    ok, trace = bg.recommander(None, REFERENCE)
    assert ok is False and "Ollama" in trace[0]


def test_reference_est_le_passage_publie_du_banc():
    ref = bg.lire_reference()
    assert ref["modele"] == "qwen2.5:3b" and ref["schema"] == "minimal" and ref["jeu"] == "validation"
    assert round(ref["f1_api"], 3) == 0.851


def test_pause_avant_appel():
    assert bg.pause_avant_appel({}, 2000, None) == 0
    assert bg.pause_avant_appel({}, 2000, 0.5) == pytest.approx(1.5)  # 30 requêtes par minute
    assert bg.pause_avant_appel({"jetons_restants": 6000, "remise_jetons_s": 9}, 2000, 3.0) == 0
    # jetons insuffisants : attendre la remise annoncée (depuis la fin de l'appel précédent) + 0,5 s
    assert bg.pause_avant_appel({"jetons_restants": 1500, "remise_jetons_s": 9}, 2000, 3.0) == pytest.approx(6.5)
    assert bg.pause_avant_appel({"jetons_restants": 100, "remise_jetons_s": None}, 2000, None) == pytest.approx(60.5)


def test_seulement_le_jeu_de_validation():
    demandes = bg.banc.demandes_validation(None)
    assert len(demandes) == 29 and all(d["jeu"] == "validation" for d in demandes)
    assert bg.banc.JEU == "validation"
