"""Exemples few-shot dynamiques (sous-tâche few-shot) et règle de choix du banc. Encodeur simulé (sac de
mots), LLM simulé : aucun modèle chargé, aucun réseau. Les textes du test ne sont jamais affichés."""

import time
from datetime import date

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.llm.ollama import OllamaProvider
from app.nlu import exemples as ex
from app.nlu import prompt
from app.nlu.extraction import AVERTISSEMENT_REPLI, comprendre
from scripts import banc_fewshot as bf
from scripts import jeu_nlu
from tests.test_nlu_extraction import FauxLLM, sortie_llm

REF = date(2026, 11, 9)
TEXTE = "Je vais à Djerba 3 jours avec mes 2 enfants et ma femme, plage et culture"


class FauxEncodeur:
    """Sac de mots haché, normalisé : deux textes qui partagent des mots sont proches."""

    def __init__(self, pret: bool = True, dim: int = 256):
        self.est_pret, self.dim, self.appels = pret, dim, 0

    def charger(self):
        self.est_pret = True

    def encoder_requetes(self, textes):
        self.appels += 1
        sortie = np.zeros((len(textes), self.dim), dtype=np.float32)
        for i, t in enumerate(textes):
            for mot in jeu_nlu.normaliser_activite(t) or ["vide"]:
                sortie[i, hash(mot) % self.dim] += 1.0
        return sortie / np.maximum(np.linalg.norm(sortie, axis=1, keepdims=True), 1e-9)


def selecteur_pret(k: int = 3, **kw) -> ex.SelecteurExemples:
    s = ex.SelecteurExemples(FauxEncodeur(), k, **kw)
    s.preparer()
    return s


# --- Les exemples viennent uniquement du dev ----------------------------------------------------------

def test_reserve_uniquement_dev_sans_test_ni_validation():
    reserve = ex.reserve_dev()
    autres = (jeu_nlu.demandes_du_jeu("test", relues_seulement=False)
              + jeu_nlu.demandes_du_jeu("validation", relues_seulement=False))
    dev = {d["id"] for d in jeu_nlu.demandes_du_jeu("dev")}
    assert len(reserve) == 77 and {d["id"] for d in reserve} == dev
    assert all(d["jeu"] == "dev" and d["statut"] in jeu_nlu.STATUTS_RELUS for d in reserve)
    assert not {d["id"] for d in reserve} & {d["id"] for d in autres}
    assert not {d["texte"].strip() for d in reserve} & {d["texte"].strip() for d in autres}


def test_exemples_choisis_toujours_dans_le_dev_pour_validation_et_test():
    dev = {d["id"] for d in jeu_nlu.demandes_du_jeu("dev")}
    interdits = {d["id"] for d in jeu_nlu.demandes_du_jeu("test", relues_seulement=False)} | \
                {d["id"] for d in jeu_nlu.demandes_du_jeu("validation", relues_seulement=False)}
    for k in (3, 5):
        s = selecteur_pret(k)
        for jeu in ("validation", "test"):
            for d in jeu_nlu.demandes_du_jeu(jeu, relues_seulement=False):
                choisis = s.choisir(d["texte"])
                ids = {c["id"] for c in choisis}
                assert len(choisis) == k and ids <= dev and not ids & interdits, d["id"]  # id seul, jamais le texte


def test_prompt_dynamique_ne_contient_aucun_texte_du_test():
    textes_test = {d["texte"] for d in jeu_nlu.demandes_du_jeu("test", relues_seulement=False)}
    s = selecteur_pret(5)
    for d in jeu_nlu.demandes_du_jeu("validation"):
        _, messages = prompt.construire_messages(d["texte"], minimal=True, exemples=s.choisir(d["texte"]))
        assert not any(m.contenu in textes_test for m in messages[:-1])
        assert len(messages) == 11 and messages[-1].contenu == d["texte"]


# --- Sélecteur ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("k", [2, 6])
def test_k_hors_bornes_refuse(k):
    with pytest.raises(ValueError):
        ex.SelecteurExemples(FauxEncodeur(), k)


