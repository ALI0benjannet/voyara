# Plan — 2e source de données : offres toujours à jour

> Équipe TravelMinds · proposition du 2026-11-27 · à valider en équipe avant de coder (règle de `CLAUDE.md`)

## 1. Objectif

Aujourd'hui, les offres de Voyara (séjours, vols, voitures, transferts, activités) viennent des **seeds de démo** :
elles ne bougent pas. Objectif : une **2e source** qui garde à jour les **offres, les promos et les dates exactes**,
de façon légale et reproductible, sans casser le moteur IA (qui lit déjà catalog en direct).

Trois canaux, du plus fiable au plus limité :

| Canal | Exemple | Pourquoi |
|---|---|---|
| **A. Flux des partenaires** | Une agence ou un hôtel publie ses offres et promos dans l'Espace prestataire (formulaire, import CSV/JSON, ou API avec clé) | Source principale : données exactes, fournies par leur propriétaire, aucun risque juridique |
| **B. API officielles** | Vols via **Duffel** (mode test gratuit) ; autres API partenaires si un accord est obtenu | Données structurées et stables. Amadeus a fermé son portail gratuit le 17/07/2026 : écarté |
| **C. Scraping autorisé** | Site d'une agence partenaire qui a donné son accord écrit, ou dont les CGU et le `robots.txt` le permettent | Complément pour les partenaires sans API ni fichier |

Le scraping de sites qui l'interdisent (Booking, Expedia, compagnies aériennes, TripAdvisor…) reste **exclu**,
comme décidé au cadrage (étape 0). Ce plan **complète** cette décision : un avenant à l'ADR-007 est prévu (lot 7).

## 2. Architecture (dans le service `catalog`, propriétaire des offres)

```
 Partenaires (formulaire, CSV/JSON, API)  ─┐
 API officielles (Duffel…)                 ├─► Connecteurs ─► OffreNormalisee ─► contrôles + déduplication
 Sites autorisés (scraping poli)          ─┘                                          │
                                                                                      ▼
                                       table offres_importees (en attente) ─► validation admin / auto
                                                                                      │
                                                                                      ▼
                         tables existantes (stays, flights, car_rentals, transfers, activities)
                         + provenance + promo + expiration ─► site, admin, moteur IA (inchangés)
```

- **Registre des sources** (`sources_donnees`) : nom, canal (partenaire / api / scraping), URL, fréquence,
  preuve d'autorisation (pour le scraping), statut, dernier passage, prochaine exécution.
- **Journal des collectes** (`collectes`) : début, fin, nombre d'offres lues / créées / mises à jour / expirées / rejetées, erreurs.
- **File d'attente** (`offres_importees`) : chaque offre collectée, normalisée, avec son état
  (`en_attente`, `publiee`, `rejetee`, `doublon`). Une source « de confiance » peut publier automatiquement.
- **Colonnes ajoutées** aux 5 tables d'offres (migration idempotente, comme `add_transport_ia.py`) :
  `source_id`, `ref_externe`, `source_url`, `collecte_le`, `valide_jusqu_au`, et pour les promos
  `prix_promo`, `promo_debut`, `promo_fin`.
- **Expiration automatique** : une offre dont `valide_jusqu_au` est passé, ou une promo dont `promo_fin` est
  passée, disparaît du site sans intervention.
- **Planification** : chaque source a sa fréquence (ex. vols toutes les 6 h, séjours chaque nuit) ; bouton
  « Lancer maintenant » dans l'admin. Désactivée par défaut en dev (`COLLECTE_AUTO=false`).
- **Contrat commun** : chaque connecteur renvoie une liste d'`OffreNormalisee` (schéma Pydantic unique). C'est
  ce contrat qui permet de travailler en parallèle.

### Règles du scraping autorisé (non négociables)

1. Le site est dans le registre **avec la preuve d'autorisation** (accord écrit archivé, ou CGU relues et datées).
2. `robots.txt` vérifié automatiquement **à chaque passage** ; arrêt si la page est interdite.
3. Robot identifié (`User-Agent: VoyaraBot (+contact de l'équipe)`), **une requête toutes les 5 s au plus**, arrêt sur 403 / 429.
4. Pages publiques seulement : jamais de connexion, de contournement de captcha ou d'anti-robot.
5. Données d'offre uniquement (prix, dates, places, promo) : aucune donnée personnelle.
6. Chaque offre garde son `source_url` et sa date de collecte.

