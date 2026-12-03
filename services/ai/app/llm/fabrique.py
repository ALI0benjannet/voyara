"""Choix du fournisseur LLM et bascule automatique (étape 3).

`LLM_PROVIDER` :
- `claude` : Claude seul (une panne remonte à l'appelant) ;
- `ollama` : Ollama seul (coût nul, hors-ligne) ;
- `groq`   : Groq seul, niveau gratuit uniquement (une limite atteinte remonte à l'appelant) ;
- `auto`   : Claude, puis Groq, puis Ollama. On passe au suivant si la clé est absente ou refusée,
  si le fournisseur est indisponible (réseau, délai, 429 dont le quota gratuit de Groq, 5xx) ou si
  la requête est rejetée. Sans clé Claude ni clé Groq : Ollama directement (comportement d'origine).
Un **refus de sécurité ne déclenche jamais de bascule** : le contourner avec un autre modèle
irait contre la décision du classifieur. Chaque tentative est journalisée, chaînée par
`appel_parent_id`.
"""

import asyncio
import time
from typing import Any

from app.llm.base import (
    LLMCleAbsente,
    LLMIndisponible,
    LLMProvider,
    LLMRefus,
    LLMRequeteInvalide,
    Message,
    Outil,
    ReponseLLM,
)
from app.llm.claude import ClaudeProvider
from app.llm.groq import GroqProvider
from app.llm.journal import JournalLLM
from app.llm.ollama import OllamaProvider

MODES = ("claude", "ollama", "groq", "auto")


def _ms_depuis(debut: float) -> int:
    return round((time.perf_counter() - debut) * 1000)


ERREURS_DE_BASCULE = (LLMCleAbsente, LLMIndisponible, LLMRequeteInvalide)


class ClientLLM:
    """Point d'entrée unique du métier vers les LLM."""

    def __init__(self, mode: str, claude: ClaudeProvider, ollama: OllamaProvider, journal: JournalLLM,
                 groq: GroqProvider | None = None):
        if mode not in MODES:
            raise ValueError(f"LLM_PROVIDER inconnu : {mode!r} (attendu : {', '.join(MODES)})")
        if mode == "groq" and groq is None:
            raise ValueError("LLM_PROVIDER=groq sans fournisseur Groq")
        self.mode = mode
        self.claude = claude
        self.ollama = ollama
        # Facultatif : les appelants d'avant Groq (scripts, tests) construisent toujours ClientLLM sans lui.
        self.groq = groq
        self.journal = journal

    async def _appeler(
        self, provider: LLMProvider, usage: str, parent: int | None, basculable: bool = False,
        **params: Any,
    ) -> tuple[ReponseLLM, int | None]:
        debut = time.perf_counter()
        try:
            reponse = await provider.generer(**params)
        except asyncio.CancelledError:
            # Appel coupé par l'appelant (`asyncio.wait_for` du délai de la route) : `CancelledError`
            # n'est pas une `Exception`, il échappait au journal. Écriture protégée par `shield`
            # (une seconde annulation ne doit pas la perdre), puis l'annulation continue.
            await asyncio.shield(self.journal.enregistrer(
                provider.nom, provider.modele, "delai", usage, latence_ms=_ms_depuis(debut),
                erreur="appel coupé par le délai de l'appelant", appel_parent_id=parent))
            raise
        except LLMRefus as exc:
            await self.journal.enregistrer(provider.nom, provider.modele, "refus", usage,
                                           latence_ms=_ms_depuis(debut),
                                           erreur=f"catégorie={exc.categorie}", appel_parent_id=parent)
            raise
        except Exception as exc:
            # Le temps perdu compte aussi : un délai dépassé coûte OLLAMA_TIMEOUT_S secondes.
            statut = "bascule" if basculable and isinstance(exc, ERREURS_DE_BASCULE) else "erreur"
            exc.id_journal = await self.journal.enregistrer(  # type: ignore[attr-defined]
                provider.nom, provider.modele, statut, usage, latence_ms=_ms_depuis(debut),
                erreur=exc, appel_parent_id=parent)
            raise
        id_journal = await self.journal.enregistrer(
            provider.nom, reponse.modele, "succes", usage,
            tokens_entree=reponse.tokens_entree, tokens_sortie=reponse.tokens_sortie,
            latence_ms=reponse.latence_ms, cout_estime=reponse.cout_estime, appel_parent_id=parent,
        )
        return reponse, id_journal

    async def generer(
        self,
        messages: list[Message],
        systeme: str | None = None,
        outils: list[Outil] | None = None,
        schema_sortie: dict[str, Any] | None = None,
        max_tokens: int = 16000,
        temperature: float | None = None,
        usage: str = "inconnu",
    ) -> ReponseLLM:
        params = {"messages": messages, "systeme": systeme, "outils": outils,
                  "schema_sortie": schema_sortie, "max_tokens": max_tokens, "temperature": temperature}
        if self.mode == "claude":
            return (await self._appeler(self.claude, usage, None, **params))[0]
        if self.mode == "ollama":
            return (await self._appeler(self.ollama, usage, None, **params))[0]
        if self.mode == "groq":
            return (await self._appeler(self.groq, usage, None, **params))[0]

        # Mode auto : Claude, puis Groq (s'il est configuré), puis Ollama.
        parent: int | None = None
        premier: str | None = None
        for provider, variable in ((self.claude, "ANTHROPIC_API_KEY"), (self.groq, "GROQ_API_KEY")):
            if provider is None:
                continue
            premier = premier or provider.nom
            if not provider.cle_presente:
                # Une clé absente n'est journalisée que pour Claude (comportement d'origine) : un poste sans
                # Groq ne doit pas voir apparaître une ligne « groq » à chaque appel.
                if provider is self.claude:
                    parent = await self.journal.enregistrer(
                        provider.nom, provider.modele, "bascule", usage, erreur=f"{variable} absente",
                        appel_parent_id=parent)
                continue
            try:
                return (await self._appeler(provider, usage, parent, basculable=True, **params))[0]
            except ERREURS_DE_BASCULE as exc:
                parent = getattr(exc, "id_journal", None) or parent
        reponse, _ = await self._appeler(self.ollama, usage, parent, **params)
        reponse.bascule_depuis = premier
        return reponse


