# Collecte · Lot 3 — Flux des partenaires

> Date : 2026-12-03 · Branche : collecte/lot-3-partenaires-v2 (sur collecte/lot-5-admin-v2) · Module(s) : collecte des offres (catalog), Espace prestataire (site client)

## 1. Objectif

Plan de collecte, §3, lot 3 :
- Espace prestataire étendu aux séjours et aux promotions ;
- import CSV/JSON avec un rapport d'erreurs ligne par ligne ;
- API partenaire, avec une clé par prestataire ;
- réutilisation de la modération existante ;
- textes en fr, en et ar.

Critères de « fini » (§4) :
- une offre modifiée chez un partenaire apparaît sur le site en moins d'un cycle de collecte ;
- une promotion expirée disparaît sans action manuelle.

**Historique.** Une première version datait du 27/11, sur la branche locale `collecte/lot-3-partenaires`, jamais poussée. Elle écrivait directement dans `stays` et `activities`, avec un statut `en_attente` sur les séjours et une source fictive n° 0, en attendant le lot 1. Ce lot **la reporte sur le socle d'Ons**. Tout passe par le pipeline et la file d'attente du lot 1 : la modération reste unique (choix validé par l'étudiant).

## 2. Réalisé

| Fichier | Créé / modifié | Rôle (une ligne) |
|---|---|---|
| `services/catalog/app/collecte/connecteurs/partenaire_import.py` | créé | lecture CSV (« ; » d'Excel, virgule décimale, BOM) et JSON, contrôle ligne par ligne, conversion en `OffreNormalisee`, modèles de fichier |
| `services/catalog/app/collecte/partenaires.py` | créé | une source `partenaire` par prestataire ; `importer` (connecteur → pipeline du lot 1 → journal `collectes` → rapport) ; clés d'API |
| `services/catalog/app/collecte/routes_partenaires.py` | créé | `/prestataire/import`, `/import/modele`, `/offres`, `/offres-importees`, `/cles`, `/api/offres` (X-Api-Key), promotion d'une activité |
| `services/catalog/app/collecte/modeles.py`, `migration.py` | modifiés | table `cles_api_prestataire` (empreinte SHA-256 seule) |
| `services/catalog/app/collecte/pipeline.py` | modifié (lot 1) | une activité publiée pour un prestataire lui est rattachée (`prestataire_id`) |
| `services/catalog/app/collecte/planificateur.py` | modifié (lot 1) | les sources `partenaire` ne sont jamais planifiées : elles reçoivent leurs offres |
| `services/catalog/app/promotions.py` | créé | `promo_active`, `prix_actuel`, `verifier_promo` (règles partagées), `PromoIn` |
| `services/catalog/app/schemas.py`, `travel_routes.py` | modifiés | `ActivityRead` et `StayRead` : promotion, `promo_active`, `prix_actuel` |
| `services/catalog/app/routers.py` | modifié | `/internal/activities/batch` : `prix` = prix du jour (le booking-service facture la promo), `prix_normal` |
| `services/catalog/app/main.py` | modifié | routeur des partenaires |
| `services/catalog/tests/test_collecte_partenaires.py` | créé | 15 tests de bout en bout (import → file → validation admin → mise à jour, clés, promotions, planificateur) |
| `services/catalog/tests/test_collecte_partenaire_import.py` | créé | 19 tests du connecteur et des promotions |
| `services/catalog/tests/test_collecte_socle.py` | modifié | le test du planificateur utilise une source `api` |
| `frontend/apps/client/src/views/ProviderSpacePage.tsx` | modifié | onglets séjour, import, API ; « Mes offres » : activités et offres envoyées (état, motif) |
| `frontend/apps/client/src/components/provider/*` | créés | `StayForm` (une ligne d'import), `ImportPanel`, `ApiKeysPanel`, `PromoEditor`, `ProviderUi` |
| `frontend/apps/client/src/components/offres/PromoPrice.tsx`, `features/offres/promo.ts` | créés | prix barré et badge de réduction, promotion active entre ses dates |
| `ActivityCard`, `BookingCard`, `OffreCards`, page activité, `features/catalog/api.ts`, `features/offres/api.ts` | modifiés | affichage de la promotion ; la réservation montre le prix du jour |
| `frontend/apps/client/src/features/prestataire/hooks.ts`, `rules.ts` | modifiés / créé | appels du flux, rapport, contrôle de promotion avant l'envoi |
| `frontend/packages/api/src/endpoints.ts`, `i18n/.../{fr,en,ar}/common.json` | modifiés | routes et textes |
| `frontend/apps/client/src/views/ProviderSpacePage.test.tsx` | créé | 4 tests de la page (API simulée) |

## 3. Choix techniques

### Une modération unique : la file d'attente du lot 1

- **Retenu :** toute offre d'un prestataire entre dans `offres_importees`.
  - Source en confiance « manuelle », le réglage par défaut : la nouvelle offre attend dans la file, que l'admin valide dans la page du lot 5.
  - Une offre déjà validée est mise à jour directement (prix, promotion) : c'est l'intérêt du flux.
- **Écarté : le statut `en_attente` sur les séjours (ma version du 27/11).** Il ajoutait une deuxième modération, une colonne et des filtres dans 5 routes publiques.
- **Conséquence :** le prestataire ne modifie plus un séjour par un formulaire de mise à jour. Il renvoie la même référence, par le formulaire, l'import ou l'API.

### Une source par prestataire, créée au premier envoi

- **Retenu :** une source `partenaire` par prestataire, avec `prestataire_id`, des champs prévus par Ons.
- **Bénéfices :** l'admin voit chaque prestataire dans le registre (lot 5). Il peut passer un partenaire fiable en confiance « auto ». Chaque envoi laisse une ligne `collectes`.

### Trois entrées, un seul chemin

- **Retenu :** le formulaire « Publier un séjour » envoie UNE ligne au format de l'import. L'import de fichier et l'API utilisent le même connecteur et le même pipeline.
- **Pourquoi :** les mêmes contrôles et les mêmes messages partout, et une seule chose à tester.

### Rapport ligne par ligne, y compris les refus du pipeline

Le rapport rassemble :
- les erreurs du fichier (champ manquant, type, promotion incohérente, référence en double) ;
- les erreurs ajoutées par le lot 3 :
  - catégorie inconnue, avec la liste des catégories, retrouvée sans tenir compte de la casse (le pipeline compare au nom exact) ;
  - référence déjà utilisée pour un autre type (la file du lot 1 a une ligne par source et par référence) ;
- les refus et les doublons du pipeline, avec le motif d'Ons et leur numéro de ligne.

### Clés d'API

- **Format :** une clé aléatoire de 256 bits, préfixe `vya_`. Seule l'empreinte SHA-256 est stockée.
- **Règles :** la clé est montrée une seule fois, 5 clés actives au plus, et la révocation garde l'historique.
- **Écarté : bcrypt.** Inutile pour un secret aléatoire de cette taille, qu'on ne devine pas par dictionnaire, et coûteux à chaque appel.

### Promotion calculée à la lecture

- **Retenu :** `promo_active` et `prix_actuel` sont calculés à la lecture. Le prix normal revient le lendemain de `promo_fin` sans aucune tâche. L'expiration du lot 1 efface ensuite les colonnes.
- **Réservations :** le booking-service lit `/internal/activities/batch` et facture donc le même prix que celui affiché.

### Deux ajustements du lot 1 (validés dans le plan)

- **Rattachement :** une activité publiée pour un prestataire lui est rattachée (`prestataire_id`). Elle apparaît dans « Mes activités », et il peut y poser une promotion.
- **Planificateur :** il ignore les sources `partenaire`. Sinon, chaque passage échouerait avec « aucun connecteur ».
- **Pas de rattachement pour les séjours :** `Stay` n'a pas de `prestataire_id` dans le lot 1, et je n'ai pas ajouté de colonne. Les séjours d'un prestataire se suivent par « Offres envoyées » (la file du lot 1).

## 4. Vérification

Base catalog temporaire vierge `revue_lot3` (créée puis supprimée). Ma base de dev a encore la table `sources_donnees` de ma version du 28/11 ; voir le rapport du lot 5, §6.

```
PS> $env:POSTGRES_DB="revue_lot3"; ..\..\.venv\Scripts\python -m pytest -q -p no:cacheprovider
FAILED tests/test_export_interne.py::test_modifie_depuis_sans_fuseau_est_utc
1 failed, 286 passed, 25 warnings in 3.84s
```

**Sur l'échec restant :** il existe aussi sur `main` avec une base vierge (31 passed, 1 failed sur les mêmes fichiers avant mes changements). Le test attend des données de démonstration.

**Sur le test d'Ons modifié :** `test_execution_journalisee_et_prochain_passage` échouait avec mes changements, comme prévu : sa source par défaut est `partenaire`, et ces sources ne sont plus planifiées. Le test passe maintenant sur une source `api`, avec un commentaire.

Service `ai`, inchangé :

```
PS> ..\..\.venv\Scripts\python -m pytest -q -p no:cacheprovider
775 passed, 1 skipped, 22 warnings in 31.39s
```

Site, dans `frontend` :

```
PS> npm run typecheck    (aucune erreur)
PS> npm test
 Test Files  6 passed (6)      Tests  38 passed (38)   # client
 Test Files  2 passed (2)      Tests  20 passed (20)   # admin
```

Mutations, toutes détectées, le code étant rétabli après chacune :

| Code cassé exprès | Résultat |
|---|---|
| le planificateur ne filtre plus les sources partenaires | 1 test en échec |
| la publication ne rattache plus l'activité au prestataire | 1 test en échec |
| la page n'affiche plus le motif d'un refus | 1 test en échec |

## 5. Métriques

Non applicable : c'est une fonctionnalité, sans modèle.

## 6. Limites, dette technique, risques

- **Séjours d'un prestataire :** ils ne sont pas rattachés au prestataire dans `stays`. Leur promotion se modifie en renvoyant l'offre (import, formulaire ou API), et non par le bouton « Promo » réservé aux activités.
- **Formulaire « Publier un séjour » :** sans référence saisie, une référence `form-…` est créée. Pour mettre l'offre à jour plus tard, le prestataire doit la reprendre dans « Offres envoyées ».
- **Pas de photo** par l'import ni par l'API : c'est un champ qui ne passe pas par `OffreNormalisee` côté partenaire.
- **Ancienne page admin de modération :** celle des séjours, de ma version du 27/11, n'est pas reprise. La modération se fait dans la file d'attente du lot 5.
- **Ma base de dev :** les tables de démo de ma version provisoire (28/11) doivent être supprimées pour essayer le flux en local. Voir le rapport du lot 5.
- **Captures d'écran :** aucune capture n'a été refaite. Celles du 27/11 montrent l'ancienne version.

## 7. À vérifier par moi

1. Avoir une base catalog créée par le lot 1, puis démarrer catalog, gateway et le site.
2. Se connecter avec un compte prestataire, puis aller dans l'Espace prestataire et l'onglet « Importer ».
3. Télécharger le modèle CSV, l'importer, et lire le rapport : 2 offres en attente.
4. Dans l'admin, aller dans la file d'attente, valider le séjour : il apparaît dans « Hébergements », avec son prix barré si la promotion est en cours.
5. Réimporter le même fichier avec un autre prix : le rapport indique « 1 mise à jour », et le site affiche le nouveau prix sans nouvelle validation.
6. Dans l'onglet « API », créer une clé, puis lancer l'exemple `curl` affiché. L'offre arrive dans « Offres envoyées ».
7. Passer le site en arabe : les messages d'erreur du serveur, en français, restent lisibles (`dir="auto"`).

## 8. Étape suivante recommandée

Lot 6, qualité et fraîcheur (Boutheina) : les indicateurs peuvent maintenant inclure les envois des partenaires (table `collectes`, source `partenaire`).

Côté serveur, il reste un correctif : la règle « accord daté » du scraping, voir le rapport du lot 5.
