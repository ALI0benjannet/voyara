# Étape 08 — Lot A2 : mémoire, modifications incrémentales et justifications (rapport partiel)

> Date : 2026-12-01 · Branche : ia/etape-08-memoire-modifs · Module(s) : 6 (agent) · Responsable : Ghayth Mahmoud

Rapport partiel de l'étape 8 : il couvre le lot A2 du plan d'équipe (`plan-optimisation-agent.pdf`).
La boucle agentique (A1 partie 2, Ons), le streaming (A3, Ghayth) et les scénarios (A4, Boutheina)
restent à faire. Le rapport final de l'étape sera `etape-08-module6-agent.md`.

## 1. Objectif

Rendre la conversation persistante et les modifications incrémentales, et expliquer chaque choix
avec les vraies valeurs du score. Critères d'acceptation du lot :
- chaque modification crée une nouvelle version, l'ancienne reste consultable ;
- la liste des changements correspond exactement à la différence entre les deux versions ;
- chaque justification reprend des valeurs réelles du score (critère du guide) ;
- les tests existants du service ai restent verts.

Prérequis : les contrats O1 (Boutheina, `ia/etape-07-modeles-budget`) et A1 (Ons,
`ia/etape-08-outils-boucle`) n'étaient pas encore sur `main`. Sur décision de l'utilisateur, les deux
branches ont été **fusionnées dans la branche A2** (commits `28e3017` et `f3d20e4`). Seuls
`docs/ia/journal.md` et `docs/ia/README.md` étaient en conflit : des lignes ajoutées en fin de fichier,
toutes conservées. Le solveur O2 n'existe pas encore : un planificateur simulé le remplace derrière une
interface.

## 2. Réalisé

| Fichier | Créé / modifié | Rôle (une ligne) |
|---|---|---|
| `services/ai/app/models.py` | modifié | Tables `conversations` (UUID), `messages`, `itineraires_versions` |
| `services/ai/app/agent/memoire.py` | créé | Créer/reprendre une conversation, messages, historique, versions (numéro sous verrou, version de base périmée refusée) |
| `services/ai/app/agent/planification.py` | créé | `ContextePlanification`, interfaces `Planificateur` et `SourceCandidats`, adaptateur réel des étapes 5 et 6 |
| `services/ai/app/agent/simulation.py` | créé | `PlanificateurSimule` (en attendant O2) et `SourceCandidatsSimulee` |
| `services/ai/app/agent/differences.py` | créé | Différence exacte entre deux versions : étapes, transport, 7 postes + total, demande |
| `services/ai/app/agent/modifications.py` | créé | Consignes par règles (fr/en/ar/darija), 3 modifications, enregistrement de la version suivante |
| `services/ai/app/agent/justification.py` | créé | Justification à partir des composantes enregistrées, phrases fr/en/ar sans nombre inventé |
| `services/ai/app/agent/outils_memoire.py` | créé | Exécution des outils `modifier_itineraire` et `justifier_choix` |
| `services/ai/app/agent/outils.py` (Ons) | modifié | Ces 2 outils branchés dans le registre (le reste est inchangé) |
| `services/ai/app/main.py` | modifié | `app.state.source_candidats` (étapes 5-6) et `app.state.planificateur` (simulé) |
| `services/ai/app/config.py` | modifié | `AGENT_PAS_MARCHE`, `AGENT_HISTORIQUE_MAX`, `AGENT_CANDIDATS_REMPLACEMENT`, `AGENT_SIMULATION_MARGE_VOL_MIN` |
| `services/ai/tests/agent_donnees.py` | créé | Données de test Djerba (scénarios 1 et 4), composantes calculées par les vraies fonctions de l'étape 6 |
| `services/ai/tests/test_agent_memoire.py` | créé | 7 tests de la mémoire |
| `services/ai/tests/test_agent_modifications.py` | créé | 30 tests : consignes, différences, 3 modifications, enchaînement, concurrence, outil, source réelle |
| `services/ai/tests/test_agent_justification.py` | créé | 5 tests : valeurs réelles du score, aucun nombre inventé |
| `services/ai/tests/test_agent_outils.py` (Ons) | modifié | 2 outils de plus proposés au LLM |
| `docs/mcd.md` | modifié | 3 tables dans le diagramme de `voyara_ai` et leur description |
| `docs/plan.md`, `docs/ia/journal.md`, `docs/ia/README.md` | modifiés | Sous-tâche cochée, ligne de journal, index des rapports |

