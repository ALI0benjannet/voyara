"""Fournisseur Groq : API compatible OpenAI simulée par httpx.MockTransport (aucun appel réseau)."""

import json
import logging

import httpx
import pytest

from app.llm.base import (
    LLMCleAbsente,
    LLMIndisponible,
    LLMLimiteDebit,
    LLMRefus,
    LLMRequeteInvalide,
    LLMSortieInvalide,
    Message,
    Outil,
)
from app.llm.groq import GroqProvider, _secondes, schema_strict_possible
from app.nlu.schemas import schema_llm_hybride

pytestmark = pytest.mark.anyio

CLE = "gsk_cle_factice_de_test_0123456789"  # factice : jamais une vraie clé dans les tests
LIMITES_GRATUITES = {"x-ratelimit-limit-requests": "1000", "x-ratelimit-limit-tokens": "8000",
                     "x-ratelimit-remaining-requests": "999", "x-ratelimit-remaining-tokens": "7000",
                     "x-ratelimit-reset-tokens": "7.5s"}
SCHEMA = {"type": "object", "properties": {"nb_adultes": {"anyOf": [{"type": "integer"}, {"type": "null"}]}},
          "required": ["nb_adultes"], "additionalProperties": False}


def groq(reponses, modele="openai/gpt-oss-20b", cle=CLE, **options):
    """`reponses` : une fonction (requête → réponse) ou une liste de réponses servies dans l'ordre."""
    requetes, attentes = [], []

    def gerer(requete: httpx.Request) -> httpx.Response:
        requetes.append(requete)
        if callable(reponses):
            return reponses(requete)
        return reponses[len(requetes) - 1]

    async def dormir(s):
        attentes.append(s)

    fournisseur = GroqProvider(cle, modele, transport=httpx.MockTransport(gerer), dormir=dormir, **options)
    return fournisseur, requetes, attentes


def corps(contenu="", tool_calls=None, fin="stop", modele="openai/gpt-oss-20b"):
    message = {"role": "assistant", "content": contenu}
    if tool_calls:
        message["tool_calls"] = tool_calls
    return {"model": modele, "choices": [{"index": 0, "message": message, "finish_reason": fin}],
            "usage": {"prompt_tokens": 900, "completion_tokens": 60, "queue_time": 0.04, "prompt_time": 0.01,
                      "completion_time": 0.05, "completion_tokens_details": {"reasoning_tokens": 20}}}


def ok(contenu="", **kw):
    return httpx.Response(200, json=corps(contenu, **kw), headers=LIMITES_GRATUITES)


def envoye(requete: httpx.Request) -> dict:
    return json.loads(requete.content)


# --- Requête -------------------------------------------------------------------------------------------

async def test_sortie_json_stricte_et_marge_de_raisonnement():
    g, requetes, _ = groq([ok('{"nb_adultes": 2}')])
    r = await g.generer([Message("user", "2 adultes à Djerba")], systeme="Extrais.", schema_sortie=SCHEMA,
                        max_tokens=150, temperature=0)
    corps_envoye = envoye(requetes[0])
    assert requetes[0].url == "https://api.groq.com/openai/v1/chat/completions"
    assert requetes[0].headers["authorization"] == f"Bearer {CLE}"
    assert corps_envoye["messages"][0] == {"role": "system", "content": "Extrais."}
    assert corps_envoye["response_format"] == {"type": "json_schema", "json_schema": {
        "name": "sortie", "strict": True, "schema": SCHEMA}}
    # gpt-oss raisonne toujours : marge ajoutée au plafond, effort minimal, raisonnement non renvoyé
    assert corps_envoye["max_completion_tokens"] == 150 + 256
    assert corps_envoye["reasoning_effort"] == "low" and corps_envoye["include_reasoning"] is False
    assert corps_envoye["temperature"] == 0 and corps_envoye["stream"] is False and "tools" not in corps_envoye
    assert r.donnees == {"nb_adultes": 2}
    assert (r.provider, r.modele, r.tokens_entree, r.tokens_sortie, r.cout_estime) == (
        "groq", "openai/gpt-oss-20b", 900, 60, 0.0)
    assert r.durees == {"file_ms": 40.0, "prompt_ms": 10.0, "generation_ms": 50.0, "jetons_raisonnement": 20.0}
    assert g.dernieres_limites["jetons_minute"] == 8000 and g.dernieres_limites["remise_jetons_s"] == 7.5


async def test_qwen3_sans_raisonnement_ni_marge():
    g, requetes, _ = groq([ok("Bonjour", modele="qwen/qwen3.8-27b")], modele="qwen/qwen3.8-27b")
    await g.generer([Message("user", "Salut")], max_tokens=100)
    corps_envoye = envoye(requetes[0])
    assert corps_envoye["reasoning_effort"] == "none" and corps_envoye["max_completion_tokens"] == 100
    assert "temperature" not in corps_envoye and "response_format" not in corps_envoye


