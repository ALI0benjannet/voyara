"""Option `--boucle {auto,reelle,simulee}` de `scripts/scenario_demo.py` (plan B de la démo de l'agent).

Aucun service démarré, aucun réseau : la couche LLM est remplacée par des doublures.
"""

from types import SimpleNamespace

import pytest

from app.agent.boucle import BoucleLLM
from scripts.scenario_demo import (
    BoucleIndisponible,
    analyser_arguments,
    choisir_boucle,
    etat_llm,
)


class OllamaFactice:
    modele = "qwen2.5:3b"

    def __init__(self, joignable: bool):
        self.joignable = joignable

    async def est_joignable(self) -> bool:
        return self.joignable


def llm_factice(mode: str = "auto", cle: bool = False, ollama: bool = False) -> SimpleNamespace:
    return SimpleNamespace(mode=mode, claude=SimpleNamespace(cle_presente=cle), ollama=OllamaFactice(ollama))


def test_arguments_par_defaut_et_choix():
    assert analyser_arguments([]).boucle == "auto"
    for mode in ("auto", "reelle", "simulee"):
        assert analyser_arguments(["--boucle", mode]).boucle == mode
    with pytest.raises(SystemExit):
        analyser_arguments(["--boucle", "inconnue"])


@pytest.mark.parametrize(("mode", "cle", "ollama", "attendu"), [
    ("auto", False, False, False),
    ("auto", False, True, True),
    ("auto", True, False, True),
    ("claude", False, True, False),  # Ollama joignable ne compte pas en mode claude
    ("claude", True, False, True),
    ("ollama", True, False, False),  # clé Claude ne compte pas en mode ollama
    ("ollama", False, True, True),
])
def test_etat_llm_selon_le_fournisseur(mode, cle, ollama, attendu):
    disponible, description = etat_llm(llm_factice(mode, cle, ollama))
    assert disponible is attendu
    assert f"LLM_PROVIDER={mode}" in description


def test_etat_llm_sans_couche_llm():
    assert etat_llm(None) == (False, "couche LLM absente (app.state.llm)")


def test_simulee_ignore_la_boucle_du_service_meme_avec_un_llm():
    llm = llm_factice(cle=True)
    assert choisir_boucle("simulee", BoucleLLM(), llm, True, "ok") is None


def test_reelle_sans_llm_echoue_avec_un_message_clair():
    with pytest.raises(BoucleIndisponible) as exc:
        choisir_boucle("reelle", BoucleLLM(), llm_factice(), False, "LLM_PROVIDER=auto, clé Claude absente")
    message = str(exc.value)
    assert "aucun LLM disponible" in message
    assert "clé Claude absente" in message
    assert "--boucle simulee" in message


def test_reelle_sans_boucle_du_service_echoue():
    with pytest.raises(BoucleIndisponible, match="app.state.boucle est absente"):
        choisir_boucle("reelle", None, llm_factice(cle=True), True, "ok")


def test_auto_bascule_sur_la_simulee_sans_llm():
    assert choisir_boucle("auto", BoucleLLM(), llm_factice(), False, "aucun") is None
    assert choisir_boucle("auto", None, llm_factice(cle=True), True, "ok") is None


@pytest.mark.parametrize("mode", ["auto", "reelle"])
def test_boucle_reelle_recoit_le_client_llm(mode):
    """Les données `demo` retirent `app.state.llm` : la boucle A1 doit recevoir le client explicitement."""
    llm = llm_factice(cle=True)
    boucle = choisir_boucle(mode, BoucleLLM(), llm, True, "ok")
    assert isinstance(boucle, BoucleLLM)
    assert boucle.client_llm is llm


def test_boucle_avec_son_propre_client_gardee_telle_quelle():
    boucle_app = BoucleLLM(client_llm=object())
    assert choisir_boucle("reelle", boucle_app, llm_factice(cle=True), True, "ok") is boucle_app


@pytest.mark.parametrize(("mode", "cle_groq", "ollama", "attendu"), [
    ("groq", True, False, True),
    ("groq", False, True, False),   # Ollama joignable ne compte pas en mode groq
    ("auto", True, False, True),    # auto : Groq suffit sans Claude ni Ollama
    ("auto", False, False, False),
])
def test_etat_llm_avec_groq(mode, cle_groq, ollama, attendu):
    llm = llm_factice(mode, False, ollama)
    llm.groq = SimpleNamespace(cle_presente=cle_groq, modele="openai/gpt-oss-20b")
    disponible, description = etat_llm(llm)
    assert disponible is attendu
    assert f"clé Groq {'présente' if cle_groq else 'absente'}" in description
