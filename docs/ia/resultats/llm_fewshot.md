# Exemples few-shot fixes ou dynamiques — module 1, jeu de validation (29 demandes)

Généré par `scripts/banc_fewshot.py rapport` depuis `docs/ia/resultats/llm_fewshot_passages/*.json` (un fichier par passage, provenance complète). Jeu test jamais utilisé.

Configuration commune : variante B + garde-fou, schéma minimal, num_ctx 3072, num_predict 150, température 0 ; e5 chargé dans tous les passages.

## Par configuration (2 passages chacune)

| Configuration | Replis (sur 58) | p50 | p95 | F1 API (moyenne) | F1 API par passage | F1 sans délai par passage |
|---|---|---|---|---|---|---|
| qwen2.5:1.5b · dynamiques k=3 | **0**/58 | 9.3 s | 15.8 s | **0.836** | 0.836 · 0.836 | 0.836 · 0.836 |
| qwen2.5:1.5b · dynamiques k=5 | **0**/58 | 12.8 s | 22.0 s | **0.830** | 0.830 · 0.830 | 0.830 · 0.830 |
| qwen2.5:1.5b · fixes | **0**/58 | 5.0 s | 7.8 s | **0.831** | 0.831 · 0.831 | 0.831 · 0.831 |
| qwen2.5:3b · dynamiques k=3 | **23**/58 | 20.5 s | 54.2 s | **0.840** | 0.845 · 0.836 | 0.845 · 0.845 |
| qwen2.5:3b · dynamiques k=5 | **54**/58 | 37.2 s | 61.7 s | **0.814** | 0.814 · 0.814 | 0.833 · 0.833 |
| qwen2.5:3b · fixes | **1**/58 | 11.1 s | 18.6 s | **0.851** | 0.851 · 0.851 | 0.851 · 0.851 |

## Critère (fixé avant la mesure)

- référence qwen2.5:3b · fixes : 1/58 replis, F1 API 0.851, p50 11.1 s, p95 18.6 s
- qwen2.5:1.5b · dynamiques k=3 : éligible mais pas meilleure (F1 API 0.836 ≤ 0.851)
- qwen2.5:1.5b · dynamiques k=5 : écartée (p95 22.0 s > 20 s)
- qwen2.5:1.5b · fixes : éligible mais pas meilleure (F1 API 0.831 ≤ 0.851)
- qwen2.5:3b · dynamiques k=3 : écartée (23 replis > 1 pour la référence)
- qwen2.5:3b · dynamiques k=5 : écartée (54 replis > 1 pour la référence)
- qwen2.5:3b · fixes : éligible (configuration actuelle)
- aucune configuration ne fait mieux : on garde l'actuelle (qwen2.5:3b · fixes)

## Par passage

Tokens du prompt : `prompt_eval_count` d'Ollama, qui compte le prompt entier même quand son préfixe est en cache ; l'effet du cache se lit dans le temps d'évaluation du prompt.

| Passage | Replis | p50 | p95 | max | F1 API [IC 95 %] | F1 champs LLM | Tokens du prompt p50 (max) | Évaluation du prompt p50 | Choix des exemples p50 | Préchauffage | RAM pic | RAM libre au départ | Tronqué |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `fewshot-1.5b-dyn3-r1` | 0/29 | 9.5 s | 16.2 s | 16.3 s | 0.836 [0.759 ; 0.887] | 0.654 | 689 (750) | 4819.0 ms | 89.1 ms | 38.3 s | 2599 Mo | 0.23 Go | non |
| `fewshot-1.5b-dyn3-r2` | 0/29 | 9.2 s | 12.6 s | 15.8 s | 0.836 [0.759 ; 0.887] | 0.654 | 689 (750) | 4827.5 ms | 90.2 ms | 39.8 s | 2596 Mo | 0.18 Go | non |
| `fewshot-1.5b-dyn5-r1` | 0/29 | 13.4 s | 22.0 s | 23.6 s | 0.830 [0.749 ; 0.881] | 0.719 | 900 (1015) | 8519.6 ms | 162.4 ms | 44.2 s | 2726 Mo | 0.4 Go | non |
| `fewshot-1.5b-dyn5-r2` | 0/29 | 12.8 s | 20.0 s | 22.7 s | 0.830 [0.749 ; 0.881] | 0.719 | 900 (1015) | 7916.0 ms | 143.7 ms | 44.5 s | 2727 Mo | 0.12 Go | non |
| `fewshot-1.5b-fixes-r1` | 0/29 | 4.9 s | 5.9 s | 6.0 s | 0.831 [0.758 ; 0.885] | 0.796 | 880 (893) | 647.0 ms | — | 45.0 s | 1262 Mo | 0.15 Go | non |
| `fewshot-1.5b-fixes-r2` | 0/29 | 5.2 s | 8.1 s | 8.8 s | 0.831 [0.758 ; 0.885] | 0.796 | 880 (893) | 670.0 ms | — | 38.9 s | 2187 Mo | 0.91 Go | non |
| `fewshot-3b-dyn3-r1` | 2/29 | 19.2 s | 30.6 s | 36.8 s | 0.845 [0.765 ; 0.896] | 0.717 | 689 (750) | 9711.7 ms | 159.5 ms | 82.3 s | 2907 Mo | 0.64 Go | non |
| `fewshot-3b-dyn3-r2` | 21/29 | 36.4 s | 72.6 s | 73.7 s | 0.836 [0.756 ; 0.887] | 0.717 | 689 (750) | 14008.4 ms | 404.8 ms | 83.3 s | 2818 Mo | 0.12 Go | non |
| `fewshot-3b-dyn5-r1` | 27/29 | 41.4 s | 62.9 s | 81.2 s | 0.814 [0.729 ; 0.873] | 0.766 | 900 (1015) | 23465.6 ms | 387.7 ms | 118.8 s | 2888 Mo | 0.22 Go | non |
| `fewshot-3b-dyn5-r2` | 27/29 | 36.7 s | 48.9 s | 59.8 s | 0.814 [0.729 ; 0.873] | 0.766 | 900 (1015) | 23101.2 ms | 332.6 ms | 131.1 s | 2910 Mo | 0.12 Go | non |
| `fewshot-3b-fixes-r1` | 0/29 | 11.5 s | 18.4 s | 18.6 s | 0.851 [0.772 ; 0.902] | 0.710 | 880 (893) | 1609.1 ms | — | 86.6 s | 2799 Mo | 0.6 Go | non |
| `fewshot-3b-fixes-r2` | 1/29 | 10.8 s | 21.3 s | 28.5 s | 0.851 [0.772 ; 0.902] | 0.710 | 880 (893) | 1417.3 ms | — | 100.7 s | 2812 Mo | 0.13 Go | non |

