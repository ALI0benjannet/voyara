"""Fabrique et bascule Claude -> Ollama, avec des fournisseurs simulés et un journal en mémoire."""

import asyncio

import pytest

from app.llm.base import (
    LLMIndisponible,
    LLMLimiteDebit,
    LLMProvider,
    LLMRefus,
    LLMSortieInvalide,
    Message,
    ReponseLLM,
)
from app.llm.fabrique import ClientLLM, creer_client_llm
from app.llm.journal import JournalMemoire

pytestmark = pytest.mark.anyio
MESSAGES = [Message("user", "Bonjour")]


class Faux(LLMProvider):
    def __init__(self, nom, resultat=None, cle_presente=True):
        self.nom = nom
        self.resultat = resultat
        self.cle_presente = cle_presente
        self.appels = 0

    @property
    def modele(self):
        return f"modele-{self.nom}"

    async def generer(self, messages, systeme=None, outils=None, schema_sortie=None,
                      max_tokens=16000, temperature=None):
        self.appels += 1
        if isinstance(self.resultat, Exception):
            raise self.resultat
        return ReponseLLM(texte=f"réponse {self.nom}", provider=self.nom, modele=self.modele,
                          tokens_entree=10, tokens_sortie=5, latence_ms=12, cout_estime=0.0)


def client(mode, claude, ollama):
    journal = JournalMemoire()
    return ClientLLM(mode, claude, ollama, journal), journal


async def test_auto_sans_cle_bascule_directement():
    claude, ollama = Faux("claude", cle_presente=False), Faux("ollama")
    llm, journal = client("auto", claude, ollama)
    r = await llm.generer(MESSAGES, usage="essai")
    assert claude.appels == 0 and r.provider == "ollama" and r.bascule_depuis == "claude"
    assert [(ligne["provider"], ligne["statut"], ligne["erreur"]) for ligne in journal.lignes] == [
        ("claude", "bascule", "ANTHROPIC_API_KEY absente"), ("ollama", "succes", None)]
    assert journal.lignes[1]["appel_parent_id"] == 1 and journal.lignes[1]["usage"] == "essai"


async def test_auto_bascule_sur_panne():
    llm, journal = client("auto", Faux("claude", LLMIndisponible("délai dépassé", "claude")), Faux("ollama"))
    r = await llm.generer(MESSAGES)
    assert r.provider == "ollama"
    assert [ligne["statut"] for ligne in journal.lignes] == ["bascule", "succes"]
    assert "délai dépassé" in journal.lignes[0]["erreur"]


async def test_auto_claude_disponible():
    ollama = Faux("ollama")
    llm, journal = client("auto", Faux("claude"), ollama)
    r = await llm.generer(MESSAGES)
    assert r.provider == "claude" and r.bascule_depuis is None and ollama.appels == 0
    assert journal.lignes[0]["tokens_entree"] == 10 and journal.lignes[0]["statut"] == "succes"


async def test_pas_de_bascule_sur_refus():
    ollama = Faux("ollama")
    llm, journal = client("auto", Faux("claude", LLMRefus("refus", "claude", "cyber")), ollama)
    with pytest.raises(LLMRefus):
        await llm.generer(MESSAGES)
    assert ollama.appels == 0 and journal.lignes[0]["statut"] == "refus"


async def test_pas_de_bascule_sur_sortie_invalide():
    ollama = Faux("ollama")
    llm, journal = client("auto", Faux("claude", LLMSortieInvalide("json", "claude")), ollama)
    with pytest.raises(LLMSortieInvalide):
        await llm.generer(MESSAGES)
    assert ollama.appels == 0 and journal.lignes[0]["statut"] == "erreur"


async def test_latence_journalisee_meme_en_erreur():
    class Lent(Faux):
        async def generer(self, *args, **kwargs):
            await asyncio.sleep(0.05)
            raise LLMIndisponible("délai dépassé", self.nom)

    llm, journal = client("ollama", Faux("claude"), Lent("ollama"))
    with pytest.raises(LLMIndisponible):
        await llm.generer(MESSAGES)
    assert journal.lignes[0]["latence_ms"] >= 40  # le temps perdu est mesuré, pas 0


