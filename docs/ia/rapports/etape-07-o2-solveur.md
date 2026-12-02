# Étape 07 — Lot O2 : solveur CP-SAT et glouton de secours (rapport partiel)

> Date : 2026-12-02 · Branche : ia/etape-07-solveur · Module(s) : 4 (itinéraire) et 5 (optimisation) · Responsable : Ons Alouini

Rapport partiel de l'étape 7 : il couvre le lot O2 du plan d'équipe (`plan-optimisation-agent.pdf`).
Le contrat et le budget (O1) et l'endpoint avec les tests de propriétés (O3) sont livrés par Boutheina.

## 1. Objectif

Remplacer `PlanificateurSimule` (lot A2), qui place les activités dans l'ordre du score sans rien
optimiser, par un vrai solveur : un planning jour par jour **optimal sous contraintes** de budget, de
temps et de distance, avec un glouton de secours et une **comparaison chiffrée** des méthodes (« chaque
niveau répond à une limite mesurée du précédent »). Critères du plan : réponse en moins de 2 s, aucune
activité avant l'atterrissage ni après le décollage, comparaison qualité / temps.

## 2. Réalisé

| Fichier | Créé / modifié | Rôle (une ligne) |
|---|---|---|
| `services/ai/app/itineraire/solveur.py` | créé | `PlanificateurCPSAT` et `PlanificateurGlouton` (interface `Planificateur` du lot A2) |
| `services/ai/app/main.py` | modifié | `app.state.planificateur = PlanificateurCPSAT()` (la ligne prévue par l'équipe) |
| `services/ai/tests/test_itineraire_reference.py` | modifié | Un planificateur qui tient le budget lui-même n'a plus à passer par le retrait d'activités après coup |
| `services/ai/scripts/comparer_planificateurs.py` | créé | Banc d'essai : 60 demandes × 3 planificateurs, sortie CSV + Markdown |
| `docs/ia/resultats/itineraire_comparaison.csv`, `.md` | créés | Résultats de la comparaison |
| `services/ai/requirements.txt`, `requirements-dev.txt` | modifiés | `ortools==9.15.6755` |
| `docs/plan.md`, `docs/ia/journal.md`, `docs/ia/README.md` | modifiés | Sous-tâche cochée, journal, index |

Aucun autre module n'a été touché : `construction.py` (O3), l'endpoint, la mémoire et l'agent utilisent
le solveur par l'interface `Planificateur`. Les tests de propriétés d'O3 découvrent automatiquement les
classes `Planificateur*` de `solveur.py` : le CP-SAT et le glouton y passent comme la simulation.

## 3. Choix techniques

- **Interface de l'équipe, pas de doublon.** Un premier brouillon (branche locale, non poussée) avait
  sa propre construction de l'itinéraire et sa propre solution assouplie. Entre-temps, O3 et A2 avaient
  livré `construction.py` et l'interface `Planificateur` : le brouillon a été abandonné au profit d'une
  seule classe qui la respecte. Seul le modèle CP-SAT a été repris.
- **Scénarios de transport énumérés, CP-SAT pour les activités.** Chaque vol aller × vol retour du Top-3
  (au plus 9) et chaque mode (voiture, transferts) forment un scénario, car le vol fixe la fenêtre du
  voyage et donc les créneaux possibles. Autre option : un seul modèle avec les vols en variables.
  Écartée : les implications vol → créneaux multiplient les contraintes pour un gain nul (9 sous-problèmes
  de 30 à 200 ms). Pour la voiture et les transferts, l'option la moins chère est retenue : elle a le
  même effet sur le planning et coûte moins, elle domine les autres. Une option imposée par une
  modification (`choix_imposes`) est toujours respectée.
- **Mêmes règles que la simulation** pour la logistique (transfert 30 min après l'atterrissage, puis
  prise de voiture, transfert retour 150 min avant le décollage, marge `AGENT_SIMULATION_MARGE_VOL_MIN`),
  pour que les mêmes tests de propriétés s'appliquent aux deux.
- **Créneaux stricts.** Matin 9 h – 12 h 30, après-midi 14 h 30 – 19 h 30, « journée » 9 h – 19 h 30 (sans
  déjeuner) pour les activités de 5 h à 10 h 30 ; `moment_ideal` respecté (« soir » : fin à 19 h 30) ;
  au-delà de 10 h 30 (excursions de plusieurs jours), non planifiée, avec un avertissement.
- **Budget en contrainte dure, calculé comme le lot O1.** Montants en millionièmes de dinar (le
  carburant à 17,675 millimes par 100 m est exact) ; kilomètres arrondis une seule fois à 0,1 km par
  activité, dans le modèle ET dans le budget affiché ; marge de 3 centimes pour les arrondis au centime
  du lot O1. Le budget affiché est toujours recalculé par `budget.calculer_budget` : aucun double calcul.
- **Objectif du guide** : Σ score − 0,01 × km − 0,2 × (jour le plus chargé − le moins chargé) − 0,001 ×
  coût du transport (carburant compris), identique dans le modèle, la fonction `objectif` et le banc d'essai.
- **Budget impossible ≠ échec du solveur.** Si CP-SAT prouve qu'aucun plan ne tient le budget (repas,
  hébergement et transport le dépassent déjà), il ne place que les activités gratuites (même règle que le
  levier « moins d'activités payantes » d'O1) et `construction.py` signale le dépassement. Le repli sur
  le glouton est réservé au cas « rien trouvé dans le temps imparti ».
- **`respecte_budget = True`** sur les deux classes : les tests de référence d'O3 distinguent un
  planificateur qui tient le budget en planifiant (aucune activité à retirer) de la simulation, dont
  `construction.py` retire les activités payantes après coup. Les autres vérifications sont inchangées.
