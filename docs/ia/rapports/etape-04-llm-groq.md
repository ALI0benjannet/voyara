# Étape 04 — Fournisseur Groq au niveau gratuit : compréhension et agent (sous-tâche)

> Date : 2026-12-03 · Branche : ia/llm-groq (depuis `main`, `bf3f4b8`) · Module(s) : 1 (NLU), 6 (agent), couche LLM · LLM : Groq niveau gratuit + référence Ollama, coût 0 DT

## 1. Objectif

Ajouter un fournisseur « groq » à la couche LLM, **utilisé uniquement au niveau gratuit**, puis le comparer à la
configuration actuelle. Celle-ci, issue des bancs du 02/12/2026, est qwen2.5:3b avec 5 exemples fixes et le
schéma minimal, pour un F1 API de 0,851 sur la validation.

1. `app/llm/groq.py` : même interface `LLMProvider`, sortie JSON structurée, appel d'outils, journal
   `llm_appels` (coût 0), clé `GROQ_API_KEY` lue dans `.env` et jamais affichée. Modèles et limites
   vérifiés avant de coder.
2. `LLM_PROVIDER=groq` accepté. En `auto` sans clé Claude : Groq, puis Ollama en repli (429, panne, délai),
   sans bascule sur un refus et sans erreur 500.
3. Compréhension mesurée sur la **validation seulement**, avec le même prompt et le même schéma. **Critère
   fixé avant la mesure** : Groq recommandé par défaut si son F1 API est au moins celui de qwen2.5:3b à 0,01
   près **et** sa p95 ≤ 5 s ; sinon Ollama reste par défaut.
4. Agent mesuré (`essai_agent_reel.py --donnees reelles`), en comptant les scénarios **vraiment réussis**.
   Comparaison avec Ollama du 03/12 (qwen2.5:3b : 2/4 ; qwen2.5:1.5b : aucun outil appelé).
5. **Démo de vendredi** : aucune valeur par défaut ni le `.env` de l'utilisateur ne changent. Si Groq gagne,
   la configuration et la commande d'activation sont données (§ 8).
6. Confidentialité, limites du niveau gratuit, dépendance au réseau, Ollama hors ligne. Tests avec un Groq
   simulé.

**Critère de « fini »** : les livrables 1 à 6 sont produits, avec des chiffres issus de passages réels.
**Atteint.** Le critère du point 3 est rempli de justesse ; l'agent avec Groq fait 0 scénario vraiment réussi
sur 4 (§ 5).

## 2. Réalisé

| Fichier | Créé / modifié | Rôle (une ligne) |
|---|---|---|
| `services/ai/app/llm/groq.py` | créé | `GroqProvider` : httpx vers l'API compatible OpenAI, JSON Schema strict, outils, raisonnement minimal, 429 → `LLMLimiteDebit` (une reprise si `retry-after` ≤ 3 s), garde-fou du niveau gratuit, clé jamais exposée, coût 0 |
| `services/ai/app/llm/base.py` | modifié | `LLMLimiteDebit(LLMIndisponible)` avec `attente_s` |
| `services/ai/app/llm/fabrique.py` | modifié | Mode `groq` ; `auto` = Claude → Groq → Ollama, journal chaîné ; `ClientLLM(..., groq=None)` reste compatible |
| `services/ai/app/llm/tarifs.py` | modifié | Coût 0 pour `groq` (niveau gratuit) |
| `services/ai/app/config.py` | modifié | 8 réglages `GROQ_*` nouveaux ; **aucune valeur par défaut existante changée** |
| `services/ai/app/nlu/prechauffage.py` | modifié | Pas de préchauffage si l'appel irait vers Groq |
| `services/ai/app/routes.py`, `app/main.py` | modifiés | `/health` et log de démarrage : clé Groq présente oui/non, `hors_gratuit` ; aucun appel à Groq |
| `services/ai/scripts/banc_groq.py` | créé | Banc sur la validation : `passage`, `rafale`, `choisir`, `rapport` ; critère codé et testé avant la mesure ; rythme sous la limite par minute |
| `services/ai/scripts/essai_llm.py`, `essai_agent_reel.py` | modifiés | `--provider groq` ; diagnostic de la clé Groq ; `--sortie` transmis aux scénarios |
| `services/ai/scripts/scenario_demo.py` | modifié | `etat_llm` connaît Groq ; colonne et total « Vraiment réussi » |
| `services/ai/scripts/scenarios_agent.py` | modifié | `OUTILS_CLES` et `vraiment_reussi()` (fonction pure), fixés avant la mesure |
| `services/ai/tests/test_llm_groq.py` | créé | 29 tests, `MockTransport`, aucun réseau |
| `services/ai/tests/test_banc_groq.py`, `test_agent_vraiment_reussi.py` | créés | Critère, rythme, jeu de validation seul ; « vraiment réussi » |
| `tests/test_fabrique.py`, `test_essai_agent_reel.py`, `test_scenario_demo.py`, `test_nlu_pistes.py`, `test_agent_scenarios.py`, `conftest.py` | modifiés | Mode `groq`, bascules, diagnostic, `etat_llm`, préchauffage ; scripts de référence « vraiment réussis » ; `GROQ_API_KEY` vidée pendant les tests |
| `services/ai/.env.example`, `.env.example`, `RUN.md` | modifiés | Variables Groq documentées, **désactivées** (clé vide) |
| `docs/ia/resultats/llm_groq.{md,csv}`, `llm_groq_passages/*.json` | créés | Tableau et provenance du banc |
| `docs/ia/resultats/agent_groq/*` | créés | Transcriptions et évaluations des scénarios avec Groq. Dossier séparé : l'évaluation de la démo (`agent_scenarios_eval.*`) n'est pas écrasée |

