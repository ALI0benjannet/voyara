# Étape 04 — Pistes NLU : jeu de validation, priorité des règles, délai, préchauffage (sous-tâche)

> Date : 2026-11-28 · Branche : ia/nlu-pistes (depuis `main`) · Module(s) : 1 (NLU), couche LLM

## 1. Objectif

Les quatre pistes notées à la fin de l'étape 4 (`docs/plan.md`) :

1. **Jeu de validation** de 20 à 30 demandes, pour choisir entre deux variantes sans toucher au
   test (`evaluer_nlu.py --jeu validation`).
2. **Priorité des règles** sur `type_voyage` et `niveau_marche_max` en hybride, décidée sur ce jeu
   seulement, avec un avant / après.
3. **Journaliser les appels coupés par le délai** dans `llm_appels` (`statut = delai`).
4. **Ollama** : réglage `OLLAMA_KEEP_ALIVE` et préchauffage au démarrage du service ai.

Le jeu test n'est relancé **qu'une seule fois, à la fin**, sur la version choisie (étiquette
`final`), sans écraser les résultats officiels de l'étape 4.

**Critère de décision, fixé avant toute mesure** : la variante B est retenue si, sur la
validation, son F1 macro hybride est ≥ à celui de A **et** son F1 `type_voyage` est ≥ à celui de A.

## 2. Réalisé

