# Collecte des offres — Lot 2 : connecteurs API officielles (Duffel, API partenaire générique)

> Date : 2026-12-02 · Branche : collecte/lot-2-api · Module(s) : 2e source de données (service catalog) · Responsable : Boutheina Rjab

Plan de référence : `plan-collecte-offres.pdf` (27/11/2026), §3.2 (canal B), §6 (lot 2) et annexe (contrat).
Partie 1, déjà livrée (PR n° 10) : le contrat commun `OffreNormalisee` / `Connecteur` / `SourceDonnees`
(`app/collecte/contrat.py`). Ce rapport couvre la partie 2 : les deux connecteurs.

## 1. Objectif

Brancher des sources structurées et stables :
- **Duffel** pour les vols, en mode test gratuit (jeton `duffel_test_`) ;
- un **connecteur générique** pour l'API JSON d'un partenaire.

Les deux renvoient des `OffreNormalisee`, gèrent les erreurs (délai, quota, réponse invalide → collecte en
échec, rien de publié à moitié) et sont testés avec des réponses enregistrées, **sans aucun appel réseau**.

Critères d'acceptation du plan :
1. une collecte Duffel en mode test publie des vols visibles sur la page Vols du site ;
2. une 2e collecte met à jour les prix sans doublon ;
3. clé absente → message clair, aucune exception non gérée.

Les critères 1 et 2 passent par la publication, qui relève du pipeline du lot 1 (Ons). Il n'est pas encore
livré : la branche ne contient que le contrat. Ce lot fournit et teste ce qui en dépend (§6).

## 2. Réalisé

| Fichier | Créé / modifié | Rôle (une ligne) |
|---|---|---|
| `services/catalog/app/collecte/erreurs.py` | créé | `ErreurCollecte` et 8 sous-classes (configuration, clé absente, authentification, quota, délai, source indisponible, requête refusée, réponse invalide) ; messages en français, sans secret. |
| `services/catalog/app/collecte/cles.py` | créé | `lire_cle(nom_env)` : environnement puis `services/catalog/.env`, valeur en `SecretStr`. |
| `services/catalog/app/collecte/connecteurs/commun.py` | créé | `Rejet`, `ResultatConnecteur`, `appeler` (HTTP → `ErreurCollecte`), `TauxChange` (conversion en DT datée), chemins pointés, lecture de la configuration. |
| `services/catalog/app/collecte/connecteurs/duffel.py` | créé | `ConnecteurDuffel` : recherches ligne × jour × classe, conversion en `OffreNormalisee` de type `vol`. |
| `services/catalog/app/collecte/connecteurs/api_partenaire.py` | créé | `ConnecteurApiPartenaire` : correspondance des champs, pagination, devises, rejets par élément. |
| `services/catalog/app/collecte/connecteurs/__init__.py` | créé | Exporte les deux connecteurs, `Rejet` et `ResultatConnecteur`. |
| `services/catalog/tests/test_connecteur_duffel.py` | créé | 36 tests (dont le garde-fou réseau). |
| `services/catalog/tests/test_connecteur_api_partenaire.py` | créé | 23 tests. |
| `services/catalog/tests/donnees/duffel/*.json` | créé | 4 offres TUN → DJE, erreurs 401 et 429. Construits d'après la doc Duffel v2, **signalés comme tels** dans chaque fichier. |
| `services/catalog/tests/donnees/api_partenaire/*.json` | créé | 3 pages d'un partenaire fictif, avec des éléments invalides volontaires. |
| `services/catalog/scripts/essai_connecteur_duffel.py` | créé | Essai manuel : aucun appel sans `--confirmer` ; `--enregistrer` pour garder une vraie réponse. |

Contrat (`contrat.py`) inchangé. Avant le lot, la branche a été mise à jour avec `main` (commit de fusion
`ec2eacd` : solveur O2, boucle A1, banc LLM ; aucun conflit).

## 3. Choix techniques

