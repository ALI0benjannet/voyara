# Étape 04 — Banc LLM : optimisation d'Ollama et choix du modèle gratuit (sous-tâche)

> Date : 2026-12-02 · Branche : ia/llm-banc (depuis `main`, `80367d4`) · Module(s) : 1 (NLU), couche LLM · LLM : Ollama local uniquement, coût 0 DT

## 1. Objectif

**Constat de départ.** Sur ce poste, l'hybride donnait à peu près le même score que les règles (test 0,842
contre 0,841). En cause : Ollama dépassait souvent le délai de 25 s de la route (12/29 replis après
préchauffage aux pistes NLU, avec 0,2 Go de RAM libre).

Travail demandé, sur le **jeu de validation uniquement** (29 demandes), sans toucher au jeu test :

1. **Optimiser Ollama sans changer de modèle**, avec une mesure avant / après (p50, p95, replis sur les
   29 demandes) :
   - `num_ctx`, `num_predict` et `num_thread` ;
   - schéma de sortie minimal ;
   - réglage mémoire de WSL (`.wslconfig`), proposé et expliqué sans être appliqué.
2. **Banc de modèles Ollama gratuits** compatibles avec 8 Go : qwen2.5:3b, qwen2.5:1.5b, llama3.2:3b,
   gemma2:2b et phi3.5.
   - **Critère fixé avant la mesure** : meilleur F1 macro hybride **en conditions API** parmi les modèles
     à moins de 10 % de replis ; à 0,01 près, le plus rapide (p50, puis p95). Choix de l'utilisateur :
     F1 en conditions API, avec le F1 sans délai publié à côté.
3. **Le modèle retenu devient `OLLAMA_MODEL`**, documenté dans `.env.example` et RUN.md.
4. **Tableau de résultats** avec provenance complète (`docs/ia/resultats/llm_banc.md`) et ce rapport.

Ordre imposé : d'abord le défaut de la clé du cache d'évaluation (avec son test), puis l'optimisation,
puis le banc.

**Critère de « fini »** : livrables 1 à 4 produits, avec des chiffres issus de passages réels.
**Atteint** (§ 4 et § 5).

## 2. Réalisé