def test_ordre_du_moins_proche_au_plus_proche_et_texte_identique_exclu():
    reserve = [{"id": f"G-90{i}", "jeu": "dev", "texte": t} for i, t in enumerate([
        "Djerba plage famille enfants", "Tozeur desert chameau", "Djerba plage", "Sousse musee", "Djerba"])]
    s = selecteur_pret(3, reserve=reserve)
    choisis = s.choisir("Djerba plage famille")
    assert [c["id"] for c in choisis][-1] in ("G-900", "G-902")  # le plus proche en dernier
    assert s.dernier["similarites"] == sorted(s.dernier["similarites"])
    # Une demande identique à un exemple de la réserve ne se voit jamais elle-même.
    assert "G-901" not in [c["id"] for c in s.choisir("Tozeur desert chameau")]
    assert s.dernier["duree_ms"] >= 0 and len(s.dernier["ids"]) == 3


def test_ordre_dans_le_prompt_suit_le_choix():
    s = selecteur_pret(3)
    choisis = s.choisir(TEXTE)
    _, messages = prompt.construire_messages(TEXTE, minimal=True, exemples=choisis)
    assert [m.contenu for m in messages[0:6:2]] == [c["texte"] for c in choisis]


def test_encodeur_pas_pret_repli_none_puis_preparation():
    enc = FauxEncodeur(pret=False)
    s = ex.SelecteurExemples(enc, 3)
    enc.charger = lambda: time.sleep(0.05) or setattr(enc, "est_pret", True)
    assert s.choisir(TEXTE) is None  # n'attend jamais : exemples fixes, préparation lancée en fond
    for _ in range(100):
        if s.etat == "pret":
            break
        time.sleep(0.02)
    assert s.etat == "pret" and len(s.choisir(TEXTE)) == 3


def test_sans_argument_exemples_fixes_inchanges():
    _, fixes = prompt.construire_messages(TEXTE, minimal=True)
    _, explicites = prompt.construire_messages(TEXTE, minimal=True, exemples=prompt.exemples_dev())
    assert [m.contenu for m in fixes] == [m.contenu for m in explicites]
    assert [m.contenu for m in fixes[0:10:2]] == [d["texte"] for d in prompt.exemples_dev()]


# --- comprendre : exemples transmis, replis, délai -----------------------------------------------------

@pytest.mark.anyio
async def test_comprendre_envoie_les_exemples_dynamiques():
    llm, s = FauxLLM(sortie_llm()), selecteur_pret(3)
    rep = await comprendre(TEXTE, REF, client_llm=llm, priorite_regles=True, schema_minimal=True, selecteur=s)
    assert rep.methode == "hybride"
    envoyes = [m.contenu for m in llm.appels[0]["messages"][:-1:2]]
    assert envoyes == [next(d["texte"] for d in s.reserve if d["id"] == i) for i in s.dernier["ids"]]
    assert len(envoyes) == 3


class SelecteurEnPanne:
    dernier = None

    def choisir(self, texte):
        raise RuntimeError("e5 cassé")


class SelecteurLent:
    dernier = None

    def choisir(self, texte):
        time.sleep(0.3)
        return None


@pytest.mark.anyio
async def test_selecteur_en_erreur_exemples_fixes_sans_erreur():
    llm = FauxLLM(sortie_llm())
    rep = await comprendre(TEXTE, REF, client_llm=llm, priorite_regles=True, schema_minimal=True,
                           selecteur=SelecteurEnPanne())
    assert rep.methode == "hybride"
    assert [m.contenu for m in llm.appels[0]["messages"][:-1:2]] == [d["texte"] for d in prompt.exemples_dev()]


@pytest.mark.anyio
async def test_choix_des_exemples_compte_dans_le_delai():
    # 0,3 s de choix + 0,2 s de LLM > 0,4 s de délai → repli sur les règles (la route reste sous 25 s).
    rep = await comprendre(TEXTE, REF, client_llm=FauxLLM(sortie_llm(), attente_s=0.2), delai_s=0.4,
                           priorite_regles=True, schema_minimal=True, selecteur=SelecteurLent())
    assert rep.methode == "regles" and AVERTISSEMENT_REPLI in rep.avertissements
    rep = await comprendre(TEXTE, REF, client_llm=FauxLLM(sortie_llm(), attente_s=0.2), delai_s=0.4,
                           priorite_regles=True, schema_minimal=True)
    assert rep.methode == "hybride"


