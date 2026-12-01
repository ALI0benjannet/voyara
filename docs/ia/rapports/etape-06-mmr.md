# Étape 6 — Sous-tâche : choix du λ du MMR sur un jeu de validation

> Date : 2026-12-01 · Branche : ia/etape-06-mmr · Module(s) : 3 (Recommandation personnalisée)

## 1. Objectif

À l'étape 6, le MMR à λ = 0,7 (figé avant la mesure) a fait baisser la précision@5 de 0,218 sur le jeu officiel
`reco_cas.jsonl` (0,482 contre 0,700 sans MMR). Changer λ après avoir vu ce jeu aurait été du sur-ajustement.

Démarche décidée par l'utilisateur :
1. un **jeu de validation** de 10 profils, distinct du jeu officiel, relu avant toute mesure ;
2. un **critère fixé avant la mesure** : parmi {λ = 0,7 ; λ = 0,9 ; sans MMR}, la meilleure précision@5 sur la
   validation ; à **0,04** près (2 activités sur 50 places), la plus diversifiée ;
3. **un seul passage** sur `reco_cas.jsonl` avec le λ retenu (étiquette `final`), sans écraser les résultats
   officiels de l'étape 6.

Critère de « fini » : λ choisi par la règle sur la validation, passage final unique fait, résultats officiels
intacts.

## 2. Réalisé

| Fichier | Créé / modifié | Rôle (une ligne) |
|---|---|---|
| `services/ai/data/eval/reco_validation.jsonl` | créé | 10 profils V6-01 à V6-10, annotés à l'aveugle, relus par ali (8 ok, 1 retrait, 1 ajout) |
| `docs/ia/relecture/relecture_reco_validation.md` | créé | Fiche de relecture, décisions de relecture reportées |
| `services/ai/scripts/evaluer_reco.py` | modifié | `--choisir-lambda` (règle codée), `--final` (passage unique protégé), paramètres officiels figés |
| `services/ai/tests/test_evaluer_reco_choix.py` | créé | 7 tests : règle de décision, seuil 0,04, configurations, copie figée |
| `services/ai/app/recommandation/parametres.toml` | modifié | λ = 0,9, version 2026-12-01 |
| `services/ai/app/recommandation/parametres_etape06.toml` | créé | Copie figée des paramètres officiels de l'étape 6 (λ = 0,7), lue par l'évaluation |
| `services/ai/tests/test_reco_mmr_raisons.py`, `test_reco_criteres.py` | modifiés | Test du MMR à λ = 0,7 explicite ; lecture des paramètres indépendante de la version |
| `docs/ia/resultats/reco_validation.{md,csv}`, `reco_validation_profils.csv` | créés | Mesure sur la validation et décision |
| `docs/ia/resultats/reco_final.{md,csv}`, `reco_final_profils.csv` | créés | Passage final unique sur le jeu officiel |
| `services/ai/data/eval/README.md`, `CLAUDE.md`, `docs/architecture.md` | modifiés | Format du jeu, commande, nouveau λ |

## 3. Choix techniques

- **Jeu de validation distinct.**
  - Aucune combinaison destination + type de voyage + envies du jeu officiel n'est reprise. V6-08 a été changé avant la relecture : « Tunis, couple, culture » doublait presque R6-06.
  - Annotation **à l'aveugle** : le moteur n'a été lancé sur aucun de ces profils avant la relecture.
  - La fiche liste toutes les activités de la destination plutôt que les propositions du moteur.
  - Écarté : réutiliser une partie de `reco_cas.jsonl`, déjà vu.
- **V6-07 « Djerba, désert » gardé** (consigne : seulement si le catalogue a des excursions désert au départ de Djerba). Le catalogue en a deux : n° 36 Ksar Ghilane et n° 37 Matmata / Tataouine. Douz n'aurait eu qu'une activité.
- **Règle codée et testée avant la mesure** (`choisir_configuration`, 6 tests verts avant le lancement) :
  - meilleure P@5 ;
  - configurations à 0,04 près → la plus diversifiée ;
  - égalité restante → λ = 0,7 (la configuration en place).
