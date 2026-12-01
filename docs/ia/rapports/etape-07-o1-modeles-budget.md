# Étape 07 — Lot O1 : contrat de l'itinéraire, budget ventilé, solution assouplie (rapport partiel)

> Date : 2026-11-28 · Branche : ia/etape-07-modeles-budget · Module(s) : 4 (itinéraire) et 5 (budget) · Responsable : Boutheina Rjab

Rapport partiel de l'étape 7 : il couvre le lot O1 du plan d'équipe (`plan-optimisation-agent.pdf`).
Le solveur (O2, Ons) et l'endpoint avec les tests de propriétés (O3) restent à faire. Le rapport
final de l'étape sera `etape-07-modules4-5-itineraire-budget.md`.

## 1. Objectif

Fournir au niveau 4 :
- le **contrat commun** de l'itinéraire (`Itineraire`, `Jour`, `Creneau`, `Etape`, `Budget`, §5 du
  plan), publié en premier parce que le solveur (O2) et les versions d'itinéraire (A2) en dépendent ;
- un **calcul de budget exact** en 7 postes (vols, transferts, location de voiture, hébergement,
  restaurants, activités, déplacements), avec le transport inclus ou non dans la contrainte ;
- une **solution assouplie** quand le budget est trop faible, avec un avertissement clair au lieu
  d'une erreur.

Critères d'acceptation du lot : somme des 7 postes = total au dinar près ; un budget trop faible
renvoie une solution assouplie et un avertissement, jamais une erreur 500 ; un test par poste, dont
les cas transport inclus / exclu.

## 2. Réalisé

| Fichier | Créé / modifié | Rôle (une ligne) |
|---|---|---|
| `services/ai/app/itineraire/__init__.py` | créé | Paquet des modules 4 et 5 |
| `services/ai/app/itineraire/modeles.py` | créé | Contrat Pydantic du §5 + constantes `MOMENTS`, `POSTES_BUDGET`, `POSTES_TRANSPORT` |
| `services/ai/app/itineraire/budget.py` | créé | `ChoixVoyage`, un calcul par poste, `calculer_budget`, plafond et dépassement |
| `services/ai/app/itineraire/relaxation.py` | créé | `assouplir` : 4 leviers ordonnés, `SolutionAssouplie` avec avertissements |
| `services/ai/app/config.py` | modifié | 5 paramètres `ITINERAIRE_*` (forfait repas, carburant, consommation, taxi) |
| `services/ai/tests/test_itineraire_modeles.py` | créé | 23 tests du contrat |
| `services/ai/tests/test_itineraire_budget.py` | créé | 20 tests : un par poste, transport inclus/exclu, somme = total, plafond |
| `services/ai/tests/test_itineraire_relaxation.py` | créé | 13 tests : chaque levier, leur ordre, cas impossible, cas sans score |
| `docs/plan.md`, `docs/ia/journal.md`, `docs/ia/README.md` | modifiés | Sous-tâche O1 cochée, ligne de journal, index des rapports |

Le contrat a été commité seul en premier (`767d208`) pour pouvoir être poussé tout de suite.

## 3. Choix techniques

- **Contrat JSON exact, aides en propriétés Python.** `Budget.transport` et
  `Budget.montant_soumis_au_budget` sont des `@property`, pas des `computed_field`. Autre option :
  les ajouter au JSON. Écartée parce que le §5 fixe le contrat partagé avec O2 et A2 ; un test
  vérifie que les champs sérialisés sont exactement ceux du plan.
- **`Budget` refuse un total incohérent** (écart > 0,01 DT avec la somme des 7 postes). Autre
  option : recalculer le total en silence. Écartée parce qu'un total faux venu du solveur doit être
  visible tout de suite. Le critère « au dinar près » est garanti par construction : chaque poste est
  arrondi au centime, puis le total est la somme des postes arrondis.
- **`total` compte toujours les 7 postes, transport compris.** Si `budget_inclut_transport` est
  faux, le transport est affiché mais retiré de `montant_soumis_au_budget`. Autre option : mettre les
  postes transport à 0. Écartée parce que le plan demande que le transport soit « affiché à part ».
  Les **déplacements sur place** (taxi) ne comptent pas comme transport : ils restent dans la contrainte.
- **Calcul pur, sur des dictionnaires au format catalog.** `ChoixVoyage` porte les offres telles que
  les routes internes les renvoient (`prix_total`, `prix_nuit`, `capacite`, `prix`, `prix_moyen`).
  Autre option : appeler catalog depuis `budget.py`. Écartée parce que le solveur passera les offres
  déjà récupérées : aucune I/O, des tests rapides (0,29 s pour les 56) et aucun doublon d'appel.