# --- Service : valeurs par défaut inchangées (démo), route ----------------------------------------------

def test_valeurs_par_defaut_inchangees_pour_la_demo():
    defaut = Settings.model_fields
    assert defaut["NLU_EXEMPLES"].default == "fixes" and defaut["OLLAMA_MODEL"].default == "qwen2.5:3b"
    assert ex.creer_selecteur(Settings(NLU_EXEMPLES="fixes"), FauxEncodeur()) is None


def test_creer_selecteur_si_dynamiques():
    s = ex.creer_selecteur(Settings(NLU_EXEMPLES="dynamiques", NLU_EXEMPLES_K=5), FauxEncodeur())
    assert isinstance(s, ex.SelecteurExemples) and s.k == 5


def test_route_transmet_le_selecteur():
    from app.main import app

    s = selecteur_pret(3)
    app.state.llm, app.state.selecteur_exemples = FauxLLM(sortie_llm()), s
    try:
        r = TestClient(app).post("/api/ai/comprendre", json={"texte": TEXTE, "date_reference": "2026-11-09"})
        assert r.status_code == 200 and r.json()["methode"] == "hybride"
        envoyes = [m.contenu for m in app.state.llm.appels[0]["messages"][:-1:2]]
        assert len(envoyes) == 3 and envoyes[-1] == next(d["texte"] for d in s.reserve if d["id"] == s.dernier["ids"][-1])
    finally:
        del app.state.llm
        app.state.selecteur_exemples = None


def test_durees_ollama_converties_en_ms():
    corps = {"model": "qwen2.5:3b", "message": {"content": "{}"}, "prompt_eval_count": 900, "eval_count": 40,
             "load_duration": 2_000_000, "prompt_eval_duration": 1_500_000_000, "eval_duration": 3_000_000_000}
    r = OllamaProvider("http://x", "qwen2.5:3b", 10)._normaliser(corps, {"type": "object"}, 4600)
    assert r.durees == {"chargement_ms": 2.0, "prompt_ms": 1500.0, "generation_ms": 3000.0}
    assert OllamaProvider("http://x", "qwen2.5:3b", 10)._normaliser({"message": {"content": "{}"}}, {"type": "object"}, 1).durees is None


# --- Règle de choix du banc (testée avant toute mesure) ----------------------------------------------

def config(modele, exemples, k, replis, p50, p95, f1, passages=2, troncature=False):
    cle = bf.cle_config(modele, exemples, k)
    return {"cle": cle, "nom": bf.nom_config(cle), "passages": passages, "n": 58, "replis": replis,
            "troncature": troncature, "p50": p50, "p95": p95, "f1_api": f1}


REF_3B = config("qwen2.5:3b", "fixes", None, 0, 10_000, 12_000, 0.851)


def test_choix_aucune_meilleure_on_garde_l_actuelle():
    configs = [REF_3B, config("qwen2.5:3b", "dynamiques", 3, 0, 9_000, 11_000, 0.851),
               config("qwen2.5:1.5b", "fixes", None, 0, 5_000, 6_000, 0.831)]
    retenue, trace = bf.choisir_configuration(configs)
    assert retenue is None and "on garde l'actuelle" in trace[-1]


def test_choix_replis_et_p95_excluent():
    configs = [REF_3B, config("qwen2.5:3b", "dynamiques", 5, 1, 9_000, 11_000, 0.900),
               config("qwen2.5:3b", "dynamiques", 3, 0, 9_000, 20_001, 0.900)]
    retenue, trace = bf.choisir_configuration(configs)
    assert retenue is None
    assert any("1 replis > 0" in t for t in trace) and any("p95 20.0 s > 20 s" in t for t in trace)


def test_choix_p95_egal_a_20_s_eligible():
    retenue, _ = bf.choisir_configuration([REF_3B, config("qwen2.5:3b", "dynamiques", 3, 0, 9_000, 20_000, 0.870)])
    assert retenue["cle"] == ("qwen2.5:3b", "dynamiques", 3)