async def test_auto_les_deux_en_panne():
    llm, journal = client("auto", Faux("claude", LLMIndisponible("x", "claude")),
                          Faux("ollama", LLMIndisponible("y", "ollama")))
    with pytest.raises(LLMIndisponible):
        await llm.generer(MESSAGES)
    assert [ligne["statut"] for ligne in journal.lignes] == ["bascule", "erreur"]


async def test_modes_stricts_ne_basculent_jamais():
    ollama = Faux("ollama")
    llm, journal = client("claude", Faux("claude", LLMIndisponible("x", "claude")), ollama)
    with pytest.raises(LLMIndisponible):
        await llm.generer(MESSAGES)
    assert ollama.appels == 0 and journal.lignes[0]["statut"] == "erreur"

    claude = Faux("claude")
    llm, _ = client("ollama", claude, Faux("ollama"))
    assert (await llm.generer(MESSAGES)).provider == "ollama" and claude.appels == 0


def test_mode_inconnu_et_fabrique():
    with pytest.raises(ValueError):
        ClientLLM("gpt", Faux("claude"), Faux("ollama"), JournalMemoire())

    class Reglages:
        LLM_PROVIDER, ANTHROPIC_API_KEY, CLAUDE_MODEL, CLAUDE_EFFORT = "auto", None, "claude-sonnet-5-5", "low"
        CLAUDE_TIMEOUT_S, CLAUDE_MAX_RETRIES, CLAUDE_FALLBACKS = 30.0, 0, False
        OLLAMA_URL, OLLAMA_MODEL, OLLAMA_TIMEOUT_S = "http://x:11434", "qwen2.5:7b", 60.0

    llm = creer_client_llm(Reglages, JournalMemoire())
    assert llm.mode == "auto" and llm.claude.cle_presente is False
    assert (llm.claude.modele, llm.claude.effort, llm.ollama.modele) == ("claude-sonnet-5-5", "low", "qwen2.5:7b")
    # Réglages d'avant Groq (sans aucune clé GROQ_*) : fournisseur créé, sans clé, défauts du module
    assert llm.groq is not None and llm.groq.cle_presente is False and llm.groq.modele == "openai/gpt-oss-20b"


# --- Groq (niveau gratuit) ------------------------------------------------------------------------------

def client3(mode, claude, groq, ollama):
    journal = JournalMemoire()
    return ClientLLM(mode, claude, ollama, journal, groq=groq), journal


async def test_mode_groq_seul_ne_bascule_jamais():
    ollama = Faux("ollama")
    llm, journal = client3("groq", Faux("claude"), Faux("groq", LLMLimiteDebit("429", "groq", 30)), ollama)
    with pytest.raises(LLMLimiteDebit):
        await llm.generer(MESSAGES)
    assert ollama.appels == 0 and [(x["provider"], x["statut"]) for x in journal.lignes] == [("groq", "erreur")]
    llm, _ = client3("groq", Faux("claude"), Faux("groq"), ollama)
    assert (await llm.generer(MESSAGES)).provider == "groq"


def test_mode_groq_exige_un_fournisseur():
    with pytest.raises(ValueError):
        ClientLLM("groq", Faux("claude"), Faux("ollama"), JournalMemoire())


async def test_auto_sans_cle_claude_passe_par_groq():
    claude, groq, ollama = Faux("claude", cle_presente=False), Faux("groq"), Faux("ollama")
    llm, journal = client3("auto", claude, groq, ollama)
    r = await llm.generer(MESSAGES, usage="nlu")
    assert r.provider == "groq" and claude.appels == 0 and ollama.appels == 0
    assert [(x["provider"], x["statut"]) for x in journal.lignes] == [("claude", "bascule"), ("groq", "succes")]
    assert journal.lignes[1]["appel_parent_id"] == 1


