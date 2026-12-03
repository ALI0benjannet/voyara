# Étape 04 — Exemples few-shot dynamiques (sous-tâche du module 1)

> Date : 2026-12-03 · Branche : ia/llm-fewshot (depuis `main`, `c099582`) · Module(s) : 1 (NLU), couche LLM · LLM : Ollama local uniquement, coût 0 DT

## 1. Objectif

**Constat de départ.** Le prompt du module 1 contient 5 exemples few-shot fixes, tirés du dev
(`prompt.IDS_EXEMPLES` : G-001, G-014, G-004, G-011, G-007). La consigne parlait de 4 exemples ; il y en
a bien 5, et ces 5 restent la référence.

Travail demandé :

1. **Remplacer ces exemples par des exemples dynamiques** : pour chaque demande, les k demandes du dev
   les plus proches (k = 3 ou 5), retrouvées avec l'encodeur e5 de la recherche (étape 5).
2. **Garantir que les exemples viennent uniquement du dev**, jamais du test ni de la validation, avec
   un test qui le vérifie.
3. **Comparer sur la validation** (29 demandes) : {qwen2.5:3b, qwen2.5:1.5b} × {fixes, dynamiques k = 3,
   dynamiques k = 5}, soit 6 configurations, deux passages chacune. Tous les passages utilisent la
   configuration du banc LLM : variante B, schéma minimal, num_ctx 3072, num_predict 150.
4. **Mesurer honnêtement la latence**, puisque le prompt dynamique empêche Ollama de réutiliser le
   cache de son préfixe.
5. **Ne changer aucune valeur par défaut** : une démo de l'agent a lieu vendredi. Si une variante gagne,
   le rapport donne la configuration à activer et la commande pour le faire.

Ordre imposé : d'abord le correctif de la clé du cache d'évaluation, avec son test.

**Critère, fixé et codé avant la mesure** (`banc_fewshot.choisir_configuration`, testé avant tout
appel) :
1. **éligibles** : au plus autant de replis que « 3b fixes » sur les deux passages, p95 ≤ 20 s, aucun
   prompt tronqué, deux passages complets ;
2. seules comptent les configurations **strictement meilleures** que « 3b fixes » (F1 API arrondi à
   3 décimales) ; s'il n'y en a aucune, on garde la configuration actuelle ;
3. parmi elles, le meilleur F1 API ; à 0,01 près, la plus petite p50.

L'utilisateur a validé cet ordre (amélioration stricte avant la tolérance) et le choix d'une référence
mesurée pendant ce banc.

**Critère de « fini »** : correctif et tests, exemples dynamiques implémentés avec leur repli, 12
passages réels, décision selon le critère, rapport et tableau de résultats. **Atteint.** Décision :
**on garde la configuration actuelle** (qwen2.5:3b, exemples fixes). Il n'y a rien à activer.

## 2. Réalisé

