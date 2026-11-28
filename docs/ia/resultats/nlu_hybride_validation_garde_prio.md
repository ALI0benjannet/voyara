# Évaluation NLU — méthode `hybride`, jeu `validation` — avec garde-fou des voyageurs — variante B (priorité des règles sur type_voyage et niveau_marche_max)

## Provenance

| Élément | Valeur |
|---|---|
| Commit Git | `a084ea6` |
| Modifications non commitées | oui (22 fichiers modifiés ou non suivis) |
| Variante | v1 |
| Garde-fou des voyageurs | oui |
| Priorité des règles (variante B) | oui |
| LLM | Ollama `qwen2.5:3b` (digest `357c53fb659c`), serveur Ollama 0.40.6 · temperature 0.0 |
| Demandes évaluées | 29 |
| Date | 2026-11-28 18:34 |
| Replis sur les règles | 0 |
| Appels LLM réels (hors cache) | 0 |

## Conditions API

Simulation depuis le cache (aucun nouvel appel) : chaque demande dont l'appel Ollama a dépassé `NLU_DELAI_LLM_S` = 25 s reçoit la sortie des règles seules, comme la route. Le résultat officiel reste le F1 sans limite de temps ci-dessous ; celui-ci est une donnée pour l'étape 9.

| Conditions API | Valeur |
|---|---|
| Demandes au-delà de 25 s (repli sur les règles) | 1 / 29 (3.4%) |
| F1 macro en conditions API | 0.836 |
| F1 transport macro en conditions API | 0.828 |

> Généré le 2026-11-28 par `services/ai/scripts/evaluer_nlu.py`. 29 demandes relues (`valide` ou `corrige`). LLM : Ollama `qwen2.5:3b` (local). Coût : **0 DT** (aucun appel payant).

## Scores

| Score | Valeur |
|---|---|
| **F1 macro** (champs de support ≥ 5, critère « fini » ≥ 0,85) | **0.837** |
| F1 micro global (28 champs) | 0.883 |
| **F1 transport macro** (8 champs, support ≥ 5) | **0.828** |
| F1 transport micro | 0.889 |
| IC 95 % du F1 macro (bootstrap, 1000 tirages, graine 20261109) | [0.757 ; 0.888] |
| IC 95 % du F1 transport macro (idem) | [0.571 ; 0.982] |
| Latence moyenne | 16.1 s |
| Méthode effective | hybride 29 |
| Replis sur les règles (LLM en panne, trop lent ou JSON invalide) | 0 |
| Coût | 0 DT |

Champs hors moyenne macro (support < 5) : `autres_villes` (0), `date_debut` (4), `budget_illimite` (0), `activites_souhaitees` (3), `mobilite_reduite` (2), `ville_depart` (3), `vol` (4), `vol_direct` (1), `boite_auto` (1), `priorite` (0), `hors_sujet` (2).

## Par champ

| Champ | Support | Précision | Rappel | F1 | Exactitude | Macro |
|---|---|---|---|---|---|---|
| `destination` | 27 | 0.964 | 1.000 | 0.982 | 0.966 | oui |
| `autres_villes` | 0 | — | — | — | 1.000 | non |
| `date_debut` | 4 | 1.000 | 1.000 | 1.000 | 1.000 | non |
| `duree_jours` | 27 | 1.000 | 0.963 | 0.981 | 0.966 | oui |
| `nb_nuits` | 25 | 0.920 | 0.920 | 0.920 | 0.897 | oui |
| `budget_montant` | 25 | 0.960 | 0.960 | 0.960 | 0.931 | oui |
| `budget_devise` | 25 | 0.960 | 0.960 | 0.960 | 0.931 | oui |
| `budget_base` | 25 | 0.960 | 0.960 | 0.960 | 0.931 | oui |
| `budget_illimite` | 0 | — | — | — | 1.000 | non |
| `nb_voyageurs` | 23 | 0.850 | 0.739 | 0.791 | 0.793 | oui |
| `nb_adultes` | 22 | 1.000 | 0.909 | 0.952 | 0.931 | oui |
| `nb_enfants` | 6 | 1.000 | 0.333 | 0.500 | 0.862 | oui |
| `type_voyage` | 24 | 0.850 | 0.708 | 0.773 | 0.759 | oui |
| `preferences` | 15 | 0.875 | 0.933 | 0.903 | 0.931 | oui |
| `activites_souhaitees` | 3 | 0.273 | 1.000 | 0.429 | 0.793 | non |
| `niveau_marche_max` | 7 | 0.600 | 0.429 | 0.500 | 0.793 | oui |
| `mobilite_reduite` | 2 | 0.500 | 1.000 | 0.667 | 0.931 | non |
| `langue` | 29 | 0.966 | 0.966 | 0.966 | 0.966 | oui |
| `ville_depart` (transport) | 3 | 1.000 | 1.000 | 1.000 | 1.000 | non |
| `vol` (transport) | 4 | 1.000 | 1.000 | 1.000 | 1.000 | non |
| `voiture` (transport) | 6 | 1.000 | 0.833 | 0.909 | 0.966 | oui |
| `transfert` (transport) | 5 | 1.000 | 0.600 | 0.750 | 0.931 | oui |
| `vol_direct` (transport) | 1 | 1.000 | 1.000 | 1.000 | 1.000 | non |
| `boite_auto` (transport) | 1 | 1.000 | 1.000 | 1.000 | 1.000 | non |
| `priorite` (transport) | 0 | — | — | — | 1.000 | non |
| `budget_inclut_transport` (transport) | 9 | 0.875 | 0.778 | 0.824 | 0.897 | oui |
| `hors_sujet` | 2 | — | 0.000 | 0.000 | 0.931 | non |
| `champs_manquants` | 8 | 0.421 | 1.000 | 0.593 | 0.759 | oui |

## Par langue et par source

| Groupe | n | F1 macro | F1 micro | F1 transport macro |
|---|---|---|---|---|
| langue = ar | 7 | 0.677 | 0.803 | 0.444 |
| langue = darija | 5 | 0.834 | 0.885 | 1.000 |
| langue = en | 3 | 0.858 | 0.839 | 1.000 |
| langue = fr | 14 | 0.848 | 0.924 | 0.600 |
| origine = propositions | 29 | 0.837 | 0.883 | 0.828 |

(F1 macro d'un groupe : mêmes champs que la moyenne globale.)

## Matrices d'erreurs

**`type_voyage`** (lignes : attendu, colonnes : prédit)

| attendu \ prédit | amis | couple | famille | groupe | solo | None |
|---|---|---|---|---|---|---|
| amis | 4 | · | · | · | · | · |
| couple | · | 4 | · | · | · | · |
| famille | · | 3 | 5 | · | · | 4 |
| groupe | · | · | · | 1 | · | · |
| solo | · | · | · | · | 3 | · |
| None | · | · | · | · | · | 5 |

**`besoins_transport.vol`** (lignes : attendu, colonnes : prédit)

| attendu \ prédit | indifferent | non | oui |
|---|---|---|---|
| indifferent | 25 | · | · |
| non | · | 1 | · |
| oui | · | · | 3 |

**`besoins_transport.voiture`** (lignes : attendu, colonnes : prédit)

| attendu \ prédit | indifferent | non | oui |
|---|---|---|---|
| indifferent | 23 | · | · |
| non | · | 3 | · |
| oui | 1 | · | 2 |

**`besoins_transport.transfert`** (lignes : attendu, colonnes : prédit)

| attendu \ prédit | indifferent | non | oui |
|---|---|---|---|
| indifferent | 24 | · | · |
| non | 1 | · | · |
| oui | 1 | · | 3 |