## 3. Choix techniques

**Modèles et limites vérifiés avant de coder.**
- `GET /openai/v1/models` avec la clé : seuls 3 modèles de texte sont utilisables, `openai/gpt-oss-20b`,
  `openai/gpt-oss-120b` et `qwen/qwen3.8-27b`. Les `llama-3.x` de la documentation ne sont pas proposés à
  cette clé, et `allam-2-7b` n'a que 4 096 jetons de contexte.
- Un appel réel de 100 jetons a renvoyé ces en-têtes : 1 000 requêtes par jour, **8 000 jetons par minute**.
- La documentation (`console.groq.com/docs/rate-limits`) ajoute 30 requêtes par minute et 200 000 jetons par
  jour, par modèle et par organisation. Sa page des modèles annonce 250 000 jetons par minute pour le plan
  Developer (payant). **La clé est donc au niveau gratuit**, ce que l'utilisateur confirmera dans la console
  (§ 7).

**httpx direct plutôt que le SDK `groq`.**
- Même construction qu'`ollama.py`, aucune dépendance de plus, `httpx.MockTransport` dans les tests.
- *Écarté* : le SDK `groq`, une dépendance de plus pour un seul appel.

**Sortie structurée et outils.**
- `response_format: json_schema`, avec `strict: true` quand le schéma le permet (vérifié récursivement).
  Le schéma minimal de la route le permet.
- Groq ne combine pas sortie structurée et outils ; le métier non plus.
- Outils au format « function » ; arguments en chaîne JSON décodés, illisibles → `LLMSortieInvalide`.

**Raisonnement.**
- gpt-oss raisonne toujours : `reasoning_effort: low` (le minimum), plus une marge de 256 jetons sur
  `max_completion_tokens`. Les jetons de raisonnement comptent dans la sortie, et les 150 jetons de la NLU
  auraient tronqué le JSON.
- qwen3.8 : `none`. Raisonnement non renvoyé (`include_reasoning: false`).
- Le prompt et le schéma restent identiques à ceux de la référence.

**Limite du niveau gratuit, sans jamais d'erreur 500.**
- 429 → une seule nouvelle tentative si `retry-after` ≤ `GROQ_ATTENTE_429_MAX_S` (3 s, pour rester sous les
  25 s de `/comprendre`). Sinon `LLMLimiteDebit`, sous-classe de `LLMIndisponible` : `auto` bascule sur
  Ollama ; en mode `groq`, la NLU répond par les règles.