def creer_client_llm(settings: Any, journal: JournalLLM) -> ClientLLM:
    claude = ClaudeProvider(
        api_key=settings.ANTHROPIC_API_KEY,
        modele=settings.CLAUDE_MODEL,
        effort=settings.CLAUDE_EFFORT,
        timeout_s=settings.CLAUDE_TIMEOUT_S,
        max_retries=settings.CLAUDE_MAX_RETRIES,
        replis_serveur=settings.CLAUDE_FALLBACKS,
    )
    ollama = OllamaProvider(settings.OLLAMA_URL, settings.OLLAMA_MODEL, settings.OLLAMA_TIMEOUT_S,
                            keep_alive=getattr(settings, "OLLAMA_KEEP_ALIVE", None),
                            num_ctx=getattr(settings, "OLLAMA_NUM_CTX", None),
                            num_thread=getattr(settings, "OLLAMA_NUM_THREAD", None))
    groq = GroqProvider(
        api_key=getattr(settings, "GROQ_API_KEY", None),
        modele=getattr(settings, "GROQ_MODEL", "openai/gpt-oss-20b"),
        timeout_s=getattr(settings, "GROQ_TIMEOUT_S", 20.0),
        attente_429_max_s=getattr(settings, "GROQ_ATTENTE_429_MAX_S", 3.0),
        raisonnement=getattr(settings, "GROQ_RAISONNEMENT", None),
        marge_raisonnement=getattr(settings, "GROQ_MARGE_RAISONNEMENT", 256),
        exiger_gratuit=getattr(settings, "GROQ_EXIGER_GRATUIT", True),
        tpm_max_gratuit=getattr(settings, "GROQ_TPM_MAX_GRATUIT", 30000),
    )
    return ClientLLM(settings.LLM_PROVIDER, claude, ollama, journal, groq=groq)
