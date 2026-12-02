# Banc LLM du module 1 — jeu de validation (29 demandes)

Généré par `scripts/banc_llm.py rapport` depuis `docs/ia/resultats/llm_banc_passages/*.json` (un fichier par passage, provenance complète). Jeu test jamais utilisé.

## Définitions (fixées avant la mesure)

- Repli : appel en erreur ou de plus de 25 s (`NLU_DELAI_LLM_S`).
- F1 API : F1 macro hybride (variante B, garde-fou) où les demandes en repli reçoivent la sortie des règles, comme la route ; champs de la macro = ceux du passage sans délai (support ≥ 5).
- F1 champs LLM : sortie brute du LLM avant fusion (nb_voyageurs, nb_adultes, nb_enfants, preferences, activites_souhaitees, mobilite_reduite, hors_sujet), macro sur support ≥ 5.
- p50 / p95 : latence des appels LLM, rang le plus proche ; préchauffage exclu.
- RAM pic : `docker stats` du conteneur Ollama toutes les 2 s.

## Partie 1 — optimisation d'Ollama (qwen2.5:3b)

| Passage | Modèle | Schéma | num_ctx | num_thread | num_predict | n | Replis | p50 | p95 | F1 API [IC 95 %] | F1 sans délai | F1 champs LLM | RAM pic | Préchauffage | Tronqué |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `optim-avant` | qwen2.5:3b | historique | défaut | défaut | 300 | 29 | **0** (0%) | 12.5 s | 14.2 s | **0.837** [0.757 ; 0.888] | 0.837 | 0.670 | 2531 Mo | 88.1 s | non |
| `optim-schema-historique` | qwen2.5:3b | historique | 3072 | défaut | 150 | 29 | **1** (3%) | 14.3 s | 21.9 s | **0.837** [0.757 ; 0.888] | 0.837 | 0.670 | 2801 Mo | 106.4 s | non |
| `optim-schema-minimal` | qwen2.5:3b | minimal | 3072 | défaut | 150 | 29 | **0** (0%) | 10.2 s | 11.9 s | **0.851** [0.772 ; 0.902] | 0.851 | 0.710 | 2899 Mo | 80.7 s | non |
| `optim-thread-10` | qwen2.5:3b | historique | 3072 | 10 | 150 | 10 | **0** (0%) | 14.4 s | 17.1 s | **0.959** [0.919 ; 1.000] | 0.959 | 0.700 | 2654 Mo | 90.8 s | non |
| `optim-thread-4` | qwen2.5:3b | historique | 3072 | 4 | 150 | 10 | **0** (0%) | 13.2 s | 15.7 s | **0.959** [0.919 ; 1.000] | 0.959 | 0.700 | 2477 Mo | 89.5 s | non |
| `optim-thread-6` | qwen2.5:3b | historique | 3072 | 6 | 150 | 10 | **1** (10%) | 14.2 s | 26.9 s | **0.959** [0.919 ; 1.000] | 0.959 | 0.700 | 2773 Mo | 94.8 s | non |
| `optim-thread-8` | qwen2.5:3b | historique | 3072 | 8 | 150 | 10 | **0** (0%) | 13.9 s | 15.9 s | **0.959** [0.919 ; 1.000] | 0.959 | 0.700 | 2818 Mo | 83.2 s | non |
| `optim-thread-defaut` | qwen2.5:3b | historique | 3072 | défaut | 150 | 10 | **0** (0%) | 13.9 s | 22.8 s | **0.959** [0.919 ; 1.000] | 0.959 | 0.700 | 2450 Mo | 81.5 s | non |

Les passages `optim-thread-*` ne portent que sur les 10 premières demandes (réglage de `num_thread` sur la latence) : leur F1 n'est pas comparable à celui des passages de 29 demandes.

## Partie 2 — banc de modèles