## Provenance

| Passage | Digest | Ollama | Commit (modifs) | Date | Pile | Appels réels |
|---|---|---|---|---|---|---|
| `fewshot-1.5b-dyn3-r1` | `65ec06548149` | 0.40.6 | `c099582` (oui) | 2026-12-03 00:16 | arrêtée (postgres, postgres-ai, ollama seulement) | 29 |
| `fewshot-1.5b-dyn3-r2` | `65ec06548149` | 0.40.6 | `c099582` (oui) | 2026-12-03 00:38 | arrêtée (postgres, postgres-ai, ollama seulement) | 29 |
| `fewshot-1.5b-dyn5-r1` | `65ec06548149` | 0.40.6 | `c099582` (oui) | 2026-12-03 00:24 | arrêtée (postgres, postgres-ai, ollama seulement) | 29 |
| `fewshot-1.5b-dyn5-r2` | `65ec06548149` | 0.40.6 | `c099582` (oui) | 2026-12-03 00:32 | arrêtée (postgres, postgres-ai, ollama seulement) | 29 |
| `fewshot-1.5b-fixes-r1` | `65ec06548149` | 0.40.6 | `c099582` (oui) | 2026-12-03 00:10 | arrêtée (postgres, postgres-ai, ollama seulement) | 29 |
| `fewshot-1.5b-fixes-r2` | `65ec06548149` | 0.40.6 | `c099582` (oui) | 2026-12-03 00:42 | arrêtée (postgres, postgres-ai, ollama seulement) | 29 |
| `fewshot-3b-dyn3-r1` | `357c53fb659c` | 0.40.6 | `c099582` (oui) | 2026-12-02 23:43 | arrêtée (postgres, postgres-ai, ollama seulement) | 29 |
| `fewshot-3b-dyn3-r2` | `357c53fb659c` | 0.40.6 | `c099582` (oui) | 2026-12-03 01:23 | arrêtée (postgres, postgres-ai, ollama seulement) | 29 |
| `fewshot-3b-dyn5-r1` | `357c53fb659c` | 0.40.6 | `c099582` (oui) | 2026-12-03 00:06 | arrêtée (postgres, postgres-ai, ollama seulement) | 29 |
| `fewshot-3b-dyn5-r2` | `357c53fb659c` | 0.40.6 | `c099582` (oui) | 2026-12-03 01:03 | arrêtée (postgres, postgres-ai, ollama seulement) | 29 |
| `fewshot-3b-fixes-r1` | `357c53fb659c` | 0.40.6 | `c099582` (oui) | 2026-12-02 23:31 | arrêtée (postgres, postgres-ai, ollama seulement) | 29 |
| `fewshot-3b-fixes-r2` | `357c53fb659c` | 0.40.6 | `c099582` (oui) | 2026-12-03 01:32 | arrêtée (postgres, postgres-ai, ollama seulement) | 29 |

## Taille du prompt (appels à froid, sans cache)

| Modèle | Prompt | Tokens | Marge sous num_ctx (− num_predict) |
|---|---|---|---|
| qwen2.5:3b | fixes | 886 | 2036 |
| qwen2.5:3b | dynamiques_k5_pire_cas | 1094 | 1828 |
| qwen2.5:1.5b | fixes | 886 | 2036 |
| qwen2.5:1.5b | dynamiques_k5_pire_cas | 1094 | 1828 |