def test_choix_a_0_01_pres_la_plus_rapide():
    configs = [REF_3B, config("qwen2.5:3b", "dynamiques", 5, 0, 12_000, 14_000, 0.880),
               config("qwen2.5:1.5b", "dynamiques", 3, 0, 6_000, 7_000, 0.871),
               config("qwen2.5:1.5b", "dynamiques", 5, 0, 7_000, 8_000, 0.869)]
    retenue, _ = bf.choisir_configuration(configs)
    assert retenue["cle"] == ("qwen2.5:1.5b", "dynamiques", 3)


def test_choix_la_tolerance_ne_ramene_jamais_une_config_pas_meilleure():
    # 1.5b fixes est à 0,01 du meilleur et plus rapide, mais pas meilleure que l'actuelle : jamais retenue.
    configs = [REF_3B, config("qwen2.5:3b", "dynamiques", 3, 0, 11_000, 13_000, 0.858),
               config("qwen2.5:1.5b", "fixes", None, 0, 5_000, 6_000, 0.850)]
    retenue, _ = bf.choisir_configuration(configs)
    assert retenue["cle"] == ("qwen2.5:3b", "dynamiques", 3)


def test_choix_egalite_a_3_decimales_pas_meilleure():
    retenue, _ = bf.choisir_configuration([REF_3B, config("qwen2.5:3b", "dynamiques", 3, 0, 5_000, 6_000, 0.8514)])
    assert retenue is None


def test_choix_mesure_incomplete_ou_tronquee_ou_reference_absente():
    configs = [REF_3B, config("qwen2.5:3b", "dynamiques", 3, 0, 9_000, 11_000, 0.9, passages=1),
               config("qwen2.5:3b", "dynamiques", 5, 0, 9_000, 11_000, 0.9, troncature=True)]
    retenue, trace = bf.choisir_configuration(configs)
    assert retenue is None and any("incomplète" in t for t in trace) and any("tronqué" in t for t in trace)
    retenue, trace = bf.choisir_configuration(configs[1:])
    assert retenue is None and "non mesurée" in trace[0]


def test_agreger_deux_passages():
    def passage(rep, f1, latences, replis):
        return {"modele": "qwen2.5:3b", "exemples": "dynamiques", "k": 3, "n": len(latences), "replis": replis,
                "troncature": False, "f1_api": f1, "f1_sans_delai": f1,
                "demandes": [{"latence_totale_ms": l} for l in latences]}
    (c,) = bf.agreger([passage(1, 0.85, [1000, 3000], 0), passage(2, 0.86, [2000, 26000], 1)])
    assert c["passages"] == 2 and c["n"] == 4 and c["replis"] == 1
    assert c["f1_api"] == pytest.approx(0.855) and c["p50"] == 2000 and c["p95"] == 26000


def test_reglages_a_activer():
    assert bf.reglages_a_activer(("qwen2.5:1.5b", "dynamiques", 5)) == {
        "OLLAMA_MODEL": "qwen2.5:1.5b", "NLU_EXEMPLES": "dynamiques", "NLU_EXEMPLES_K": "5"}
    assert bf.reglages_a_activer(("qwen2.5:3b", "fixes", None)) == {"OLLAMA_MODEL": "qwen2.5:3b", "NLU_EXEMPLES": "fixes"}


def test_repli_par_demande():
    lignes = [{"erreur": None, "latence_totale_ms": 25_000}, {"erreur": None, "latence_totale_ms": 25_001},
              {"erreur": "LLMIndisponible", "latence_totale_ms": 100}]
    assert bf.latences_api(lignes) == [False, True, True]


def test_banc_jamais_le_jeu_test(monkeypatch):
    assert bf.JEU == "validation"
    assert {d["jeu"] for d in bf.demandes_validation()} == {"validation"} and len(bf.demandes_validation()) == 29
    # Aucune option ne permet de choisir un autre jeu : argparse refuse `--jeu`.
    monkeypatch.setattr("sys.argv", ["banc_fewshot.py", "passage", "--modele", "qwen2.5:3b", "--exemples", "fixes",
                                     "--repetition", "1", "--jeu", "test"])
    with pytest.raises(SystemExit):
        bf.main()