- **Prix catalog repris tels quels.** Vols : `prix_total`, qui couvre déjà tout le groupe (repli
  sur `prix_par_passager × nb`). Transferts : `prix_total` par véhicule, de capacité déjà vérifiée par
  catalog. Voiture : `prix_total` sur la durée, plus le carburant. Recalculer ces prix aurait dupliqué
  la logique de catalog.
- **Hébergement : `ceil(personnes / capacite)` unités**, avec un avertissement. Autre option :
  refuser le séjour. Écartée parce que le choix du séjour revient au solveur ; ici on compte le coût
  réel et on le signale.
- **Tarif enfant : `prix_enfant` lu s'il est présent, sinon prix adulte.** catalog n'a aucun tarif
  enfant aujourd'hui (vérifié dans `/internal/activities/export`). On n'invente donc pas de réduction.
- **Restaurants : `prix_moyen` du POI, sinon forfait configurable.** L'EDA de l'étape 1 a montré
  que 99,7 % des prix de POI manquent, donc le forfait sera le cas courant.
- **Nombre de voyageurs supposé quand la demande ne le dit pas** (couple 2, solo 1, sinon 2), avec un
  avertissement. Autre option : lever une erreur. Écartée parce que la règle est « jamais d'erreur
  500 » ; l'avertissement rend l'hypothèse visible.
- **Devise différente de TND : aucune contrainte et un avertissement.** Aucun taux de change dans la
  base : convertir reviendrait à inventer un chiffre.
- **Leviers d'assouplissement dans un ordre fixe**, arrêt dès que le budget est respecté. Ordre :
  vol moins cher à la même date, puis vol à ± 1 jour, puis transferts et taxi au lieu de la voiture,
  puis retrait d'activités payantes. On commence par ce qui change le moins le voyage. Un levier
  n'est retenu que s'il fait baisser le coût. Autre option : chercher la meilleure combinaison. C'est
  le travail du solveur (O2) ; ici, la règle doit rester lisible et explicable.
- **La voiture n'est jamais retirée si le voyageur l'a demandée** (`voiture = "oui"`). Assouplir ne
  doit pas contredire une demande explicite.
- **Ordre de retrait des activités (consigne de Boutheina) :** d'abord les activités payantes **sans
  `score`**, des plus chères aux moins chères. C'est le cas tant que l'étape 6 et le solveur ne
  fournissent pas de score. Ensuite seulement les activités notées, par `score / coût` croissant. Les
  activités gratuites ne sont jamais retirées.
- **Leviers de transport ignorés si le transport est exclu** de la contrainte : ils ne feraient
  pas baisser le montant comparé au budget.
- **Configuration injectable** (`config: Settings = settings`). Les tests utilisent
  `settings.model_copy(update=...)` : leurs valeurs ne dépendent pas du `.env`.

## 4. Vérification

Tests du contrat, lancés avant le commit 1 :

```
PS> cd services\ai; ..\..\.venv\Scripts\python -m pytest tests\test_itineraire_modeles.py -q
.......................                                                  [100%]
23 passed in 0.21s
```

Les 3 fichiers du lot :

```
PS> cd services\ai; ..\..\.venv\Scripts\python -m pytest tests\test_itineraire_modeles.py tests\test_itineraire_budget.py tests\test_itineraire_relaxation.py -q
........................................................                 [100%]
56 passed in 0.29s
```

Suite complète du service ai (Docker Desktop **arrêté**, donc `postgres-ai` injoignable) :

```
PS> cd services\ai; ..\..\.venv\Scripts\python -m pytest -q
...
5 failed, 322 passed, 3 warnings, 14 errors in 105.85s (0:01:45)
FAILED tests/test_dl_routes.py::test_recherche_requete_du_test_marque_les_pertinentes
FAILED tests/test_dl_routes.py::test_modele_pas_pret_repond_tout_de_suite_puis_se_charge_en_fond
FAILED tests/test_dl_routes.py::test_recherche_hors_test_et_fine_tune_absent
FAILED tests/test_dl_routes.py::test_classification_regles_et_ml - ModuleNotF...
FAILED tests/test_main.py::test_health_et_health_detaillee - sqlalchemy.exc.O...
```

