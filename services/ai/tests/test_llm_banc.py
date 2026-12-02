"""Banc LLM : options Ollama, schéma minimal, règles de décision du banc (écrites et testées avant
toute mesure). Sans réseau ni base."""

import asyncio
import json
from datetime import date
from types import SimpleNamespace

import httpx
import pytest

from app.llm.base import Message, ReponseLLM
from app.llm.fabrique import creer_client_llm
from app.llm.ollama import OllamaProvider
from app.nlu import prompt as pr
from app.nlu.extraction import comprendre
from app.nlu.schemas import CHAMPS_LLM_MINIMAL, schema_llm_hybride
from scripts import banc_llm as b
from scripts import evaluer_nlu as ev

# --- Options Ollama -------------------------------------------------------------------------------


def requete(**kwargs):
    p = OllamaProvider("http://ollama", "qwen2.5:3b", **kwargs)
    return p.construire_requete([Message("user", "x")], None, None, None, 300, 0.0)


def test_options_absentes_par_defaut():
    options = requete()["options"]
    assert options == {"num_predict": 300, "temperature": 0.0}


def test_num_ctx_et_num_thread_envoyes():
    options = requete(num_ctx=3072, num_thread=6)["options"]
    assert options["num_ctx"] == 3072 and options["num_thread"] == 6


def test_options_envoyees_a_chaque_appel():
    vues = []

    def gerer(req: httpx.Request) -> httpx.Response:
        vues.append(json.loads(req.content)["options"])
        return httpx.Response(200, json={"message": {"content": "{}"}, "model": "qwen2.5:3b", "done_reason": "stop"})

    p = OllamaProvider("http://ollama", "qwen2.5:3b", transport=httpx.MockTransport(gerer), num_ctx=2048, num_thread=4)
    for _ in range(2):
        asyncio.run(p.generer([Message("user", "x")], schema_sortie={"type": "object"}, max_tokens=150))
    assert all(o["num_ctx"] == 2048 and o["num_thread"] == 4 and o["num_predict"] == 150 for o in vues)


def test_fabrique_transmet_les_reglages():
    reglages = SimpleNamespace(ANTHROPIC_API_KEY=None, CLAUDE_MODEL="claude-sonnet-5-5", CLAUDE_EFFORT="medium",
                               CLAUDE_TIMEOUT_S=60, CLAUDE_MAX_RETRIES=1, CLAUDE_FALLBACKS=True,
                               OLLAMA_URL="http://ollama", OLLAMA_MODEL="gemma2:2b", OLLAMA_TIMEOUT_S=180,
                               OLLAMA_KEEP_ALIVE="30m", OLLAMA_NUM_CTX=3072, OLLAMA_NUM_THREAD=None,
                               LLM_PROVIDER="ollama")
    client = creer_client_llm(reglages, journal=None)
    assert (client.ollama.modele, client.ollama.num_ctx, client.ollama.num_thread) == ("gemma2:2b", 3072, None)


# --- Schéma minimal --------------------------------------------------------------------------------


def test_schema_minimal_sans_les_deux_champs():
    props = schema_llm_hybride(minimal=True)["properties"]
    assert set(props) == set(CHAMPS_LLM_MINIMAL) and "type_voyage" not in props and "niveau_marche_max" not in props
    assert set(schema_llm_hybride(minimal=True)["required"]) == set(props)
    assert len(schema_llm_hybride()["properties"]) == 9  # historique inchangé


def test_consigne_minimale_coherente():
    assert "type_voyage" not in pr.SYSTEME_MINIMAL and "niveau_marche_max" not in pr.SYSTEME_MINIMAL
    assert "mobilite_reduite" in pr.SYSTEME_MINIMAL and "hors_sujet" in pr.SYSTEME_MINIMAL
    assert pr.SYSTEME_MINIMAL.count("\n") == pr.SYSTEME.count("\n") - 1  # une ligne retirée, une remplacée


