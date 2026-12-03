"""Test de l'agent (boucle A1) avec un VRAI LLM, en une commande (étape 8, lot A1).

Trois étapes, chacune arrête le test avec une explication si elle échoue :

1. **Diagnostic** : quel LLM sera utilisé (`--provider`, sinon `LLM_PROVIDER` du .env), clés Claude et Groq
   présentes ou non (leur valeur n'est jamais affichée), Ollama joignable ou non ;
2. **Appel réel avec outil** : le LLM doit appeler l'outil `meteo` (comme l'agent appelle ses 8 outils) ;
   l'appel est journalisé dans `llm_appels` ;
3. **Les 4 scénarios de l'agent** (`scenario_demo.py`, lot A4) joués par la route SSE avec la boucle A1
   réelle ; transcription et évaluation dans `docs/ia/resultats/`.

Prérequis : Docker démarré et `docker compose up -d postgres-ai` ; avec `--donnees reelles`, aussi catalog
(:8002) et l'index construit (`scripts/indexer.py`). Puis l'un des deux LLM :
- Claude : ajouter soi-même `ANTHROPIC_API_KEY=...` dans `services/ai/.env` (jamais dans Git) ;
- Ollama : un serveur joignable à `OLLAMA_URL` (par exemple sur une autre machine), modèle `OLLAMA_MODEL` ;
- Groq (niveau gratuit seulement) : `GROQ_API_KEY=...` dans `services/ai/.env`, modèle `GROQ_MODEL`.

Usage (depuis services/ai) :
    ..\\..\\.venv\\Scripts\\python scripts\\essai_agent_reel.py --verifier-seulement   # étapes 1 et 2
    ..\\..\\.venv\\Scripts\\python scripts\\essai_agent_reel.py                        # tout, données de démo
    ..\\..\\.venv\\Scripts\\python scripts\\essai_agent_reel.py --provider claude --donnees reelles
    ..\\..\\.venv\\Scripts\\python scripts\\essai_agent_reel.py --provider groq --donnees reelles --sortie ..\\..\\docs\\ia\\resultats\\agent_groq

Codes de sortie : 0 réussi · 1 erreur du LLM · 2 refus de sécurité · 3 aucun LLM utilisable · sinon le code
de `scenario_demo.py`.
"""

import argparse
import asyncio
import os
import subprocess
import sys
from pathlib import Path

RACINE_AI = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE_AI))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import httpx

from app.config import settings

AUCUN_LLM = 3


def ollama_joignable(url: str) -> bool:
    try:
        return httpx.get(f"{url.rstrip('/')}/api/tags", timeout=3).status_code == 200
    except httpx.HTTPError:
        return False


def diagnostic(provider: str) -> str | None:
    """Renvoie le fournisseur à utiliser, ou None (avec l'explication affichée) si aucun n'est utilisable."""
    cle = bool((settings.ANTHROPIC_API_KEY or "").strip())
    groq = bool((getattr(settings, "GROQ_API_KEY", None) or "").strip())
    ollama = ollama_joignable(settings.OLLAMA_URL)
    print("1. Diagnostic")
    print(f"   fournisseur demandé : {provider}")
    print(f"   clé Claude (ANTHROPIC_API_KEY) : {'présente' if cle else 'absente'} · modèle {settings.CLAUDE_MODEL}")
    print(f"   clé Groq (GROQ_API_KEY, niveau gratuit) : {'présente' if groq else 'absente'} · "
          f"modèle {getattr(settings, 'GROQ_MODEL', '?')}")
    print(f"   Ollama ({settings.OLLAMA_URL}) : {'joignable' if ollama else 'injoignable'} · modèle {settings.OLLAMA_MODEL}")
    if provider == "claude" and not cle:
        print("   ✗ Pas de clé Claude. Ajoute toi-même la ligne ANTHROPIC_API_KEY=... dans services/ai/.env "
              "(fichier non versionné), puis relance.")
        return None
    if provider == "groq" and not groq:
        print("   ✗ Pas de clé Groq. Ajoute toi-même la ligne GROQ_API_KEY=... dans services/ai/.env "
              "(fichier non versionné ; niveau gratuit uniquement), puis relance.")
        return None
    if provider == "ollama" and not ollama:
        print("   ✗ Ollama ne répond pas. Démarre-le sur une machine du réseau et mets son adresse dans "
              "OLLAMA_URL (services/ai/.env), ou utilise --provider claude avec une clé.")
        return None
    if provider == "auto" and not (cle or groq or ollama):
        print("   ✗ Aucun LLM utilisable : ni clé Claude, ni Ollama joignable. Deux possibilités :")
        print("     - ajouter ANTHROPIC_API_KEY=... dans services/ai/.env (Claude) ;")
        print("     - mettre OLLAMA_URL vers un Ollama qui tourne sur une autre machine.")
        return None
    if provider == "auto":
        print(f"   → auto : Claude {'en premier' if cle else 'absent'}, Groq {'ensuite' if groq else 'absent'}, "
              f"Ollama {'en secours' if ollama else 'absent'}")
    return provider


def main() -> int:
    parser = argparse.ArgumentParser(description="Test de l'agent avec un vrai LLM.")
    parser.add_argument("--provider", choices=["claude", "ollama", "groq", "auto"], default=settings.LLM_PROVIDER)
    parser.add_argument("--donnees", choices=["demo", "reelles"], default="demo",
                        help="demo : sources simulées ; reelles : catalog et index réels")
    parser.add_argument("--verifier-seulement", action="store_true", help="étapes 1 et 2 seulement")
    parser.add_argument("--sortie", help="dossier des résultats des scénarios (défaut : docs/ia/resultats) ; "
                        "un autre dossier n'écrase pas l'évaluation de la démo")
    args = parser.parse_args()

    provider = diagnostic(args.provider)
    if provider is None:
        return AUCUN_LLM

    print("\n2. Appel réel avec outil (journalisé dans llm_appels)")
    from scripts.essai_llm import essayer

    code = asyncio.run(essayer(provider, "outil", journaliser=True))
    if code != 0:
        print("   ✗ Le LLM n'a pas répondu correctement : le test des scénarios n'est pas lancé.")
        return code
    if args.verifier_seulement:
        print("\n✓ Le LLM répond et sait appeler un outil. Lance sans --verifier-seulement pour les 4 scénarios.")
        return 0

    print(f"\n3. Les 4 scénarios de l'agent, boucle A1 réelle, données « {args.donnees} »")
    env = os.environ | {"LLM_PROVIDER": provider, "PYTHONIOENCODING": "utf-8"}
    commande = [sys.executable, str(RACINE_AI / "scripts" / "scenario_demo.py"),
                "--boucle", "reelle", "--donnees", args.donnees]
    if args.sortie:
        commande += ["--sortie", str(Path(args.sortie).resolve())]
    code = subprocess.call(commande, cwd=RACINE_AI, env=env)
    print("\nRésultats : docs/ia/resultats/agent_scenarios_eval.md (évaluation) et "
          "agent_scenarios_<date>_a1_<données>.md (transcription).")
    print("Vérifier en tête de transcription : « boucle A1 réelle » (et non « simulée »).")
    return code


if __name__ == "__main__":
    sys.exit(main())