- **Un seul thread CP-SAT, graine fixe** : résultat reproductible et léger sur un poste de 6 Go.

## 4. Vérification

```powershell
cd services\ai; ..\..\.venv\Scripts\python -m pytest -q -p no:cacheprovider tests/test_itineraire_proprietes.py tests/test_itineraire_reference.py
46 passed, 1 warning in 44.17s

cd services\ai; ..\..\.venv\Scripts\python -m pytest -q -p no:cacheprovider
677 passed, 22 warnings in 93.88s

cd services\ai; ..\..\.venv\Scripts\ruff check app/itineraire/solveur.py scripts/comparer_planificateurs.py
All checks passed!
```

- Les tests de propriétés (hypothesis, 60 demandes par test) vérifient pour **chacun des 3 planificateurs** :
  budget, chevauchements, unicité, distances, fenêtre de vol, vols.
- Premier passage : 4 échecs dans les tests de référence. Deux venaient des tests (ils supposaient un
  retrait d'activités après coup) ; deux révélaient un vrai défaut du solveur (budget impossible → aucune
  activité, même gratuite). Les deux sont corrigés.
- Le banc d'essai a révélé deux autres défauts, corrigés : un arrondi du carburant qui rendait le modèle
  plus strict que le budget réel, et un point de départ des distances différent entre le solveur et la mesure.

## 5. Métriques

Banc d'essai `scripts/comparer_planificateurs.py` : 60 demandes (graine 2026 : 1 à 6 jours, 150 à 3 000 DT,
1 à 6 voyageurs, préférences, niveau de marche, avec ou sans vol), les 36 activités de Djerba du seed de
catalog (scores par l'étape 6), le transport de démonstration des tests de l'agent.

Demandes au budget possible (46/60) :

| Planificateur | Objectif moyen | Score moyen | Activités | Budget respecté | km moy. | Temps médian | Temps max | Objectif ≥ CP-SAT |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **CP-SAT** | **2,678** | 3,960 | 5,57 | **46/46** | **80,4** | 254 ms | 2 035 ms | 46/46 |
| Glouton | 2,461 | 3,903 | 5,22 | 46/46 | 95,1 | 34 ms | 148 ms | 4/46 |
| Simulation (A2) | 3,101 | 4,749 | 6,37 | **31/46** | 119,2 | 3 ms | 4 ms | 16/46 |

- **CP-SAT ≥ glouton sur 46/46**, strictement meilleur sur 42 ; écart moyen +0,217, max +0,689 ; 15 % de km en moins.
- La simulation a un objectif plus élevé parce qu'elle **ignore le budget** (dépassé sur 15/46 demandes
  possibles) **et les créneaux** : sur les 2 seules demandes où elle respecte le budget et bat le CP-SAT,
  elle place une activité de 6 h à 9 h qui déborde sur le déjeuner, une activité « idéale le soir » le
  matin et une **excursion de 2 jours (2 880 min) dans un créneau du matin**. Sur les 31 demandes où elle
  respecte le budget, le CP-SAT fait en moyenne +0,314 mieux.
- Aucun repli du CP-SAT sur le glouton (0/60) ; 254 ms en médiane, 2,0 s au pire (limite de 2 s).
- Budget impossible même sans activité : 14/60 (repas au forfait de 25 DT par personne et par repas,
  hébergement et transport). Aucun planificateur ne peut les respecter ; CP-SAT et glouton ne gardent que
  les activités gratuites (aucune dans le seed de Djerba).

## 6. Limites, dette technique, risques

- **Cas de référence « Djerba, 3 jours, 300 DT, famille de 4 »** : impossible avec le forfait repas d'O1
  (600 DT de repas seuls). Le solveur le prouve et renvoie une solution assouplie avec avertissement ; le
  montant du forfait (25 DT par personne et par repas) est à discuter en équipe.
- **Marge de 3 centimes** pour les arrondis : 1 demande sur 60, à moins de 3 centimes de son plafond, est
  classée « impossible » alors qu'elle tient de justesse.
- Pas de créneaux réels (heures et places de `/availabilities`) dans les candidats de l'étape 6 : le
  solveur place à heures fixes (9 h, 14 h 30). À ajouter quand la recommandation les fournira.
- Distances en aller-retour depuis l'hébergement (ou le centre des activités), pas en tournée : un
  modèle de tournée (TSP par jour) serait plus précis mais bien plus lourd pour 2 activités par jour.
- Pas de malus pluie : la météo n'est pas encore dans `ContextePlanification`.
- Le CP-SAT peut atteindre sa limite de 2 s sur 6 jours avec 36 candidats (statut « faisable ») ;
  `ITINERAIRE_DELAI_PLANIFICATION_S` (5 s) laisse de la marge.
- La simulation (encore utilisée par les tests) enfreint les créneaux (voir §5) : à signaler à l'équipe,
  elle n'est plus utilisée par le service.

## 7. À vérifier par moi

1. `cd services\ai; ..\..\.venv\Scripts\python -m pytest -q tests/test_itineraire_proprietes.py tests/test_itineraire_reference.py` → 46 passed.
2. `cd services\ai; ..\..\.venv\Scripts\python scripts\comparer_planificateurs.py` → mêmes chiffres qu'au §5.
3. Projet lancé : `POST /api/ai/itineraire` avec une demande Tunis → Djerba ; le champ `planificateur`
   vaut `PlanificateurCPSAT` et l'itinéraire ne porte plus l'avertissement de la simulation.

## 8. Étape suivante recommandée

Lot A1, partie 2 : la boucle agentique (`app.state.boucle` vaut encore `None`, et `POST /agent/messages`
répond « agent_indisponible »). Elle utilisera les outils du contrat A1 et, par `construire_itineraire`,
ce solveur.