def test_exemples_few_shot_au_format_minimal():
    systeme, messages = pr.construire_messages("bonjour", minimal=True)
    assert systeme == pr.SYSTEME_MINIMAL
    reponses = [json.loads(m.contenu) for m in messages if m.role == "assistant"]
    assert reponses and all(set(r) == set(CHAMPS_LLM_MINIMAL) for r in reponses)
    # complet et transport ignorent `minimal`
    assert pr.construire_messages("x", complet=True, minimal=True)[0].startswith(pr.SYSTEME)


class LLMEspion:
    def __init__(self):
        self.schemas = []

    async def generer(self, messages, **params):
        self.schemas.append(params["schema_sortie"])
        return ReponseLLM(texte="{}", provider="ollama", modele="x", donnees={"hors_sujet": False, "preferences": []})


@pytest.mark.parametrize("priorite, minimal, attendu", [
    (True, True, len(CHAMPS_LLM_MINIMAL)),  # variante B + schéma minimal
    (True, False, 9),                      # variante B, schéma historique
    (False, True, 9),                      # variante A : le minimal est ignoré (elle a besoin des 9 champs)
])
def test_comprendre_choisit_le_schema(priorite, minimal, attendu):
    espion = LLMEspion()
    asyncio.run(comprendre("3 jours à Djerba en famille", date(2026, 11, 25), client_llm=espion,
                           priorite_regles=priorite, schema_minimal=minimal))
    assert len(espion.schemas[0]["properties"]) == attendu


def test_etiquette_cache_du_minimal_distincte():
    assert ev.etiquette_schema(schema_llm_hybride(minimal=True), pr.SYSTEME_MINIMAL).startswith("s")


# --- Règles de décision du banc ------------------------------------------------------------------


def test_percentile_rang_le_plus_proche():
    valeurs = list(range(1, 30))  # 29 valeurs
    assert b.percentile(valeurs, 0.50) == 15 and b.percentile(valeurs, 0.95) == 28
    assert b.percentile([7], 0.95) == 7 and b.percentile([], 0.5) is None


def test_num_predict():
    assert b.choisir_num_predict(80) == 150 and b.choisir_num_predict(100) == 150
    assert b.choisir_num_predict(101) == 200 and b.choisir_num_predict(10) == 50


def test_num_ctx_couvre_le_plus_gros_usage():
    usages = {"hybride": (1100, 300), "complet": (2000, 700), "reformulation": (900, 600)}
    assert b.choisir_num_ctx(usages) == 3072  # 1,1 × 2700 = 2970 → 3072
    assert b.choisir_num_ctx({"x": (400, 50)}) == 512


def test_num_thread_defaut_garde_si_gain_faible():
    assert b.choisir_num_thread({None: 10000, 4: 9700, 8: 9600})[0] is None  # 4 % < 5 %
    assert b.choisir_num_thread({None: 10000, 4: 9000, 8: 9500})[0] == 4
    with pytest.raises(ValueError):
        b.choisir_num_thread({4: 1000})


def test_schema_minimal_retenu_ou_non():
    hist = {"f1_sans_delai": 0.837, "p50": 16000}
    assert b.choisir_schema(hist, {"f1_sans_delai": 0.830, "p50": 15000})[0] is True   # −0,007, plus rapide
    assert b.choisir_schema(hist, {"f1_sans_delai": 0.820, "p50": 15000})[0] is False  # −0,017
    assert b.choisir_schema(hist, {"f1_sans_delai": 0.850, "p50": 17000})[0] is False  # plus lent


def passage(modele, f1, replis=0, p50=10000, p95=20000, troncature=False, n=29):
    return {"nom": modele, "modele": modele, "f1_api": f1, "replis": replis, "n": n, "p50": p50, "p95": p95,
            "troncature": troncature}


