# Étape 08 — Lot A4 : les 4 scénarios de bout en bout de l'agent, script de démo et évaluation

> Date : 2026-12-01 · Branche : ia/etape-08-scenarios · Module(s) : 6 (agent) · Responsable : Boutheina Rjab

Rapport du lot A4 du plan d'équipe (`plan-optimisation-agent.pdf`, §7). Il s'appuie sur les lots A1
(contrat des outils), A2 ([rapport](etape-08-module6-agent-A2.md)), A3
([rapport](etape-08-module6-agent-A3.md)), O1 et O3 ([rapport](etape-07-modules4-5-itineraire-budget.md)).

> **Ce qui est simulé en attendant la boucle A1 d'Ons.** La boucle agentique réelle (`boucle.py`, Claude ou
> Ollama) n'est pas livrée. Les scénarios sont joués par une **boucle simulée déterministe**,
> `BoucleScenario` : un « LLM simulé » qui suit un script fixe, appelle les **vrais** outils et ne construit
> ses réponses qu'à partir de leurs résultats. Les résultats ci-dessous prouvent donc que la chaîne
> outils → mémoire → route SSE fonctionne. Ils ne mesurent **pas** un LLM : nombre d'appels choisis par le
> modèle, langue, invention. `scripts/scenario_demo.py` utilisera la boucle A1 sans aucun changement dès que
> `app.state.boucle` sera posée au démarrage. Le planificateur est aussi la simulation, en attendant le
> solveur O2.

## 1. Objectif

Prouver que le niveau 5 fonctionne de bout en bout sur les 4 scénarios du guide, et le mesurer :

1. **planifier** : « 3 jours à Djerba en famille » ;
2. **modifier** : « je préfère moins marcher » ;
3. **justifier** : « pourquoi cette activité ? » et « pourquoi ce vol ? » ;
4. **transport** : « ajoute le vol depuis Tunis et une voiture », puis « finalement des transferts ».

Pour chaque tour, trois vérifications s'ajoutent : l'agent ne réserve rien, il n'invente aucun prix,
horaire ou vol, et la boucle s'arrête en 8 itérations au plus. Critère du guide : les 4 scénarios passent
de bout en bout (Ollama, et Claude si une clé est présente), et chaque justification reprend des valeurs
réelles du score.

## 2. Réalisé

| Fichier | Créé / modifié | Rôle (une ligne) |
|---|---|---|
| `services/ai/app/agent/outils_itineraire.py` | créé | Implémentation de `construire_itineraire` : `construction.construire` (O3) + version enregistrée (A2) + changements (`differences`). |
| `services/ai/app/agent/outils.py` | modifié (1 définition) | `construire_itineraire` passe de « à brancher » à disponible ; contrat inchangé. **Commit séparé, à relire par Ons.** |
| `services/ai/scripts/scenarios_agent.py` | créé | Les 4 scénarios, `BoucleScenario` (boucle simulée), journal des appels d'outils, jeu des tours par la route SSE, contrôles. Importé par les tests et par le script de démo. |
| `services/ai/scripts/scenario_demo.py` | créé | Joue les 4 scénarios dans le même processus (`TestClient` avec lifespan) : boucle A1 si elle existe, sinon boucle simulée. Écrit la transcription et l'évaluation. |
| `services/ai/tests/test_agent_scenarios.py` | créé | 4 tests de scénarios par la route SSE + 5 tests des contrôles eux-mêmes. |
| `services/ai/tests/test_agent_outil_construire.py` | créé | 4 tests de l'outil `construire_itineraire`. |
| `services/ai/tests/test_agent_outils.py` | modifié | Registre A1 : `construire_itineraire` est proposé au LLM ; seul `recommander` reste à brancher. |
| `services/ai/tests/itineraire_donnees.py` | modifié | `SourceParDemande` : source simulée qui recalcule le transport pour la demande reçue (la durée change d'un tour à l'autre). |
| `docs/ia/resultats/agent_scenarios_20261201-2141_simulee_demo.md` | créé | Transcription réelle de l'exécution du script (boucle simulée, données de démo). |
| `docs/ia/resultats/agent_scenarios_eval.csv` / `.md` | créés | Tableau d'évaluation de cette exécution. |