async def test_raisonnement_reglable():
    g, requetes, _ = groq([ok("x")], raisonnement="medium")
    await g.generer([Message("user", "x")], max_tokens=10)
    assert envoye(requetes[0])["reasoning_effort"] == "medium"


def test_schema_strict_possible():
    assert schema_strict_possible(SCHEMA)
    assert schema_strict_possible(schema_llm_hybride(minimal=True))  # schéma réel de la route
    assert not schema_strict_possible({"type": "object", "properties": {"a": {"type": "string"}}, "required": []})
    imbrique = {"type": "object", "properties": {"o": {"type": "object", "properties": {"x": {"type": "string"}}}},
                "required": ["o"], "additionalProperties": False}
    assert not schema_strict_possible(imbrique)


async def test_schema_non_strict_envoye_en_meilleur_effort():
    schema = {"type": "object", "properties": {"a": {"type": "string"}}}
    g, requetes, _ = groq([ok('{"a": "b"}')])
    await g.generer([Message("user", "x")], schema_sortie=schema, max_tokens=50)
    assert envoye(requetes[0])["response_format"]["json_schema"]["strict"] is False


async def test_appels_outils_arguments_en_chaine():
    appel = [{"id": "call_1", "type": "function",
              "function": {"name": "meteo", "arguments": '{"ville": "Djerba", "date": "2026-12-10"}'}}]
    g, requetes, _ = groq([ok(tool_calls=appel, fin="tool_calls")])
    outil = Outil("meteo", "Météo", {"type": "object", "properties": {"ville": {"type": "string"}}})
    r = await g.generer([Message("user", "Météo ?"), Message("assistant", "Je regarde."),
                         Message("user", "Merci")], outils=[outil], max_tokens=500)
    corps_envoye = envoye(requetes[0])
    assert corps_envoye["tools"] == [{"type": "function", "function": {
        "name": "meteo", "description": "Météo", "parameters": outil.schema}}]
    assert corps_envoye["tool_choice"] == "auto"
    assert [m["role"] for m in corps_envoye["messages"]] == ["user", "assistant", "user"]
    assert [(a.id, a.nom, a.arguments) for a in r.appels_outils] == [
        ("call_1", "meteo", {"ville": "Djerba", "date": "2026-12-10"})]
    assert r.raison_arret == "tool_use" and r.donnees is None


async def test_arguments_d_outil_illisibles():
    appel = [{"id": "c", "function": {"name": "meteo", "arguments": "{ville: Djerba"}}]
    g, _, _ = groq([ok(tool_calls=appel)])
    with pytest.raises(LLMSortieInvalide):
        await g.generer([Message("user", "x")], outils=[Outil("meteo", "M", {"type": "object"})])


# --- Erreurs ---------------------------------------------------------------------------------------------

async def test_cle_absente_aucun_appel_reseau():
    g, requetes, _ = groq([ok("x")], cle="  ")
    assert g.cle_presente is False
    with pytest.raises(LLMCleAbsente):
        await g.generer([Message("user", "x")])
    assert requetes == []


@pytest.mark.parametrize("statut, erreur", [
    (401, LLMCleAbsente), (403, LLMCleAbsente), (400, LLMRequeteInvalide), (404, LLMRequeteInvalide),
    (413, LLMRequeteInvalide), (422, LLMRequeteInvalide), (498, LLMIndisponible), (500, LLMIndisponible),
    (503, LLMIndisponible),
])
async def test_codes_http(statut, erreur):
    g, _, _ = groq([httpx.Response(statut, json={"error": {"message": "problème", "type": "x"}})])
    with pytest.raises(erreur):
        await g.generer([Message("user", "x")])


async def test_400_sortie_du_modele_refusee():
    reponse = httpx.Response(400, json={"error": {"code": "tool_use_failed", "message": "Failed to call a function"}})
    g, _, _ = groq([reponse])
    with pytest.raises(LLMSortieInvalide):
        await g.generer([Message("user", "x")], outils=[Outil("meteo", "M", {"type": "object"})])


async def test_429_court_une_seule_reprise():
    limite = httpx.Response(429, headers={"retry-after": "2"}, json={"error": {"message": "Rate limit"}})
    g, requetes, attentes = groq([limite, ok("Bonjour")])
    r = await g.generer([Message("user", "x")])
    assert r.texte == "Bonjour" and len(requetes) == 2 and attentes == [2.0]
    assert r.durees["attente_429_ms"] == 2000.0
    assert (g.nb_429, g.nb_reprises_429, g.attente_429_ms) == (1, 1, 2000)