def test_choix_meilleur_f1_parmi_les_eligibles():
    retenu, trace = b.choisir_modele([passage("a", 0.84, replis=3), passage("b", 0.80), passage("c", 0.82)])
    assert retenu["modele"] == "c"  # a écarté : 3/29 = 10,3 % ≥ 10 %
    assert any("a : écarté" in t for t in trace)


def test_deux_replis_sur_29_restent_eligibles():
    assert b.choisir_modele([passage("a", 0.84, replis=2)])[0]["modele"] == "a"  # 6,9 %


def test_a_001_pres_le_plus_rapide():
    retenu, _ = b.choisir_modele([passage("lent", 0.840, p50=15000), passage("vif", 0.832, p50=7000),
                                  passage("hors", 0.825, p50=3000)])
    assert retenu["modele"] == "vif"  # 0,832 ≥ 0,830 ; « hors » à 0,015 du meilleur
    egalite = b.choisir_modele([passage("x", 0.83, p50=7000, p95=12000), passage("y", 0.83, p50=7000, p95=9000)])
    assert egalite[0]["modele"] == "y"


def test_troncature_ecarte_et_aucun_eligible_statu_quo():
    retenu, trace = b.choisir_modele([passage("a", 0.9, troncature=True), passage("b", 0.9, replis=12)])
    assert retenu is None and "statu quo" in trace[-1]


# --- Mesures ------------------------------------------------------------------------------------


def annotation(**champs):
    a = {"nb_voyageurs": None, "nb_adultes": None, "nb_enfants": None, "preferences": [],
         "activites_souhaitees": [], "contraintes": {"mobilite_reduite": None}, "hors_sujet": False}
    a.update(champs)
    return a


def test_f1_champs_llm_sur_sortie_brute():
    paires = [(annotation(nb_voyageurs=4, preferences=["plage"]), {"nb_voyageurs": "4", "preferences": ["plage", "culture"]}),
              (annotation(nb_voyageurs=2), None)]  # erreur : rien de prédit
    r = b.f1_champs_llm(paires)["par_champ"]
    assert r["nb_voyageurs"]["precision"] == 1.0 and r["nb_voyageurs"]["rappel"] == 0.5
    assert r["preferences"]["precision"] == 0.5 and r["preferences"]["rappel"] == 1.0


def test_paires_api_remplace_les_appels_lents():
    lent = ev.Resultat({"id": "V-1", "attendu": {"a": 1}}, {"p": "llm"}, 30000, "hybride", False, llm_latence_ms=26000)
    vif = ev.Resultat({"id": "V-2", "attendu": {"a": 2}}, {"p": "llm"}, 9000, "hybride", False, llm_latence_ms=9000)
    run = ev.Run("hybride", "validation", [lent, vif])
    paires = b.paires_api(run, {"V-1": {"p": "regles"}, "V-2": {"p": "regles"}})
    assert [p[1]["p"] for p in paires] == ["regles", "llm"]


def test_troncature_detectee_seulement_si_non_nulle():
    journal = ("slot release: id  0 | task 73 | stop processing: n_tokens = 1109, truncated = 0\n"
               "slot release: id  0 | task 80 | stop processing: n_tokens = 3072, truncated = 1\n"
               'level=WARN msg="truncating input prompt" limit=2048 prompt=2400\n')
    lignes = b.lignes_tronquees(journal)
    assert len(lignes) == 2 and "truncated = 0" not in lignes[0]


def test_octets_docker_stats():
    assert b.octets("1.5GiB ") == 1.5 * 1024 ** 3 and b.octets("512MiB") == 512 * 1024 ** 2
    assert b.octets("--") is None


def test_jamais_le_jeu_test():
    demandes = b.demandes_validation(None)
    assert demandes and all(d["jeu"] == "validation" for d in demandes)
    assert b.JEU == "validation"
    with open(b.__file__, encoding="utf-8") as f:
        source = f.read()
    assert '"--jeu"' not in source and "demandes_du_jeu(\"test\")" not in source
