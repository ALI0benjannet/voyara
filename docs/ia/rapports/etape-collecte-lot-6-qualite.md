# Collecte des offres — Lot 6 : qualité et fraîcheur

> Date : 2026-12-03 · Branche : collecte/lot-6-qualite · Module(s) : 2e source de données (service catalog) · Responsable : Boutheina Rjab

Plan de référence : `plan-collecte-offres.md` (§3, lot 6). Branche créée à partir de `main` (`f51c0b1`, PR n° 16
du lot 2 fusionnée). Périmètre réduit validé le 03/12/2026 (validation le lendemain) : la priorité entre canaux et
la colonne `rejets_connecteur` sont reportées (§8).

## 1. Objectif

Critères du plan : contrôles (prix > 0, dates cohérentes, promo < prix), déduplication entre canaux, indicateurs
chiffrés (âge moyen des offres, taux de rejet, doublons, offres expirées), notebook d'analyse, rapport.

Déjà fait avant ce lot, et non refait :
- le contrat `OffreNormalisee` refuse une promo ≥ prix, une fin de promo avant son début, des dates de promo sans
  prix promo ;
- `pipeline.controler` (Ons) vérifie les champs requis, le prix > 0, les offres déjà expirées et l'ordre des
  horaires de vol ;
- l'empreinte (`cle_metier`) repère la même offre d'une source à l'autre ; `expirer()` retire les offres expirées.

Ce lot ajoute les contrôles métier, le comptage des rejets des connecteurs, les indicateurs par source (dont les
doublons entre canaux) et leur analyse.

## 2. Réalisé

Quatre commits, un par étape, chacun livrable avec ses tests.

| Fichier | Créé / modifié | Propriétaire | Rôle (une ligne) |
|---|---|---|---|
| `services/catalog/app/collecte/qualite.py` | créé | Boutheina | 8 contrôles métier, motifs lisibles, `tous_les_motifs` pour mesurer l'effet de chacun. |
| `services/catalog/app/collecte/qualite_seuils.toml` | créé | Boutheina | Seuils et interrupteurs (prix par type, remise, dates, villes, promo sans fin). |
| `services/catalog/app/collecte/referentiel_villes.json` | créé | Boutheina | 24 chefs-lieux de gouvernorat et lieux touristiques. |
| `services/catalog/app/collecte/indicateurs.py` | créé | Boutheina | Indicateurs par source à un instant donné, doublons entre canaux. |
| `services/catalog/app/collecte/routes_qualite.py` | créé | Boutheina | `GET /api/v1/collecte/indicateurs` (admin). |
| `services/catalog/scripts/controles_qualite.py` | créé | Boutheina | `--rejouer` : effet de chaque contrôle sur les offres déjà collectées, en lecture seule. |
| `services/catalog/scripts/indicateurs_collecte.py` | créé | Boutheina | CSV des indicateurs : `--base` (lecture seule) ou `--demo`. |
| `services/catalog/scripts/demo_qualite.py` | créé | Boutheina | Semaine simulée dans une transaction annulée, comptes vérifiés. |
| `services/catalog/scripts/donnees_demo/api_partenaire/*.json` | créé | Boutheina | Copie des pages fictives du lot 2 réservée à la démo, avec type, description et localisation des offres valides (pages des tests inchangées). |
| `notebooks/06_qualite_collecte.ipynb` | créé | Boutheina | Analyse exécutée (sorties visibles), lit seulement les CSV. |
| `docs/ia/resultats/collecte_*.csv`, `collecte_indicateurs.md` | créés | Boutheina | 8 fichiers de résultats de la démo. |
| `services/catalog/tests/test_collecte_qualite.py` | créé | Boutheina | 27 tests. |
| `services/catalog/tests/test_collecte_rejets_connecteur.py` | créé | Boutheina | 4 tests. |
| `services/catalog/tests/test_collecte_indicateurs.py` | créé | Boutheina | 21 tests (dont la démo). |
| `services/catalog/tests/test_collecte_lot2_pipeline.py` | modifié | Boutheina | `lues` et `rejetees` comptent désormais les rejets du connecteur. |
| `services/catalog/app/collecte/pipeline.py` | modifié (+3 lignes) | Ons | `traiter()` : import, contexte chargé une fois, `controler(...) or controler_qualite(...)`. |
| `services/catalog/app/collecte/planificateur.py` | modifié (+10 lignes) | Ons | `executer_source` : `collecter_detaille()` si disponible, rejets du connecteur comptés et journalisés. |
| `services/catalog/app/main.py` | modifié (+2 lignes) | Ons | Inclusion du routeur des indicateurs. |