- Chaque 429 est écrite dans le log (une reprise réussie est journalisée « succes » dans `llm_appels`).
  Ce log a servi à prouver la cause de la latence de l'agent (§ 5).
- *Écarté* : plusieurs tentatives. Avec 8 000 jetons par minute, on attend jusqu'à une minute.

**Garde-fou du niveau gratuit (`GROQ_EXIGER_GRATUIT=true`).**
- Si les en-têtes annoncent plus de 30 000 jetons par minute (plan payant), le fournisseur se coupe pour la
  durée du processus et `auto` passe sur Ollama. Au pire, un seul appel aurait été facturé.

**Refus.**
- `finish_reason = content_filter` → `LLMRefus`, jamais de bascule.
- Groq ne documente pas d'autre signal de refus. `json_validate_failed` (observé) et `tool_use_failed`
  → sortie invalide.

**Mode `auto`.**
- Une clé Claude absente est journalisée comme avant ; une clé Groq absente ne l'est pas, pour qu'un poste
  sans Groq garde exactement ses lignes de journal (testé).
- ⚠ **Effet de bord** : `LLM_PROVIDER=auto` est le défaut du code. Un poste en `auto` avec une `GROQ_API_KEY`
  passe désormais par Groq. Le poste de l'utilisateur est en `ollama`, donc non concerné. C'est signalé dans
  les deux `.env.example`.

**Banc : mêmes définitions que le banc LLM.**
- Repli = erreur ou appel de plus de 25 s. F1 API = les replis reçoivent la sortie des règles. p50 et p95 sur
  tous les appels, erreurs comprises. Choix du modèle Groq par `banc_llm.choisir_modele`.
- Rythme : avant chaque appel, attente de la remise à zéro annoncée si les jetons restants ne couvrent pas
  l'appel, et au moins 2 s entre deux appels. La pause est exclue des latences ; l'attente d'une reprise sur
  429 y est comprise.
- *Écarté* : relancer Ollama. La référence est le passage publié du banc du 02/12.

**Critère « vraiment réussi »** (`scripts/scenarios_agent.py`, fixé et testé avant la mesure).
- Il faut le « réussi » affiché, **et**, à chaque tour, l'outil clé des scripts de référence :
  `construire_itineraire`, `modifier_itineraire` ou `justifier_choix`.
- Il faut aussi au moins une version d'itinéraire créée quand l'outil modifie l'itinéraire.
- Les scripts de référence de la boucle simulée remplissent ce critère (assertion ajoutée à leurs tests).

## 4. Vérification

```text
PS services\ai> ..\..\.venv\Scripts\python -m pytest -q -p no:cacheprovider -p no:warnings
846 passed in 107.91s (0:01:47)

PS services\ai> ..\..\.venv\Scripts\python -m pytest -q -p no:cacheprovider tests/test_llm_groq.py
29 passed in 1.21s
PS services\ai> ..\..\.venv\Scripts\python -m pytest -q -p no:cacheprovider tests/test_banc_groq.py
10 passed in 0.39s
```

Au premier lancement, un de mes tests de secret a échoué : il cherchait la clé dans tous les attributs, y
compris l'attribut privé qui la stocke forcément. Il vérifie maintenant que la clé n'est gardée **que** dans
cet attribut.

**Appels réels par la couche LLM** (journalisés) :

```text
PS> scripts\essai_llm.py --provider groq --mode json
✓ Servi par groq (openai/gpt-oss-20b) · latence 930 ms · tokens 258 -> 61 · coût estimé 0.0 USD · arrêt : stop
  données : {"destination": "Jerba", "duree_jours": 3, "budget_total_dt": 300, "nb_adultes": 2, "nb_enfants": 2, ...}
PS> scripts\essai_llm.py --provider groq --mode outil
✓ Servi par groq (openai/gpt-oss-20b) · latence 745 ms · tokens 208 -> 43 · arrêt : tool_use
  appel d'outil : meteo({"date": "2026-11-07", "ville": "Djerba"})
```

**Banc** (`banc_groq.py`, extraits) :

