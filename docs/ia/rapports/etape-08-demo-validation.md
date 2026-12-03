# Étape 08 — Préparation de la validation : itinéraires réels avec CP-SAT et plan B de l'agent

> Date : 2026-12-02 · Branche : ia/demo-validation · Module(s) : 4, 5 (itinéraire, budget) et 6 (agent) · Responsable : Boutheina Rjab

## 1. Objectif

Préparer la validation de vendredi, après la fusion dans `main` du solveur O2 et de la boucle A1 d'Ons :

1. vérifier quel LLM est disponible sur le poste ;
2. rejouer les 3 appels réels de `POST /api/ai/itineraire` du rapport
   [etape-07-modules4-5-itineraire-budget.md](etape-07-modules4-5-itineraire-budget.md), maintenant avec
   `PlanificateurCPSAT`, et comparer avec la simulation ;
3. donner un plan B à la démo de l'agent : option `--boucle {auto,reelle,simulee}` de
   `services/ai/scripts/scenario_demo.py`, avec un test ;
4. jouer les scénarios avec la boucle disponible et garder la suite verte.

## 2. Réalisé

| Fichier | Créé / modifié | Rôle (une ligne) |
|---|---|---|
| `services/ai/scripts/scenario_demo.py` | modifié | Option `--boucle` ; `etat_llm` (mêmes tests que `/api/ai/health`) ; `choisir_boucle` ; `analyser_arguments` ; code de sortie 2 si `reelle` est impossible. |
| `services/ai/tests/test_scenario_demo.py` | créé | 16 tests sans service ni réseau (doublures de la couche LLM). |
| `docs/ia/resultats/agent_scenarios_20261202-2219_simulee_demo.md` | créé | Transcription de la boucle simulée (4/4 réussis). |
| `docs/ia/resultats/agent_scenarios_eval.csv` / `.md` | modifiés | Évaluation de cette dernière exécution. |

Aucun module de l'application (`app/`) n'est modifié.

## 3. Choix techniques

- **Le mode `auto` ne reprend pas tel quel le comportement du code fusionné.** Depuis la fusion d'A1,
  `main.py` crée toujours `app.state.boucle = BoucleLLM()`. Le script prenait donc toujours la boucle
  réelle. Or les données `demo` retirent `app.state.llm` (NLU par règles). Résultat mesuré avant la
  modification : **4 scénarios sur 4 en échec**, `RuntimeError: couche LLM absente (app.state.llm)` à
  chaque tour. `auto` applique maintenant la règle écrite dans la docstring du script : la boucle A1 si
  un LLM répond, sinon la boucle simulée, avec un message. Alternative : garder le comportement littéral.
  Écartée, car il échoue sans LLM et même avec un LLM en données `demo`.
- **Disponibilité du LLM = les tests de `/api/ai/health`**, selon `LLM_PROVIDER` : en mode `claude`, la
  clé ; en mode `ollama`, `ollama.est_joignable()` ; en mode `auto`, l'un ou l'autre. Alternative : faire
  un vrai appel de génération. Écartée : il peut coûter 180 s (`OLLAMA_TIMEOUT_S`) avant même le premier
  scénario.
- **`reelle` échoue avant le premier tour**, avec le code de sortie 2 et un message qui donne l'état
  (fournisseur, clé, Ollama), les commandes pour démarrer Ollama et la relance en `--boucle simulee`.
  Rien n'est écrit dans `docs/ia/resultats/`.
- **La boucle A1 reçoit le client LLM explicitement** (`BoucleLLM(client_llm=llm)`) quand celle du
  service n'en a pas : avec les données `demo`, la NLU reste par règles, mais la boucle peut quand même
  parler au LLM. Alternative : remettre `app.state.llm`. Écartée : la NLU appellerait le LLM et la démo
  ne serait plus déterministe.
- **Arguments dans une fonction (`analyser_arguments`)**, pour tester l'option sans démarrer le service
  ni la base.

## 4. Vérification

Environnement : Windows 11, `.venv` Python 3.11.9. Au début de la séance, seul `postgres-ai` tournait.
Démarrés : `docker compose up -d postgres`, puis `.\scripts\dev.ps1`.