- **Résultat détaillé à côté du contrat.** `collecter()` renvoie toujours `list[OffreNormalisee]`, comme le
  demande l'annexe. Chaque connecteur offre en plus `collecter_detaille()`, qui renvoie un
  `ResultatConnecteur` : offres, `rejets` (indice, référence, motif), nombre de requêtes et avertissements.
  Le pipeline du lot 1 peut s'en servir pour `collectes.rejetees`, et le lot 6 pour le taux de rejet par
  source (décision d'équipe n° 3).
  Alternative : changer la signature du contrat. Écartée, car les lots 3 et 4 l'utilisent déjà.

- **Erreurs : tout ou rien au niveau de la source, rejet au niveau de l'élément.**
  - Une requête en échec, une structure illisible, ou des éléments reçus tous invalides lèvent une
    `ErreurCollecte` : rien n'est renvoyé, donc rien n'est publié à moitié.
  - Un élément invalide est écarté avec son motif.
  - Aucun nouvel essai automatique : la doc Duffel déconseille de réessayer après 500/502, et le passage
    suivant du planificateur relance la collecte.
  - Un 429 garde l'heure de reprise (`ratelimit-reset`, ou à défaut `retry-after`) dans `QuotaAtteint.reprise`.

- **Secrets.**
  - La configuration ne contient que le nom de la variable (`cle_env`).
  - `lire_cle` renvoie un `SecretStr`.
  - Les messages d'erreur ne reprennent jamais les en-têtes.
  - Des tests vérifient que le jeton n'apparaît ni dans les exceptions ni dans les journaux (`caplog` au
    niveau DEBUG).
  - Le jeton n'a été ni affiché ni utilisé pendant ce lot : seul son préfixe a été contrôlé, au moment du plan.

- **Duffel : `ref_externe` stable.** L'`id` d'une offre Duffel change à chaque recherche et expire en 15 à
  30 min. La référence est donc faite des segments et de la classe :
  `ZZ1234|TUN|DJE|2026-12-09T08:00|economy`, avec les segments joints par `+` pour une correspondance.
  Plusieurs tarifs du même vol dans une collecte : seul le moins cher est gardé.
  Alternative : l'`id` Duffel. Écartée, car il créerait un doublon à chaque collecte.

- **Duffel : `valide_jusqu_au`** = collecte + 2 × `frequence_h` (12 h pour 6 h), sans dépasser le départ.
  L'expiration Duffel est gardée dans `details.offre_expire_le` (décision d'équipe n° 1). Un vol déjà parti
  est écarté.

- **Duffel : `details` = les colonnes de `flights`.**
  - Horaires en heure locale de l'aéroport, sans fuseau, comme `flights.depart_le`. Si Duffel envoie un
    horaire avec fuseau, il est ramené en heure locale.
  - Villes et fuseaux tirés de `AEROPORTS_REFERENCE`, sans appel à la base ; à défaut, `city_name` et
    `time_zone` de Duffel.
  - `places_disponibles = None` (décision n° 2, voir §6).
  - Champs propres à Duffel : escales, segments, compagnie opérante, `offre_duffel_id`, montant et devise
    d'origine, taux appliqué, `mode_test`.

- **Duffel : sécurité et charge.**
  - Un jeton sans préfixe `duffel_test_` est refusé, sauf si la configuration contient `autoriser_production`.
  - Un adulte par recherche, donc un prix par passager, comme `flights.prix`.
  - Pause d'au moins 1 s entre deux requêtes (la limite Duffel est de 60 par minute).
  - Au plus `max_requetes` recherches (12 par défaut, 60 au plus). Une configuration qui en demande plus est
    refusée, au lieu d'être coupée sans le dire.
  - `supplier_timeout` (10 s) reste inférieur au délai httpx (20 s), comme le recommande la doc.
  - Classes limitées à `economy` et `business`, les deux valeurs de `flights.classe`.

- **Devises.** `TauxChange` (date, source, taux) vient de la configuration de la source, et le taux appliqué
  est recopié dans chaque offre (décision n° 4). Dans les tests, les taux sont **fictifs et marqués « TEST »**.
  Une devise sans taux fait écarter l'offre. Les montants sont arrondis au millime.

- **API partenaire : tout dans la configuration.**
  - Chemins pointés pour la correspondance et les `details`.
  - Pagination par page (arrêt sur une page vide) ou par curseur, bornée par `max_pages`. Un avertissement
    signale une lecture coupée par la borne.
  - En-tête et préfixe de la clé configurables.
  - Devise fixe ou lue dans chaque élément.
  - Validité sans fuseau lue en heure de Tunis.
  - Prix « 95,500 » acceptés.
  - Référence en double dans la même réponse : écartée.
  - Une configuration incohérente (champ inconnu, champ obligatoire absent, devise sans taux, curseur sans
    chemin, URL non http) est refusée avant tout appel.

