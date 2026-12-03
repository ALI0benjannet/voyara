"""Script de test de l'agent avec un vrai LLM (`scripts/essai_agent_reel.py`) : diagnostic et enchaînement.

Aucun LLM, aucun réseau : la présence de la clé, la joignabilité d'Ollama et l'appel réel sont simulés.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import essai_agent_reel as script


@pytest.fixture
def config(monkeypatch):
    def regler(cle: str | None, ollama: bool):
        monkeypatch.setattr(script.settings, "ANTHROPIC_API_KEY", cle)
        monkeypatch.setattr(script, "ollama_joignable", lambda url: ollama)
    return regler


@pytest.mark.parametrize(("provider", "cle", "ollama", "attendu"), [
    ("auto", None, False, None),
    ("auto", "sk-test", False, "auto"),
    ("auto", None, True, "auto"),
    ("claude", None, True, None),
    ("claude", "sk-test", False, "claude"),
    ("ollama", "sk-test", False, None),
    ("ollama", None, True, "ollama"),
])
def test_diagnostic(config, capsys, provider, cle, ollama, attendu):
    config(cle, ollama)
    assert script.diagnostic(provider) == attendu
    sortie = capsys.readouterr().out
    assert "sk-test" not in sortie  # la clé n'est jamais affichée
    assert ("présente" if cle else "absente") in sortie


def test_sans_llm_code_3_et_aucun_appel(config, monkeypatch):
    config(None, False)
    monkeypatch.setattr(sys, "argv", ["essai_agent_reel.py", "--provider", "auto"])
    monkeypatch.setattr(script.subprocess, "call", lambda *a, **k: pytest.fail("scénarios lancés sans LLM"))
    assert script.main() == script.AUCUN_LLM


def test_verification_seule_appelle_le_llm_avec_un_outil(config, monkeypatch):
    config("sk-test", False)
    appels = []

    async def essayer(provider, mode, journaliser):
        appels.append((provider, mode, journaliser))
        return 0

    import scripts.essai_llm as essai

    monkeypatch.setattr(essai, "essayer", essayer)
    monkeypatch.setattr(sys, "argv", ["essai_agent_reel.py", "--provider", "claude", "--verifier-seulement"])
    monkeypatch.setattr(script.subprocess, "call", lambda *a, **k: pytest.fail("scénarios lancés"))
    assert script.main() == 0
    assert appels == [("claude", "outil", True)]


def test_echec_du_llm_arrete_avant_les_scenarios(config, monkeypatch):
    config("sk-test", False)

    async def essayer(provider, mode, journaliser):
        return 1

    import scripts.essai_llm as essai

    monkeypatch.setattr(essai, "essayer", essayer)
    monkeypatch.setattr(sys, "argv", ["essai_agent_reel.py", "--provider", "claude"])
    monkeypatch.setattr(script.subprocess, "call", lambda *a, **k: pytest.fail("scénarios lancés"))
    assert script.main() == 1


def test_scenarios_lances_avec_le_fournisseur_choisi(config, monkeypatch):
    config(None, True)
    lancements = []

    async def essayer(provider, mode, journaliser):
        return 0

    import scripts.essai_llm as essai

    monkeypatch.setattr(essai, "essayer", essayer)
    monkeypatch.setattr(sys, "argv", ["essai_agent_reel.py", "--provider", "ollama", "--donnees", "reelles"])
    monkeypatch.setattr(script.subprocess, "call",
                        lambda cmd, cwd, env: lancements.append((cmd[1:], env["LLM_PROVIDER"])) or 0)
    assert script.main() == 0
    assert lancements[0][0][0].endswith("scenario_demo.py")
    # --boucle reelle : sans LLM au moment des scénarios, arrêt (code 2) au lieu d'une bascule muette sur la simulée
    assert lancements[0][0][1:] == ["--boucle", "reelle", "--donnees", "reelles"]
    assert lancements[0][1] == "ollama"


# --- Groq (niveau gratuit) ------------------------------------------------------------------------------

@pytest.mark.parametrize(("provider", "cle_groq", "ollama", "attendu"), [
    ("groq", None, True, None),           # pas de clé Groq : arrêt clair, pas de bascule muette
    ("groq", "gsk-test", False, "groq"),
    ("auto", "gsk-test", False, "auto"),  # auto sans Claude ni Ollama : Groq suffit
])
def test_diagnostic_groq(config, monkeypatch, capsys, provider, cle_groq, ollama, attendu):
    config(None, ollama)
    monkeypatch.setattr(script.settings, "GROQ_API_KEY", cle_groq)
    assert script.diagnostic(provider) == attendu
    sortie = capsys.readouterr().out
    assert "gsk-test" not in sortie and "clé Groq" in sortie


def test_groq_et_dossier_de_sortie_transmis(config, monkeypatch, tmp_path):
    config(None, False)
    monkeypatch.setattr(script.settings, "GROQ_API_KEY", "gsk-test")
    lancements = []

    async def essayer(provider, mode, journaliser):
        return 0

    import scripts.essai_llm as essai

    monkeypatch.setattr(essai, "essayer", essayer)
    monkeypatch.setattr(sys, "argv", ["essai_agent_reel.py", "--provider", "groq", "--donnees", "reelles",
                                      "--sortie", str(tmp_path / "agent_groq")])
    monkeypatch.setattr(script.subprocess, "call",
                        lambda cmd, cwd, env: lancements.append((cmd[1:], env["LLM_PROVIDER"])) or 0)
    assert script.main() == 0
    assert lancements[0][0][1:] == ["--boucle", "reelle", "--donnees", "reelles", "--sortie",
                                    str((tmp_path / "agent_groq").resolve())]
    assert lancements[0][1] == "groq"