## 3. Répartition des tâches

Échelle d'effort de `plan.md` : **S** ≤ ½ j · **M** 1–2 j · **L** ≥ 3 j. Une branche et un rapport (`docs/ia/rapports/`) par lot.

| Lot | Contenu | Responsable | Effort | Dépend de |
|---|---|---|---|---|
| **1. Socle de collecte** | Schéma `OffreNormalisee`, interface `Connecteur`, tables `sources_donnees` / `collectes` / `offres_importees`, colonnes de provenance et de promo (migration idempotente), pipeline normalisation → déduplication → publication → expiration, planificateur | **Ons** | L | — (à livrer en premier : le contrat dès le J1) |
| **2. Connecteurs API officielles** | Connecteur Duffel (vols, mode test), connecteur générique « API partenaire » (JSON avec clé), conversion des devises et des aéroports vers le référentiel `aeroports` | **Boutheina** | M | Contrat du lot 1 |
| **3. Flux des partenaires** | Espace prestataire étendu aux séjours et aux promos, import CSV/JSON avec rapport d'erreurs ligne par ligne, API partenaire (clé par prestataire), réutilisation de la modération existante, textes fr / en / ar | **Ghayth** | L | Contrat du lot 1 |
| **4. Scraping autorisé** | Connecteur de scraping « poli » (règles du §2), vérification `robots.txt`, extracteurs par site (1 ou 2 sites partenaires pour la démo), tests sur pages enregistrées (aucun accès réseau en test) | **Ons** | M | Lot 1 |
| **5. Admin « Sources & collectes »** | Page admin : registre des sources (ajout, autorisation, fréquence), historique des collectes, file des offres en attente (valider / rejeter), bouton « Lancer maintenant » | **Ghayth** | M | Lots 1 et 3 |
| **6. Qualité et fraîcheur** | Contrôles (prix > 0, dates cohérentes, promo < prix), déduplication entre canaux, indicateurs chiffrés (âge moyen des offres, taux de rejet, doublons, offres expirées), notebook d'analyse, rapport | **Boutheina** | M | Lots 1, 2 |
| **7. Architecture et moteur IA** | Avenant à l'ADR-007 (le scraping autorisé complète la décision du cadrage), relecture des schémas, vérification que le moteur IA ne voit que les offres valides (filtres `valide_jusqu_au`, promo) | **Ali** | S | Lot 1 |

### Ordre de travail

1. **J1** : Ons publie le contrat (`OffreNormalisee`, `Connecteur`) et la migration ; Ali relit le schéma.
2. **J2 → J4** : en parallèle — lots 2 (Boutheina), 3 (Ghayth), 4 (Ons).
3. **J4 → J5** : lots 5 (Ghayth) et 6 (Boutheina) ; avenant ADR (Ali).
4. **J6** : intégration sur `main` (une Pull Request par lot), démo de bout en bout, mise à jour de `plan.md` et du journal.

## 4. Critères de « fini »

- Une offre modifiée chez un partenaire (import, API ou site autorisé) apparaît sur le site en moins d'un cycle de collecte.
- Une promo expirée disparaît sans action manuelle.
- Chaque offre affiche sa source et sa date de mise à jour (admin).
- Aucun site sans preuve d'autorisation dans le registre de scraping ; tests sans accès réseau.
- Tests catalog verts, moteur IA inchangé (ses tests passent toujours), textes fr / en / ar.

## 5. Risques

- **Autorisations** : sans accord d'au moins une agence, le lot 4 se démontre sur une page de test fournie par l'équipe.
- **Duffel en mode test** renvoie une compagnie fictive (« Duffel Airways ») : utile pour prouver le connecteur, pas pour de vrais prix tunisiens.
- **Charge du poste** : la collecte tourne en tâche planifiée légère ; désactivée par défaut en dev.