- **« Sans MMR »** = classement par score seul (`avec_mmr=False`), exactement comme l'ablation de l'étape 6.
- **Passage final protégé** : `--final` lit la configuration marquée `retenue` dans `reco_validation.csv`, refuse de tourner si `reco_final.md` existe déjà, et n'écrit jamais `reco_eval.*`.
  - La recherche seule (étape 5) est mesurée dans le même passage : c'est une référence, pas un réglage.
- **Reproductibilité des résultats officiels.** Le service passe à λ = 0,9 (`parametres.toml`), mais l'évaluation lit `parametres_etape06.toml`, copie figée de l'étape 6 (λ = 0,7).
  - Un test vérifie que les deux fichiers ne diffèrent que par λ et la version.
  - Relancer `evaluer_reco.py` sans option redonne donc les chiffres de l'étape 6.
  - Écarté : relire λ dans un fichier de résultats, plus fragile.

## 4. Vérification

Relecture de la validation par ali appliquée avant la mesure : V6-04 retrait du n° 115 (golf), V6-10 ajout du
n° 82 (balade à cheval), 8 profils `ok`.

Règle de décision testée avant la mesure :
```
services\ai> ..\..\.venv\Scripts\python -m pytest -q -p no:warnings tests\test_evaluer_reco_choix.py
6 passed in 3.60s
```

Mesure sur la validation :
```
services\ai> ..\..\.venv\Scripts\python scripts\evaluer_reco.py --choisir-lambda
Modèle : multilingual-e5-base-bf16 (chargé en 55.9 s)
lambda_0.7  P@5 0.460 [0.400 ; 0.520]  div 0.904  couv 0.376
lambda_0.9  P@5 0.720 [0.620 ; 0.820]  div 0.709  couv 0.385
sans_mmr    P@5 0.740 [0.640 ; 0.860]  div 0.649  couv 0.385
Décision : lambda_0.9 — P@5 maximale 0.740 ; à 0.04 près : lambda_0.9, sans_mmr ; la plus diversifiée : lambda_0.9 → lambda_0.9
```

Passage final unique sur le jeu officiel :
```
services\ai> ..\..\.venv\Scripts\python scripts\evaluer_reco.py --final
lambda_0.9        P@5 0.691 [0.609 ; 0.773]  div 0.680  écart vs recherche +0.027 [-0.064 ; +0.118]
recherche_etape5  P@5 0.664 [0.591 ; 0.736]  div 0.664
```

Tests après passage du service à λ = 0,9 :
```
services\ai> ..\..\.venv\Scripts\python -m pytest -q -p no:warnings
1 failed, 484 passed     ← test_lire_parametres_depuis_un_fichier : remplaçait la chaîne exacte de l'ancienne version
485 passed in 11.42s     ← après correction (remplacement par expression régulière)
ruff check --select F,E9 → All checks passed!
```
`reco_eval.*` n'a pas été régénéré (fichiers de l'étape 6 inchangés).

## 5. Métriques

**Validation** (`reco_validation.jsonl`, 10 profils : fr 5, darija 2, en 2, ar 1 ; 3 à 6 pertinentes par profil) :

| Configuration | P@5 [IC 95 %] | P@5 normalisée | Diversité | Couverture |
|---|---:|---:|---:|---:|
| λ = 0,7 | 0,460 [0,400 ; 0,520] | 0,522 | 0,904 | 0,376 |
| **λ = 0,9 (retenu)** | **0,720** [0,620 ; 0,820] | 0,802 | 0,709 | 0,385 |
| sans MMR | 0,740 [0,640 ; 0,860] | 0,817 | 0,649 | 0,385 |

**Passage final** (`reco_cas.jsonl`, 22 profils, une seule fois) :

