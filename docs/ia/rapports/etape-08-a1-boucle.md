# Étape 08 — Lot A1 (partie 2) : boucle agentique (rapport partiel)

> Date : 2026-12-02 · Branche : ia/etape-08-boucle · Module(s) : 6 (agent) · Responsable : Ons Alouini

Rapport partiel de l'étape 8 : il couvre la partie 2 du lot A1 (`plan-optimisation-agent.pdf`). Le contrat
des outils (A1, partie 1), la mémoire (A2), le streaming (A3) et les scénarios (A4) sont livrés. Avec cette
boucle, `app.state.boucle` n'est plus `None` : `POST /api/ai/agent/messages` répond par une vraie
conversation au lieu de l'erreur « agent_indisponible ».

## 1. Objectif

Faire choisir à un LLM les bons outils (nos modules) au lieu de répondre de mémoire : les faits viennent
de la base, les calculs du solveur, le LLM comprend et explique. Garde-fous du guide : 8 itérations au
plus, budget de jetons par tour, journal de chaque appel d'outil, prompt système en français (aucune valeur
inventée, langue du voyageur, question si besoin, jamais de réservation ni de passeport / permis / carte).

## 2. Réalisé

| Fichier | Créé / modifié | Rôle (une ligne) |
|---|---|---|
| `services/ai/app/agent/boucle.py` | créé | `BoucleLLM` : contrat `flux.BoucleAgent` du lot A3, garde-fous, rejeu des outils en texte |
| `services/ai/app/agent/prompt.py` | créé | Prompt système en français (règles et méthode) |
| `services/ai/app/config.py` | modifié | 5 réglages `AGENT_*` de la boucle (itérations, jetons, outils par réponse, troncature, longueur de réponse) |
| `services/ai/app/main.py` | modifié | `app.state.boucle = BoucleLLM()` |
| `services/ai/tests/test_agent_boucle.py` | créé | 10 tests avec un LLM simulé, dont un de bout en bout par l'endpoint SSE |
| `services/ai/scripts/essai_agent_reel.py` | créé (03/12) | Test avec un vrai LLM en une commande : diagnostic (clé, Ollama), appel réel avec outil, puis les 4 scénarios (`scenario_demo.py`) |
| `services/ai/tests/test_essai_agent_reel.py` | créé (03/12) | 11 tests du script, sans LLM ni réseau (la clé n'est jamais affichée) |
| `docs/plan.md`, `docs/ia/journal.md`, `docs/ia/README.md` | modifiés | Sous-tâche cochée, journal, index |

## 3. Choix techniques

- **Contrat du lot A3 respecté tel quel** : `executer(messages, ctx)` produit `Texte`, `OutilDebut`,
  `OutilFin` puis toujours `Fin`. L'endpoint (Ghayth) relaie, enregistre et détecte les versions ;
  la boucle ne connaît ni le SSE ni la mémoire.
- **Résultats d'outils rejoués en texte.** La couche LLM (Ali) ne transporte que des messages
  `user` / `assistant` en texte : l'appel est résumé dans un message `assistant` (« J'appelle :
  outil({…}) ») et le résultat dans un message `user` (« Résultat de l'outil … : {json} »). Autre option :
  ajouter des messages `tool_use` / `tool_result` natifs à la couche LLM. Écartée pour ce lot : elle
  touche Claude et Ollama (lot d'Ali) ; le rejeu en texte marche à l'identique avec les deux.
- **Garde-fous** : `AGENT_MAX_ITERATIONS` = 8 appels LLM par tour ; `AGENT_BUDGET_TOKENS_TOUR` = 60 000
  jetons ; `AGENT_MAX_OUTILS_PAR_REPONSE` = 4 ; résultats tronqués à 6 000 caractères. Quand une limite
  est atteinte, un **dernier appel sans outil** demande au LLM de conclure avec ce qu'il a : le voyageur
  reçoit toujours une réponse, jamais un tour coupé.
- **Refus de sécurité** (`LLMRefus`) : réponse polie dans la langue du voyageur, sans bascule vers un
  autre fournisseur (règle de l'étape 3).
- **Panne du LLM** (`LLMIndisponible`, délai…) : l'exception remonte et l'endpoint émet l'événement
  `erreur` prévu par le lot A3, plutôt qu'une réponse inventée.
- **Outils proposés** : ceux de `definitions_llm()` (8 aujourd'hui ; `recommander` reste caché tant qu'il
  n'est pas branché). Journal : une ligne de log par appel d'outil (nom, statut, durée) en plus des
  messages `outil` enregistrés par l'endpoint.
- **Prompt système** : rôle, 5 règles absolues du guide, méthode par type de demande (analyser puis
  construire, modifier, justifier…), consigne de présentation d'un itinéraire.

## 4. Vérification

```powershell
cd services\ai; ..\..\.venv\Scripts\python -m pytest -q -p no:cacheprovider tests/test_agent_boucle.py
10 passed in 11.32s

cd services\ai; ..\..\.venv\Scripts\python -m pytest -q -p no:cacheprovider
673 passed, 22 warnings in 52.08s

cd services\ai; ..\..\.venv\Scripts\ruff check app/agent/boucle.py app/agent/prompt.py tests/test_agent_boucle.py
All checks passed!
```

Les 10 tests couvrent : réponse directe ; outil réel (`analyser_demande`, règles hors ligne) puis réponse,
avec l'historique renvoyé au LLM ; arguments invalides corrigés par le LLM ; limite de 8 itérations et
conclusion sans outil ; budget de jetons ; nombre d'outils par réponse ; refus de sécurité ; troncature ;
absence de couche LLM ; **une conversation de bout en bout par `POST /api/ai/agent/messages`** (flux SSE
`conversation → outil:debut → outil:fin → texte → fin`, message final enregistré en base).

Trois erreurs de mes propres tests au premier lancement (paramètre en double, champ `texte` de la requête,
champ `id` de l'événement `conversation`) : corrigées.

## 5. Métriques

**Non mesurées avec un vrai LLM** : ni Ollama (image et modèle absents du poste) ni clé Claude n'étaient
disponibles. Le script de Boutheina `scripts/scenario_demo.py` utilise automatiquement `app.state.boucle` :
il jouera les 4 scénarios avec cette boucle dès qu'un LLM sera disponible (voir §7).

## 6. Limites, dette technique, risques

- **Pas encore testée avec un vrai LLM** : le comportement réel (choix des outils, respect des règles) de
  `qwen2.5:3b` ou de Claude reste à mesurer avec les 4 scénarios. Le test est prêt depuis le 03/12/2026
  (`scripts/essai_agent_reel.py`) ; sur le poste d'Ons, le diagnostic s'arrête aujourd'hui avec le code 3 :
  clé Claude absente, Ollama injoignable (non installé, par choix : poste de 8 Go).
- Ollama `qwen2.5:3b` peut être lent (> 25 s par appel à l'étape 4) : un tour à plusieurs outils peut
  approcher `AGENT_DELAI_TOUR_S` (170 s). Le préchauffage de l'étape 4 aide ; Claude est bien plus rapide.
- Rejeu des outils en texte : un peu plus de jetons qu'un format natif, et le LLM pourrait imiter le format
  « J'appelle : … » dans sa réponse finale. À surveiller dans les transcriptions.
- `recommander` n'est toujours pas branché (l'étape 6 est livrée mais l'outil n'a pas de responsable).
- Conflit possible à la fusion avec la PR du solveur (#11) : les deux modifient le bloc d'imports et le
  lifespan de `main.py` (lignes voisines, résolution triviale).

## 7. À vérifier par moi

1. `cd services\ai; ..\..\.venv\Scripts\python -m pytest -q tests/test_agent_boucle.py` → 10 passed.
2. Avec un vrai LLM (Docker et `postgres-ai` démarrés) : ajouter soi-même `ANTHROPIC_API_KEY=...` dans
   `services/ai/.env`, ou faire pointer `OLLAMA_URL` vers un Ollama d'une autre machine, puis
   `cd services\ai; ..\..\.venv\Scripts\python scripts\essai_agent_reel.py --verifier-seulement`
   (diagnostic + un appel réel avec outil), puis sans `--verifier-seulement` pour les 4 scénarios :
   `docs/ia/resultats/agent_scenarios_eval.md` doit indiquer « boucle A1 réelle » et 4 scénarios réussis.
3. Sur le site : poser une question à l'agent ; le flux doit afficher les appels d'outils puis la réponse.

## 8. Étape suivante recommandée

Jouer les 4 scénarios avec Ollama puis Claude (critère de fin de l'étape 8), corriger le prompt selon les
transcriptions, puis brancher l'outil `recommander` sur l'étape 6. Ensuite l'étape 9 (interface
« Planifier mon voyage »).