```text
groq-openai-gpt-oss-20b  · n=29 · replis 0 · 429 0 · p50 0.8 s · p95 1.1 s · max 1.2 s
F1 macro hybride : API 0.842 [0.766 ; 0.895] · sans délai 0.842 · F1 champs LLM 0.887 · 1205 jetons/demande
groq-openai-gpt-oss-120b · n=29 · replis 8 (dont erreurs 8) · 429 0 · p50 1.0 s · p95 3.2 s · max 3.6 s
F1 macro hybride : API 0.836 [0.761 ; 0.890] · F1 champs LLM 0.802
groq-qwen-qwen3.8-27b    · n=29 · replis 2 (dont erreurs 2) · 429 1 (reprises 1) · p50 0.8 s · p95 2.6 s · max 58.5 s
F1 macro hybride : API 0.840 [0.760 ; 0.893] · F1 champs LLM 0.788

PS> scripts\banc_groq.py choisir
openai/gpt-oss-120b : écarté (8/29 replis = 27.6% ≥ 10 %)
openai/gpt-oss-20b : éligible (0/29 replis, F1 API 0.842)
qwen/qwen3.8-27b : éligible (2/29 replis, F1 API 0.840)
retenu : openai/gpt-oss-20b (plus petite p50 parmi eux, puis p95)
F1 API 0.842 contre 0.851 pour qwen2.5:3b (seuil 0.841) : ok
p95 1.1 s (seuil 5 s) : ok
→ Groq (openai/gpt-oss-20b) recommandé par défaut (activation laissée à l'utilisateur)
```

Les 10 erreurs (8 pour 120b, 2 pour qwen3.8) sont toutes des `json_validate_failed` : Groq refuse une sortie
qui ne respecte pas le schéma. Elles finissent bien en repli sur les règles, sans erreur 500.

**Incidents, signalés tels quels :**
- **Définition des latences corrigée en cours de route.** Mon script excluait d'abord les erreurs des
  latences, alors que `banc_llm` les compte. Je l'ai aligné, puis j'ai tout recalculé depuis le cache
  (0 appel). Seules les p95 de 120b (1,4 → 3,2 s) et de qwen3.8 (max 2,2 → 58,5 s) changent ; la décision
  ne change pas.
- **Provenance reconstituée.** Un premier recalcul, lancé avec l'ancien code après un remplacement raté, a
  réécrit les JSON des 3 passages avec « 0 appel réel, pause 0 ». Les chiffres mesurés étaient identiques
  (même cache), mais la provenance d'exécution était perdue. Je l'ai reconstituée :
  - appels, date et durée lus dans `llm_appels` (fenêtre de chaque passage) ;
  - limites lues dans les fichiers `.limites.jsonl` ;
  - pauses recopiées de la sortie réelle.
  Chaque JSON porte un champ `provenance_reconstituee` qui le dit. Le script garde désormais ces champs lors
  d'un recalcul (`enregistrer`).
- **184 appels `groq / gpt-oss-120b` du 16/11/2026** (`usage = nlu`) étaient déjà dans `llm_appels`. Ils
  viennent d'un essai antérieur, absent de `main`. Ils sont exclus de tous les chiffres ci-dessus.