Analyse des échecs, aucun ne vient du lot :
- les 14 erreurs (`test_aeroports`, `test_collecte`, `test_journal`, `test_meteo`) et
  `test_main` : `sqlalchemy.exc.OperationalError`, car `postgres-ai` n'est pas démarré ;
- les 4 échecs de `test_dl_routes` : `ModuleNotFoundError: No module named 'sklearn'`. Le `.venv`
  n'a pas `scikit-learn`, pourtant listé dans `requirements-dev.txt`. Le même fichier relancé
  sans la modification de `config.py` donne le même résultat (`4 failed, 4 passed`).

**À relancer avec Docker démarré** et `scikit-learn` installé (voir §7), en comparant à la
référence de l'interface DL test (285 passed) plus les 56 nouveaux tests.

## 5. Métriques

Non applicable : le lot ne contient que des modèles et des calculs déterministes, sans jeu de
données. Couverture fonctionnelle : 56 tests purs, exécutés en 0,29 s.

## 6. Limites, dette technique, risques

- **Valeurs de configuration indicatives** : forfait repas 25 DT, carburant 2,525 DT/L, 7 L/100 km,
  taxi 0,9 DT/km, 4 places par taxi. Elles ne viennent d'aucune source vérifiée et sont à confirmer
  en équipe avant la démo. Elles se changent dans `.env` sans toucher au code.
- **Aucun tarif enfant dans catalog** : les enfants paient le prix adulte tant que `prix_enfant`
  n'existe pas dans l'export. Ajouter la colonne serait une tâche de catalog (découpage par domaine).
- **Restaurants** : un même forfait pour adultes et enfants.
- **Hébergement** : on suppose que `prix_nuit` porte sur une unité de `capacite` personnes.
- **Relaxation volontairement simple** : aucun levier sur l'hébergement (non demandé au lot), et
  un ordre fixe plutôt qu'une optimisation. Le solveur O2 peut appeler `assouplir` en dernier recours.
- **« date ± 1 jour »** : seules les options vols dont `|ecart_jours| = 1` sont prises en compte.
  Décaler les jours du planning quand un vol change de date revient au solveur.
- **Avertissements en français uniquement** : la traduction fr/en/ar se fera côté interface
  (étape 9) ou via l'agent.
- **Suite complète non revérifiée avec la base** (Docker arrêté) : voir §4.

## 7. À vérifier par moi

1. `cd services\ai; ..\..\.venv\Scripts\python -m pytest tests\test_itineraire_modeles.py tests\test_itineraire_budget.py tests\test_itineraire_relaxation.py -q` → `56 passed`.
2. Démarrer Docker Desktop, puis `docker compose up -d postgres-ai` à la racine.
3. `..\..\.venv\Scripts\pip install scikit-learn==1.9.1` (déjà dans `requirements-dev.txt`, absent du `.venv`).
4. `cd services\ai; ..\..\.venv\Scripts\python -m pytest -q` → plus aucun échec attendu.
5. Lire `app/itineraire/modeles.py` avec Ons et Ghayth pour valider le contrat avant qu'ils codent dessus.
6. Essai rapide dans un terminal Python (`cd services\ai`) :
   ```python
   from app.nlu.schemas import DemandeVoyage
   from app.itineraire.budget import ChoixVoyage, calculer_budget
   from app.itineraire.relaxation import assouplir
   d = DemandeVoyage(destination="Djerba", duree_jours=3, nb_adultes=2, nb_enfants=2, budget_montant=300, budget_devise="TND")
   c = ChoixVoyage(activites=[{"titre": "Plongée", "prix": 90}, {"titre": "Musée", "prix": 10}], repas=[{}] * 2)
   print(calculer_budget(d, c)[0]); print(assouplir(d, c).avertissements)
   ```
7. Valider les 5 valeurs `ITINERAIRE_*` de la configuration (§6).

## 8. Étape suivante recommandée

- **O2 (Ons)** : solveur CP-SAT et glouton, sur `ChoixVoyage` et `calculer_budget` pour la
  contrainte de budget, et `assouplir` quand il n'y a aucune solution.
- **O3 (Boutheina)** : `POST /api/ai/itineraire`, tests hypothesis (ajouter `hypothesis` aux
  dépendances de dev), cas de référence Djerba 300 DT famille et Tunis → Djerba 1200 DT couple
  avec voiture, puis le rapport final de l'étape 7.
- **Prérequis équipe** : désigner un responsable pour les étapes 5 et 6. En attendant, candidats
  simulés, sans `score`, ce que le levier 4 gère déjà.
