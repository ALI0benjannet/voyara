# Étape 08 — Lot A1 (partie 1) : contrat des 9 outils de l'agent (rapport partiel)

> Date : 2026-11-29 · Branche : ia/etape-08-outils-boucle · Module(s) : 6 (agent) · Responsable : Ons Alouini

Rapport partiel de l'étape 8 : il couvre la partie 1 du lot A1 du plan d'équipe
(`plan-optimisation-agent.pdf`, publié le J1). La boucle agentique (A1, partie 2), la mémoire et les
modifications (A2, Ghayth), le streaming (A3, Ghayth) et les scénarios (A4, Boutheina) restent à faire.
Le rapport final de l'étape sera `etape-08-module6-agent.md`.

## 1. Objectif

Publier en premier le **contrat des outils** de l'agent, dont dépendent la mémoire (A2), le streaming
(A3) et les scénarios (A4) : pour chacun des 9 outils du guide, ses arguments (JSON Schema proposé au
LLM) et le format de sa réponse. Brancher tout de suite les outils dont le module existe déjà, et
faire répondre proprement « indisponible » aux autres.

## 2. Réalisé

| Fichier | Créé / modifié | Rôle (une ligne) |
|---|---|---|
| `services/ai/app/agent/__init__.py` | créé | Paquet du module 6 |
| `services/ai/app/agent/outils.py` | créé | Contrat des 9 outils (arguments Pydantic, `ResultatOutil`, `ContexteOutils`), 5 outils branchés, `definitions_llm`, `executer_outil` |
| `services/ai/app/recherche/routes.py` | modifié | Logique de la route extraite dans `executer_recherche`, partagée avec l'outil `rechercher` |
| `services/ai/app/transport/routes.py` | modifié | Logique de la route extraite dans `executer_transport`, partagée avec l'outil `rechercher_transport` |
| `services/ai/tests/test_agent_outils.py` | créé | 16 tests : registre, erreurs, 5 outils branchés, 4 outils à brancher |
| `docs/plan.md`, `docs/ia/journal.md`, `docs/ia/README.md` | modifiés | Sous-tâche cochée, ligne de journal, index des rapports |

| Outil | Module appelé | État |
|---|---|---|
| `analyser_demande` | étape 4 — `nlu.extraction.comprendre` | branché |
| `rechercher` | étape 5 — `recherche.routes.executer_recherche` | branché |
| `rechercher_transport` | étape 5 — `transport.routes.executer_transport` | branché |
| `recommander` | étape 6 (recommandation) | à brancher |
| `construire_itineraire` | étape 7 (solveur, lot O2) | à brancher |
| `modifier_itineraire` | étapes 7 et 8 (lot A2) | à brancher |
| `justifier_choix` | étapes 6 et 7 (scores) | à brancher |
| `obtenir_meteo` | étape 1 — `meteo.obtenir_meteo` | branché |
| `proposer_reservation` | site client (lien) | branché |

## 3. Choix techniques

- **Logique des routes extraite, pas recopiée.** `executer_recherche` et `executer_transport` reprennent
  à l'identique le corps des routes de l'étape 5, qui les appellent désormais. Autre option : recopier
  ces quelques lignes dans les outils. Écartée : le guide demande d'appeler les modules « sans
  dupliquer leur logique », et une correction future de l'étape 5 profite ainsi aux deux.
- **Une enveloppe unique `ResultatOutil`** (`ok`, `indisponible`, `arguments_invalides`, `erreur`).
  Autre option : laisser remonter les exceptions à la boucle. Écartée : le LLM doit toujours recevoir
  une réponse lisible pour corriger son appel ; `executer_outil` ne lève jamais.
- **Arguments stricts (`extra="forbid"`, `additionalProperties: false`).** Un champ inventé par le LLM
  donne `arguments_invalides` avec le nom du champ, plutôt que d'être ignoré en silence.
- **État partagé entre outils (`ContexteOutils.etat`).** `analyser_demande` mémorise la demande ;
  `rechercher` et `rechercher_transport` la réutilisent quand le LLM ne fournit ni texte ni critères.
  Autre option : faire recopier au LLM tout le JSON de la demande à chaque appel. Écartée : plus de
  tokens et un risque d'erreur de recopie (prix ou dates modifiés). C'est aussi le point d'accroche de
  la mémoire du lot A2.
