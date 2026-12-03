"""Cache des sorties LLM d'`evaluer_nlu.py` : la clé distingue le modèle et le schéma (banc LLM).

Avant le correctif, la clé était `id:sha:hybride` dans un fichier unique : changer `OLLAMA_MODEL` ou le
schéma relisait sans le dire les sorties de qwen2.5:3b. Sans réseau ni base.
"""

import asyncio
import json

import pytest

from app.llm.base import Message, ReponseLLM
from app.nlu.prompt import SYSTEME, SYSTEME_COMPLET_EN_PLUS
from app.nlu.schemas import schema_llm_complet, schema_llm_hybride
from scripts import evaluer_nlu as ev

DEMANDE = {"id": "V-002", "texte": "3 jours à Djerba", "date_reference": "2026-11-25"}


class FauxClient:
    def __init__(self, modele: str):
        self.modele = modele
        self.appels = 0

    async def generer(self, messages, **params):
        self.appels += 1
        return ReponseLLM(texte="{}", provider="ollama", modele=self.modele, donnees={"hors_sujet": False},
                          tokens_entree=120, tokens_sortie=30, latence_ms=1000)


def appeler(cache: ev.ClientLLMCache, schema: dict, systeme: str):
    cache.cle_courante = cache.cle(DEMANDE)
    return asyncio.run(cache.generer([Message("user", DEMANDE["texte"])], systeme=systeme, schema_sortie=schema))


def test_un_fichier_par_modele_et_noms_historiques_conserves():
    assert ev.fichier_cache("qwen2.5:3b") == "nlu_llm.jsonl"
    assert ev.fichier_cache("qwen2.5:3b", v2=True) == "nlu_llm_v2.jsonl"
    assert ev.fichier_cache("llama3.2:3b") == "nlu_llm__llama3.2-3b.jsonl"
    assert ev.fichier_cache("qwen2.5:1.5b") != ev.fichier_cache("qwen2.5:3b")


def test_etiquettes_historiques_inchangees():
    # Les caches publiés (clés `:hybride` et `:complet`) restent relus tels quels.
    assert ev.etiquette_schema(schema_llm_hybride(), SYSTEME) == "hybride"
    assert ev.etiquette_schema(schema_llm_complet(), SYSTEME + SYSTEME_COMPLET_EN_PLUS) == "complet"


def test_autre_schema_ou_autre_consigne_autre_etiquette():
    reduit = schema_llm_hybride()
    reduit = {**reduit, "properties": {k: v for k, v in reduit["properties"].items() if k != "type_voyage"}}
    e1 = ev.etiquette_schema(reduit, SYSTEME)
    e2 = ev.etiquette_schema(schema_llm_hybride(), SYSTEME + "\n- une règle de plus")
    assert e1.startswith("s") and e2.startswith("s") and len({e1, e2, "hybride"}) == 3
    assert ev.etiquette_schema(reduit, SYSTEME) == e1  # déterministe


def test_schema_different_rappelle_le_llm(tmp_path):
    client = FauxClient("qwen2.5:3b")
    cache = ev.ClientLLMCache(client, tmp_path / "c.jsonl", modele="qwen2.5:3b")
    appeler(cache, schema_llm_hybride(), SYSTEME)
    appeler(cache, schema_llm_hybride(), SYSTEME)  # même schéma : relu
    reduit = {**schema_llm_hybride(), "required": ["hors_sujet"]}
    appeler(cache, reduit, SYSTEME)  # autre schéma : nouvel appel
    assert client.appels == 2
    lignes = [json.loads(x) for x in (tmp_path / "c.jsonl").read_text(encoding="utf-8").splitlines()]
    assert lignes[0]["cle"].endswith(":hybride") and lignes[0]["tokens_entree"] == 120


def test_cache_d_un_autre_modele_refuse(tmp_path):
    chemin = tmp_path / "c.jsonl"
    appeler(ev.ClientLLMCache(FauxClient("qwen2.5:3b"), chemin, modele="qwen2.5:3b"), schema_llm_hybride(), SYSTEME)
    with pytest.raises(ev.CacheModeleIncoherent):
        ev.ClientLLMCache(FauxClient("llama3.2:3b"), chemin, modele="llama3.2:3b")


def test_reponse_d_un_autre_modele_refusee_et_non_ecrite(tmp_path):
    chemin = tmp_path / "c.jsonl"
    cache = ev.ClientLLMCache(FauxClient("gemma2:2b"), chemin, modele="qwen2.5:3b")
    with pytest.raises(ev.CacheModeleIncoherent):
        appeler(cache, schema_llm_hybride(), SYSTEME)
    assert not chemin.exists()


def test_cache_historique_reel_coherent():
    """Le cache publié (s'il est présent sur le poste) ne contient que qwen2.5:3b."""
    chemin = ev.DOSSIER_CACHE / "nlu_llm.jsonl"
    if not chemin.exists():
        pytest.skip("cache non versionné absent")
    cache = ev.ClientLLMCache(FauxClient("qwen2.5:3b"), chemin, modele="qwen2.5:3b")
    assert cache.entrees


# --- Exemples few-shot dans la clé (sous-tâche few-shot dynamique) ----------------------------------

def appeler_avec_exemples(cache: ev.ClientLLMCache, textes_exemples: list[str]):
    messages = []
    for t in textes_exemples:
        messages += [Message("user", t), Message("assistant", "{}")]
    messages.append(Message("user", DEMANDE["texte"]))
    cache.cle_courante = cache.cle(DEMANDE)
    return asyncio.run(cache.generer(messages, systeme=SYSTEME, schema_sortie=schema_llm_hybride()))


def test_exemples_fixes_historiques_cle_inchangee():
    from app.nlu.prompt import construire_messages

    _, messages = construire_messages("3 jours à Djerba")
    assert ev.etiquette_exemples(messages) == ""
    _, messages = construire_messages("3 jours à Djerba", minimal=True)
    assert ev.etiquette_exemples(messages) == ""
    assert ev.etiquette_exemples([Message("user", "seule")]) == ""  # sans exemple


def test_autres_exemples_autre_cle_et_ordre_compte():
    a = [Message("user", "x"), Message("assistant", "{}"), Message("user", "y"), Message("assistant", "{}"),
         Message("user", "demande")]
    b = [a[2], a[3], a[0], a[1], a[4]]
    ea, eb = ev.etiquette_exemples(a), ev.etiquette_exemples(b)
    assert ea.startswith(":x") and eb.startswith(":x") and ea != eb
    assert ev.etiquette_exemples(a) == ea  # déterministe


def test_exemples_differents_rappellent_le_llm(tmp_path):
    from app.nlu.prompt import exemples_dev

    client = FauxClient("qwen2.5:3b")
    cache = ev.ClientLLMCache(client, tmp_path / "c.jsonl", modele="qwen2.5:3b")
    fixes = [d["texte"] for d in exemples_dev()]
    appeler_avec_exemples(cache, fixes)
    appeler_avec_exemples(cache, fixes)          # mêmes exemples : relu
    appeler_avec_exemples(cache, fixes[:3])      # autres exemples : nouvel appel
    appeler_avec_exemples(cache, fixes[:3])      # relu
    assert client.appels == 2
    cles = [json.loads(x)["cle"] for x in (tmp_path / "c.jsonl").read_text(encoding="utf-8").splitlines()]
    assert cles[0].endswith(":hybride") and ":hybride:x" in cles[1]