## 3. Choix techniques

- **Identifiant de conversation en UUID.** Autre option : un entier auto-incrémenté, comme les autres
  tables. Écartée : A3 exposera `GET /api/ai/agent/conversations/{id}` avec une authentification
  facultative, et un entier se devine en comptant. Une conversation liée à un compte n'est rendue qu'à
  ce compte ; pour un autre appelant, elle est traitée comme absente.
- **Tables créées par `create_all`**, comme toutes celles de `voyara_ai` (`AUTO_CREATE_TABLES`). Autre
  option : une migration Alembic. Écartée : le service ai n'utilise pas Alembic (plan.md : « Alembic
  généralisé » est reporté) ; ces tables sont nouvelles, aucune donnée à migrer.
- **Le contrat `Itineraire` reste inchangé ; une colonne `contexte` à côté.** Replanifier et justifier
  demandent plus que l'itinéraire : les candidats avec leurs composantes de score, le Top-3 de chaque
  transport, les choix imposés et les activités écartées. Autre option : ajouter ces champs à
  `Itineraire`. Écartée : c'est le contrat de Boutheina, partagé avec O2 et O3.
- **Numéro de version calculé sous verrou, et refus d'une base périmée.** `enregistrer_version`
  verrouille la conversation (`SELECT … FOR UPDATE`) et, avec `base_numero`, lève `VersionPerimee` si
  une autre version a été écrite pendant le calcul. La modification recommence alors depuis la nouvelle
  dernière version (2 tentatives). Sans cela, deux onglets pourraient produire une version qui ne part
  pas de la dernière.
- **Consignes reconnues par des règles, sans LLM.** Le LLM de la boucle (A1) choisit l'outil et lui passe
  la phrase du voyageur ; `modifications.py` la classe par expressions régulières (fr, en, ar, darija
  courante). Autre option : demander au LLM le type de modification. Écartée : non déterministe, lent
  avec Ollama (> 25 s), et il n'y a que 3 consignes. Une consigne non reconnue donne
  `arguments_invalides` : le LLM peut reformuler ou répondre au voyageur.
- **Solveur et candidats derrière deux interfaces injectables** (`Planificateur`, `SourceCandidats`).
  Le solveur O2 remplacera `PlanificateurSimule` sans changer `memoire.py`, `modifications.py` ni
  `justification.py`. La source réelle (`SourceCandidatsReelle`) existe déjà : les étapes 5 et 6 sont sur
  `main` (`Recommandeur.recommander`, `executer_transport` + `classer_transport`). Elle est branchée dans
  `main.py` et testée avec des doublures.
- **Contrat proposé à O2 (à valider avec Ons).** Le planificateur reçoit `(DemandeVoyage,
  ContextePlanification)` et renvoie un `Itineraire`. Il respecte `niveau_marche_max`, les besoins de
  transport, `contexte.exclus` et `contexte.choix_imposes`. Il place chaque offre retenue dans
  `Itineraire.transport` sous sa clé (`vol_aller`, `voiture`…).
- **Planificateur simulé volontairement naïf.** Il place les candidats par score décroissant, un par
  demi-journée, dans la fenêtre atterrissage + marge / décollage − marge (marge configurable). Les
  repas sont au forfait. Le budget est calculé par `calculer_budget` (O1), jamais recalculé ici. Chaque
  itinéraire simulé porte l'avertissement « planificateur simulé (solveur O2 pas encore branché) ».
- **« Moins marcher ».** Le maximum baisse de `AGENT_PAS_MARCHE` (1). Sans maximum dans la demande, on
  part du niveau le plus élevé des activités planifiées. Les candidats sont redemandés à la
  recommandation pour la demande modifiée, donc leur composante « marche » est recalculée. Les
  activités au-dessus du nouveau maximum sont mises dans `exclus`. Une activité sans niveau renseigné
  est conservée et signalée, car les tags ne sont pas validés (0/117). Au minimum (1/3), aucune version
  n'est créée et un message explique pourquoi.