| Passage | Modèle | Schéma | num_ctx | num_thread | num_predict | n | Replis | p50 | p95 | F1 API [IC 95 %] | F1 sans délai | F1 champs LLM | RAM pic | Préchauffage | Tronqué |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `banc-gemma2-2b` | gemma2:2b | minimal | 3072 | défaut | 150 | 29 | **3** (10%) | 17.7 s | 26.7 s | **0.832** [0.749 ; 0.888] | 0.851 | 0.808 | 2413 Mo | 55.6 s | non |
| `banc-llama3.2-3b` | llama3.2:3b | minimal | 3072 | défaut | 150 | 29 | **0** (0%) | 10.2 s | 13.0 s | **0.834** [0.754 ; 0.891] | 0.834 | 0.704 | 2745 Mo | 103.9 s | non |
| `banc-phi3.5` | phi3.5:latest | minimal | 3072 | défaut | 150 | 29 | **3** (10%) | 15.3 s | 63.6 s | **0.851** [0.772 ; 0.902] | 0.851 | 0.633 | 3170 Mo | 159.4 s | non |
| `banc-qwen2.5-1.5b` | qwen2.5:1.5b | minimal | 3072 | défaut | 150 | 29 | **0** (0%) | 5.5 s | 6.4 s | **0.831** [0.758 ; 0.885] | 0.831 | 0.796 | 1738 Mo | 30.1 s | non |
| `banc-qwen2.5-3b` | qwen2.5:3b | minimal | 3072 | défaut | 150 | 29 | **0** (0%) | 9.8 s | 12.0 s | **0.851** [0.772 ; 0.902] | 0.851 | 0.710 | 2688 Mo | 76.1 s | non |

## Choix du modèle (critère fixé avant la mesure)

- gemma2:2b : écarté (3/29 replis = 10.3% ≥ 10 %)
- llama3.2:3b : éligible (0/29 replis, F1 API 0.834)
- phi3.5:latest : écarté (3/29 replis = 10.3% ≥ 10 %)
- qwen2.5:1.5b : éligible (0/29 replis, F1 API 0.831)
- qwen2.5:3b : éligible (0/29 replis, F1 API 0.851)
- meilleur F1 API 0.851 ; à 0,01 près : qwen2.5:3b (0.851, p50 9.8 s)
- retenu : qwen2.5:3b (plus petite p50 parmi eux, puis p95)

## Provenance des passages