async def test_429_long_sans_reprise():
    g, requetes, attentes = groq([httpx.Response(429, headers={"retry-after": "45"})])
    with pytest.raises(LLMLimiteDebit) as exc:
        await g.generer([Message("user", "x")])
    assert exc.value.attente_s == 45.0 and isinstance(exc.value, LLMIndisponible)
    assert len(requetes) == 1 and attentes == [] and "45" in str(exc.value)


async def test_429_deux_fois_de_suite():
    limite = httpx.Response(429, headers={"retry-after": "1"})
    g, requetes, attentes = groq([limite, limite])
    with pytest.raises(LLMLimiteDebit):
        await g.generer([Message("user", "x")])
    assert len(requetes) == 2 and attentes == [1.0] and g.nb_429 == 2


async def test_429_sans_retry_after():
    g, _, attentes = groq([httpx.Response(429)])
    with pytest.raises(LLMLimiteDebit) as exc:
        await g.generer([Message("user", "x")])
    assert exc.value.attente_s is None and attentes == []


async def test_delai_et_reseau():
    def delai(requete):
        raise httpx.ReadTimeout("lent", request=requete)

    g, _, _ = groq(delai)
    with pytest.raises(LLMIndisponible, match="délai"):
        await g.generer([Message("user", "x")])

    def coupure(requete):
        raise httpx.ConnectError("hors ligne", request=requete)

    g, _, _ = groq(coupure)
    with pytest.raises(LLMIndisponible) as exc:
        await g.generer([Message("user", "x")])
    assert exc.value.__cause__ is None  # la requête (et son en-tête Authorization) n'est pas chaînée


async def test_json_invalide_et_sortie_tronquee():
    g, _, _ = groq([ok("pas du json")])
    with pytest.raises(LLMSortieInvalide):
        await g.generer([Message("user", "x")], schema_sortie=SCHEMA)
    g, _, _ = groq([ok('{"nb_adu', fin="length")])
    with pytest.raises(LLMSortieInvalide, match="tronquée"):
        await g.generer([Message("user", "x")], schema_sortie=SCHEMA)


async def test_filtre_de_contenu_est_un_refus():
    g, _, _ = groq([ok("", fin="content_filter")])
    with pytest.raises(LLMRefus):
        await g.generer([Message("user", "x")])


# --- Niveau gratuit et secret ----------------------------------------------------------------------------

async def test_garde_fou_plan_payant():
    payant = dict(LIMITES_GRATUITES, **{"x-ratelimit-limit-tokens": "250000"})
    g, requetes, _ = groq([httpx.Response(200, json=corps("x"), headers=payant), ok("y")])
    await g.generer([Message("user", "x")])  # l'appel déjà fait est rendu, puis le fournisseur se coupe
    assert g.hors_gratuit is True
    with pytest.raises(LLMCleAbsente, match="hors niveau gratuit"):
        await g.generer([Message("user", "x")])
    assert len(requetes) == 1


async def test_garde_fou_desactivable():
    payant = dict(LIMITES_GRATUITES, **{"x-ratelimit-limit-tokens": "250000"})
    g, _, _ = groq([httpx.Response(200, json=corps("x"), headers=payant)], exiger_gratuit=False)
    await g.generer([Message("user", "x")])
    assert g.hors_gratuit is False


async def test_la_cle_n_apparait_nulle_part(caplog):
    caplog.set_level(logging.DEBUG)
    assert CLE not in repr(g := groq([ok("x")])[0]) and CLE not in str(g)
    erreurs = []
    for reponse in (httpx.Response(401, json={"error": {"message": "Invalid API Key"}}),
                    httpx.Response(429, headers={"retry-after": "99"}), httpx.Response(500),
                    httpx.Response(400, json={"error": {"message": "mauvais champ"}})):
        g, _, _ = groq([reponse])
        with pytest.raises(Exception) as exc:
            await g.generer([Message("user", "x")])
        erreurs.append(exc.value)
    payant = dict(LIMITES_GRATUITES, **{"x-ratelimit-limit-tokens": "250000"})
    g, _, _ = groq([httpx.Response(200, json=corps("x"), headers=payant)])
    await g.generer([Message("user", "x")])  # écrit un log d'erreur (plan payant)
    assert all(CLE not in f"{e!r} {e}" for e in erreurs)
    assert CLE not in caplog.text
    # La clé n'est gardée que dans l'attribut privé, jamais dans un attribut public lisible.
    assert [k for k, v in vars(g).items() if CLE in str(v)] == ["_GroqProvider__cle"]


def test_secondes():
    assert _secondes("7") == 7 and _secondes("7.66s") == pytest.approx(7.66)
    assert _secondes("2m59.56s") == pytest.approx(179.56) and _secondes("120ms") == pytest.approx(0.12)
    assert _secondes(None) is None and _secondes("bientôt") is None