Non modifiés : `doublon_existant`, `routes.py`, `modeles.py`, `migration.py`, `contrat.py`, `sources_scraping.py`.

## 3. Choix techniques

- **Contrôles dans un module à moi, appelés après ceux d'Ons.** `controler(offre) or controler_qualite(...)` :
  les motifs du lot 1 passent en premier (testé). Les référentiels sont chargés une fois par collecte
  (`ContexteQualite.charger`), pas à chaque offre.

| Contrôle | Règle | Motif (exemple) | Par défaut |
|---|---|---|---|
| `dates` | collecte > instant + 60 min ; validité > collecte + 400 j | « validité au-delà de 400 jours après la collecte (…) » | actif |
| `aeroports` | code absent de la table `aeroports` (vols ; voitures si `details.aeroport`) | « aéroport inconnu du référentiel : XXX » | actif |
| `vol` | départ > instant + 330 j ; durée réelle (fuseaux du référentiel) < 20 min ou > 20 h | « durée de vol aberrante (0 h 10) » | actif |
| `prix` | hors [min ; max] par type (séjour 20–3 000 DT/nuit, activité 0–2 000, vol 40–10 000, voiture 20–2 000/jour, transfert 5–3 000) | « prix de 9500 DT hors des bornes pour un(e) séjour (20–3000 DT par nuit) » | actif |
| `remise` | remise > 80 % | « remise de 90 % au-delà du maximum (80 %) » | actif |
| `promo_validite` | début ou fin de promo après `valide_jusqu_au` | « promotion (fin le 01/03/2027) après la fin de validité de l'offre (09/01/2027) » | actif |
| `promo_sans_fin` | promo sans `promo_fin` | « promotion sans date de fin » | **désactivé** |
| `ville` | ville absente du référentiel, des villes des aéroports et du catalogue | « ville inconnue : Atlantide » | **désactivé** |

- **Deux contrôles désactivés, et pourquoi.**
  - *Promotion sans date de fin* : la décision initiale était « rejet ». Avant de coder, j'ai vérifié les sources
    de scraping d'Ons : Traveltodo et Carthage Land (Hammamet, Tunis) publient des promotions **sans date de
    fin** (par exemple Djerba Plaza, 96 DT au lieu de 135, `promo_fin = None`). Le rejet aurait écarté toutes
    leurs offres en promotion. Décision du 03/12 : contrôle codé, testé, désactivé (`exiger_date_fin = false`).
  - *Ville inconnue* : désactivé tant qu'Ons n'a pas lancé `scripts/controles_qualite.py --rejouer` sur ses
    199 hébergements et 38 activités. Le poste de Boutheina n'a aucune donnée de collecte (0 source, 0 offre
    importée, vérifié en lecture seule), donc le calibrage ne peut pas se faire ici.
- **Seuils dans un TOML** (`qualite_seuils.toml`), comme les poids du module 3 : modifiables sans toucher au code.
  Les bornes de prix sont larges, tirées du catalogue du 03/12 (séjours 95–560, activités 15–320, vols
  179–1 902, voitures 90–390, transferts 15–650). Les activités gratuites (0 DT) restent acceptées.
- **Les séjours n'ont pas de dates de séjour** (ni `stays` ni le contrat) : pour eux, « dates cohérentes » se
  limite à la validité et à la promotion.
- **Rejets des connecteurs.** `executer_source` appelle `collecter_detaille()` quand le connecteur l'offre (lot 2 :
  Duffel, API partenaire, aiguilleur), sinon `collecter()` (scraping, inchangé). `lues` = offres transmises au
  pipeline + éléments écartés par le connecteur, et `rejetees` les compte aussi : le taux `rejetees / lues` reste
  cohérent. Les motifs vont dans les journaux (`logger.info`), sans nouvelle colonne (décision du 03/12).