| Configuration | P@5 [IC 95 %] | Diversité | Couverture | Écart vs recherche seule [IC 95 %] |
|---|---:|---:|---:|---:|
| **λ = 0,9** | **0,691** [0,609 ; 0,773] | 0,680 | 0,598 | +0,027 [−0,064 ; +0,118] |
| recherche seule (étape 5) | 0,664 [0,591 ; 0,736] | 0,664 | 0,624 | — |
| *rappel étape 6, λ = 0,7 (officiel)* | *0,482* [0,418 ; 0,545] | *0,885* | *0,513* | — |

Lecture :
- **λ = 0,9 rend au score la précision que λ = 0,7 lui faisait perdre** : 0,691 contre 0,482.
- Il dépasse la recherche seule de +0,027, ce qui **n'est pas significatif**.
- La diversité est légèrement supérieure à la recherche seule (0,680 contre 0,664). La couverture est un peu inférieure (0,598 contre 0,624).
- Cohérence : 0,691 est exactement la valeur qu'annonçait la sensibilité exploratoire de l'étape 6 pour λ = 0,9 (mêmes recherches, même classement pur).

## 6. Limites, dette technique, risques

- **Petits jeux** : avec 10 profils, une activité fait varier la P@5 de 0,02. λ = 0,9 et « sans MMR » sont départagés par la diversité, pas par la précision.
- **Le score ne bat pas significativement la recherche seule** (IC de l'écart [−0,064 ; +0,118]). L'apport de l'étape 6 tient surtout à l'explicabilité (raisons, composantes, budget, transport), pas à un gain de précision démontré.
- **Annotation** : les deux jeux sont écrits par Claude, qui connaissait les résultats de l'étape 6 en écrivant la validation (contamination possible, atténuée par l'annotation à l'aveugle et la relecture). Le jeu officiel `reco_cas.jsonl` n'est **toujours pas relu** (`relecture_reco.md`).
- **Activités de test dans le catalogue, à retirer avant la démo** : n° 10 « claude » et n° 97 « Chien a verdure » (Monastir, publiées, déjà signalées à l'étape 2).
  - Elles entrent dans des Top 5 réels : V6-01 dans les trois configurations (n° 10 avec λ = 0,7, n° 97 avec λ = 0,9 et sans MMR), R6-11 en recherche seule.
  - Elles prennent une place sans favoriser une configuration : le choix de λ n'en dépend pas.
  - Non supprimées pendant cette mesure, conformément à la consigne.
- **Tags IA non validés (0/117)**, note inactive (0 avis) : inchangé depuis l'étape 6.

## 7. À vérifier par moi

1. `cd services\ai` puis `..\..\.venv\Scripts\python -m pytest -q` → 485 passed.
2. Lire `docs/ia/resultats/reco_validation.md` et `reco_final.md` : décision et détail par profil (V6-01 montre l'activité de test n° 97).
3. Ne **pas** relancer `--final` : le script refuse, puisque `reco_final.md` existe (passage unique).
4. Optionnel : `..\..\.venv\Scripts\python scripts\evaluer_reco.py` sans option doit redonner P@5 0,482 pour la configuration `complet` (paramètres figés de l'étape 6). Attention, cela réécrit `reco_eval.*` avec la même valeur et une nouvelle date.
5. Avant la démo : dépublier ou supprimer les activités n° 10 et n° 97 dans l'admin, puis lancer `scripts\indexer.py`.
6. Relire `relecture_reco.md` (jeu officiel), toujours en attente.

## 8. Étape suivante recommandée

**Étape 7 — modules 4 et 5 : itinéraire et optimisation sous contraintes** (OR-Tools CP-SAT + glouton). Elle
utilisera les Top 5 de la recommandation, désormais à λ = 0,9, avec leurs scores comme valeur de l'objectif, le Top 3
transport et le budget restant.

Prérequis : retirer les activités de test n° 10 et n° 97 ; relire `relecture_reco.md` ; relancer les seeds de
catalog si la démonstration a lieu après le 26/12/2026.
