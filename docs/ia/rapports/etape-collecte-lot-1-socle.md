# Collecte des offres — Lot 1 : socle de collecte

> Date : 2026-12-02 · Branche : collecte/lot-1-socle (à partir de `collecte/lot-1-contrat` de Boutheina) ·
> Service : catalog · Plan : [plan-collecte-offres.md](../plan-collecte-offres.md) · Responsable : Ons

## 1. Objectif

Donner au catalogue une **deuxième source de données** que l'administrateur n'a pas à saisir à la main :
les offres (activités, séjours, vols, voitures, transferts, promotions) arrivent par des connecteurs
(API officielles, flux des partenaires, scraping autorisé), passent des contrôles, et sont publiées,
mises à jour ou retirées automatiquement.

Critère de « fini » du lot 1 (plan §3) : contrat `OffreNormalisee` / `Connecteur`, tables
`sources_donnees` / `collectes` / `offres_importees`, colonnes de provenance et de promo par migration
idempotente, pipeline normalisation → déduplication → publication → expiration, planificateur.

## 2. Réalisé

| Fichier | Créé / modifié | Rôle (une ligne) |
|---|---|---|
| `services/catalog/app/collecte/contrat.py` | repris (Boutheina) | `OffreNormalisee`, `SourceDonnees`, `Connecteur` — inchangé, le lot s'appuie dessus |
| `services/catalog/app/collecte/modeles.py` | créé | Tables `sources_donnees` (registre, preuve d'autorisation, confiance, fréquence), `collectes` (journal), `offres_importees` (file d'attente) |
| `services/catalog/app/models.py` | modifié | `ProvenanceMixin` sur les 5 tables d'offres : `source_id`, `ref_externe`, `source_url`, `collecte_le`, `valide_jusqu_au`, `prix_promo`, `promo_debut`, `promo_fin` |
| `services/catalog/app/collecte/migration.py` | créé | 55 instructions `ADD COLUMN IF NOT EXISTS` / index, unicité partielle `(source_id, ref_externe)` |
| `services/catalog/scripts/add_collecte_offres.py` | créé | Migration d'une base existante, dans une transaction |
| `services/catalog/app/collecte/pipeline.py` | créé | Contrôles, empreinte, doublons, file d'attente, publication (création / mise à jour), expiration |
| `services/catalog/app/collecte/planificateur.py` | créé | Registre des connecteurs par canal, exécution journalisée d'une source, passe planifiée, tâche de fond |
| `services/catalog/app/collecte/routes.py` | créé | `/api/v1/collecte/*` (admin) : sources, lancement, historique, validation / rejet |
| `services/catalog/app/main.py`, `app/config.py` | modifiés | Migration au démarrage, tâche de fond si `COLLECTE_AUTO`, routes montées |
| `gateway/app/main.py` | modifié | Préfixe `/api/v1/collecte` routé vers catalog |
| `services/catalog/tests/conftest.py` | modifié | La base de test reçoit la migration (idempotente) |
| `services/catalog/tests/test_collecte_socle.py` | créé | 22 tests sur la base réelle (transaction annulée) |

## 3. Choix techniques

- **Expiration par les champs existants** (`actif = false`, `disponible = false`, `places_disponibles = 0`,
  `statut = "expiree"`) · alternative : un nouveau champ `expiree` filtré partout · écartée : il aurait
  fallu modifier toutes les routes publiques et internes (et l'export lu par le moteur IA). Avec les
  champs existants, une offre expirée disparaît du site **et** du moteur IA sans toucher une route.
- **Mise à jour par `(source_id, ref_externe)`** avec un index unique partiel (`WHERE source_id IS NOT
  NULL`) · alternative : comparer les titres · écartée : un titre change, la référence du partenaire non ;
  l'index partiel laisse les offres saisies à la main (sans source) hors de la contrainte.
- **Empreinte SHA-256 de la clé métier** pour la déduplication entre canaux · alternative : comparaison
  floue des titres · écartée pour ce lot (faux positifs) ; les doublons évidents sont aussi détectés face
  aux offres manuelles (vol : même numéro + même départ ; séjour : même nom). La déduplication fine est
  le lot 6 (Boutheina).
- **Confiance par source** : `auto` publie directement, `manuelle` place en file d'attente (l'admin valide
  ou rejette avec un motif) · c'est la file que la page admin du lot 5 (Ghayth) affichera.
- **Une source en panne n'arrête rien** : collecte en `erreur` avec le message, `begin_nested` pour un
  tout-ou-rien des offres d'une collecte, prochaine exécution planifiée quand même.