| Fichier | Créé / modifié | Rôle (une ligne) |
|---|---|---|
| `services/ai/scripts/evaluer_nlu.py` | modifié | **Correctif** : `etiquette_exemples` ajoute à la clé du cache une empreinte des exemples quand ce ne sont pas les 5 fixes (clés historiques inchangées) ; `executer(..., selecteur)` note les exemples choisis ; durées d'Ollama mises en cache |
| `services/ai/tests/test_nlu_cache.py` | modifié | 3 tests du correctif : clé historique identique, ordre des exemples pris en compte, nouvel appel si les exemples changent |
| `services/ai/app/nlu/exemples.py` | créé | `reserve_dev()` : les 77 demandes du dev relues, sans aucun id ni texte du test ou de la validation ; `SelecteurExemples` : k plus proches voisins par cosinus e5, sans jamais attendre (renvoie `None`, donc les exemples fixes, tant qu'e5 n'est pas prêt) ; `creer_selecteur` (`None` si `NLU_EXEMPLES=fixes`) |
| `services/ai/app/recherche/encodeur.py` | modifié | `encoder_requetes(textes)` : préfixe `query:` des deux côtés, pour une comparaison symétrique entre demandes |
| `services/ai/app/nlu/prompt.py` | modifié | `construire_messages(..., exemples=None)` ; sans argument, le prompt est identique au caractère près |
| `services/ai/app/nlu/extraction.py` | modifié | `comprendre(..., selecteur=None)` : le choix des exemples tourne dans un thread, son temps est retiré du délai du LLM, et toute erreur retombe sur les exemples fixes |
| `services/ai/app/config.py`, `services/ai/.env.example` | modifiés | `NLU_EXEMPLES` (**`fixes` par défaut, inchangé**) et `NLU_EXEMPLES_K` (3) |
| `services/ai/app/main.py`, `app/nlu/routes.py`, `app/nlu/prechauffage.py`, `app/llm_test/routes.py`, `app/agent/outils.py` | modifiés | Un seul sélecteur dans `app.state.selecteur_exemples` (`None` par défaut), transmis par tous les appelants de `comprendre` |
| `services/ai/app/llm/base.py`, `app/llm/ollama.py` | modifiés | Champ facultatif `ReponseLLM.durees` (chargement, évaluation du prompt, génération, en ms) ; aucun comportement modifié |
| `services/ai/scripts/banc_fewshot.py` | créé | Banc sur la validation seulement : `tailles`, `passage`, `choisir`, `rapport` ; critère en fonctions pures ; dossier de passages séparé de celui du banc LLM |
| `services/ai/tests/test_nlu_exemples.py` | créé | 27 tests (liste au § 4) |
| `docs/ia/resultats/llm_fewshot.{md,csv}`, `llm_fewshot_passages/*.json` | créés | Tableau généré, un fichier par passage (12) et `tailles.json` : provenance complète et détail par demande, avec les ids des exemples choisis |
| `CLAUDE.md` | modifié | Commande du banc few-shot ; état des exemples few-shot |

## 3. Choix techniques

**Correctif de la clé du cache.**
- *Le défaut* : la clé valait `id:sha:<schéma+consigne>`, sans les exemples. Une évaluation avec des
  exemples dynamiques aurait relu les sorties obtenues avec les exemples fixes.
- *Retenu* : une étiquette `:x<sha10>` des textes d'exemples, dans l'ordre, ajoutée **seulement** quand
  ces textes diffèrent des 5 fixes.
- *Écarté* : hacher toujours les exemples. Les caches publiés n'auraient plus servi, et les résultats
  n'auraient plus été reproductibles sans rappeler Ollama.
- *Vérifié* : la validation B rejouée redonne 0,837 avec 0 appel réel (§ 4).

**Similarité entre demandes.**
- *Retenu* : préfixe `query:` des deux côtés, cosinus.
- *Écarté* : `passage:` pour la réserve. Ce préfixe sert à une recherche asymétrique (requête vers
  document), alors qu'ici on compare deux demandes.
- L'encodeur est celui de la recherche (`app.state.encodeur`) : il n'y a pas de seconde copie d'e5 en
  mémoire.

**Ordre des exemples.** Du moins proche au plus proche, pour que le plus proche soit juste avant la
demande. Cet ordre a été fixé avant la mesure. Une demande identique à un exemple de la réserve ne se
voit jamais elle-même.