**LLM disponible** :
```
GET http://127.0.0.1:8000/api/ai/health
{"service":"ai-service","status":"ok","base":"ok","pgvector":"0.8.7","llm":{"provider":"auto",
 "claude":{"modele":"claude-sonnet-5-5","cle_configuree":false},"ollama":{"modele":"qwen2.5:3b",
 "joignable":false,"keep_alive":"30m","prechauffage":{"statut":"injoignable"}}}}
```
**Aucun LLM** : pas de clé Anthropic, et ni conteneur ni image Ollama sur le poste. `GET /health` du
gateway : les 8 services sont `ok`.

**Itinéraires réels** (script dans le dossier temporaire de la séance, appels par le gateway, départ le
5 décembre 2026). Premier passage, juste après le démarrage :
```
=== couple 2200 DT : HTTP 503 en 20.02 s   (recommandation des activités indisponible)
=== famille 1500 DT : HTTP 503 en 22.78 s
=== famille 300 DT : HTTP 200 en 5.04 s
```
Deuxième passage (service chaud) :
```
=== couple 2200 DT : HTTP 200 en 2.33 s
planificateur=PlanificateurCPSAT temps_calcul=2309 ms assoupli=False leviers=[] sources={'activites': 'ok', 'transport': 'ok', 'hebergement': 'ok'}
hebergement=Dar Fresques d'Erriadh (150.0 DT/nuit, cap. 2)
budget : 812.00 / 0.00 / 296.91 / 450.00 / 300.00 / 340.00 / 0.00 = 2198.91 (plafond 2200)
=== famille 1500 DT : HTTP 200 en 1.54 s
planificateur=PlanificateurCPSAT temps_calcul=1531 ms assoupli=False ...
budget : 0.00 / 0.00 / 0.00 / 480.00 / 600.00 / 320.00 / 76.86 = 1476.86 (plafond 1500)
=== famille 300 DT : HTTP 200 en 1.41 s
planificateur=PlanificateurCPSAT temps_calcul=1399 ms assoupli=False ...
budget : 0.00 / 0.00 / 0.00 / 480.00 / 600.00 / 0.00 / 0.00 = 1080.00 (plafond 300)
  ! aucun des hébergements proposés ne laisse dans le budget au moins une activité par jour : le moins cher est retenu
  ! budget insuffisant même assoupli : 780,00 DT au-dessus du budget de 300,00 DT
```

**Scénario de démo avant la modification** (sortie dans le dossier temporaire) :
```
RuntimeError: couche LLM absente (app.state.llm)
  transport  ÉCHEC · 0.03 s / 0 outil(s) · 0.02 s / 0 outil(s) · 0.02 s / 0 outil(s)
exit=1
```
(les 4 scénarios en échec, même message).

**Nouveaux tests et suite complète** :
```powershell
cd services\ai; ..\..\.venv\Scripts\python -m pytest -q tests/test_scenario_demo.py
16 passed in 2.25s
cd services\ai; ..\..\.venv\Scripts\python -m pytest -q
703 passed, 22 warnings in 104.90s (0:01:44)
```
687 avant la séance + 16 nouveaux. Ruff : seulement l'ordre des imports (dont une alerte qui existait
déjà dans le script), corrigé avec `ruff --fix`.

**`--boucle reelle` sans LLM** :
```
ERREUR : --boucle reelle impossible : aucun LLM disponible (LLM_PROVIDER=auto, clé Claude absente,
Ollama qwen2.5:3b injoignable). Démarrez Ollama (docker compose --profile ollama up -d ollama, puis
docker compose exec ollama ollama pull qwen2.5:3b) ou renseignez ANTHROPIC_API_KEY dans
services/ai/.env ; sinon relancez avec --boucle simulee.
exit=2
```