| Fichier | Créé / modifié | Rôle (une ligne) |
|---|---|---|
| `services/ai/scripts/evaluer_nlu.py` | modifié | **Correctif** : un cache par modèle (`fichier_cache`), sorties d'un autre modèle refusées (`CacheModeleIncoherent`), étiquette de schéma et de consigne dans la clé (`etiquette_schema`, noms historiques gardés) ; `tokens_entree` mis en cache ; options `num_ctx` / `num_thread` du service ; `executer(..., schema_minimal)` |
| `services/ai/scripts/banc_llm.py` | créé | Banc sur la validation seulement : `tailles`, `passage`, `route`, `choisir`, `rapport` ; règles de décision en fonctions pures, testées avant toute mesure |
| `services/ai/app/llm/ollama.py`, `app/llm/fabrique.py` | modifiés | Options `num_ctx` et `num_thread` envoyées à chaque appel si elles sont réglées |
| `services/ai/app/config.py` | modifié | `OLLAMA_NUM_CTX = 3072`, `OLLAMA_NUM_THREAD` vide (défaut d'Ollama), `NLU_SCHEMA_MINIMAL = true` |
| `services/ai/app/nlu/schemas.py`, `app/nlu/prompt.py` | modifiés | Schéma minimal à 7 champs (`CHAMPS_LLM_MINIMAL`), consigne `SYSTEME_MINIMAL` et exemples few-shot au même format ; `SYSTEME` inchangé au caractère près |
| `services/ai/app/nlu/extraction.py` | modifié | `comprendre(..., schema_minimal)`, appliqué seulement en variante B ; `MAX_TOKENS_HYBRIDE` 300 → 150 |
| `services/ai/app/nlu/routes.py`, `app/nlu/prechauffage.py`, `app/llm_test/routes.py` | modifiés | La route, le préchauffage et la page LLM test passent les mêmes réglages (`NLU_PRIORITE_REGLES`, `NLU_SCHEMA_MINIMAL`) : un seul prompt, donc un seul cache de prompt dans Ollama |
| `services/ai/tests/test_nlu_cache.py` | créé | 7 tests du correctif du cache |
| `services/ai/tests/test_llm_banc.py` | créé | 25 tests : options, schéma minimal, choix du schéma par `comprendre`, règles de décision, F1 des champs du LLM, conditions API, détection de troncature, jeu test jamais lu |
| `docker-compose.yml` | modifié | Service `ollama` : `OLLAMA_NUM_PARALLEL=1`, `OLLAMA_MAX_LOADED_MODELS=1` |
| `.env.example`, `services/ai/.env.example` | modifiés | `OLLAMA_MODEL` justifié, `OLLAMA_NUM_CTX`, `OLLAMA_NUM_THREAD`, `NLU_SCHEMA_MINIMAL` |
| `RUN.md` | modifié | Modèle retenu, réglages, `.wslconfig` proposé avec ses valeurs justifiées |
| `CLAUDE.md` | modifié | Commande du banc ; couche LLM : modèle retenu, réglages, cache séparé |
| `docs/ia/resultats/llm_banc.{md,csv}` | créés | Tableau généré par `banc_llm.py rapport` |
| `docs/ia/resultats/llm_banc_passages/*.json` | créés | Un fichier par passage (13), 2 mesures par la route, `tailles.json` : provenance complète et détail par demande |

## 3. Choix techniques

**Correctif de la clé du cache.**
- *Le défaut* : `id:sha:hybride` dans un fichier unique. Changer `OLLAMA_MODEL` ou le schéma relisait sans
  le dire les sorties de qwen2.5:3b.
- *Retenu* :
  - un fichier par modèle ; le modèle historique garde `nlu_llm.jsonl` ;
  - un contrôle anti-mélange, à la lecture comme à l'écriture ;
  - une étiquette dans la clé : les schémas et consignes historiques gardent `hybride` / `complet`,
    tout autre couple reçoit une empreinte SHA-256.
- *Écarté* : hacher tous les schémas, y compris l'historique. Les 246 sorties en cache n'auraient plus
  servi, et les résultats publiés n'auraient plus été reproductibles sans rappeler Ollama.
- *Vérifié* : la validation B redonne F1 0,837 avec 0 appel réel (§ 4).

**Une seule valeur de `num_ctx` pour tous les usages.**
- Ollama recharge le modèle quand `num_ctx` change d'un appel à l'autre.
- *Règle* : 1,1 × (prompt + plafond de sortie) du plus gros usage, arrondi au multiple de 512. Le plus
  gros usage est « Ollama seul » (1 955 + 700), d'où 3072.
- *Écarté* : un `num_ctx` par usage, qui provoquerait un rechargement à chaque alternance.

**`num_thread` : défaut d'Ollama gardé.**
- La règle fixée gardait le défaut sauf gain d'au moins 5 % sur la p50.
- Le meilleur réglage, 4 threads, gagne 4,8 %. Les cinq valeurs restent entre 13,2 et 14,4 s, soit dans
  le bruit d'une machine à court de mémoire.

**`num_predict` = 150.**
- Règle : 1,5 × la plus longue sortie observée (97 tokens).
- Il coupe surtout une génération qui partirait en boucle. Aucune sortie n'a changé entre 300 et 150 :
  champ par champ, `optim-avant` et `optim-schema-historique` sont identiques.

**Schéma minimal (7 champs).**
- *Pourquoi* : en variante B, la fusion n'utilise jamais `type_voyage` ni `niveau_marche_max` venus du LLM.
  Ils ne coûtaient que des tokens.
- *Règle* : retenu si F1 sans délai ≥ historique − 0,01 et p50 ≤ historique.
- *Résultat* : retenu, et même meilleur (0,851 contre 0,837).
- *Lecture* : la fusion est identique dans les deux cas, donc l'écart vient de la consigne. Sans ces deux
  champs, qwen2.5:3b se trompe moins sur les voyageurs et les préférences : F1 des champs du LLM
  0,670 → 0,710.
- *Sécurités* :
  - en variante A, le schéma minimal est ignoré, car elle a besoin des 9 champs (test) ;
  - `evaluer_nlu.py` garde le schéma historique par défaut, donc les résultats publiés restent
    reproductibles.

**Mêmes réglages pour la route, le préchauffage et la page LLM test.**
- Avec un schéma différent, le préchauffage aurait construit le cache d'un autre prompt que celui de la
  route.
- Changement visible : la colonne « Hybride » de la page LLM test passe en variante B, comme la route
  depuis le 28/11.

**`OLLAMA_NUM_PARALLEL=1`, `OLLAMA_MAX_LOADED_MODELS=1`.**
- Ce sont des réglages de mémoire du serveur, sans effet sur la qualité.
- Leur effet propre n'a pas été isolé : ils sont appliqués entre `optim-avant` et le balayage de
  `num_thread`.

**F1 « champs du LLM » sur la sortie brute.**
- Mesuré avant fusion et garde-fou, pour isoler le modèle : en hybride, les règles sûres écrasent une
  partie de ses sorties.
- Sur la validation, seuls 4 champs ont un support d'au moins 5 et entrent dans la moyenne :
  `nb_voyageurs`, `nb_adultes`, `nb_enfants`, `preferences`. `activites_souhaitees` (support 3),
  `mobilite_reduite` (2) et `hors_sujet` (2) sont publiés hors moyenne.

**Conditions du banc** (décision de l'utilisateur).
- Pile de dev et Next arrêtés : seuls les deux Postgres et Ollama tournent.
- La pile n'est relancée que pour les deux mesures par la route.
- Chaque passage décharge tous les modèles, puis préchauffe avec le même prompt. Le préchauffage est
  exclu des latences mais publié.

**Détection de troncature.**
- *Première version* : faux positif, car llama.cpp écrit `truncated = 0` à chaque requête. Le passage
  `optim-avant` a été marqué « tronqué » à tort.
- *Corrigé* : on cherche `truncated = N` avec N > 0, ou `truncating input`. Le motif est testé et
  l'indicateur d'`optim-avant` a été recalculé sur son journal (le JSON le note).
- Le journal montre au plus 1 197 tokens par requête, contre un contexte de 4096 puis 3072.

## 4. Vérification

```text
# Correctif du cache : la validation B rejouée depuis le cache existant (étiquette jetable, supprimée)
PS services\ai> ..\..\.venv\Scripts\python scripts\evaluer_nlu.py --methode hybride --jeu validation --priorite-regles --etiquette verifcache
F1 macro 0.837 · F1 micro 0.883 · F1 transport macro 0.828 · micro 0.889
Replis : 0 · appels LLM réels : 0 · durée 0 s · latence moyenne 16.1 s

# Tests du service ai (postgres-ai démarré)
PS services\ai> ..\..\.venv\Scripts\python -m pytest -q -p no:warnings
517 passed in 12.29s            # 485 avant la tâche + 7 (cache) + 25 (banc)
```

En cours de route, après un `stop-dev.ps1`, une exécution a donné « 1 failed, 466 passed, 50 errors » :
`postgres-ai` était arrêté. Une fois relancé : 517 passed.

**Taille des prompts** (appels à froid, qwen2.5:3b) :

```text
PS> banc_llm.py tailles --modele qwen2.5:3b
nlu_hybride            prompt  1103 · sortie   82 / 300 · 90.0 s
nlu_hybride_minimal    prompt   886 · sortie   61 / 300 · 186.5 s
nlu_complet            prompt  1955 · sortie  224 / 700 · 333.8 s
reco_reformulation     prompt   762 · sortie  270 / 600 · 234.7 s
→ num_ctx selon la règle : 3072
```

Le premier essai avait échoué (délai client de 180 s dépassé pendant les téléchargements). Il a été
relancé avec un délai de 600 s.

**Passages** (extraits de sortie réelle) :

```text
optim-avant · qwen2.5:3b · n=29 · replis 0 (dont erreurs 0) · p50 12.5 s · p95 14.2 s · max 14.4 s
F1 macro hybride : API 0.837 [0.757 ; 0.888] · sans délai 0.837 [0.757 ; 0.888] · F1 champs LLM 0.670
num_thread : (None, 'défaut conservé (meilleur gain 4.8% < 5 %)')
optim-schema-historique · n=29 · replis 1 · p50 14.3 s · p95 21.9 s · max 29.0 s · F1 API 0.837
optim-schema-minimal    · n=29 · replis 0 · p50 10.2 s · p95 11.9 s · max 12.5 s · F1 API 0.851
banc-qwen2.5-3b   · replis 0 · p50 9.8 s  · p95 12.0 s · F1 API 0.851 · LLM 0.710 · RAM pic 2688 Mo
banc-qwen2.5-1.5b · replis 0 · p50 5.5 s  · p95 6.4 s  · F1 API 0.831 · LLM 0.796 · RAM pic 1738 Mo
banc-llama3.2-3b  · replis 0 · p50 10.2 s · p95 13.0 s · F1 API 0.834 · LLM 0.704 · RAM pic 2745 Mo
banc-gemma2-2b    · replis 3 · p50 17.7 s · p95 26.7 s · F1 API 0.832 (sans délai 0.851) · LLM 0.808
banc-phi3.5       · replis 3 · p50 15.3 s · p95 63.6 s · max 134.3 s · F1 API 0.851 · LLM 0.633 · RAM pic 3170 Mo

PS> banc_llm.py choisir
gemma2:2b : écarté (3/29 replis = 10.3% ≥ 10 %)
llama3.2:3b : éligible (0/29 replis, F1 API 0.834)
phi3.5:latest : écarté (3/29 replis = 10.3% ≥ 10 %)
qwen2.5:1.5b : éligible (0/29 replis, F1 API 0.831)
qwen2.5:3b : éligible (0/29 replis, F1 API 0.851)
meilleur F1 API 0.851 ; à 0,01 près : qwen2.5:3b (0.851, p50 9.8 s)
retenu : qwen2.5:3b (plus petite p50 parmi eux, puis p95)
→ OLLAMA_MODEL = qwen2.5:3b
```

Incidents, signalés tels quels :
- le premier lancement de phi3.5 a échoué : Ollama l'enregistre sous `phi3.5:latest`. Le script vérifie
  désormais le modèle avant d'enregistrer la configuration du passage ;
- la première mesure `route-apres` s'est arrêtée sur un `TimeoutError` de `/api/ai/health`, service
  saturé avec 0,01 Go de RAM libre. Le délai est maintenant intercepté, et la mesure relancée a abouti ;
- au début de la session, les trois conteneurs s'étaient arrêtés proprement (`fast shutdown`), sans
  doute à cause d'un redémarrage de Docker Desktop pendant la fermeture des applications. Ils ont été
  relancés.

**Par la route** (`POST /api/ai/comprendre` via le gateway, pile lancée sans Next) :

```text
Préchauffage : {'statut': 'repli', 'duree_s': 300.6} · modèle qwen2.5:3b
route-avant · qwen2.5:3b · replis 11/29 · p50 12.6 s · p95 25.5 s · F1 macro 0.830
Préchauffage : {'statut': 'pret', 'duree_s': 147.5} · modèle qwen2.5:3b
route-apres · qwen2.5:3b · replis 0/29 · p50 11.2 s · p95 23.9 s · F1 macro 0.851
```

## 5. Métriques

**Jeu** : `services/ai/data/eval/nlu_validation.jsonl`, 29 demandes relues (fr 14, darija 5, ar 7, en 3),
variante B avec garde-fou. **Jeu test non lu.**

**Machine** : i7-1255U (12 threads), 7,7 Go de RAM, Docker 3,7 Go, Ollama 0.40.6 sur CPU, température 0.
RAM libre de Windows au départ des passages : 0,03 à 0,91 Go. Une seule exécution par configuration.

**Avant / après de l'optimisation** (qwen2.5:3b, pile arrêtée) :

| Passage | Configuration | Replis | p50 | p95 | F1 API | F1 champs LLM |
|---|---|---|---|---|---|---|
| `optim-avant` | num_ctx 4096 (défaut), num_predict 300, 9 champs | 0/29 | 12,5 s | 14,2 s | 0,837 | 0,670 |
| `optim-schema-historique` | num_ctx 3072, num_predict 150, 9 champs | 1/29 | 14,3 s | 21,9 s | 0,837 | 0,670 |
| **`optim-schema-minimal`** (retenu) | num_ctx 3072, num_predict 150, **7 champs** | **0/29** | **10,2 s** | **11,9 s** | **0,851** | **0,710** |

Lecture :
- **Le gain de vitesse vient du schéma** : p50 −29 % et p95 −46 % par rapport au même réglage sur 9 champs.
- num_ctx et num_predict ne changent ni les sorties ni, de façon mesurable, la latence.
- Modèle chargé : 2 068 Mo avec num_ctx 4096, 2 031 Mo avec 3072.

**Banc de modèles** (configuration retenue, pile arrêtée) :

| Modèle | Replis | p50 | p95 | F1 API [IC 95 %] | F1 sans délai | F1 champs LLM | RAM pic (conteneur) | Modèle chargé |
|---|---|---|---|---|---|---|---|---|
| **qwen2.5:3b (retenu)** | 0/29 | 9,8 s | 12,0 s | **0,851** [0,772 ; 0,902] | 0,851 | 0,710 | 2 688 Mo | 2 031 Mo |
| qwen2.5:1.5b | 0/29 | **5,5 s** | **6,4 s** | 0,831 [0,758 ; 0,885] | 0,831 | 0,796 | 1 738 Mo | 1 090 Mo |
| llama3.2:3b | 0/29 | 10,2 s | 13,0 s | 0,834 [0,754 ; 0,891] | 0,834 | 0,704 | 2 745 Mo | 2 336 Mo |
| gemma2:2b | 3/29 (écarté) | 17,7 s | 26,7 s | 0,832 [0,749 ; 0,888] | 0,851 | **0,808** | 2 413 Mo | 1 788 Mo |
| phi3.5 | 3/29 (écarté) | 15,3 s | 63,6 s | 0,851 [0,772 ; 0,902] | 0,851 | 0,633 | 3 170 Mo | 3 308 Mo |

F1 des champs du LLM par champ (support entre parenthèses) :

| Modèle | nb_voyageurs (23) | nb_adultes (22) | nb_enfants (6) | preferences (15) |
|---|---|---|---|---|
| qwen2.5:3b | 0,800 | 0,898 | 0,533 | 0,609 |
| qwen2.5:1.5b | 0,840 | 0,857 | 0,857 | 0,632 |
| llama3.2:3b | 0,816 | 0,833 | 0,833 | 0,333 |
| gemma2:2b | 0,880 | 0,857 | 0,769 | 0,727 |
| phi3.5 | 0,783 | 0,739 | 0,308 | 0,703 |

Lecture :
- **Les IC se recouvrent tous** : sur 29 demandes, aucune différence de F1 hybride n'est significative.
  Le critère tranche, mais l'écart qwen2.5:3b / qwen2.5:1.5b (0,020) reste dans le bruit statistique.
- **Le F1 hybride dépend peu du modèle** : trois modèles donnent exactement 0,851 sans délai. En
  variante B avec garde-fou, les règles fixent la plupart des champs.
- **Le F1 des champs du LLM montre de vraies différences** : gemma2:2b (0,808) et qwen2.5:1.5b (0,796)
  comprennent mieux les voyageurs et les préférences que qwen2.5:3b (0,710). Ce gain se perd en partie
  dans la fusion. Le prompt et ses exemples ont été mis au point avec qwen2.5:3b, ce qui pourrait
  favoriser ce modèle.
- gemma2:2b est écarté par la lenteur : 3 appels entre 25 et 28 s. phi3.5 a un appel à 134 s et une
  p95 de 63,6 s.

**Par la route, conditions réelles** (pile lancée, après la fin du préchauffage du service) :

| Mesure | Configuration | Préchauffage | Replis | p50 | p95 | F1 macro | RAM libre au départ |
|---|---|---|---|---|---|---|---|
| `route-avant` | config actuelle | **repli** (300,6 s) | **11/29** | 12,6 s | 25,5 s | 0,830 | 0,08 Go |
| `route-apres` | config retenue | prêt (147,5 s) | **0/29** | 11,2 s | 23,9 s | 0,851 | 0,79 Go |

Lecture honnête :
- **Les 11 replis d'avant sont les 11 premières demandes consécutives** (V-002 à V-012), toutes coupées
  à 25,4 s. Le préchauffage avait échoué : le modèle finissait de se charger pendant ces demandes. Les
  18 demandes suivantes sont toutes hybrides.
- L'écart 11 → 0 tient donc **surtout à la réussite du préchauffage**. Elle a deux causes probables :
  un prompt plus court (886 tokens contre 1 103) et plus de RAM libre au départ (0,79 contre 0,08 Go).
- **Une fois chaud, l'ancien réglage ne faisait pas non plus de repli.**
- **p95 de 23,9 s sous la pile complète**, soit seulement 1,1 s sous le délai de 25 s : la marge reste
  mince.

**Coût** : 0 DT. Tous les appels sont des appels Ollama locaux, journalisés dans `llm_appels`
(`usage = nlu` et `banc_*`). Aucun appel Claude.

## 6. Limites, dette technique, risques

- **Une seule exécution par configuration**, sur une machine en manque de mémoire (0,03 à 0,91 Go libres).
  Les écarts de latence de moins de 10 % ne sont pas interprétés. Le passage `optim-schema-historique`
  est plus lent qu'`optim-avant` (14,3 contre 12,5 s) à réglage presque égal : c'est du bruit.
- **29 demandes** : IC larges (environ ± 0,07). Le jeu de validation a été écrit en connaissant les règles
  (rapport des pistes NLU), ce qui favorise les règles, donc les modèles dont la fusion dépend peu.
- **Effet des variables du serveur non isolé** (`NUM_PARALLEL`, `MAX_LOADED_MODELS`).
- **Prompt mis au point avec qwen2.5:3b** : les autres modèles n'ont pas eu d'exemples ni de consigne
  adaptés. Le banc compare les modèles avec ce prompt, pas leur meilleur potentiel.
- **Effet sur le test non mesuré** : le schéma minimal change la sortie du LLM. Le résultat officiel
  (0,842, hybride B, schéma historique) reste celui des pistes NLU, et le test n'est pas relancé (règle
  de la tâche).
- **Le F1 de 0,851 n'est pas comparable au 0,85 du guide** : c'est la validation, pas le test.
- **`num_ctx` = 3072** : si un prompt grossit (plus d'exemples, phrases plus longues), Ollama le tronquera
  sans erreur. La commande `tailles` et le contrôle du journal le détectent, mais seulement quand on les
  lance.
- **Marge de la route** : la p95 sous la pile est à 1,1 s du délai. Un poste plus chargé (Next en dev,
  navigateur, e5 chargé) refera des replis. La solution durable reste celle notée pour l'étape 9 :
  streaming, ou délai propre à `/api/ai`.
- **Disque** : 7,1 Go libres après les téléchargements. `qwen2.5:7b` (4,7 Go, inutilisable sur ce poste)
  et les 4 modèles non retenus (environ 6,8 Go) peuvent être supprimés
  (`docker compose exec ollama ollama rm …`) ; je ne l'ai pas fait.
- **`.wslconfig` non appliqué** (décision de l'utilisateur) : ses effets ne sont pas mesurés.
- **Fichier versionné non lié** : `services/catalog/static/activities/97-….jpg` était déjà supprimé avant
  la tâche. Il n'est pas touché ici et ne fait pas partie du commit proposé.

## 7. À vérifier par moi

1. `cd services\ai ; ..\..\.venv\Scripts\python -m pytest -q` → `517 passed` (postgres-ai démarré).
2. `..\..\.venv\Scripts\python scripts\banc_llm.py choisir` → « retenu : qwen2.5:3b », sans appel LLM
   (lecture des passages enregistrés).
3. Ouvrir `docs/ia/resultats/llm_banc.md` : contrôler la provenance (digest, Ollama 0.40.6, RAM libre,
   pile arrêtée) et la section « Conditions réelles ».
4. `docker compose --profile ollama up -d ollama` (le conteneur est recréé avec les deux variables), puis
   `docker exec voyara-ollama-1 sh -c 'env | grep OLLAMA_'` → `OLLAMA_NUM_PARALLEL=1`,
   `OLLAMA_MAX_LOADED_MODELS=1`.
5. Vérifier que ton `services/ai/.env` ne fixe ni `OLLAMA_NUM_CTX` ni `NLU_SCHEMA_MINIMAL` à d'autres
   valeurs (aujourd'hui : `LLM_PROVIDER=ollama`, `OLLAMA_TIMEOUT_S=600`).
6. `.\scripts\dev.ps1`, attendre que `http://127.0.0.1:8000/api/ai/health` montre `prechauffage: pret`,
   puis envoyer la phrase du scénario 4 depuis l'accueil : `methode = hybride` en 10 à 15 s environ.
7. Facultatif : appliquer le `.wslconfig` de RUN.md, puis `wsl --shutdown` et relancer Docker Desktop.
   Refaire ensuite `banc_llm.py route --nom wslconfig` pour mesurer son effet.

## 8. Étape suivante recommandée

- **Étape 7 du guide** (itinéraire et budget, CP-SAT), qui ne dépend pas de ce banc.
- **Pour le module 1** :
  - une piste gratuite : tester qwen2.5:1.5b avec un prompt adapté, puisque son F1 des champs du LLM
    (0,796) dépasse celui du 3b. Il faudra un nouveau passage de validation et le même critère, jamais
    le test ;
  - fermer `mobilite_reduite` au LLM (variante C, piste déjà notée).
- **Pour l'étape 9 (démo)** : streaming, ou délai propre à `/api/ai` dans le gateway. La p95 sous la pile
  (23,9 s) laisse trop peu de marge sous 25 s.