- **Réponses compactes pour le LLM.** `rechercher` ne renvoie que titre, ville, type, prix, lien et score
  fusionné, sans les scores partiels ni les coordonnées : moins de tokens par tour. Les scores
  détaillés resteront accessibles à `justifier_choix`.
- **Outils pas encore branchés cachés au LLM.** `definitions_llm()` ne propose que les 5 outils
  disponibles : le LLM ne peut pas choisir un outil qui répondrait « indisponible ». Ils restent dans
  le registre (contrat complet pour A2, A3, A4) et répondent `indisponible` avec le module attendu
  s'ils sont appelés directement.
- **`proposer_reservation` ne fait que renvoyer un lien** (`/activities/{id}`, `/stays`, `/flights`,
  `/car-rentals`, `/transfers`, les mêmes chemins que l'étape 5) avec le message « le voyageur réserve
  et paie lui-même » : l'agent ne réserve ni ne paie jamais.
- **Méthode NLU configurable (`methode_nlu`)** : `hybride` par défaut comme la route `/comprendre` ;
  `regles` pour les tests et une démo hors ligne.
- **Aucune dépendance à FastAPI dans les outils.** Le contexte reçoit `app.state` et une fabrique de
  sessions : les tests utilisent des doublures, la boucle (partie 2) passera les vrais objets.

## 4. Vérification

```powershell
cd services\ai; ..\..\.venv\Scripts\python -m pytest -q -p no:cacheprovider tests/test_agent_outils.py
16 passed in 8.13s

cd services\ai; ..\..\.venv\Scripts\python -m pytest -q -p no:cacheprovider
430 passed, 16 warnings in 66.38s
```

- 430 = 414 tests existants (référence de l'étape 5) + 16 nouveaux : l'extraction des deux routes ne
  change aucun comportement (tests de recherche et de transport verts, base `postgres-ai` démarrée).
- Un premier lancement avait révélé une faute dans la journalisation de la route transport (variable
  déplacée) : corrigée, puis `tests/test_transport.py` et `tests/test_recherche_routes.py` relancés
  (`27 passed`).
- Chargement du contrat :
  `9 outils ; 5 proposés au LLM : ['analyser_demande', 'rechercher', 'rechercher_transport', 'obtenir_meteo', 'proposer_reservation']`.

## 5. Métriques

Non applicable (contrat et branchement d'outils) ; les métriques de l'agent viendront avec les 4
scénarios (lot A4).

## 6. Limites, dette technique, risques

- **4 outils à brancher** : `recommander` dépend de l'étape 6, qui n'a pas encore de responsable ;
  `construire_itineraire` attend le solveur (O2) ; `modifier_itineraire` le lot A2 ; `justifier_choix`
  les composantes de score des étapes 6 et 7.
- `analyser_demande` en mode `hybride` peut prendre 15 à 25 s avec Ollama (constat de l'étape 4) :
  la boucle devra en tenir compte (budget de temps, préchauffage).
- Les critères explicites de transport passent en dictionnaires validés par les schémas de l'étape 5 :
  un format inattendu donne `arguments_invalides`, jamais une exception.
- Pas encore de boucle : ce contrat n'a pas été testé avec un vrai LLM (partie 2).

## 7. À vérifier par moi

1. Lire `services/ai/app/agent/outils.py` : les 9 outils, leurs descriptions et leurs arguments.
2. `cd services\ai; ..\..\.venv\Scripts\python -m pytest -q tests/test_agent_outils.py` → 16 passed.
3. Partager le contrat avec Ghayth (mémoire, A2) et Boutheina (scénarios, A4).

## 8. Étape suivante recommandée

Lot O2 : solveur CP-SAT et glouton de secours, sur la branche du contrat O1 de Boutheina
(`ia/etape-07-modeles-budget`). Puis A1 partie 2 : la boucle agentique, qui branchera
`construire_itineraire` sur le solveur.
