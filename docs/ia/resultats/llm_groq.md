# Banc Groq du module 1 — jeu de validation (29 demandes), niveau gratuit

Généré par `scripts/banc_groq.py rapport` depuis `docs/ia/resultats/llm_groq_passages/*.json`. Jeu test jamais utilisé.

## Définitions (identiques au banc LLM, fixées avant la mesure)

- Configuration de la référence : variante B, garde-fou, schéma minimal, 5 exemples fixes, même prompt.
- Repli : appel en erreur (dont refus de la limite gratuite) ou de plus de 25 s.
- F1 API : F1 macro hybride où les demandes en repli reçoivent la sortie des règles, comme la route.
- p50 / p95 : latence de tous les appels, erreurs comprises, comme le banc LLM (attente d'une reprise après 429 comprise, pause de rythme exclue).
- 429 : réponses « limite atteinte » de Groq ; reprises = nouvelle tentative après `retry-after` ≤ 3 s.

## Référence (banc LLM du 02/12/2026, non relancée)

| Passage | Modèle | n | Replis | p50 | p95 | F1 API [IC 95 %] | F1 champs LLM |
|---|---|---|---|---|---|---|---|
| `banc-qwen2.5-3b` | qwen2.5:3b | 29 | 0 | 9.8 s | 12.0 s | **0.851** [0.772 ; 0.902] | 0.710 |

## Passages Groq (rythme sous la limite par minute)

| Passage | Modèle | Raisonnement | n | Replis | Refus (limite) | 429 (reprises) | p50 | p95 | F1 API [IC 95 %] | F1 sans délai | F1 champs LLM | Jetons / demande |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `groq-openai-gpt-oss-120b` | openai/gpt-oss-120b | low | 29 | **8** (28%) | 0 | 0 (0) | 1.0 s | 3.2 s | **0.836** [0.761 ; 0.890] | 0.836 | 0.802 | 1217 |
| `groq-openai-gpt-oss-20b` | openai/gpt-oss-20b | low | 29 | **0** (0%) | 0 | 0 (0) | 0.8 s | 1.1 s | **0.842** [0.766 ; 0.895] | 0.842 | 0.887 | 1205 |
| `groq-qwen-qwen3.8-27b` | qwen/qwen3.8-27b | none | 29 | **2** (7%) | 0 | 1 (1) | 0.8 s | 2.6 s | **0.840** [0.760 ; 0.893] | 0.840 | 0.788 | 919 |

## Rafale (10 demandes sans pause, hors critère)

| Passage | Modèle | Raisonnement | n | Replis | Refus (limite) | 429 (reprises) | p50 | p95 | F1 API [IC 95 %] | F1 sans délai | F1 champs LLM | Jetons / demande |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `rafale-openai-gpt-oss-20b` | openai/gpt-oss-20b | low | 10 | **0** (0%) | 0 | 0 (0) | 0.6 s | 1.0 s | **0.952** [0.860 ; 1.000] | 0.952 | 0.867 | 1205 |

## Essais partiels (hors critère)

| Passage | Modèle | Raisonnement | n | Replis | Refus (limite) | 429 (reprises) | p50 | p95 | F1 API [IC 95 %] | F1 sans délai | F1 champs LLM | Jetons / demande |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `essai-qwen3.8` | qwen/qwen3.8-27b | none | 2 | **0** (0%) | 0 | 0 (0) | 1.2 s | 1.3 s | **—** — | — | — | 926 |

## Décision (critère fixé avant la mesure)

- openai/gpt-oss-120b : écarté (8/29 replis = 27.6% ≥ 10 %)
- openai/gpt-oss-20b : éligible (0/29 replis, F1 API 0.842)
- qwen/qwen3.8-27b : éligible (2/29 replis, F1 API 0.840)
- meilleur F1 API 0.842 ; à 0,01 près : openai/gpt-oss-20b (0.842, p50 0.8 s), qwen/qwen3.8-27b (0.840, p50 0.8 s)
- retenu : openai/gpt-oss-20b (plus petite p50 parmi eux, puis p95)
- F1 API 0.842 contre 0.851 pour qwen2.5:3b (seuil 0.841) : ok
- p95 1.1 s (seuil 5 s) : ok
- → Groq (openai/gpt-oss-20b) recommandé par défaut (activation laissée à l'utilisateur)

## Provenance

| Passage | Commit (modifs) | Date | Appels réels | Durée | Pause de rythme | Limites lues à la fin | Hors gratuit |
|---|---|---|---|---|---|---|---|
| `essai-qwen3.8` | `bf3f4b8` (oui) | 2026-12-03 19:30 | 2 | 4.7 s | 2.0 s | 1000 req/jour, 8000 jetons/min | non |
| `groq-openai-gpt-oss-120b` | `bf3f4b8` (oui) | 2026-12-03 19:33 | 29 | 185.3 s | 155.6 s | 1000 req/jour, 8000 jetons/min | non |
| `groq-openai-gpt-oss-20b` | `bf3f4b8` (oui) | 2026-12-03 19:30 | 29 | 179.6 s | 155.9 s | 1000 req/jour, 8000 jetons/min | non |
| `groq-qwen-qwen3.8-27b` | `bf3f4b8` (oui) | 2026-12-03 19:37 | 29 | 195.7 s | 168.7 s | 1000 req/jour, 8000 jetons/min | non |
| `rafale-openai-gpt-oss-20b` | `bf3f4b8` (oui) | 2026-12-03 19:43 | 10 | 6.5 s | 0.0 s | 1000 req/jour, 8000 jetons/min | non |