**Agent** (`essai_agent_reel.py --provider groq --donnees reelles`, `GROQ_ATTENTE_429_MAX_S=30` pour cette
mesure, variables d'environnement du processus seulement) :

```text
1er passage (19:44 → 19:47, officiel)
  planifier  réussi (vraiment : non) · 2.30 s / 1 outil(s)
  modifier   réussi (vraiment : non) · 30.94 s / 1 outil(s) · 12.12 s / 0 outil(s)
  justifier  réussi (vraiment : non) · 39.44 s / 1 outil(s) · 10.23 s / 0 outil(s) · 13.81 s / 0 outil(s)
  transport  ÉCHEC (vraiment : non) · 13.96 s / 1 outil(s) · 13.40 s / 0 outil(s) · 37.68 s / 1 outil(s)
2e passage (log des 429 ajouté)
  WARNING app.llm.groq | Groq : 429 (limite du niveau gratuit, openai/gpt-oss-20b), retry-after 10.0 s, reprise après attente
  (5 fois en 50 s : retry-after 10, 10, 10, 14, 11 s)
```

Le 2ᵉ passage a été **interrompu par une mise en veille du poste**. Le journal système Windows indique :
« Le système est en veille moderne, motif : Lid » à 19:49:38, puis la sortie de veille à 20:28:24. Un tour
de `justifier` y affiche 2 341 s et finit en erreur `delai`. Ce passage sert seulement à prouver la cause de
la latence ; le 1er passage est la mesure officielle. Les deux donnent 0/4 vraiment réussis.

## 5. Métriques

**Jeu** : `services/ai/data/eval/nlu_validation.jsonl`, 29 demandes relues (fr 14, darija 5, ar 7, en 3).
Variante B avec garde-fou, schéma minimal, 5 exemples fixes. **Jeu test non lu.** Une seule exécution par
modèle, depuis ce poste, par Internet (la latence inclut le réseau).

**Compréhension, Groq contre la référence** (`docs/ia/resultats/llm_groq.md`) :

| Modèle | Replis | p50 | p95 | F1 API [IC 95 %] | F1 champs LLM | Jetons / demande |
|---|---|---|---|---|---|---|
| qwen2.5:3b (Ollama, banc du 02/12, référence) | 0/29 | 9,8 s | 12,0 s | **0,851** [0,772 ; 0,902] | 0,710 | — |
| **openai/gpt-oss-20b (retenu)** | **0/29** | **0,8 s** | **1,1 s** | **0,842** [0,766 ; 0,895] | **0,887** | 1 205 |
| qwen/qwen3.8-27b | 2/29 | 0,8 s | 2,6 s | 0,840 [0,760 ; 0,893] | 0,788 | 919 |
| openai/gpt-oss-120b | 8/29 (écarté) | 1,0 s | 3,2 s | 0,836 [0,761 ; 0,890] | 0,802 | 1 217 |

F1 des champs du LLM par champ (support entre parenthèses) :

| Modèle | nb_voyageurs (23) | nb_adultes (22) | nb_enfants (6) | preferences (15) |
|---|---|---|---|---|
| qwen2.5:3b | 0,800 | 0,898 | 0,533 | 0,609 |
| openai/gpt-oss-20b | **0,936** | **0,913** | **0,923** | 0,774 |
| qwen/qwen3.8-27b | 0,857 | 0,667 | 0,769 | **0,857** |
| openai/gpt-oss-120b | 0,810 | 0,780 | 0,833 | 0,786 |

Lecture :
- **Le critère est rempli, mais de justesse** : 0,842 pour un seuil de 0,841. La vitesse, elle, n'est pas
  discutable : p95 de 1,1 s contre 12,0 s, soit **11 fois plus rapide**.
- **Les IC se recouvrent entièrement** : sur 29 demandes, l'écart de 0,009 avec la référence n'est pas
  significatif, dans un sens comme dans l'autre.
- **Le modèle comprend nettement mieux** (champs du LLM 0,887 contre 0,710 ; `nb_enfants` 0,923 contre 0,533),
  mais ce gain se perd dans la fusion hybride, où les règles fixent la plupart des champs. Le banc LLM avait
  fait le même constat avec gemma2:2b. Le prompt et ses exemples ont été mis au point avec qwen2.5:3b.
- **Coût en quota** : 29 demandes = 35 K jetons. Pendant la rafale, 10 demandes en 6,5 s sans aucune 429 :
  à partir de la 6ᵉ demande, chaque appel ne décompte plus que 70 à 130 jetons au lieu de ~1 100. Le prompt
  système et ses exemples sont en effet communs, et la documentation dit que les jetons mis en cache ne
  comptent pas dans la limite. La NLU tient donc largement dans le niveau gratuit.

**Agent avec Groq** (`docs/ia/resultats/agent_groq/`, 1er passage, données réelles, `PlanificateurCPSAT`) :

| Scénario | Réussi affiché | Vraiment réussi | Outils par tour | Versions | Ce que fait l'agent |
|---|---|---|---|---|---|
| planifier | oui | **non** | 1 (`analyser_demande`) | 0 | « Quel est votre budget total, en dinars (DT) ? » |
| modifier | oui | **non** | 1 / 0 | 0 | Redemande le budget, puis budget et nombre de voyageurs |
| justifier | oui | **non** | 1 / 0 / 0 | 0 | « À quelle date souhaitez-vous partir ? », puis demande quel élément justifier |
| transport | non | **non** | 1 / 0 / 1 | 0 | Redemande le budget ; faux positif « valeurs inventées : 1, 2 » (numérotation d'une liste) |

| Fournisseur (agent) | Vraiment réussis | Réussis affichés | Source |
|---|---|---|---|
| Groq openai/gpt-oss-20b | **0/4** | 3/4 | ce rapport, 03/12/2026 |
| Ollama qwen2.5:3b | non compté (critère créé ici) | 2/4 (planifier et modifier en échec) | communiqué par l'utilisateur, 03/12/2026, non versionné |
| Ollama qwen2.5:1.5b | 0/4 (aucun outil appelé) | — (faux positifs) | idem |

Lecture honnête :
- **Groq applique à la lettre la règle 3 du prompt de l'agent** (`app/agent/prompt.py`) : « si une information
  indispensable manque (dates, nombre de voyageurs, budget…), pose UNE question précise au lieu de
  supposer ». Les scénarios ne donnent ni budget ni date ; gpt-oss-20b analyse donc la demande, puis pose une
  question au lieu de construire.
- C'est le comportement que le prompt demande, mais ce n'est pas ce que les scénarios attendent. **Aucune
  valeur inventée, aucune réservation.**
- La comparaison avec Ollama n'est pas à conditions égales : son 2/4 est un « réussi » affiché, mesuré avant
  le critère « vraiment réussi ».
- **Latence de l'agent** : environ 1 700 jetons par appel (prompt et 8 outils), avec moins de cache que la NLU.
  À 8 000 jetons par minute, on peut faire ~4,5 appels par minute. Dès le 4ᵉ appel, Groq répond 429 avec
  `retry-after` 10 à 14 s.
  - 1er passage : 14 appels, p50 12,2 s, 32 K jetons.
  - Sans l'attente de 30 s autorisée pour la mesure (3 s par défaut), ces appels auraient échoué en
    `LLMLimiteDebit` : bascule sur Ollama en `auto`, erreur propre en mode `groq`.
  - **Un seul voyageur à la fois** sature déjà le quota de l'agent.

**Coût** : 0 DT. Les appels Groq sont au niveau gratuit, journalisés avec `cout_estime = 0` (`usage` `nlu`,
`agent`, `essai`). Environ 140 appels et 160 K jetons sur la journée (banc 99, agent 2 × 20, essais), répartis
sur 3 modèles. Aucun appel Claude.

## 6. Limites, dette technique, risques

- **Confidentialité.** Avec Groq, les textes des voyageurs (destination, dates, composition de la famille,
  besoins de mobilité) partent chez un tiers américain (Groq LLC, Mountain View). D'après
  `console.groq.com/docs/your-data` :
  - Groq ne conserve pas les données d'inférence par défaut ;
  - il peut en journaliser **jusqu'à 30 jours** pour la fiabilité ou les abus ;
  - le stockage se fait sur GCP aux États-Unis ;
  - le *Zero Data Retention* est activable par tous les clients dans *Data Controls* (le niveau gratuit n'est
    pas cité nommément) ;
  - l'usage pour l'entraînement n'est pas indiqué sur ces pages (renvoi au contrat et au DPA, non lus).
  Il faut prévenir les voyageurs, et activer le ZDR avant tout usage réel.
- **Limites du niveau gratuit** (par modèle) : 30 requêtes par minute, 1 000 par jour, 8 000 jetons par minute,
  200 000 par jour. La NLU y tient grâce au cache ; **l'agent non**, dès le 4ᵉ appel. Le quota se partage
  entre tous les usages du jour et toute l'organisation : banc, démo, coéquipiers sur la même clé. Les
  limites peuvent changer sans préavis : elles n'ont été lues que le 03/12/2026.
- **Dépendance au réseau.** Sans Internet, ou en cas de panne de Groq (498, 5xx), seul Ollama répond : c'est
  le **mode hors ligne**. En `auto`, la bascule est automatique ; en `groq`, la NLU passe sur les règles et
  l'agent renvoie une erreur propre.
- **Ollama doit rester installé et préchauffé**, même avec Groq. Or le préchauffage est ignoré quand l'appel
  irait vers Groq : la première bascule tombera sur un modèle froid (~150 s), donc sur les règles pour
  `/comprendre`.
- **`LLM_PROVIDER` est unique pour tous les usages.** Activer Groq pour la NLU l'active aussi pour l'agent
  (0/4) et pour la reformulation du module 3 (non mesurée). Un réglage par usage n'existe pas.
- **29 demandes, une exécution, IC larges** : le « gain » de Groq sur le critère tient à 0,001 près.
- **Le prompt de l'agent bloque Groq.** La règle 3 et les scénarios sans budget ni date sont incompatibles
  avec un modèle qui suit les consignes. Ce n'est pas corrigé ici, pour ne rien changer avant la démo.
- **Contrôle « valeurs inventées »** : faux positif sur une liste numérotée (« 1. », « 2. »).
- Le **garde-fou du plan payant** repose sur l'en-tête `x-ratelimit-limit-tokens`. Si Groq cessait de l'envoyer,
  il ne détecterait plus rien.
- `json_validate_failed` et `tool_use_failed` ne sont pas documentés sur la page d'erreurs : le premier a été
  observé, le second est traité par prudence.

## 7. À vérifier par moi

1. `cd services\ai ; ..\..\.venv\Scripts\python -m pytest -q` → `846 passed` (postgres-ai démarré). Les tests
   ne font aucun appel à Groq (`GROQ_API_KEY` vidée par `conftest.py`).
2. **Confirmer le niveau gratuit** : console.groq.com → Settings → Billing → plan « Free », sans moyen de
   paiement. Envisager *Data Controls* → Zero Data Retention.
3. `..\..\.venv\Scripts\python scripts\banc_groq.py choisir` → « Groq (openai/gpt-oss-20b) recommandé », sans
   appel (lecture des passages).
4. Ouvrir `docs/ia/resultats/llm_groq.md` et `docs/ia/resultats/agent_groq/agent_scenarios_20261203-1944_a1_reelles.md`.
5. Vérifier que `services/ai/.env` est inchangé (`LLM_PROVIDER=ollama`, `OLLAMA_MODEL=qwen2.5:3b`) : la
   démo de vendredi tourne comme avant.
6. Facultatif : `scripts\essai_llm.py --provider groq --mode json` → servi par groq en ~1 s.

## 8. Étape suivante recommandée

**Configuration recommandée par le critère** (à activer **toi-même, après la démo**). Dans
`services/ai/.env`, la clé `GROQ_API_KEY` y est déjà : remplacer la ligne `LLM_PROVIDER=ollama` par ces deux
lignes, avec un éditeur (pas `Set-Content`, qui changerait l'encodage).

```ini
LLM_PROVIDER=auto
GROQ_MODEL=openai/gpt-oss-20b
```

Puis redémarrer et vérifier :

```powershell
.\scripts\stop-dev.ps1; .\scripts\dev.ps1
Invoke-RestMethod http://127.0.0.1:8000/api/ai/health | ConvertTo-Json -Depth 5   # llm.provider = auto, groq.cle_configuree = True
```

Retour arrière : remettre `LLM_PROVIDER=ollama`.

Mise en garde : ce réglage passe **aussi l'agent** sur Groq, qui fait 0/4 vraiment réussis tant que le prompt
et les scénarios ne changent pas. Si l'agent doit être montré, garder `ollama`. Les pistes, dans l'ordre :
1. un fournisseur par usage (par exemple `NLU_LLM_PROVIDER=groq`, agent sur Ollama), pour prendre la vitesse
   de Groq sur `/comprendre` sans toucher à l'agent ;
2. revoir la règle 3 du prompt de l'agent : construire avec des valeurs par défaut annoncées, puis demander,
   ou compléter les scénarios avec budget et date. Remesurer Groq et Ollama avec « vraiment réussi » ;
3. réduire les jetons d'un tour d'agent (outils et historique), qui saturent les 8 000 jetons par minute ;
4. corriger le faux positif des listes numérotées dans `valeurs_inventees`.