**`--boucle simulee`** (données `demo`) :
```
Boucle : BoucleScenario (SIMULÉE) · données : demo · planificateur : PlanificateurSimule
  planifier  réussi · 0.36 s / 3 outil(s)
  modifier   réussi · 0.19 s / 3 outil(s) · 0.16 s / 1 outil(s)
  justifier  réussi · 0.22 s / 3 outil(s) · 0.08 s / 1 outil(s) · 0.05 s / 1 outil(s)
  transport  réussi · 0.15 s / 3 outil(s) · 0.14 s / 2 outil(s) · 0.13 s / 1 outil(s)
exit=0
```

**Essai `--boucle simulee --donnees reelles`** (sortie dans le dossier temporaire, non conservée) :
1 scénario réussi sur 4 (`transport`). Causes relevées dans la transcription :
- `planifier` et `modifier` : `construire_itineraire` → indisponible au bout de 20,1 et 21,0 s. L'encodeur
  e5 du processus du script n'était pas encore chargé (délai des sources de 20 s) ;
- `justifier` : `KeyError` dans le script de `BoucleScenario` (`_vol_aller`). Ses réponses sont écrites
  pour les données `demo`.

## 5. Métriques

**Itinéraires réels : simulation (01/12, rapport de l'étape 7) et CP-SAT (02/12)**. Catalog du poste,
départ le 5 décembre, temps mesuré côté client par le gateway, service chaud. Budget en 7 postes : vols /
transferts / voiture / hébergement / restaurants / activités / déplacements.

| Cas | Planificateur | Hébergement | Budget (7 postes) | Total (plafond) | Activités par jour | Temps |
|---|---|---|---|---|---|---|
| Tunis → Djerba, couple, voiture, 2 200 DT | simulation | Dar Fresques d'Erriadh (150) | 812 / 0 / 295,13 / 450 / 300 / 330 / 0 | 2 187,13 ✅ | 1 · 2 · 2 · 1 | 1,4 s |
| idem | **CP-SAT** | Dar Fresques d'Erriadh (150) | 812 / 0 / 296,91 / 450 / 300 / 340 / 0 | **2 198,91** ✅ | 1 · 2 · 2 · 1 | 2,33 s |
| Djerba, famille de 4, 1 500 DT | simulation | Dar El Menzel (240) | 0 / 0 / 0 / 480 / 600 / 320 / 42,39 | 1 442,39 ✅ (assoupli, 2 retirées) | 2 · 2 · 0 | 1,7 s |
| idem | **CP-SAT** | Dar El Menzel (240) | 0 / 0 / 0 / 480 / 600 / 320 / 76,86 | **1 476,86** ✅ (sans relaxation) | **1 · 1 · 2** | 1,54 s |
| Djerba, famille de 4, 300 DT | simulation | Dar El Menzel | 0 / 0 / 0 / 480 / 600 / 0 / 0 | 1 080 ❌ 780 de trop | 0 · 0 · 0 | 1,5 s |
| idem | **CP-SAT** | Dar El Menzel | 0 / 0 / 0 / 480 / 600 / 0 / 0 | 1 080 ❌ 780 de trop | 0 · 0 · 0 | 1,41 s |

Détail CP-SAT, couple à 2 200 DT : vols Tunisair Express UG101 le 5 déc. à 07:00 (432 DT) et UG104 le
8 déc. à 14:15 (380 DT) ; voiture Voyara Location, Aéroport Djerba-Zarzis (285 DT + carburant).
- 5 déc. : vol, prise de la voiture à 08:30, Musée du patrimoine de Guellala à 14:30 ;
- 6 déc. : Musée du patrimoine traditionnel de Djerba à 09:00, Parcours street art Djerbahood à 14:30 ;
- 7 déc. : Synagogue de la Ghriba et village d'Erriadh à 09:00, Visite guidée de Houmt Souk à 14:30 ;
- 8 déc. : Circuit des mosquées ibadites à 09:00, puis le vol retour à 14:15.

Détail CP-SAT, famille à 1 500 DT :
- 5 déc. : Marché hebdomadaire de Midoun à 09:00 ;
- 6 déc. : Djerbahood à 14:30 ;
- 7 déc. : Guellala à 09:00, Musée du patrimoine traditionnel à 14:30.

Lecture :
- mêmes hébergements, mêmes vols et même voiture : le choix de l'hébergement et du transport ne dépend
  pas du planificateur ;
- le CP-SAT respecte le budget par lui-même, sans relaxation (`leviers=[]`), et utilise mieux la marge
  (2 198,91 au lieu de 2 187,13 ; 1 476,86 au lieu de 1 442,39) ;
- la famille à 1 500 DT a maintenant **au moins une activité chaque jour**. La limite « la simulation
  remplit les jours dans l'ordre » (2 · 2 · 0) du rapport de l'étape 7 est levée ;
- le cas à 300 DT reste infaisable à cause des repas et de l'hébergement : seul l'avertissement chiffré
  est montrable ;
- les temps restent sous les 3 s du critère du guide, mais montent avec le solveur (2,3 s au lieu de
  1,4 s pour le cas avec transport).

**Agent, boucle simulée, données `demo`** : 4/4 réussis, de 0,05 à 0,36 s par tour (détail au §4).
Pas de mesure avec un vrai LLM : aucun n'est disponible.

## 6. Limites, dette technique, risques

- **Aucun LLM sur le poste** : la boucle A1 n'a toujours pas été jouée avec un vrai LLM, et le temps par
  scénario face à la limite de 170 s par tour (`AGENT_DELAI_TOUR_S`) n'est **pas mesuré**. Avec
  `qwen2.5:3b` sur un poste de 8 Go, un tour à plusieurs appels d'outils peut s'en approcher : à mesurer
  avant vendredi si Ollama est installé.
- **Démarrage à froid** : les 2 premiers itinéraires après le démarrage ont répondu 503 au bout de
  20 s. Avant la démo, faire un appel de préchauffage puis attendre une réponse 200.
- **Nuance d'affichage** : à 300 DT, `assoupli=False` (aucun levier, puisque le CP-SAT tient le budget
  seul) et l'avertissement dit « budget insuffisant même assoupli ». Les deux sont cohérents dans le code
  (`assoupli = bool(leviers)`), mais la formulation peut surprendre devant le jury.