| Fichier | Créé / modifié | Rôle (une ligne) |
|---|---|---|
| `services/ai/data/eval/nlu_validation.jsonl` | créé | 29 demandes `V-002` à `V-030` (fr 14, darija 5, ar 7, en 3), relues : 28 `valide`, 1 `corrige` (V-023 : « spa » en activité) |
| `services/ai/scripts/jeu_nlu.py` | modifié | jeu `validation` (`demandes_validation`), contrôle anti-fuite `fuites_validation()` (Jaccard des mots ≥ 0,6, identifiants seulement) |
| `services/ai/scripts/evaluer_nlu.py` | modifié | `--jeu validation`, `--priorite-regles` (variante B), `--etiquette` (n'écrase jamais un résultat publié), `--erreurs` refusé hors dev, groupe « origine = propositions » |
| `services/ai/scripts/generer_relecture.py` | modifié | `--validation` : un classeur `relecture_validation.xlsx`, colonne `relu_par`, refus d'écraser une relecture commencée |
| `services/ai/scripts/importer_relecture.py` | modifié | `--validation` : lit seulement ce classeur, écrit seulement `nlu_validation.jsonl` ; l'import habituel l'ignore |
| `docs/ia/relecture/relecture_validation.xlsx` | créé | classeur relu par ali (29 lignes) |
| `services/ai/app/nlu/extraction.py` | modifié | `fusionner(..., priorite_regles)` : variante B, le LLM n'écrit jamais `type_voyage` ni `niveau_marche_max` |
| `services/ai/app/nlu/routes.py` · `app/config.py` · `.env.example` | modifiés | `NLU_PRIORITE_REGLES` (**true** après la décision), `NLU_PRECHAUFFAGE`, `NLU_DELAI_PRECHAUFFAGE_S` |
| `services/ai/app/llm/fabrique.py` · `app/models.py` | modifiés | `CancelledError` (délai de l'appelant) → ligne `statut = delai` sous `asyncio.shield`, puis l'annulation continue |
| `services/ai/app/nlu/prechauffage.py` | créé | appel hybride neutre en arrière-plan au démarrage, Ollama seulement (`ignore`, `injoignable`, `en_cours`, `pret`, `repli`) |
| `services/ai/app/main.py` · `app/routes.py` | modifiés | tâche lancée dans le `lifespan` (annulée à l'arrêt) ; `/api/ai/health` montre `keep_alive` et `prechauffage` |
| `services/ai/tests/test_nlu_pistes.py` · `tests/conftest.py` | créé · modifié | 39 tests (jeu, script, variante B, délai, préchauffage, Excel) ; préchauffage coupé dans les tests |
| `services/ai/data/eval/README.md` · `docs/mcd.md` | modifiés | § 4 « Jeu de validation » ; statut `delai` |
| `docs/ia/resultats/nlu_*_validation*.{md,csv}` · `nlu_*_test*_final.{md,csv}` | créés | 4 passages sur la validation, 2 sur le test (`final`) |

## 3. Choix techniques

- **Variante B = « le LLM n'écrit jamais ces deux champs »**, y compris quand les règles n'ont rien
  trouvé. La priorité des règles **sûres** existait déjà (règle sûre > LLM > règle non sûre) ; la
  seule variante qui change quelque chose est donc de fermer complètement ces champs au LLM.
  `mobilite_reduite` reste inchangé (décision prise avant la mesure). Écartée : une B « partielle »
  qui aurait réservé un seul des deux champs, car on aurait multiplié les variantes testées sur
  29 demandes.
- **Le jeu de validation est un fichier à part**, hors de `FICHIERS_JEU` : la répartition dev / test
  (graine 20261109, 77 / 115) ne bouge pas. `--erreurs` y est refusé comme sur le test : la
  décision se prend sur des scores agrégés, sinon ce jeu deviendrait un second dev.
- **Phrases de l'équipe abandonnées** (décision de l'utilisateur, 28/11) : les 10 places V-101 à
  V-110 ont été retirées du jeu, du classeur et du README. Les 29 demandes sont celles de Claude,
  relues par ali.
- **Délai : journaliser dans `ClientLLM._appeler`**, au seul endroit qui voit tous les appels.
  `asyncio.wait_for` annule la tâche : le `CancelledError` est intercepté, la ligne est écrite sous
  `asyncio.shield` (sinon l'écriture serait annulée elle aussi), puis l'exception est relancée.
  Aucune migration : la colonne est un `String(20)` sans contrainte CHECK.
- **Préchauffage : une vraie demande hybride, en tâche de fond, avec son propre délai (300 s)**.
  Il passe par `comprendre` (le même chemin que la route), ne bloque pas le démarrage, et ne vise
  jamais Claude (mode `ollama`, ou `auto` sans clé). Écarté : un appel `/api/generate` vide, qui
  charge le modèle mais ne remplit pas le cache du prompt système (≈ 1 060 tokens).
- **Cache Ollama de l'évaluation réutilisé** : le prompt ne change pas entre A et B, donc B et le
  passage sans garde-fou relisent les 29 sorties de A, et le passage final sur le test relit les
  115 sorties du résultat officiel. Les écarts mesurés viennent donc **de la fusion seule**.

## 4. Vérification

```text
# Import de la relecture (après renommage de relecture_validation_revue.xlsx)
> ..\..\.venv\Scripts\python scripts\importer_relecture.py --validation --appliquer
ERREURS (lignes non appliquées) : 0
Avertissements : 0
Non relues (statut vide) : 10            # V-101 … V-110, retirées ensuite
Appliquées : valide 28, corrige 1

# Tests du service ai (après le passage de NLU_PRIORITE_REGLES à true)
> ..\..\.venv\Scripts\python -m pytest -q
360 passed, 13 warnings in 32.75s

# Hybride A sur la validation (29 vrais appels Ollama qwen2.5:3b)
Replis : 0 · appels LLM réels : 29 · durée 470 s · latence moyenne 16.2 s
Conditions API (> 25 s → règles) : 1/29 demandes (3.4%) · F1 macro 0.831

# Statut « delai » en conditions réelles (instance :8018, Ollama redémarré, sans préchauffage)
 statut | count | lat_moy_ms |                 erreur
--------+-------+------------+----------------------------------------
 delai  |    29 |      25079 | appel coupé par le délai de l'appelant

# Passage final unique sur le test (aucun appel LLM : sorties du résultat officiel en cache)
> evaluer_nlu.py --methode regles --jeu test --etiquette final
F1 macro 0.841 · F1 transport macro 0.831 · IC 95 % F1 macro [0.798 ; 0.873]
> evaluer_nlu.py --methode hybride --jeu test --priorite-regles --etiquette final
F1 macro 0.842 · F1 transport macro 0.831 · IC 95 % F1 macro [0.807 ; 0.870]
Replis : 0 · appels LLM réels : 0
Conditions API (> 25 s → règles) : 20/115 demandes (17.4%) · F1 macro 0.842
```

Contrôle anti-fuite : aucune paire ≥ 0,6 avec les 192 demandes du dev et du test ; la plus proche
est V-021 / G-127 (test) à 0,455 (texte du test non lu).

## 5. Métriques

**Jeu de validation** : 29 demandes `V-002` à `V-030`, `date_reference` 2026-11-25, relues par ali
le 28/11/2026. Champs de support < 5 hors de la moyenne macro. Une seule origine
(« propositions ») : le score par origine est égal au score global.

| Passage (validation, 29) | F1 macro [IC 95 %] | F1 transport | `type_voyage` | `niveau_marche_max` | `nb_voyageurs` |
|---|---|---|---|---|---|
| Règles | 0,814 [0,729 ; 0,873] | 0,828 | 0,773 | 0,444 | 0,732 |
| Hybride sans garde-fou | 0,800 [0,721 ; 0,855] | 0,828 | 0,667 | 0,625 | 0,720 |
| **Avant : hybride A** (garde-fou) | 0,831 [0,749 ; 0,885] | 0,828 | 0,667 | 0,625 | 0,756 |
| **Après : hybride B** (garde-fou + priorité) | **0,837** [0,757 ; 0,888] | 0,828 | **0,773** | 0,500 | 0,791 |

**Décision** : 0,837 ≥ 0,831 et 0,773 ≥ 0,667 → **B retenue**, `NLU_PRIORITE_REGLES = true` par
défaut. L'écart macro (+0,006) est très inférieur à la largeur des IC : B est « au moins aussi
bonne », pas « significativement meilleure ».

**Passage final sur le test** (115 demandes, une seule fois) :

| Passage (test, 115) | F1 macro [IC 95 %] | F1 transport | `type_voyage` | `niveau_marche_max` | `nb_voyageurs` |
|---|---|---|---|---|---|
| Officiel étape 4 : hybride v1 (sans garde-fou, 10/11) | 0,841 [0,810 ; 0,867] | 0,831 | 0,837 | 0,160 | 0,863 |
| Officiel étape 4 : règles (10/11) | 0,841 [0,798 ; 0,872] | 0,831 | 0,869 | 0,500 | 0,813 |
| `final` : règles (code du 28/11) | 0,841 [0,798 ; 0,873] | 0,831 | 0,869 | 0,500 | 0,813 |
| **`final` : hybride B** | **0,842** [0,807 ; 0,870] | 0,831 | 0,869 | 0,222 | 0,847 |

Le critère « fini » de l'étape 4 (F1 ≥ 0,85) **n'est toujours pas atteint** en valeur ponctuelle.

**Préchauffage** : instance du service ai sur le port 8018, Ollama redémarré juste avant
(aucun modèle chargé), puis les 29 demandes envoyées à `POST /api/ai/comprendre`, l'une après l'autre.

| Condition | Replis sur les règles | 1ʳᵉ réponse | Durée moyenne |
|---|---|---|---|
| `NLU_PRECHAUFFAGE=false` | **29 / 29** | 25,6 s | 26,0 s |
| `NLU_PRECHAUFFAGE=true` (préchauffage `pret` en 136,4 s) | **12 / 29** | 15,2 s | 19,1 s |

Sans préchauffage, le modèle **ne se charge jamais** : chaque requête coupée à 25 s abandonne le
chargement (encore aucun modèle dans `/api/ps` après les 29 requêtes). Avec préchauffage, les
11 premières réponses sont hybrides ; les 12 replis suivants (V-013 à V-029) arrivent alors que le
modèle reste chargé, avec 0,2 Go de RAM libre (deux instances du service ai lancées) : ce sont
des générations plus lentes, pas des rechargements.

## 6. Limites, dette technique, risques

- **Jeu de validation peu indépendant** : les 29 demandes ont été écrites par Claude **en
  connaissant les règles** (V-012, V-013 et V-016 testent même des règles récentes : louage,
  « en taxi », « taxi kbir »), puis relues par ali. Il est plutôt favorable aux règles, ce qui
  peut avoir aidé B. Un jeu de validation plus indépendant (phrases écrites sans voir les règles)
  reste une piste.
- **29 demandes seulement** : les IC se recouvrent largement. `niveau_marche_max` a 7 exemples sur la
  validation et 6 sur le test.
- **`niveau_marche_max` en B dépend encore du LLM par `mobilite_reduite`** : la normalisation met
  le niveau à 1 quand le LLM dit `mobilite_reduite = true`. D'où une précision de 0,600 (validation)
  et 0,167 (test), contre 1,000 pour les règles seules. Fermer aussi `mobilite_reduite` au LLM est
  une variante C, à décider sur un jeu de validation, **pas** sur ce test, maintenant consommé.
- **Le test est consommé** pour cette décision : toute nouvelle variante devra passer par un
  autre jeu.
- **Mesure du préchauffage dépendante de la machine** : une seule passe par condition, avec
  0,2 à 0,4 Go de RAM libre. Elle montre l'effet du démarrage à froid, pas une latence de
  production.
- **Le préchauffage dure environ 2 min 16 s** : un visiteur qui arrive avant reçoit la réponse
  des règles, ce qui est le comportement voulu.

## 7. À vérifier par moi

1. `cd services\ai ; ..\..\.venv\Scripts\python -m pytest -q` → `360 passed`.
2. `..\..\.venv\Scripts\python scripts\importer_relecture.py --validation` → 0 erreur, 0 ligne non
   relue (V-023 signalée « corrige sans modification » : la correction est déjà appliquée).
3. `..\..\.venv\Scripts\python scripts\evaluer_nlu.py --methode hybride --jeu validation --priorite-regles`
   → F1 macro 0,837, sans appel LLM (cache).
4. Redémarrer le service ai (`.\scripts\dev.ps1`), puis ouvrir `http://127.0.0.1:8008/api/ai/health` :
   `llm.ollama.prechauffage.statut` passe de `en_cours` à `pret`, `keep_alive` vaut `30m`.
5. Envoyer une phrase depuis l'accueil, Ollama arrêté puis relancé : une ligne `statut = delai`
   apparaît dans `llm_appels` (`voyara_ai`, port 5435).
6. Ouvrir `docs/ia/resultats/nlu_hybride_test_garde_prio_final.md` : provenance `--priorite-regles`
   et étiquette `final` ; `nlu_hybride_test.md` (officiel) n'a pas changé.

## 8. Étape suivante recommandée

**Étape 5 — index sémantique** (activités, hébergements, POI). Pour le module 1 : jeu de
validation indépendant (variante C sur `mobilite_reduite`), et un délai `/api/ai` propre au gateway
ou le streaming à l'étape 9 (17,4 % des appels du test dépassent 25 s).