**Réserve encodée au démarrage, en mémoire.**
- *Retenu* : 77 textes encodés une fois, dans un thread (20 s, chargement d'e5 compris, mesuré).
- *Écarté* : un fichier `.npy`, qu'il aurait fallu tenir à jour à chaque relecture du jeu.

**Repli sans attente.**
- Si l'encodeur ou la réserve n'est pas prêt, ou en cas d'erreur, la demande reçoit les exemples fixes.
- Le temps de choix des exemples est **retiré du délai de 25 s** de la route : celle-ci reste sous le
  délai du gateway (test).

**Conditions de mesure.**
- e5 est chargé dans **tous** les passages, exemples fixes compris, pour reproduire la pression mémoire
  du service.
- Un passage = modèles déchargés, préchauffage avec la même configuration (publié, exclu des latences),
  puis les 29 demandes l'une après l'autre.
- Ordre alterné : 3b F, D3, D5, 1.5b F, D3, D5 pour la 1ʳᵉ répétition, puis l'ordre inverse.
- Latence d'une demande = choix des exemples + appel LLM.

**Mesure de l'effet du cache de prompt.**
- `prompt_eval_count` ne suffit pas : Ollama compte le prompt entier (880 tokens) même quand son préfixe
  est en cache.
- J'ai donc ajouté `prompt_eval_duration` (champ facultatif `durees`) : c'est lui qui montre l'effet.

## 4. Vérification

```text
# Correctif du cache : validation B rejouée depuis le cache publié (étiquette jetable, fichiers supprimés)
PS services\ai> ..\..\.venv\Scripts\python scripts\evaluer_nlu.py --methode hybride --jeu validation --priorite-regles --etiquette verifcache
F1 macro 0.837 · F1 micro 0.883 · F1 transport macro 0.828 · micro 0.889
Replis : 0 · appels LLM réels : 0 · durée 0 s · latence moyenne 16.1 s

PS services\ai> ..\..\.venv\Scripts\python -m pytest -q -p no:warnings tests/test_nlu_cache.py
10 passed in 0.47s

PS services\ai> ..\..\.venv\Scripts\python -m pytest -q -p no:warnings tests/test_nlu_exemples.py tests/test_nlu_cache.py
37 passed in 10.94s

# Suite complète du service ai (postgres-ai démarré)
PS services\ai> ..\..\.venv\Scripts\python -m pytest -q -p no:warnings
749 passed in 39.14s
```

Les 27 tests de `test_nlu_exemples.py` couvrent :
- **origine des exemples** : la réserve contient exactement les 77 ids du dev, sans aucun id ni texte du
  test ou de la validation ; pour chacune des 29 demandes de validation et des 115 du test, avec k = 3
  et k = 5, tous les exemples choisis viennent du dev (contrôle par ids, les textes ne sont jamais
  affichés) ; aucun texte du test dans un prompt dynamique ;
- **sélecteur** : k hors de [3 ; 5] refusé ; ordre croissant de similarité ; texte identique exclu ;
  repli `None` puis préparation en fond ; prompt sans argument identique aux exemples fixes ;
- **`comprendre`** : exemples transmis au LLM ; sélecteur en erreur → exemples fixes, sans erreur ; le
  temps de choix compte dans le délai (choix 0,3 s + LLM 0,2 s > délai 0,4 s → règles) ;
- **service** : valeurs par défaut inchangées (`NLU_EXEMPLES=fixes`, `OLLAMA_MODEL=qwen2.5:3b`) ; la
  route transmet le sélecteur ; durées d'Ollama converties en ms ;
- **règle de choix** (9 tests écrits avant la mesure) : aucune meilleure ; replis ; p95 > 20 s et p95 =
  20 s ; tolérance ; tolérance qui ne ramène jamais une configuration pas meilleure ; égalité à 3
  décimales ; mesure incomplète, prompt tronqué, référence absente ; agrégation de deux passages ;
  réglages à activer ; repli par demande ; jeu test impossible à choisir (`--jeu` refusé).

**Essai réel d'e5, sans LLM** : préparation 20,1 s ; choix des exemples 55 à 81 ms par demande, à
vide (V-002 → G-003, H-008, H-113, H-088, G-019, similarités 0,892 à 0,903).

**Calcul long** : 12 passages, du 02/12 à 23:24 au 03/12 à 01:32, sans erreur.

```text
PS> banc_fewshot.py tailles --modele qwen2.5:3b   (et qwen2.5:1.5b : mêmes tokens)
fixes                     prompt   886 · marge sous num_ctx 2036
dynamiques_k5_pire_cas    prompt  1094 · marge sous num_ctx 1828   (5 exemples les plus longs du dev)

PS> banc_fewshot.py choisir
référence qwen2.5:3b · fixes : 1/58 replis, F1 API 0.851, p50 11.1 s, p95 18.6 s
qwen2.5:1.5b · dynamiques k=3 : éligible mais pas meilleure (F1 API 0.836 ≤ 0.851)
qwen2.5:1.5b · dynamiques k=5 : écartée (p95 22.0 s > 20 s)
qwen2.5:1.5b · fixes : éligible mais pas meilleure (F1 API 0.831 ≤ 0.851)
qwen2.5:3b · dynamiques k=3 : écartée (23 replis > 1 pour la référence)
qwen2.5:3b · dynamiques k=5 : écartée (54 replis > 1 pour la référence)
qwen2.5:3b · fixes : éligible (configuration actuelle)
aucune configuration ne fait mieux : on garde l'actuelle (qwen2.5:3b · fixes)
→ aucune modification : configuration actuelle conservée
```

Incident, signalé tel quel : le journal du calcul est resté vide jusqu'à la fin (le `grep` qui
l'écrivait gardait sa sortie en tampon). La progression a été suivie dans les fichiers de passages. Le
journal final ne contient aucune erreur.

## 5. Métriques

**Jeu** : `services/ai/data/eval/nlu_validation.jsonl`, 29 demandes relues (fr 14, darija 5, ar 7,
en 3). Variante B avec garde-fou, schéma minimal. Réserve d'exemples : 77 demandes du dev relues.
**Jeu test non utilisé.**

**Machine** : i7-1255U, 7,7 Go de RAM, Docker 3,7 Go, Ollama 0.40.6 sur CPU, température 0. Pile de dev
et Next arrêtés. RAM libre de Windows au départ des passages : **0,12 à 0,91 Go**.

**Par configuration** (2 passages × 29 demandes ; p50 / p95 sur les 58 latences, choix des exemples
compris ; F1 API = moyenne des deux passages) :

| Configuration | Replis | p50 | p95 | F1 API | F1 sans délai | F1 champs LLM | Évaluation du prompt (p50, r1 · r2) | Tokens du prompt (p50) |
|---|---|---|---|---|---|---|---|---|
| **qwen2.5:3b · fixes (actuelle)** | **1/58** | 11,1 s | 18,6 s | **0,851** [0,772 ; 0,902] | 0,851 | 0,710 | **1,6 s · 1,4 s** | 880 |
| qwen2.5:3b · dynamiques k=3 | 23/58 | 20,5 s | 54,2 s | 0,840 | 0,845 | 0,717 | 9,7 s · 14,0 s | 689 |
| qwen2.5:3b · dynamiques k=5 | 54/58 | 37,2 s | 61,7 s | 0,814 | 0,833 | 0,766 | 23,5 s · 23,1 s | 900 |
| qwen2.5:1.5b · fixes | 0/58 | 5,0 s | 7,8 s | 0,831 [0,758 ; 0,885] | 0,831 | 0,796 | 0,65 s · 0,67 s | 880 |
| qwen2.5:1.5b · dynamiques k=3 | 0/58 | 9,3 s | 15,8 s | 0,836 [0,759 ; 0,887] | 0,836 | 0,654 | 4,8 s · 4,8 s | 689 |
| qwen2.5:1.5b · dynamiques k=5 | 0/58 | 12,8 s | 22,0 s | 0,830 [0,749 ; 0,881] | 0,830 | 0,719 | 8,5 s · 7,9 s | 900 |

IC 95 % bootstrap du premier passage. Le détail par passage (max, préchauffage, RAM, temps de choix
des exemples) est dans `docs/ia/resultats/llm_fewshot.md`.

**Lecture : le cache de prompt, quantifié.**
- **Avec les exemples fixes**, tout le préfixe (consigne + 5 exemples) est en cache : Ollama n'évalue
  que la demande. Évaluation du prompt : **1,4 à 1,6 s** pour le 3b, **0,65 s** pour le 1.5b.
- **Avec les exemples dynamiques**, seule la consigne reste en cache, et les exemples sont réévalués à
  chaque appel :
  - 3b : **9,7 à 14 s** avec k = 3, **23 s** avec k = 5 ;
  - 1.5b : 4,8 s avec k = 3, 8 s avec k = 5.
- Le prompt k = 3 est **22 % plus court** (689 tokens contre 880), mais son évaluation est **6 à 10 fois
  plus lente**. Un prompt plus court ne compense pas la perte du cache.
- Sur le 3b, cette perte fait passer la p95 bien au-delà de 25 s : 23 et 54 replis sur 58.

**Lecture : la qualité, indépendamment du délai.**
- Même sans délai, les exemples dynamiques ne battent pas les fixes sur le 3b : F1 sans délai 0,845
  (k = 3) et 0,833 (k = 5), contre 0,851. Les deux passages donnent la même valeur.
- Le 1.5b gagne 0,005 avec k = 3 (0,836 contre 0,831), ce qui reste sous 0,851 et dans le bruit (IC
  d'environ ± 0,065).
- **F1 des champs du LLM** (sortie brute, avant fusion) : les exemples dynamiques k = 5 aident le 3b
  (0,710 → 0,766 ; `nb_enfants` 0,533 → 0,833). Ce gain disparaît dans la fusion : les règles fixent la
  plupart des champs. Pour le 1.5b, ils dégradent la sortie (0,796 → 0,654 avec k = 3).
- Tous les IC se recouvrent : sur 29 demandes, aucune différence de F1 n'est significative.

**Lecture : la variabilité.**
- « 3b dyn3 » passe de 2 replis (r1, 0,64 Go libres) à 21 (r2, 0,12 Go libres). La latence de cette
  machine dépend fortement de la mémoire libre. Même le r1 seul aurait été écarté (p95 30,6 s > 20 s).
- La référence a fait 1 repli au r2 (28,5 s, 0,13 Go libres).
- Les sorties du LLM sont **identiques d'un passage à l'autre** (même F1 sans délai et même F1 des
  champs du LLM) : seule la latence varie.

**Taille du prompt** : pire cas k = 5, 1 094 tokens (1 015 au maximum sur la validation) pour un
num_ctx de 3072. Aucune troncature dans les 12 passages.

**Coût** : 0 DT, 352 appels Ollama locaux (12 × 29 et 4 appels `tailles`), plus les préchauffages.

## 6. Limites, dette technique, risques

- **29 demandes** : les IC sont larges (environ ± 0,065). Le critère tranche sans qu'aucune différence
  de F1 soit significative.
- **Machine à court de mémoire** (0,12 à 0,91 Go libres), deux passages par configuration : les
  latences absolues ne valent que pour ce poste. Mais l'écart du temps d'évaluation du prompt (× 6 à
  × 15) dépasse largement ce bruit.
- **Un serveur plus puissant changerait le compromis** : avec un GPU ou plus de mémoire, réévaluer
  700 à 900 tokens coûte moins cher, et seul le critère de qualité resterait. Sur le 3b, ce critère ne
  donnait pas non plus l'avantage aux exemples dynamiques (0,845 contre 0,851 sans délai).
- **Le jeu de validation a été écrit en connaissant les règles** (pistes NLU), ce qui favorise les
  configurations où la fusion dépend peu du LLM.
- **Le prompt fixe a été mis au point avec qwen2.5:3b** : les exemples dynamiques sont comparés à des
  exemples choisis à la main pour ce modèle.
- **Code laissé dans le service, désactivé** : `NLU_EXEMPLES=dynamiques` reste disponible, avec son
  repli. Il ajouterait 20 s de préparation en fond au démarrage et environ 0,1 à 0,4 s par demande.
- **Ajout dans la couche LLM** : `ReponseLLM.durees` est facultatif, et le journal `llm_appels` ne le
  stocke pas.
- **L'agent n'utilise pas les réglages de la route** : `_analyser_demande` (`app/agent/outils.py`)
  appelle `comprendre` sans `priorite_regles` ni `schema_minimal`, donc avec un autre prompt que la
  route et le préchauffage. Le cache de prompt d'Ollama change quand on alterne entre les deux. Ce défaut
  existait avant cette tâche. Je ne l'ai pas corrigé, pour ne pas toucher l'agent avant la démo.
- **Disque** : les modèles non retenus (qwen2.5:7b, phi3.5, gemma2:2b, llama3.2:3b) occupent toujours
  environ 10,5 Go ; je ne les ai pas supprimés.

## 7. À vérifier par moi

1. `cd services\ai ; ..\..\.venv\Scripts\python -m pytest -q` → `749 passed` (postgres-ai démarré).
2. `..\..\.venv\Scripts\python scripts\banc_fewshot.py choisir` → « on garde l'actuelle
   (qwen2.5:3b · fixes) », sans appel LLM (lecture des passages enregistrés).
3. Ouvrir `docs/ia/resultats/llm_fewshot.md` : vérifier la colonne « Évaluation du prompt » (environ
   1,5 s en fixes contre 10 à 23 s en dynamique pour le 3b) et la provenance (digests, RAM libre).
4. Ouvrir un passage, par exemple `llm_fewshot_passages/fewshot-3b-dyn3-r1.json` : chaque demande liste
   les ids des exemples choisis (champ `exemples`). Contrôle automatique sur les 12 passages :
   `..\..\.venv\Scripts\python -c "import json,glob; from scripts import jeu_nlu as j; dev={d['id'] for d in j.demandes_du_jeu('dev')}; print(all(set(x['exemples'] or [])<=dev for f in glob.glob('../../docs/ia/resultats/llm_fewshot_passages/fewshot-*.json') for x in json.load(open(f,encoding='utf-8'))['demandes']))"`
   → `True` (vérifié : 232 demandes à exemples dynamiques, 8 passages × 29).
5. Vérifier que ton `services/ai/.env` ne contient pas `NLU_EXEMPLES=dynamiques` (défaut : `fixes`).
   **Rien n'est à activer après la démo.**
6. Facultatif, pour voir le repli : mettre `NLU_EXEMPLES=dynamiques` dans `services/ai/.env`, lancer
   `.\scripts\dev.ps1`, envoyer une phrase depuis l'accueil dans les 20 premières secondes (exemples
   fixes, car e5 n'est pas prêt), puis une seconde. **Remettre ensuite `fixes`.**

## 8. Étape suivante recommandée

- **Pas de suite à donner aux exemples dynamiques sur ce poste.** S'ils sont réessayés un jour, il faut
  un serveur où l'évaluation du prompt est rapide, avec une nouvelle validation et le même critère,
  jamais le test.
- **Pistes du module 1, toujours ouvertes** :
  - fermer `mobilite_reduite` au LLM (variante C) ;
  - aligner l'outil `analyser_demande` de l'agent sur les réglages de la route (variante B, schéma
    minimal), **après la démo** ;
  - qwen2.5:1.5b reste 2,2 fois plus rapide (p50 5,0 s contre 11,1 s) pour un F1 API inférieur de
    0,020, dans le bruit. Ce serait l'option si la marge sous 25 s devenait critique.
- **Étape 9 (démo)** : streaming, ou délai propre à `/api/ai` dans le gateway.