- **`--donnees reelles` avec la boucle simulée ne marche pas** : le script de `BoucleScenario` est écrit
  pour les données `demo`. En démo, la boucle simulée ne se montre qu'avec `--donnees demo`, et dans ce
  cas le planificateur est `PlanificateurSimule` (celui des données `demo`, daté du 10/12/2026).
- **Écart avec le comportement fusionné** : `auto` bascule maintenant sur la boucle simulée sans LLM (§3).
  À signaler à Ons.

## 7. À vérifier par moi

1. `docker compose up -d postgres`, puis `.\scripts\dev.ps1` ; ouvrir `http://localhost:8000/health`
   (8 × `ok`) et `http://localhost:8000/api/ai/health` (lire `cle_configuree` et `joignable`).
2. Préchauffage : un premier `POST http://localhost:8000/api/ai/itineraire` (peut répondre 503), puis
   relancer jusqu'à une réponse 200.
3. Rejouer le cas du couple à 2 200 DT (corps : `tests/agent_donnees.py::demande_avion_voiture` avec
   `budget_montant=2200` et `date_debut=2026-12-05`). Attendus : `planificateur = "PlanificateurCPSAT"`,
   total 2 198,91 DT et 1 · 2 · 2 · 1 activités (si le catalog n'a pas changé).
4. `cd services\ai; ..\..\.venv\Scripts\python scripts\scenario_demo.py --boucle reelle`, sans LLM →
   message clair et code de sortie 2.
5. `cd services\ai; ..\..\.venv\Scripts\python scripts\scenario_demo.py --boucle simulee` → 4 × « réussi ».
6. `cd services\ai; ..\..\.venv\Scripts\python -m pytest -q` → `703 passed`.

## 8. Étape suivante recommandée

- Installer Ollama (`docker compose --profile ollama up -d ollama`, puis `ollama pull qwen2.5:3b`) ou
  ajouter une clé Claude, puis jouer `scenario_demo.py --boucle reelle` et mesurer le temps par tour
  face aux 170 s.
- Étape 9 : interface « Planifier mon voyage ».
- Étape 13 : `docs/ia/demo.md`, avec ce plan B.