- **Tests sans réseau.**
  - `httpx.MockTransport` et horloge injectée : pas d'attente réelle, les pauses sont relevées.
  - Garde-fou automatique dans les deux fichiers : `httpx.HTTPTransport.handle_request` lève une erreur, et un
    test prouve qu'il bloque un vrai `httpx.get`.
  - Les réponses Duffel sont **construites** d'après la doc. Une vraie réponse ne sera enregistrée qu'avec
    l'accord de l'équipe (§7).

## 4. Vérification

Environnement : Windows 11, `.venv` Python 3.11.9, Postgres démarré (`docker compose up -d postgres`).

Référence avant le lot, après la fusion de `main` :
```
cd services\catalog; ..\..\.venv\Scripts\python -m pytest -q
115 passed, 20 warnings in 8.01s
```
Nouveaux tests :
```
cd services\catalog; ..\..\.venv\Scripts\python -m pytest -q tests/test_connecteur_duffel.py tests/test_connecteur_api_partenaire.py
58 passed, 2 warnings in 3.67s
```
Puis le test du garde-fou réseau (`-k garde_fou` : `1 passed, 35 deselected`) et, après les corrections
ruff :
```
59 passed, 2 warnings in 2.11s
```
Suite complète :
```
cd services\catalog; ..\..\.venv\Scripts\python -m pytest -q
174 passed, 20 warnings in 7.88s
```
115 + 59. Les avertissements (`on_event is deprecated`) existaient déjà dans `app/main.py`.

Ruff sur les nouveaux fichiers : 6 alertes au premier passage. Ordre des imports corrigé par `--fix` ;
`TRY004` corrigé en levant `TypeError` pour un élément qui n'est pas un objet ou un prix booléen (les deux
sont déjà interceptés comme rejets) ; `ISC004` corrigé avec des parenthèses ; 0 alerte restante.

Script d'essai sans `--confirmer`, avec des taux bidon, donc aucun appel :
```
..\..\.venv\Scripts\python scripts\essai_connecteur_duffel.py --taux-date 2026-12-01 --taux EUR=1 GBP=1
Recherche prévue : TUN → DJE, aujourd'hui + 7 j, economy, 1 adulte ; taux BCT du 01/12/2026 : {'EUR': 1.0, 'GBP': 1.0}
Aucun appel lancé : ajoutez --confirmer pour interroger Duffel (mode test).
exit=2
```

Suite ai après la fusion de `main` (aucun fichier du service ai modifié par ce lot) :
```
cd services\ai; ..\..\.venv\Scripts\python -m pytest -q
FAILED tests/test_reco_moteur.py::test_recommandeur_meteo_lue_dans_le_cache
1 failed, 717 passed, 1 skipped, 22 warnings in 191.04s (0:03:11)
```
Cause : `UniqueViolation … uq_meteo_ville_date, Key (ville, date)=(Djerba, 2026-12-02) already exists`.
Le test insère la météo de Djerba du jour dans la vraie base `voyara_ai`. Or la table `meteo_cache` en
contenait déjà 5 lignes, écrites le 02/12 entre 22:12 et 22:20 (heure de Tunis) par le service ai réel
pendant les appels de la préparation de la démo. C'est une **fragilité du test, antérieure à ce lot** : il
n'est pas isolé des données réelles du jour. Les lignes n'ont pas été supprimées sans accord. Le test repasse
quand le cache réel ne contient pas Djerba à la date du jour.

**Aucun appel réel à Duffel** n'a été fait pendant ce lot.

## 5. Métriques

Jeu de données : réponses construites (`tests/donnees/`) : 4 offres Duffel (dont 2 tarifs du même vol et
1 devise sans taux), 3 pages d'un partenaire fictif (7 éléments dont 4 invalides, plus une page vide).

| Mesure | Duffel | API partenaire |
|---|---|---|
| Tests | 36 | 23 |
| Offres retenues / éléments reçus (jeu enregistré) | 2 / 4 (1 tarif plus cher fusionné, 1 rejet) | 3 / 7 (4 rejets motivés) |
| Erreurs HTTP couvertes | 401, 403, 429, 422, 500, 503, délai, connexion, JSON invalide, structure | 500, 503, structure (3 cas), tous invalides |
| Temps des 59 tests (les deux fichiers) | 2,11 s, sans réseau | |

Pas de mesure sur de vraies données Duffel : en attente de l'accord et des taux BCT (§7).

## 6. Limites, dette technique, risques