| Passage | Digest | Ollama | Commit (modifs) | Date | Pile de dev | RAM libre Windows au départ | Limite conteneur | Contexte chargé | Appels réels |
|---|---|---|---|---|---|---|---|---|---|
| `banc-gemma2-2b` | `8ccf136fdd52` | 0.40.6 | `80367d4` (oui) | 2026-12-02 01:05 | arrêtée (postgres, postgres-ai, ollama seulement) | 0.37 Go | 3781 Mo | 3072 | 29 |
| `banc-llama3.2-3b` | `a80c4f17acd5` | 0.40.6 | `80367d4` (oui) | 2026-12-02 00:55 | arrêtée (postgres, postgres-ai, ollama seulement) | 0.03 Go | 3781 Mo | 3072 | 29 |
| `banc-phi3.5` | `61819fb370a3` | 0.40.6 | `80367d4` (oui) | 2026-12-02 01:20 | arrêtée (postgres, postgres-ai, ollama seulement) | 0.17 Go | 3781 Mo | 3072 | 29 |
| `banc-qwen2.5-1.5b` | `65ec06548149` | 0.40.6 | `80367d4` (oui) | 2026-12-02 00:48 | arrêtée (postgres, postgres-ai, ollama seulement) | 0.58 Go | 3781 Mo | 3072 | 29 |
| `banc-qwen2.5-3b` | `357c53fb659c` | 0.40.6 | `80367d4` (oui) | 2026-12-02 00:45 | arrêtée (postgres, postgres-ai, ollama seulement) | 0.25 Go | 3781 Mo | 3072 | 29 |
| `optim-avant` | `357c53fb659c` | 0.40.6 | `80367d4` (oui) | 2026-12-01 23:57 | arrêtée (postgres, postgres-ai, ollama seulement) | 0.91 Go | 3781 Mo | 4096 | 29 |
| `optim-schema-historique` | `357c53fb659c` | 0.40.6 | `80367d4` (oui) | 2026-12-02 00:31 | arrêtée (postgres, postgres-ai, ollama seulement) | 0.11 Go | 3781 Mo | 3072 | 29 |
| `optim-schema-minimal` | `357c53fb659c` | 0.40.6 | `80367d4` (oui) | 2026-12-02 00:38 | arrêtée (postgres, postgres-ai, ollama seulement) | 0.39 Go | 3781 Mo | 3072 | 29 |
| `optim-thread-10` | `357c53fb659c` | 0.40.6 | `80367d4` (oui) | 2026-12-02 00:21 | arrêtée (postgres, postgres-ai, ollama seulement) | 0.47 Go | 3781 Mo | 3072 | 10 |
| `optim-thread-4` | `357c53fb659c` | 0.40.6 | `80367d4` (oui) | 2026-12-02 00:08 | arrêtée (postgres, postgres-ai, ollama seulement) | 0.3 Go | 3781 Mo | 3072 | 10 |
| `optim-thread-6` | `357c53fb659c` | 0.40.6 | `80367d4` (oui) | 2026-12-02 00:13 | arrêtée (postgres, postgres-ai, ollama seulement) | 0.57 Go | 3781 Mo | 3072 | 10 |
| `optim-thread-8` | `357c53fb659c` | 0.40.6 | `80367d4` (oui) | 2026-12-02 00:16 | arrêtée (postgres, postgres-ai, ollama seulement) | 0.41 Go | 3781 Mo | 3072 | 10 |
| `optim-thread-defaut` | `357c53fb659c` | 0.40.6 | `80367d4` (oui) | 2026-12-02 00:04 | arrêtée (postgres, postgres-ai, ollama seulement) | 0.25 Go | 3781 Mo | 3072 | 10 |

## Conditions réelles : `POST /api/ai/comprendre` (pile de dev lancée, mesure lancée à la fin du préchauffage du service, qu'il ait réussi ou non)

| Mesure | Modèle | Replis (règles) | p50 | p95 | F1 macro (route) | Préchauffage | RAM libre au départ | Date | Note |
|---|---|---|---|---|---|---|---|---|---|
| `apres` | qwen2.5:3b | **0/29** | 11.2 s | 23.9 s | 0.851 | pret 147.5 s | 0.79 Go | 2026-12-02 01:33 | config retenue : qwen2.5:3b, num_ctx 3072, num_predict 150, schéma minimal, OLLAMA_NUM_PARALLEL=1 ; pile sans Next ; 2e lancement (le 1er s'est arrêté sur un délai de /health non intercepté) |
| `avant` | qwen2.5:3b | **11/29** | 12.6 s | 25.5 s | 0.830 | repli 300.6 s | 0.08 Go | 2026-12-01 23:48 | config actuelle : qwen2.5:3b, num_ctx 4096 (défaut), num_predict 300, schéma 9 champs ; pile sans Next |

## Taille des prompts (appels à froid) → num_ctx

| Modèle | Usage | Tokens du prompt | Sortie observée / plafond |
|---|---|---|---|
| qwen2.5:3b | nlu_hybride | 1103 | 82 / 300 |
| qwen2.5:3b | nlu_hybride_minimal | 886 | 61 / 300 |
| qwen2.5:3b | nlu_complet | 1955 | 224 / 700 |
| qwen2.5:3b | reco_reformulation | 762 | 270 / 600 |
| qwen2.5:3b | **num_ctx selon la règle** | **3072** | |