- **Aucun secret en base** : la configuration d'une source refuse toute clé dont le nom évoque un secret ;
  seul `cle_env` (le **nom** de la variable d'environnement) est accepté.
- **Pas d'Alembic dans catalog** : migration idempotente comme `add_tags_ia_columns.py` et
  `add_transport_ia.py`, appliquée aussi au démarrage pour que les bases des collègues ne cassent pas.
- **Collecte automatique désactivée par défaut** (`COLLECTE_AUTO=false`) pour ne pas charger les postes de
  développement ; le bouton « Lancer maintenant » suit le même chemin que la passe planifiée.

## 4. Vérification

```powershell
cd services\catalog; ..\..\.venv\Scripts\python scripts\add_collecte_offres.py   # lancé deux fois
```
```
Socle de collecte en place : 3 tables, 55 instructions idempotentes sur 5 tables d'offres.
Socle de collecte en place : 3 tables, 55 instructions idempotentes sur 5 tables d'offres.
```
```powershell
cd services\catalog; ..\..\.venv\Scripts\python -m pytest tests\test_collecte_socle.py
```
```
22 passed, 7 warnings in 6.29s
```
```powershell
cd services\catalog; ..\..\.venv\Scripts\python -m pytest     # suite complète (avec le lot 4)
cd gateway; ..\.venv\Scripts\python -m pytest
```
```
170 passed, 25 warnings in 10.31s
4 passed in 6.68s
```
Avant ce lot, la suite catalog comptait 115 tests : tous passent toujours. `ruff` : « All checks passed! »
sur les fichiers du lot (B008 ignoré : `Depends` en paramètre est la convention FastAPI du dépôt, 67
occurrences existantes). Les avertissements sont les `on_event` dépréciés déjà présents dans `main.py`.

## 5. Métriques

- 3 tables, 8 colonnes × 5 tables d'offres, 55 instructions idempotentes.
- 22 tests : migration rejouée, publication puis mise à jour sans doublon, file d'attente + validation par
  la route, rejet avec motif, 6 contrôles de base, catégorie inconnue, doublon entre sources et face à une
  offre manuelle, expiration (offres, promos, vol → 0 place) sans toucher aux offres manuelles, journal
  d'exécution, panne de connecteur, routes réservées à l'admin, refus des secrets.
- Jeu de données : offres fictives construites dans les tests (aucune donnée réelle d'agence).

## 6. Limites, dette technique, risques

- Une activité importée doit nommer une **catégorie existante** ; sinon elle est rejetée avec le motif
  (pas de création automatique de catégorie).
- Les textes `*_en` / `*_ar` ne sont pas remplis par la collecte (repli sur le français, comme le reste du
  catalogue).
- La déduplication entre canaux repose sur une clé exacte ; la version floue et les indicateurs de
  fraîcheur sont le lot 6.
- La tâche de fond vit dans le processus catalog : avec plusieurs instances en production, il faudrait un
  verrou (une seule instance planifie). Hors périmètre de la démo.
- Le moteur IA lit l'export de catalog : il ne voit déjà plus les offres expirées (champs existants) ; la
  vérification complète est le lot 7 (Ali).

## 7. À vérifier par moi

1. `docker compose up -d postgres`, puis `.\scripts\dev.ps1`.
2. `cd services\catalog; ..\..\.venv\Scripts\python scripts\add_collecte_offres.py` → le message ci-dessus.
3. Swagger catalog `http://localhost:8002/docs`, section « Collecte des offres (admin) », avec un jeton admin :
   `POST /api/v1/collecte/sources` (canal `partenaire`, confiance `manuelle`), puis `GET /api/v1/collecte/sources`.
4. Essayer `"configuration": {"api_key": "x"}` → 422 « secret interdit ».
5. `POST /api/v1/collecte/sources/{id}/lancer` → collecte en `erreur` « aucun connecteur pour le canal
   « partenaire » » (normal tant que le lot 3 n'est pas fusionné) ; `GET /api/v1/collecte/collectes` la montre.

## 8. Étape suivante recommandée

Lots parallèles sur ce socle : 2 (connecteurs API, Boutheina), 3 (flux partenaires, Ghayth), 4 (scraping,
Ons — fait, voir [etape-collecte-lot-4-scraping.md](etape-collecte-lot-4-scraping.md)). Puis lot 5 (page
admin) qui consomme les routes `/api/v1/collecte/*`, lot 6 (qualité) et lot 7 (avenant ADR-007).