@pytest.mark.parametrize("panne", [
    LLMLimiteDebit("limite du niveau gratuit atteinte (429)", "groq", 40.0),
    LLMIndisponible("délai dépassé", "groq"),
    LLMIndisponible("erreur serveur (503)", "groq"),
])
async def test_auto_groq_en_panne_bascule_sur_ollama(panne):
    claude, groq, ollama = Faux("claude", cle_presente=False), Faux("groq", panne), Faux("ollama")
    llm, journal = client3("auto", claude, groq, ollama)
    r = await llm.generer(MESSAGES)
    assert r.provider == "ollama" and r.bascule_depuis == "claude" and groq.appels == 1
    assert [(x["provider"], x["statut"]) for x in journal.lignes] == [
        ("claude", "bascule"), ("groq", "bascule"), ("ollama", "succes")]
    # chaîne complète : ollama → groq → claude
    assert journal.lignes[2]["appel_parent_id"] == 2 and journal.lignes[1]["appel_parent_id"] == 1


async def test_auto_groq_refus_ne_bascule_pas():
    ollama = Faux("ollama")
    llm, journal = client3("auto", Faux("claude", cle_presente=False),
                           Faux("groq", LLMRefus("filtré", "groq", "content_filter")), ollama)
    with pytest.raises(LLMRefus):
        await llm.generer(MESSAGES)
    assert ollama.appels == 0 and journal.lignes[-1]["statut"] == "refus"


async def test_auto_sans_cle_groq_comportement_d_origine():
    """Poste sans Groq : exactement les lignes de journal d'avant (pas de ligne « groq »)."""
    groq, ollama = Faux("groq", cle_presente=False), Faux("ollama")
    llm, journal = client3("auto", Faux("claude", cle_presente=False), groq, ollama)
    r = await llm.generer(MESSAGES)
    assert r.provider == "ollama" and groq.appels == 0 and r.bascule_depuis == "claude"
    assert [(x["provider"], x["statut"]) for x in journal.lignes] == [("claude", "bascule"), ("ollama", "succes")]


async def test_auto_claude_puis_groq():
    claude, groq = Faux("claude", LLMIndisponible("x", "claude")), Faux("groq")
    llm, journal = client3("auto", claude, groq, Faux("ollama"))
    r = await llm.generer(MESSAGES)
    assert r.provider == "groq" and [x["provider"] for x in journal.lignes] == ["claude", "groq"]


def test_fabrique_construit_groq():
    class Reglages:
        LLM_PROVIDER, ANTHROPIC_API_KEY, CLAUDE_MODEL, CLAUDE_EFFORT = "groq", None, "claude-sonnet-5-5", "low"
        CLAUDE_TIMEOUT_S, CLAUDE_MAX_RETRIES, CLAUDE_FALLBACKS = 30.0, 0, False
        OLLAMA_URL, OLLAMA_MODEL, OLLAMA_TIMEOUT_S = "http://x:11434", "qwen2.5:3b", 60.0
        GROQ_API_KEY, GROQ_MODEL, GROQ_TIMEOUT_S, GROQ_ATTENTE_429_MAX_S = "gsk_factice", "qwen/qwen3.8-27b", 9.0, 1.5
        GROQ_RAISONNEMENT, GROQ_MARGE_RAISONNEMENT, GROQ_EXIGER_GRATUIT, GROQ_TPM_MAX_GRATUIT = None, 128, True, 20000

    llm = creer_client_llm(Reglages, JournalMemoire())
    g = llm.groq
    assert llm.mode == "groq" and g.cle_presente and g.modele == "qwen/qwen3.8-27b"
    assert (g.timeout_s, g.attente_429_max_s, g.marge_raisonnement, g.tpm_max_gratuit) == (9.0, 1.5, 128, 20000)
    assert "gsk_factice" not in repr(g)
