# Collecte des offres — Lot 2 : connecteurs API officielles (Duffel, API partenaire générique)

> Date : 2026-12-02, branchement sur le pipeline du lot 1 le 2026-12-03 (§9) · Branche : collecte/lot-2-api · Module(s) : 2e source de données (service catalog) · Responsable : Boutheina Rjab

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
  **Fait le 03/12/2026** (§9), avec la réponse enregistrée rejouée par le vrai pipeline.
  Déjà prouvé ici :
  - les `details` alimentent un `Flight` (test qui construit la ligne) ;
  - deux collectes du même vol avec des `id` Duffel différents donnent la même `ref_externe` et le nouveau
    prix.
  À refaire à l'intégration : collecte → page Vols, puis 2e collecte sans doublon.
- **À signaler à Ons (lot 1)** :
  1. `places_disponibles` vaut `None` pour Duffel. Le pipeline doit fixer une valeur par défaut à la
     publication : `flights.places_disponibles` vaut 0 par défaut, et un vol à 0 place n'est pas réservable ;
     **réglé le 03/12 côté connecteur** (`places_par_defaut`, §9) ;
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

## 9. Suite du 03/12/2026 : branchement sur le pipeline du lot 1

Le pipeline d'Ons (lots 1 et 4) est arrivé dans `main`. La branche a été mise à jour avec `main` (commit de
fusion `62df9a7` ; conflits de `docs/ia/README.md`, `docs/ia/journal.md` et `docs/plan.md` résolus en gardant
les deux côtés ; catalog **236 passed** après la fusion). Plan validé par Boutheina avant le code.

### 9.1 Réalisé