- **« Pas de voiture ».** La voiture passe à `non` et les transferts à `oui`. Les transferts sont
  cherchés s'ils manquent au contexte (Top-3 de l'étape 6). Le budget recalculé par O1 passe de la
  voiture + carburant aux transferts + taxi.
- **« Un vol plus tôt ».** On retient l'option du Top-3 qui part le plus près avant le vol actuel,
  imposée au planificateur (`choix_imposes`). Si aucune option n'est plus tôt, aucune version n'est créée.
- **Différence exacte, sans heuristique cachée.** Une étape est identifiée par
  `(type, source, source_id)`. Les repas au forfait n'ont pas d'identifiant : ils sont appariés dans
  l'ordre chronologique. Une étape à la même place mais avec un coût, une durée ou une distance
  différents est « modifiée » ; à une autre place, elle est « déplacée » ; le surplus est « ajouté » ou
  « retiré ». Le budget est comparé poste par poste avec le total, le transport offre par offre, et la
  demande champ par champ.
- **Justification sans nombre inventé.** Elle reprend telles quelles les composantes et les raisons de
  l'étape 6 enregistrées avec la version, puis ajoute des phrases construites avec les faits du planning
  et du budget. Les nombres sont formatés par `raisons.nombre` (le même formateur que l'étape 6).
  `Justification.faits()` expose toutes les valeurs utilisées : un test vérifie que chaque nombre de
  chaque phrase en fait partie.
- **Outils dans un module à part (`outils_memoire.py`).** Dans `outils.py` d'Ons, seules les 2 entrées
  du registre changent, avec un import différé comme pour les autres outils (pas d'import circulaire).
  Une modification impossible (déjà au minimum, aucun vol plus tôt) répond `statut = ok,
  modifie = false` et un motif. C'est une réponse normale à transmettre au voyageur, pas une erreur.

## 4. Vérification

Environnement de ce poste, avant les tests : `postgres-ai` n'avait jamais été démarré (volume
`voyara_pgdata_ai` créé, donc une base neuve, ce qui suffit pour les tests). `services/ai/.env` n'existait
pas : il a été créé à partir de `.env.example` et des secrets du `.env` racine, et il n'est pas versionné.
Le `.venv` n'avait pas les dépendances lourdes (`numpy`, `torch`, `scikit-learn`, `anthropic`…) :
`pip install -r requirements-dev.txt` a été lancé.

Tests du lot (base `voyara_ai` réelle, transaction annulée, sans LLM ni réseau) :

```
PS> cd services\ai; ..\..\.venv\Scripts\python -m pytest -q -p no:cacheprovider tests/test_agent_memoire.py tests/test_agent_modifications.py tests/test_agent_justification.py
42 passed in 2.68s
```

Contrats fusionnés (outils d'Ons, avec le test du registre mis à jour pour 7 outils proposés au LLM ;
itinéraire de Boutheina inchangé) :

```
PS> cd services\ai; ..\..\.venv\Scripts\python -m pytest -q -p no:cacheprovider tests/test_agent_outils.py tests/test_itineraire_modeles.py tests/test_itineraire_budget.py tests/test_itineraire_relaxation.py
72 passed in 1.16s
```

Suite complète du service ai :

```
PS> cd services\ai; ..\..\.venv\Scripts\python -m pytest -q -p no:cacheprovider
599 passed, 20 warnings in 15.21s
```

599 = 485 (référence de `main`, rapport MMR) + 56 (O1) + 16 (A1) + 42 (A2) : aucun test existant
cassé. Les 20 avertissements sont des `StarletteDeprecationWarning` (`HTTP_422_UNPROCESSABLE_ENTITY`),
présents avant ce lot.

Contrôles complémentaires :
- **Les tests détectent bien une erreur.** On a supprimé à la main l'appariement des étapes déplacées
  dans `differences.py`, puis relancé : `3 failed, 26 passed`. Le fichier a ensuite été restauré :
  `29 passed`.
- **Le test « aucun nombre inventé » a trouvé un vrai défaut** au premier lancement :
  `« Option classée n° 1 sur 3 comparées. » cite 3.0, absent des faits`. Le nombre d'options était
  écrit dans la phrase sans figurer dans `faits()`. Corrigé (`nb_options`), puis relancé : vert.
- `ruff check` sur les fichiers créés : `All checks passed!`. Les 4 remarques restantes dans
  `main.py`, `models.py`, `outils.py` et `test_agent_outils.py` existaient avant ce lot.
- Table créée dans `postgres-ai` (`\d itineraires_versions`) : colonne `conversation_id uuid`,
  contrainte `UNIQUE (conversation_id, numero_version)`, clé étrangère vers `conversations(id)` avec
  `ON DELETE CASCADE`.

Exemple de sortie réelle du planificateur simulé, scénario 4 (Tunis → Djerba, 4 jours, couple,
voiture) : vol BJ214 à 11:15, location de voiture à 12:45, première activité à 14:30, ce qui respecte
l'atterrissage à 12:15 + 90 min. Le dernier jour, l'activité commence à 09:00 et aucun repas n'est
prévu à midi (vol retour à 14:00 − 90 min). Budget :
`vols=300.0 location_voiture=327.71 restaurants=250.0 activites=200.0 total=1077.71`.

## 5. Métriques

Non applicable : le lot ne contient pas de modèle appris ni de jeu de données mesuré. Les indicateurs
de l'agent (appels d'outils par tour, durée, taux de réponses sans valeur inventée) sont prévus au lot A4.