Non modifiés : `simulation.py`, `flux.py`, `routes.py` (A3), `memoire.py`, `modifications.py`,
`justification.py` (A2), `construction.py` (O3). Ni `boucle.py` ni `prompt.py` n'ont été créés : c'est le lot
d'Ons.

## 3. Choix techniques

- **Brancher `construire_itineraire` (décision d'équipe).** L'outil était « à brancher ». Sans lui, aucune
  version n'est créée par l'agent : pas de scénario 1, pas d'ajout de vol au scénario 4. L'implémentation
  vit dans un module A4 et ne fait que relier `construction.construire` (O3) à la mémoire (A2). Dans
  `outils.py`, seule la définition change, dans un commit séparé à relire par Ons.
  - *Demande utilisée* : celle qu'`analyser_demande` a posée dans le tour, sinon celle de la dernière
    version (une reconstruction sans nouvelle analyse).
  - Alternatives écartées :
    - écrire la version 1 directement en base, comme les tests A3 : « planifier » ne serait plus testé
      par l'agent et l'ajout du vol deviendrait impossible ;
    - attendre Ons : deux scénarios sur quatre resteraient bloqués.

- **`BoucleScenario` plutôt que `BoucleSimulee` (décision d'équipe).** `BoucleSimulee` (A3) n'émet que des
  textes fixes. La réponse du scénario 3 ne pourrait pas être « construite à partir de `justifier_choix` »,
  et le contrôle de non-invention ne prouverait rien. `BoucleScenario` a la même interface
  (`flux.BoucleAgent.executer`, testé) et appelle les mêmes vrais outils. Ses textes peuvent être des
  fonctions des résultats d'outils déjà obtenus. Elle compte les itérations comme `BoucleSimulee`
  (1 + une par outil) et s'arrête à 8. Elle vit dans `scripts/scenarios_agent.py`, importable par les tests
  et par le script ; `simulation.py` n'est pas touché.

- **Reformulation de la demande au scénario 4.** Le contexte des outils (`ctx.etat`) est recréé à chaque
  tour par la route A3 : la demande du tour 1 n'existe plus au tour 2. Comme le ferait un LLM qui lit
  l'historique, la boucle simulée analyse la demande complète : « 3 jours à Djerba en famille, en avion
  depuis Tunis, avec une voiture ». La phrase « …avec le vol depuis Tunis et une voiture » a été écartée
  parce que les règles NLU n'y voient pas la voiture (vérifié).

- **Journal des outils sans toucher au code A1 ni à la boucle.** Pendant les scénarios, chaque entrée de
  `outils.OUTILS` est enveloppée pour enregistrer arguments, statut, données, message et durée. Cela marche
  avec toute boucle qui passe par `executer_outil`, la boucle A1 comprise. Alternative écartée : les
  événements SSE `outil`, qui ne transportent pas les résultats.

- **Contrôle de non-invention.** On extrait les montants, horaires, dates et numéros de vol cités dans la
  réponse finale de l'agent, et chacun doit figurer :
  - soit dans les **données ou messages renvoyés par les outils pendant ce tour** (horodatages ISO
    compris) ;
  - soit dans les messages du voyageur.

  Les arguments d'appel ne comptent pas : c'est le LLM qui les choisit. Le contrôle est testé dans les deux
  sens : une réponse qui cite 999,99 DT, le vol TU999 et 06:15 est refusée.

- **Aucune réservation.** Seuls les 9 outils du contrat peuvent être appelés, et `proposer_reservation`
  ne renvoie que `{type, identifiant, lien}`, avec un lien relatif vers une page du site. Le service ai n'a
  aucun client vers booking ni payment.

- **Scénarios indépendants.** Chaque scénario rejoue ses tours préalables dans sa propre conversation : le
  scénario 2 replanifie avant « moins marcher », le scénario 3 planifie un voyage en avion pour pouvoir
  justifier un vol. Un échec reste ainsi isolé. Alternative écartée : une seule conversation enchaînée, où
  un échec précoce masquerait tous les suivants.

- **Script de démo dans le même processus.** Le serveur lancé par `dev.ps1` a `boucle = None` et sa boucle
  ne peut pas être remplacée à distance. Le script démarre donc le service avec `TestClient` (lifespan
  réel) et passe par la vraie route SSE. Option `--donnees demo` (sources simulées, hors ligne) ou
  `reelles` (sources du service). La limite de 6 messages par minute est relevée pour la démo seulement.

## 4. Vérification

Environnement : Windows 11, `.venv` Python 3.11.9, `postgres-ai` démarré.

```powershell
cd services\ai; ..\..\.venv\Scripts\python -m pytest -q tests/test_agent_scenarios.py
```
```
9 passed in 15.58s
```

```powershell
cd services\ai; ..\..\.venv\Scripts\python -m pytest -q
```
```
663 passed, 22 warnings in 79.80s (0:01:19)
```
Référence avant le lot : 650 passed. Ajouts : 4 tests de l'outil et 9 de scénarios. `test_agent_outils.py`
a été mis à jour : il vérifiait que `construire_itineraire` était indisponible.

```powershell
cd services\ai; ..\..\.venv\Scripts\python scripts\scenario_demo.py
```
```
Boucle : BoucleScenario (SIMULÉE) · données : demo · planificateur : PlanificateurSimule
  planifier  réussi · 0.39 s / 3 outil(s)
  modifier   réussi · 0.13 s / 3 outil(s) · 0.12 s / 1 outil(s)
  justifier  réussi · 0.16 s / 3 outil(s) · 0.05 s / 1 outil(s) · 0.04 s / 1 outil(s)
  transport  réussi · 0.13 s / 3 outil(s) · 0.14 s / 2 outil(s) · 0.12 s / 1 outil(s)
Transcription : …\docs\ia\resultats\agent_scenarios_20261201-2141_simulee_demo.md
Évaluation    : …\docs\ia\resultats\agent_scenarios_eval.md
```

Ce que les tests vérifient, en plus des contrôles communs :
- **scénario 1** : ordre exact des événements (`conversation`, outils, `itineraire_mis_a_jour` juste après
  `construire_itineraire`, `fin`), version 1 relue par `GET /agent/conversations/{id}`, total et hébergement
  repris dans la réponse ;
- **scénario 2** : version 2 de type `modification`, version 1 toujours consultable, `niveau_marche_max`
  abaissé, activités retirées citées au voyageur ;
- **scénario 3** : chaque phrase de `justifier_choix` reprise, et le vol justifié est bien le vol aller de
  l'itinéraire ;
- **scénario 4** : version 2 avec vols et voiture, budget recalculé ; version 3 sans voiture, avec
  transferts, location à 0 et transferts > 0 ; total avant → après cité.

Ruff sur les fichiers du lot : `All checks passed!`. Les alertes ruff qui restent dans `outils.py`
existaient avant ce lot.

## 5. Métriques

Jeu de données :
- sources simulées : `tests/agent_donnees.py`, 8 activités de Djerba avec les composantes réelles de
  l'étape 6, 3 + 3 vols Tunis ↔ Djerba, 2 voitures, 2 transferts ; et `itineraire_donnees.py`, 3 hébergements
  du seed de Djerba ;
- planificateur simulé daté du 10/12/2026 ;
- NLU par règles, base `voyara_ai` réelle.

Boucle **simulée**, exécution du 01/12/2026 à 21:41 :

| Scénario | Réussi | Tours | Outils appelés (par tour) | Versions créées | Itérations max | Temps (s) | Aucune réservation | Réponses sans valeur inventée |
|---|---|---|---|---|---|---|---|---|
| planifier | oui | 1 | 3 (3) | 1 | 4 | 0.39 | oui | 1/1 |
| modifier | oui | 2 | 4 (3/1) | 2 | 4 | 0.25 | oui | 2/2 |
| justifier | oui | 3 | 5 (3/1/1) | 1 | 4 | 0.26 | oui | 3/3 |
| transport | oui | 3 | 6 (3/2/1) | 3 | 4 | 0.39 | oui | 3/3 |

Extraits de la transcription :
- **moins marcher** : « Retiré : Excursion à pied dans la médina d'Houmt Souk. Ajouté : Plongée en apnée à
  Sidi Mahrez. Budget total : 728.52 DT → 827.18 DT. »
- **pourquoi ce vol** : « Le moins cher : 75 DT par personne (150 DT au total). Vol direct, 1 h 00. Départ
  11:15, arrivée 12:15. Score de recommandation 1 ; critères les plus forts : prix 1, durée 1, escales 1.
  Option classée n° 1 sur 3 comparées. »
- **finalement des transferts** : « transfert_arrivee : aucun → berline. transfert_depart : aucun → berline.
  voiture : Djerba Cars → aucun. Budget total : 1134.38 DT → 828.64 DT. »

**Lecture.** Les temps (0,05 à 0,4 s par tour) ne comptent aucun appel LLM. Avec Ollama (> 25 s par appel
à l'étape 4), un tour durera plusieurs dizaines de secondes. Avec la boucle simulée, « 100 % sans valeur
inventée » est attendu par construction : l'indicateur ne prendra son sens qu'avec la boucle A1, sur le
même contrôle et les mêmes scénarios.

## 6. Limites, dette technique, risques

- **Pas de LLM dans ces résultats** : le critère du guide (« Ollama, et Claude si une clé est présente »)
  n'est pas encore atteint. Il le sera quand la boucle A1 d'Ons sera posée sur `app.state.boucle` : le
  script et les contrôles n'auront pas à changer. Il faudra alors relancer
  `scripts/scenario_demo.py --donnees reelles`.
- **Les tests restent sur le LLM simulé**, comme le prévoit le guide (« LLM simulé déterministe »). Ils ne
  testeront pas la boucle A1 ; ses propres tests relèvent du lot A1.
- **Le script de démo écrit dans la vraie base `voyara_ai`** : 4 conversations par exécution. C'est sans
  conséquence en dev, à purger avec le RGPD des conversations (étape 12).
- **`--donnees reelles` n'a pas été lancé** dans ce lot : il demande catalog et l'index de l'étape 5, et
  charge e5 au démarrage (environ 1 min).
- **Famille sans nombre de voyageurs** : « 3 jours à Djerba en famille » ne donne pas d'effectif, donc O1
  suppose 2 adultes, avec un avertissement. L'hébergement de capacité 2 (Studio du Souk) est alors jugé
  compatible. La vraie boucle devra poser la question de clarification renvoyée par `analyser_demande`
  (« voyageurs » manquant).
- **Contexte des outils recréé à chaque tour** : la boucle A1 devra, comme la boucle simulée, reformuler la
  demande complète avant de reconstruire. À défaut, `construire_itineraire` reprend la demande de la
  dernière version, sans l'ajout du voyageur. À signaler à Ons (prompt système).
- **Le contrôle de non-invention ne vérifie que la réponse finale du tour**, pas les textes intermédiaires
  ni les noms propres. Un nom d'activité inventé ne serait pas détecté.
- **Activité retirée au passage aux transferts** (scénario 4, tour 3) : le transfert retour occupe la
  matinée du dernier jour, et la simulation saute ce créneau. C'est attendu avec la simulation ; le solveur
  O2 décidera.

## 7. À vérifier par moi

1. `docker compose up -d postgres-ai`, puis
   `cd services\ai; ..\..\.venv\Scripts\python -m pytest -q tests/test_agent_scenarios.py tests/test_agent_outil_construire.py`
   → `13 passed`.
2. `cd services\ai; ..\..\.venv\Scripts\python -m pytest -q` → `663 passed`.
3. `cd services\ai; ..\..\.venv\Scripts\python scripts\scenario_demo.py`, puis lire la transcription
   produite dans `docs\ia\resultats\` : le bandeau « Boucle simulée » doit être en tête, et les
   4 scénarios « réussi ».
4. Faire relire à Ons le commit « brancher l'outil construire_itineraire » (fichier `outils.py`) et lui
   signaler la reformulation de la demande entre deux tours (prompt système).
5. Quand la boucle A1 est livrée : poser `app.state.boucle` dans `main.py`, puis relancer
   `scripts\scenario_demo.py --donnees reelles` avec Ollama préchauffé. Le script doit annoncer
   « boucle A1 ».

## 8. Étape suivante recommandée

- **Lot A1, partie 2 (Ons)** : boucle agentique et prompt système, puis relancer le script de démo avec
  la vraie boucle (Ollama, et Claude si une clé est présente) pour atteindre le critère du guide.
- **Lot O2 (Ons)** : solveur CP-SAT, qui remplacera le planificateur simulé utilisé ici.
- **Étape 9** : interface « Planifier mon voyage » branchée sur `POST /api/ai/agent/messages`.