| Fichier | Créé / modifié | Propriétaire | Rôle (une ligne) |
|---|---|---|---|
| `services/catalog/app/collecte/connecteurs/aiguilleur.py` | créé | Boutheina | `ConnecteurApi` : un seul connecteur pour le canal `api`, aiguille vers Duffel ou l'API partenaire selon `configuration.connecteur`. |
| `services/catalog/app/collecte/connecteurs/__init__.py` | modifié | Boutheina | Exporte `ConnecteurApi`. |
| `services/catalog/app/collecte/connecteurs/duffel.py` | modifié | Boutheina | `places_par_defaut` (1 à 500), `details.places_estimees` ; vol avec plus de `max_connexions` correspondances écarté. |
| `services/catalog/app/collecte/sources/api/duffel_test_tun_dje.json` | créé | Boutheina | Source de test TUN → DJE, inactive, confiance manuelle, taux marqués TEST. |
| `services/catalog/scripts/sources_api.py` | créé | Boutheina | Enregistre les sources de `sources/api/` (sans collecter). **Pas encore lancé** : attend l'accord. |
| `services/catalog/tests/test_collecte_lot2_pipeline.py` | créé | Boutheina | 12 tests : aiguillage, critères 1 et 2 par le vrai pipeline, fichier de la source. |
| `services/catalog/tests/test_connecteur_duffel.py` | modifié | Boutheina | 5 tests : places estimées, bornes, correspondance écartée. |
| `services/catalog/app/main.py` | modifié (+2 lignes) | Ons | `enregistrer_connecteur(ConnecteurApi())` et son import. |
| `services/catalog/tests/test_collecte_socle.py` | modifié (1 ligne) | Ons | `test_canal_sans_connecteur` : canal `"api"` → `"partenaire"` (le lot 3 n'a pas encore de connecteur). |

Non modifiés : `pipeline.py`, `planificateur.py`, `contrat.py`, `scripts/sources_scraping.py`,
`api_partenaire.py`.

### 9.2 Choix techniques

- **Aiguilleur plutôt qu'un registre par (canal, nom).** Le planificateur garde un connecteur par canal
  (`_CONNECTEURS[connecteur.canal]`). `ConnecteurApi` est enregistré pour `api` et lit
  `configuration.connecteur` (`"duffel"` ou `"api_partenaire"`). La clé est retirée avant de passer la source
  au connecteur, car les configurations Duffel et partenaire refusent tout champ inconnu
  (`extra="forbid"`). Clé absente ou inconnue → `ConfigurationInvalide`, collecte en `erreur`, aucune requête.
  Alternative écartée : changer le registre du planificateur, qui modifiait davantage le code d'Ons.
- **Fréquences cohérentes.** Pour Duffel, `frequence_min` du registre doit valoir `frequence_h × 60` (la
  validité des offres est calculée sur `frequence_h`). Sinon la collecte échoue avec un message. Ça règle le
  point 3 du §6 sans toucher à l'interface `SourceDonnees`.
- **Places : option A (valeur dans le connecteur).** Duffel ne donne pas les places, et le pipeline fait de
  `None` un 0, qui masque le vol (et 0 sert aussi de marque d'expiration). La source fixe
  `places_par_defaut = 9` (9 = maximum de passagers de la recherche interne) et le connecteur ajoute
  `details.places_estimees = true`. Le champ va dans `details`, qui est un `dict[str, Any]` libre :
  `extra="forbid"` ne porte que sur les champs du haut de `OffreNormalisee`, donc le **contrat ne change pas**.
  Option B (valeur par défaut dans `pipeline._colonnes`) écartée pour ne pas modifier le code d'Ons.
- **Vols avec escale écartés quand `max_connexions = 0`.** `flights` n'a pas de colonne d'escales : un vol
  Duffel avec correspondance deviendrait une seule ligne TUN → DJE et la recherche interne l'annoncerait
  direct. La source de test demande donc `max_connexions: 0`, et le connecteur écarte avec un motif toute
  offre qui dépasse cette limite, même si Duffel la renvoie quand même.
- **Source de test prudente** : `actif: false` (même avec `COLLECTE_AUTO`, rien n'appelle Duffel),
  `confiance: manuelle` (aucun vol de test publié sans l'admin), une ligne, 2 recherches au plus, taux
  fictifs marqués « TEST ». Le fichier est dans `sources/api/` : `scripts/sources_scraping.py` ne lit que
  `sources/*.json` (recherche non récursive), il n'est donc pas touché.
- **Tests sur la réponse enregistrée, horaires décalés.** Les routes de recherche comparent à l'heure réelle
  (départ au plus tôt dans 3 h) et la réponse enregistrée part le 09/12/2026. Le test décale les horaires à
  J+7 et donne l'heure réelle au connecteur. Le reste de la réponse n'est pas modifié.

### 9.3 Vérification

Environnement : Windows 11, `.venv` Python 3.11.9, Postgres démarré (`docker compose up -d postgres`).
Base `voyara_catalog` réelle, transaction annulée à la fin de chaque test ; garde-fou réseau actif.

Après la fusion de `main`, avant le code :
```
cd services\catalog; ..\..\.venv\Scripts\python -m pytest -q
236 passed, 25 warnings in 7.76s
```
Connecteurs (avec les 5 nouveaux tests Duffel) :
```
..\..\.venv\Scripts\python -m pytest -q tests/test_connecteur_duffel.py tests/test_connecteur_api_partenaire.py
64 passed, 6 warnings in 4.20s
```
Nouveau fichier d'intégration, premier passage : 2 échecs, tous deux des erreurs du test. Le chemin public
des vols est `/api/v1/offres/vols` (et non `/api/v1/vols`) ; sans lecture de la promotion, l'offre SEJ-005
de la page fictive devient valide (4 offres lues, pas 3), et elle n'a pas de capacité. Après correction :
```
..\..\.venv\Scripts\python -m pytest -q tests/test_collecte_lot2_pipeline.py
12 passed, 6 warnings in 0.79s
```
Suite complète, après les corrections ruff :
```
cd services\catalog; ..\..\.venv\Scripts\python -m pytest -q
253 passed, 25 warnings in 4.27s
```
236 + 17. Ruff : 11 alertes dans les nouveaux fichiers (ordre des imports, `noqa` inutiles, forme des
imports), corrigées par `--fix`, 0 restante. Les 9 alertes restantes dans les fichiers touchés existaient
déjà (8 × `B008` dans `app/collecte/routes.py`, `I001` dans `app/main.py`) ; non modifiées.

Critères du lot 2, vérifiés **sans appel à Duffel** :
1. **Vols visibles** : collecte `ok`, 1 vol publié (A1/A2 fusionnés au moins cher, B1 écarté pour sa
   correspondance, C1 en JPY sans taux), 180 DT (45 GBP × 4,0 TEST), 9 places estimées. Il est renvoyé par
   `GET /api/v1/offres/vols?depart=TUN&arrivee=DJE&jour=…` et par
   `GET /internal/flights/search?origine=TUN&destination=DJE&date=…` (direct, 9 places restantes, encore
   proposé pour 9 passagers).
2. **2e collecte sans doublon** : nouveaux `id` Duffel et prix + 5 GBP → `creees 0`, `mises_a_jour 1`,
   toujours 1 ligne `flights` et 1 `offres_importees`, prix 200 DT.
3. **Clé absente** : déjà couvert au §4 ; en plus, configuration sans `connecteur` ou avec un connecteur
   inconnu → collecte en `erreur`, aucune requête, rien en file.

Ni appel réel à Duffel, ni seed, ni indexer, ni `scripts/sources_api.py` lancé ; `.env` non touché ; aucune
donnée supprimée.

### 9.4 Métriques

| Mesure | Valeur |
|---|---|
| Nouveaux tests | 17 (12 d'intégration + 5 Duffel) |
| Suite catalog | 236 → 253 passed, 4,27 s |
| Réponse enregistrée rejouée par le pipeline | 4 offres reçues → 1 vol publié, 2 rejets connecteur, 1 tarif fusionné |
| 2e collecte | 0 créé, 1 mis à jour, 0 doublon |

### 9.5 Limites et points ouverts

- **Vols avec escale non pris en charge** : une offre Duffel avec correspondance ne peut pas devenir une seule
  ligne `flights` sans paraître directe. Elle est écartée quand `max_connexions = 0`. Pour l'accepter un jour :
  publier une ligne par segment (la recherche interne compose déjà les correspondances) ou ajouter une colonne
  d'escales. Avec `max_connexions = 1`, le problème revient : ne pas l'utiliser avant cette évolution.
- **Places estimées réécrites à chaque collecte** : la mise à jour remet `places_disponibles` à 9 et efface ce
  que les réservations ont décompté entre deux collectes. Boutheina proposera à Ons de garder les places
  existantes lors d'une mise à jour quand l'offre n'en fournit pas (changement à faire dans `pipeline.py`).
- **9 places est une estimation Voyara** affichée comme un nombre réel. `details.places_estimees` (dans
  `offres_importees.donnees`) permet de le savoir, mais `flights` n'a pas de colonne pour le montrer sur le site.
- **Rejets des connecteurs non comptés** dans `collectes.rejetees` : `executer_source` appelle `collecter()`
  et non `collecter_detaille()`. Les rejets n'apparaissent que dans les journaux. **Reporté au lot 6.**
- Date d'acceptation des conditions Duffel à compléter dans `preuve_autorisation` (encore « JJ/MM/2026 » ;
  sans effet tant que la source reste inactive).
- Les taux de change de la source sont fictifs (« TEST ») : à remplacer par les taux BCT datés avant tout
  essai réel.

### 9.6 À vérifier par moi

1. `cd services\catalog; ..\..\.venv\Scripts\python -m pytest -q` → `253 passed`.
2. Relire `app/collecte/sources/api/duffel_test_tun_dje.json`, et remplacer « JJ/MM/2026 » par la vraie date.
3. Avec ton accord : `..\..\.venv\Scripts\python scripts\sources_api.py` (écrit la source en base, inactive,
   sans collecter).
4. Transmettre à Ons : la ligne ajoutée dans `app/main.py`, le changement de `test_canal_sans_connecteur`, et la
   proposition de garder les places existantes lors d'une mise à jour.

### 9.7 Étape suivante recommandée

- Avec ton accord et les taux BCT : essai réel Duffel (§7.4), puis activation manuelle de la source et
  validation des vols par l'admin.
- Lot 6 : `collectes.rejetees` alimenté par `collecter_detaille()`, indicateurs par source.
- Avec Ons : places gardées lors d'une mise à jour ; avec l'équipe : prise en charge des vols avec escale.