## 6. Limites, dette technique, risques

- **Planificateur simulé** tant que le solveur O2 n'est pas livré : il n'optimise ni les distances ni
  le budget (il avertit si le budget est dépassé, sans assouplir). Les tests portent sur le
  comportement d'A2 (versions, différences, justifications), qui ne dépend pas de la qualité du
  planning.
- **Interface `Planificateur` à valider avec Ons** (§3) : si O2 choisit une autre signature, il faudra
  un petit adaptateur, sans toucher à `modifications.py`.
- **Construction de la version 1** : `memoire.enregistrer_version(..., origine="construction")` est
  prêt, mais c'est l'outil `construire_itineraire` (O2 + A1) qui doit l'appeler et mettre
  `conversation_id` dans `ContexteOutils.etat`. En attendant, `modifier_itineraire` répond « aucun
  itinéraire à modifier ».
- **Consignes par règles** : une formulation inattendue (« je suis fatigué de marcher ») n'est pas
  reconnue. Le LLM reçoit alors `arguments_invalides` avec les 3 consignes possibles.
- **Niveaux de marche non validés** (0/117 tags validés, étape 2) : « moins marcher » dépend de ces tags.
- **Distances simulées à vol d'oiseau** dans le planificateur simulé ; le solveur O2 décidera.
- **Le contexte d'une version peut être volumineux** (≈ 10 candidats avec leurs composantes + Top-3
  transport) : c'est acceptable pour quelques versions par conversation, mais à surveiller (étape 12 :
  purge RGPD des conversations).

## 7. À vérifier par moi

1. `docker compose up -d postgres-ai` (à la racine), puis
   `cd services\ai; ..\..\.venv\Scripts\python -m pytest -q tests/test_agent_memoire.py tests/test_agent_modifications.py tests/test_agent_justification.py tests/test_agent_outils.py`.
2. `cd services\ai; ..\..\.venv\Scripts\python -m pytest -q` : toute la suite doit être verte.
3. Lire la section « Contrat proposé à O2 » (§3) avec Ons et valider l'interface `Planificateur`.
4. Lire les phrases d'une justification, par exemple
   `test_pourquoi_guellala_valeurs_reelles_du_score`, et vérifier qu'elles sont compréhensibles en fr,
   en et ar.
5. Vérifier dans `psql` (port 5435) que les tables `conversations`, `messages` et
   `itineraires_versions` sont créées au démarrage du service.

## 8. Étape suivante recommandée

- **A3 (Ghayth)** : `POST /api/ai/agent/messages` en SSE et `GET /api/ai/agent/conversations/{id}`.
  Ils s'appuient sur `memoire.reprendre_ou_creer`, `historique`, `derniere_version` et
  `lister_versions`. L'événement `itineraire_mis_a_jour` est émis quand `ctx.etat["version"]` change.
- **O2 (Ons)** : brancher le solveur sur l'interface `Planificateur`, puis `construire_itineraire` qui
  enregistre la version 1.
- **A4 (Boutheina)** : les scénarios « modifier », « justifier » et « transport » peuvent réutiliser
  `tests/agent_donnees.py`.
