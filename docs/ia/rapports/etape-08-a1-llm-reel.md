# Étape 8 — Lot A1 : correctifs après le premier essai avec un vrai LLM

> Date : 2026-12-03 · Branche : ia/etape-08-agent-llm-reel (créée depuis ia/etape-09-dialogue-guide, PR #17) ·
> Module 6 (agent) · Responsable : Ons · Essai réel : Ali (Ollama sur son poste)

## 1. Objectif

Ali a joué les 4 scénarios de l'agent avec la boucle A1 et un vrai LLM (`scripts/essai_agent_reel.py`,
données réelles) ; transcriptions dans `resultats_agent/` (non versionné). Objectif : corriger ce que l'essai a
révélé, côté agent et côté évaluation.

## 2. Réalisé

| Fichier | Créé / modifié | Rôle (une ligne) |
|---|---|---|
| `services/ai/app/agent/boucle.py` | modifié | Appels écrits en texte exécutés pour de vrai ; chaînage `analyser_demande` → `construire_itineraire` avec valeurs par défaut annoncées |
| `services/ai/scripts/scenarios_agent.py` | modifié | Attendu par tour (`un_des`, `version`) inclus dans « réussi » ; `attendus_manquants` dans les contrôles |
| `services/ai/scripts/scenario_demo.py` | modifié | `_sources_demo` garde le LLM avec la boucle A1 réelle ; la transcription affiche ce qui manque |
| `services/ai/tests/test_agent_boucle.py` | modifié | Déroulement mis à jour (chaînage) + 9 tests des correctifs |

## 3. Choix techniques

**Lecture des transcriptions (constat, plus sévère que l'annonce)** — avec `qwen2.5:3b`, aucun scénario n'est
réellement réussi : **0 version d'itinéraire créée** dans les 4. Après `analyser_demande`, le modèle demande le
budget ou la date au lieu de construire ; « justifier » est marqué réussi alors que le modèle a **écrit**
`J'appelle : rechercher({...})` dans sa réponse sans appeler l'outil ; « transport » n'appelle que
`analyser_demande` ; « planifier » s'arrête sur le délai de 170 s (analyse 25 s puis un appel LLM trop long).
Avec `qwen2.5:1.5b`, 0 outil appelé : les « réussis » sont des faux positifs (constat d'Ali).

- **Chaînage déterministe dans la boucle** · alternatives : renforcer le prompt (déjà explicite, non suivi par
  un modèle de 3 milliards de paramètres), changer de modèle (pas de clé Claude, poste de 8 Go) · retenu :
  dès qu'`analyser_demande` connaît la destination et qu'aucun itinéraire n'existe (tour ou conversation), la
  boucle appelle elle-même `construire_itineraire` ; durée, voyageurs et budget manquants reçoivent les valeurs
  par défaut du dialogue guidé (3 jours, 2 adultes, budget libre) et une note demande au modèle de les
  annoncer. Un appel LLM de moins par tour (moins de risque de dépasser 170 s) et une version garantie.
  Principe du projet : « le LLM comprend et explique ; le planning vient du solveur ». Pas de chaînage si un
  vol est voulu sans ville de départ ni date (le modèle pose la question).
- **Appels écrits en texte exécutés** · alternative : retirer le rejeu « J'appelle : … » de l'historique ·
  écartée : la couche LLM ne transporte que du texte, le rejeu est nécessaire. Seuls un nom d'outil connu suivi
  d'un objet JSON complet et d'une parenthèse fermante sont exécutés ; une phrase ordinaire (« je vais
  rechercher… ») ne l'est jamais ; la ligne est retirée du texte montré au voyageur.
- **Critère « réussi » par scénario** (retour d'Ali) : chaque tour déclare un attendu — planifier :
  `construire_itineraire` et une version ; modifier : `modifier_itineraire` et une version ; justifier :
  `justifier_choix` ; transport : une version (construite ou modifiée), puis `modifier_itineraire` et une
  version. Une réponse vide ou une simple question ne passe plus.
- **`_sources_demo`** ne vide plus `app.state.llm` quand la boucle A1 réelle est utilisée (bogue relevé par Ali :
  `--donnees demo` cassait la vraie boucle).

## 4. Vérification

```powershell
cd services\ai; ..\..\.venv\Scripts\python -m pytest -q tests/test_agent_boucle.py tests/test_agent_scenarios.py
```
```
28 passed in 40.97s
```
Boucle simulée avec les nouveaux critères (résultats écrits hors du dépôt) :
```
planifier  réussi · 3 outil(s) · 1 version
modifier   réussi · 3 / 1 outil(s) · 2 versions
justifier  réussi · 3 / 1 / 1 outil(s)
transport  réussi · 3 / 2 / 1 outil(s) · 3 versions
```
Les critères ne rejettent donc que de vrais échecs : appliqués aux transcriptions d'Ali, les 4 scénarios du
1.5b (0 outil) et du 3b (0 version) sont « non ».

Suite complète du service ai :
```
FAILED tests/test_reco_moteur.py::test_recommandeur_meteo_lue_dans_le_cache
1 failed, 757 passed, 1 skipped, 23 warnings in 338.03s
```
Cet échec existe **sans les correctifs** (vérifié avec `git stash`) : le test insère la météo de Djerba du jour
dans la vraie base `voyara_ai`, qui contient déjà cette ligne (`uq_meteo_ville_date`). Problème d'environnement
préexistant, même cause que les tests de catalog sur la base de développement (base de test séparée à prévoir).

## 5. Métriques

- Essai d'Ali (avant correctifs, critère d'origine) : 3b « 2/4 », 1.5b « 3/4 » ; **réellement 0/4 pour les deux**.
- Après correctifs : non mesuré avec un vrai LLM (aucun sur le poste d'Ons) ; à rejouer par Ali.
- Tests : 9 nouveaux (appels écrits : 6 cas ; chaînage : 3 cas) ; agent 28 passed.

## 6. Limites, dette technique, risques

- **Correctifs non encore validés avec le vrai LLM** : Ali doit rejouer `essai_agent_reel.py --provider ollama
  --donnees reelles` sur cette branche.
- La lenteur reste : 10 à 60 s par appel avec le 3b sur CPU ; le chaînage retire un appel mais un tour peut
  encore approcher 170 s. Pistes : `OLLAMA_NUM_CTX` plus petit, résultats d'outils plus courts, Claude.
- Le 3b peut encore appeler `analyser_demande` au lieu de `modifier_itineraire` pour « ajoute le vol… »
  (le scénario transport accepte une reconstruction ou une modification).
- Branche créée depuis `ia/etape-09-dialogue-guide` (le prompt y a changé) : fusionner la PR #17 d'abord.

## 7. À vérifier par moi

1. `cd services\ai; ..\..\.venv\Scripts\python -m pytest -q tests/test_agent_boucle.py` → tous verts.
2. Demander à Ali : `git fetch; git checkout ia/etape-08-agent-llm-reel`, puis
   `cd services\ai; ..\..\.venv\Scripts\python scripts\essai_agent_reel.py --provider ollama --donnees reelles`.
3. Dans `docs/ia/resultats/agent_scenarios_eval.md` : colonne « Versions créées » > 0 pour planifier et modifier,
   et, dans la transcription, plus aucune ligne « J'appelle : … » dans les réponses de l'agent.

## 8. Étape suivante recommandée

Rejouer l'essai réel (Ali), puis décider de la démo de vendredi : avec le chaînage, planifier et modifier
devraient passer en direct ; garder la boucle simulée en plan B, annoncée comme telle.