- **Indicateurs « à un instant donné ».** `calculer(db, instant, fenetre_jours, source_ids)` ignore les collectes
  postérieures à `instant`, ce qui permet de rejouer la fraîcheur relevé par relevé (démo, toutes les 6 h).
  - Retard : source **active** sans collecte réussie depuis plus de 2 × `frequence_min` (depuis sa création si elle
    n'a jamais réussi). Une source inactive n'est jamais en retard.
  - Offres expirées comptées dans le catalogue, par source : `collectes.expirees` compte toutes les sources à la
    fois (`expirer()` est global).
  - Motifs regroupés par famille : valeurs chiffrées retirées (« prix de N DT hors des bornes pour un(e) séjour ») ;
    pour une erreur du contrat sur toute l'offre (« objet : prix promo … »), la famille est le message, pas
    « objet » (défaut trouvé le 03/12 en corrigeant la démo, §9).
  - Doublons entre canaux : même empreinte, offres non rejetées, chez des sources de canaux différents.
- **Route et script.** La route admin sert la page « Sources & collectes » du lot 5 (le gateway relaie déjà
  `/api/v1/collecte`). Le script écrit les CSV : `--base` en `SET TRANSACTION READ ONLY`, `--demo` dans une
  transaction annulée.
- **Démo reproductible.** Semaine fixe du 01/12 au 08/12/2026 : la réponse Duffel enregistrée (départ le 09/12)
  reste valable sans décalage. Le scraping date ses offres avec l'heure réelle (`scraping.maintenant`, non
  injectable) : pendant la démo seulement, elle est remplacée par l'heure simulée (`mock.patch.object`). Toutes les
  sources sont en confiance « auto », pour que les offres soient publiées et que les doublons soient visibles.

## 4. Vérification

Environnement : Windows 11, `.venv` Python 3.11.9, Postgres démarré (`docker compose up -d postgres`). Base
`voyara_catalog` réelle, transaction annulée à la fin de chaque test ; garde-fou réseau dans les fichiers concernés.

Référence au départ de la branche :
```
cd services\catalog; ..\..\.venv\Scripts\python -m pytest -q
253 passed
```
Étape 1 (contrôles). Premier passage des tests : 1 échec, le format du pourcentage (« 83% » au lieu de « 83 % »),
corrigé dans le code. Puis :
```
280 passed, 25 warnings in 4.37s
```
Étape 2 (rejets des connecteurs) :
```
284 passed, 25 warnings in 5.00s
```
Étape 3 (indicateurs). Premier passage : 3 échecs, ma regex des familles retirait aussi le « (e) » de « un(e) » ;
corrigée (seules les parenthèses qui contiennent un chiffre sont retirées). Puis :
```
303 passed, 26 warnings in 7.71s
```
Étape 4, suites complètes (avant la correction de la démo, §9) :
```
cd services\catalog; ..\..\.venv\Scripts\python -m pytest -q
304 passed, 26 warnings in 12.91s
cd gateway; ..\.venv\Scripts\python -m pytest -q
4 passed in 2.35s
```
253 + 51 (27 qualité, 4 rejets du connecteur, 20 indicateurs). Ruff sur les fichiers créés ou modifiés : 0 alerte
(après `--fix`).

Démo (sortie réelle, lignes de journal retirées) :
```
cd services\catalog; ..\..\.venv\Scripts\python scripts\indicateurs_collecte.py --demo
Démo : 49 collectes simulées du 01/12 au 08/12, 6 offres publiées au 08/12, taux de rejet 0.61
Comptes des tables identiques avant et après : sources_donnees 0, collectes 0, offres_importees 0, stays 27, flights 632, activities 95, car_rentals 35, transfers 32, categories 5, aeroports 14
CSV et collecte_indicateurs.md écrits dans C:\Users\LENOVO\Voyara\docs\ia\resultats
```
Notebook exécuté avec `jupyter nbconvert --execute --inplace` : 8 cellules de code sur 8, aucune erreur. Les
3 graphiques ont été relus à l'image ; corrigés : seuils de retard superposés, points d'âge identiques cachés,
libellé chevauchant une courbe.

Ni appel réseau, ni seed, ni indexer, ni écriture gardée en base ; `.env` non touché ; aucune donnée supprimée.

## 5. Métriques

Jeu de données : démo de 7 jours (`docs/ia/resultats/collecte_indicateurs.md`), sources enregistrées ou construites.
Indicateurs au 08/12/2026 00:00, fenêtre de 7 jours (la collecte Duffel du 01/12 00:00 est à la limite et hors
fenêtre : 48 collectes vues pour 49 jouées).

| Source | Canal | Collectes (erreurs) | Lues | Taux de rejet | Taux de doublons | Publiées | Doublons entre canaux | En retard |
|---|---|---|---|---|---|---|---|---|
| Traveltodo (page enregistrée) | scraping | 7 (0) | 14 | 0,0 % | 0,0 % | 2 | 2 | non |
| Agence partenaire (CONSTRUIT) | partenaire | 7 (0) | 56 | 37,5 % | 25,0 % | 3 | 2 | non |
| Duffel (réponse enregistrée) | api | 27 (12) | 45 | 66,7 % | 0,0 % | 1 | 0 | non |
| API partenaire fictive (après correction, §9) | api | 7 (0) | 49 | 57,1 % | 0,0 % | 3 | 0 | non |