- **Publication non testée de bout en bout** (critères 1 et 2 du plan) : elle dépend du pipeline du lot 1.
  Déjà prouvé ici :
  - les `details` alimentent un `Flight` (test qui construit la ligne) ;
  - deux collectes du même vol avec des `id` Duffel différents donnent la même `ref_externe` et le nouveau
    prix.
  À refaire à l'intégration : collecte → page Vols, puis 2e collecte sans doublon.
- **À signaler à Ons (lot 1)** :
  1. `places_disponibles` vaut `None` pour Duffel. Le pipeline doit fixer une valeur par défaut à la
     publication : `flights.places_disponibles` vaut 0 par défaut, et un vol à 0 place n'est pas réservable ;
  2. le pipeline doit attraper `ErreurCollecte` (statut `echec` + message), et peut appeler
     `collecter_detaille()` pour remplir `collectes.rejetees` ;
  3. `frequence_h` est lue dans `configuration`, faute de colonne dans l'interface `SourceDonnees` :
     l'aligner sur la colonne `frequence` de `sources_donnees` ;
  4. la colonne JSON `configuration` est nécessaire (déjà signalé dans le commit du contrat).
- **Mode test Duffel** : la compagnie « Duffel Airways » (ZZ) est fictive, avec des horaires et des prix non
  réalistes (doc Duffel). Cela suffit pour prouver le connecteur ; les vrais prix tunisiens viendront des
  partenaires (lot 3). `details.mode_test` permet de les distinguer, par exemple pour les masquer sur le site.
- **Réponses Duffel construites, pas enregistrées** : un écart avec la vraie forme reste possible. Deux points
  ne sont pas affirmés par la doc et sont gérés prudemment : l'heure locale de `departing_at` (convertie si un
  fuseau est présent) et `city_name`, qui peut être nul (repli sur le référentiel, puis sur le code).
- **Plafond de 60 requêtes par collecte** : avec une pause de 1 s, une collecte Duffel dure au plus environ
  1 min, plus les temps de réponse. Le planificateur du lot 1 doit la lancer hors des requêtes HTTP.
- **Test ai non isolé** (hors lot) : `test_recommandeur_meteo_lue_dans_le_cache` échoue si `meteo_cache`
  contient déjà la ville à la date du jour (§4). À corriger dans le service ai, par exemple avec un nettoyage
  préalable dans la transaction du test ou une date fictive.
  **Corrigé** par le commit `0883a5a` (branche `ia/demo-validation`, pas encore fusionnée dans `main`) :
  date fictive passée (juin 2001) avec `aujourd_hui` injecté ; suite ai 703 passed deux fois de suite après
  des appels réels à `/api/ai/itineraire`, sans effacer aucune donnée. Le correctif arrivera ici à la
  prochaine fusion de `main`.
- **Connecteurs synchrones** (contrat `collecter()` synchrone) : à appeler dans un thread depuis du code
  asynchrone.

## 7. À vérifier par moi

1. `docker compose up -d postgres`, puis
   `cd services\catalog; ..\..\.venv\Scripts\python -m pytest -q` → `174 passed`.
2. Débrancher le réseau et relancer
   `..\..\.venv\Scripts\python -m pytest -q tests/test_connecteur_duffel.py tests/test_connecteur_api_partenaire.py`
   → toujours `59 passed` (aucun appel réseau).
3. Relire `tests/donnees/duffel/offres_tun_dje.json` : le champ `_origine` dit « CONSTRUIT d'après la
   documentation ».
4. **Essai réel (avec ton accord et les taux BCT datés)** :
   ```powershell
   cd services\catalog
   ..\..\.venv\Scripts\python scripts\essai_connecteur_duffel.py --taux-date AAAA-MM-JJ --taux EUR=… GBP=… USD=… --confirmer --enregistrer tests\donnees\duffel\reelle_tun_dje.json
   ```
   C'est une recherche, avec au plus 5 offres enregistrées et `client_key` retiré. Vérifier que le fichier ne
   contient aucun jeton, puis ajouter un test qui rejoue cette vraie réponse.
5. Transmettre à Ons les 4 points du §6.

## 8. Étape suivante recommandée

- Avec ton accord : essai réel Duffel et test sur la réponse enregistrée (§7.4).
- Lot 1 (Ons) : pipeline, tables, publication, puis intégration des deux connecteurs (critères 1 et 2).
- Lot 6 (Boutheina) : contrôles et déduplication entre canaux, indicateurs. `collecter_detaille().rejets`
  fournit le taux de rejet par source.