- **Retard** : Duffel en retard sur 11 relevés, du 03/12 12:00 au 06/12 00:00. Dernière réussite le 02/12 à 18:00,
  seuil 12 h, rattrapage au premier passage réussi du 06/12.
- **Effet des contrôles** (offres distinctes reçues) : prix 1, remise 1, promo sans fin 2 (désactivé ; dont
  l'offre en promotion de Traveltodo), autres 0.
- **Rejets du connecteur désormais comptés** : Duffel 16 + 16 (devise JPY, correspondance), API fictive 4 × 7
  (sans prix, référence en double, pas un objet JSON, promotion supérieure au prix), agence 7.

## 6. Limites, dette technique, risques

- **Données simulées** : les vrais ordres de grandeur ne sont pas mesurés, faute de données de collecte sur ce
  poste. Ons doit lancer `indicateurs_collecte.py --base` et `controles_qualite.py --rejouer` sur le sien.
- **Deux contrôles désactivés** (promo sans fin, ville) : leur activation dépend de ce calibrage.
- **Doublons entre canaux détectés, pas arbitrés** : le pipeline garde la première offre publiée. Dans la démo,
  c'est l'offre de **scraping** qui reste et celle du **partenaire** qui passe en doublon, l'inverse de la priorité
  voulue (§8).
- **Motifs des rejets du connecteur non conservés en base** : seulement dans les journaux (et les CSV de la démo).
  La route des indicateurs ne montre donc que les motifs du pipeline.
- **L'empreinte n'a pas été changée** : les doublons d'activités entre sites (titres différents) peuvent passer
  inaperçus. À mesurer sur les données réelles avant de toucher à `cle_metier`.
- **Horloge du scraping non injectable** : la démo la remplace par `mock.patch`. Un paramètre `maintenant` dans
  `ConnecteurScraping` serait plus propre (code d'Ons).
- **Seuils de prix larges** : ils écartent les erreurs grossières (prix × 100, prix à 1 DT), pas les prix
  simplement inhabituels. Un contrôle relatif à la médiane par type et par ville est une piste.

## 7. À vérifier par moi

1. `cd services\catalog; ..\..\.venv\Scripts\python -m pytest -q` → `304 passed` ; `cd gateway; … pytest -q` → `4 passed`.
2. Ouvrir `notebooks/06_qualite_collecte.ipynb` (sorties déjà visibles) et `docs/ia/resultats/collecte_indicateurs.md`.
3. Rejouer la démo : `..\..\.venv\Scripts\python scripts\indicateurs_collecte.py --demo` → mêmes chiffres, et la
   ligne « Comptes des tables identiques avant et après ».
4. Transmettre à Ons :
   - les 3 lignes dans `pipeline.traiter`, les 10 dans `executer_source`, les 2 dans `app/main.py` ;
   - la demande de lancer sur son poste `scripts\controles_qualite.py --rejouer --csv controles.csv` et
     `scripts\indicateurs_collecte.py --base --sortie <dossier>` (lecture seule), pour décider d'activer
     `villes.actif` et `promotion.exiger_date_fin`.
5. Avec l'admin connecté : `GET /api/v1/collecte/indicateurs` par le gateway.

## 8. Suite (reporté) et étape suivante

Reporté le 03/12/2026, à faire après la validation :

- **Priorité entre canaux** (saisie manuelle > partenaire > api > scraping) :
  - `arbitrer_doublon(db, source, offre, emp)` dans `qualite.py`, à la place de l'appel à `doublon_existant`
    dans `traiter()`. Une offre de rang plus bas déjà publiée est **retirée** (mêmes marques que l'expiration,
    sans rien supprimer) et sa ligne passe en `doublon` avec le motif « remplacée par la source n° X (canal
    partenaire, prioritaire) ». À rang égal, la première publiée reste. Si la prioritaire disparaît, l'autre est
    republiée à sa collecte suivante ;
  - **changement de `doublon_existant` (Ons)** : limiter la recherche dans le catalogue aux saisies manuelles
    (`source_id IS NULL`). Sinon la ligne retirée de l'ancienne source bloquerait la nouvelle ; les autres sources
    sont déjà couvertes par l'empreinte dans `offres_importees` ;
  - **arbitrage dans la route `valider`** (`routes.py`, Ons) avant `publier()`, sinon une offre partenaire validée à
    la main s'ajoute à l'offre de scraping déjà publiée ;
  - tests prévus (`test_collecte_priorite.py`) : dans les deux ordres d'arrivée, même canal, saisie manuelle,
    retour après expiration de la prioritaire, validation par l'admin, aucune suppression.
- **Colonne `collectes.rejets_connecteur`** (JSONB, 100 motifs au plus) : +1 colonne dans `modeles.py`, +1
  instruction idempotente dans `migration.py` (Ons). Elle permettrait à la route des indicateurs de montrer aussi
  les motifs du connecteur.

Étape suivante recommandée : calibrage sur les données d'Ons, puis activation des deux contrôles désactivés ; la
priorité entre canaux ensuite, avec l'accord d'Ons sur `doublon_existant`.

## 9. Correction de la démo (03/12/2026)

**Constat** : dans la première démo, l'API partenaire fictive était à **100 % de rejet**, et pas seulement à cause
de données voulues. Sur les 7 éléments lus à chaque collecte :
- 3 étaient volontairement invalides (sans prix, référence en double, pas un objet JSON) ;
- les 4 autres étaient rejetés par le pipeline pour « champs manquants pour un(e) sejour : type, description,
  localisation ». La configuration de la démo, reprise du test du lot 2, ne décrivait pas ces champs, et les pages
  fictives ne les contenaient pas.

La promotion n'était pas lue non plus, donc SEJ-005 (promotion supérieure au prix) n'était pas reconnu.

**Correction (configuration de la démo seulement ; connecteur et pipeline inchangés)** :
- le connecteur API partenaire n'accepte pas de valeur fixe dans `details` (seulement des chemins). J'ai donc créé
  une copie des pages réservée à la démo, `scripts/donnees_demo/api_partenaire/`, avec type, description et
  localisation des offres valides (et la capacité de SEJ-005). Les pages de `tests/donnees/api_partenaire/` ne
  changent pas, et les éléments invalides sont gardés tels quels ;
- la configuration de la démo lit maintenant `type`, `description`, `localisation`, `capacite`, `classement`, la
  promotion (`promo.prix`, `promo.debut`, `promo.fin`), `fin_validite` et `lien` ;
- `collecte_indicateurs.md` et le notebook expliquent en une phrase la différence de comptage : les rejets du
  connecteur sont additionnés sur les collectes, ceux du pipeline sont l'état actuel de chaque offre.

**Défaut trouvé au passage** (code des indicateurs du lot 6) : le rejet de SEJ-005 tombait dans la famille
« objet ». Le motif du contrat commence par `objet : prix promo …`, et je coupais au premier « : ». Corrigé dans
`famille_motif`, avec un cas de test.

**Résultat, à chaque collecte** : 7 éléments lus, 4 écartés par le connecteur (les 3 voulus et SEJ-005 pour
« prix promo supérieur ou égal au prix normal »), 3 offres publiées (SEJ-001, SEJ-002, SEJ-004 ; créées le
01/12, mises à jour ensuite).

| Source | Lues | Rejetées | Taux de rejet | Publiées au 08/12 |
|---|---|---|---|---|
| API partenaire fictive, avant | 49 | 49 | 100,0 % | 0 |
| API partenaire fictive, après | 49 | 28 | 57,1 % | 3 |

Démo relancée (sortie réelle, lignes de journal retirées) :
```
cd services\catalog; ..\..\.venv\Scripts\python scripts\indicateurs_collecte.py --demo
Démo : 49 collectes simulées du 01/12 au 08/12, 9 offres publiées au 08/12, taux de rejet 0.482
Comptes des tables identiques avant et après : sources_donnees 0, collectes 0, offres_importees 0, stays 27, flights 632, activities 95, car_rentals 35, transfers 32, categories 5, aeroports 14
CSV et collecte_indicateurs.md écrits dans C:\Users\LENOVO\Voyara\docs\ia\resultats
```
Notebook réexécuté : 8 cellules de code sur 8, aucune erreur, graphiques relus. Tests :
```
cd services\catalog; ..\..\.venv\Scripts\python -m pytest -q
305 passed, 26 warnings in 22.46s
```
304 + 1 (famille « objet »). Le test de la démo vérifie maintenant 49 lues, 28 rejetées, 3 publiées et les
4 familles de motifs de cette source. Ruff : 0 alerte.

Les autres sources ne changent pas (Traveltodo 0 %, agence 37,5 %, Duffel 66,7 %, retard de Duffel du 03/12 12:00
au 06/12 00:00, 2 offres communes partenaire/scraping). Le taux de rejet global passe de 0,61 à 0,482, et le
nombre d'offres publiées au 08/12 de 6 à 9.
