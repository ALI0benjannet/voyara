# Modèle de données Voyara (MCD)

> Généré depuis les modèles SQLAlchemy réels (14/08/2026). Architecture
> **database-per-service** : chaque diagramme correspond à une base distincte ;
> les références inter-services (pointillés du dernier schéma) sont de simples
> entiers **sans clé étrangère**, validés par appel API (voir
> [architecture.md — ADR-002](architecture.md#adr-002--une-base-postgresql-par-service)).

## 1. Base `voyara` — auth-service

```mermaid
erDiagram
    USERS {
        int id PK
        string nom
        string prenom
        string email UK "index"
        string hashed_password "pbkdf2_sha256"
        enum role "admin=1 | tourist=2"
        string preferences "nullable"
        datetime date_inscription
        bool is_active
        bool is_verified
        datetime email_verified_at "nullable"
        string preferred_language "fr par defaut"
        string phone "nullable"
        string avatar_url "nullable"
        datetime created_at
        datetime updated_at
    }
    REFRESH_TOKENS {
        uuid id PK
        int user_id FK "ON DELETE CASCADE"
        string token_hash UK "SHA-256, index"
        datetime expires_at
        bool revoked
        string user_agent "nullable"
    }
    EMAIL_VERIFICATION_TOKENS {
        uuid id PK
        int user_id FK "ON DELETE CASCADE"
        string token_hash "index"
        datetime expires_at
        datetime used_at "nullable = non utilise"
    }
    PASSWORD_RESET_TOKENS {
        uuid id PK
        int user_id FK "ON DELETE CASCADE"
        string token_hash UK "index"
        datetime expires_at
        datetime used_at "nullable = non utilise"
    }

    USERS ||--o{ REFRESH_TOKENS : "possede"
    USERS ||--o{ EMAIL_VERIFICATION_TOKENS : "recoit"
    USERS ||--o{ PASSWORD_RESET_TOKENS : "recoit"
```

## 2. Base `voyara_catalog` — catalog-service

```mermaid
erDiagram
    CATEGORIES {
        int id PK
        string nom UK
    }
    ACTIVITIES {
        int id PK
        string titre
        text description
        float prix
        int duree "minutes"
        string localisation
        float latitude "nullable"
        float longitude "nullable"
        text photos "nullable — /static/activities/…"
        int category_id FK
        string statut "publiee | en_attente | refusee"
        int prestataire_id "nullable — user_id auth, sans FK"
        jsonb themes "tags IA : plage, culture, histoire, nature…"
        jsonb public "tags IA : famille, couple, solo, groupe, enfants"
        int niveau_marche "nullable — 1 faible, 2 moyen, 3 eleve"
        bool interieur "nullable"
        string moment_ideal "nullable — matin, apres_midi, soir, indifferent"
        bool tags_valides "valide par un humain (admin)"
        jsonb tags_proposes "nullable — copie de la proposition automatique"
        timestamptz modifie_le "trigger a chaque UPDATE — synchro du service ai"
    }
    AVAILABILITIES {
        int id PK
        int activity_id FK
        date date
        time heure
        int places_disponibles "decrement atomique"
    }

    CATEGORIES ||--o{ ACTIVITIES : "classe"
    ACTIVITIES ||--o{ AVAILABILITIES : "propose"
```

**Attributs IA (étape 2 du moteur IA)** — vocabulaire unique dans
`services/catalog/app/tags_ia.py`. Les listes `themes` et `public` sont en JSONB plutôt
qu'en table d'association : catalog ne filtre jamais dessus (le service `ai` indexe dans sa
propre base) et l'export reste une requête sans jointure. Cinq contraintes `CHECK`
(`ck_activities_*`) garantissent les valeurs autorisées même hors API, et qu'une activité
`tags_valides` a des tags complets. Migration d'une base existante :
`scripts/add_tags_ia_columns.py` (idempotente).

### Offres de voyage

Onglets Séjours, Vols, Voitures de location et Transferts de la navbar : lecture publique
(`/api/v1/offres/*`), CRUD admin, export et recherche internes pour le moteur IA (étape 2-bis).
Sans relation avec les activités.

**Étape 2-bis (20/10/2026)** — ajouts pour le moteur IA, migration idempotente
`scripts/add_transport_ia.py` (aucune donnée modifiée hors colonnes nouvelles) :
- table **`aeroports`** : référentiel du transport (14 codes utilisés par `flights`). Le **fuseau**
  rend les horaires locaux de `flights` comparables (durée réelle, correspondances) ; la **ville**
  relie un code (`TUN`) à une ville demandée (« Tunis ») et aux voitures et transferts. Pas de
  coordonnées (elles viennent des POI OSM `aeroport` de `voyara_ai`) ; lien **logique** par code
  IATA, sans clé étrangère (un code saisi par l'admin hors référentiel reste accepté) ;
- `stays.modifie_le` (trigger `trg_stays_modifie_le`) : synchronisation incrémentale de l'index ;
- `car_rentals.ville` / `aeroport` et `transfers.ville_depart` / `ville_arrivee` /
  `aeroport_depart` / `aeroport_arrivee` : jusque-là le lieu n'était qu'un texte libre. Remplis
  depuis ce texte (`app/lieux.py::deduire_lieu`) à la migration et à chaque écriture admin ou seed
  lorsqu'ils sont omis.

```mermaid
erDiagram
    STAYS {
        int id PK
        string nom
        string type "hotel | riad | maison_hotes | appartement"
        text description
        string localisation
        float latitude "nullable"
        float longitude "nullable"
        int etoiles "nullable, 1 a 5"
        float prix_nuit
        int capacite "voyageurs max"
        text equipements "nullable"
        text photos "nullable"
        bool actif
        datetime modifie_le "trigger, index (2-bis)"
    }
    FLIGHTS {
        int id PK
        string compagnie
        string numero_vol "index"
        string aeroport_depart "IATA"
        string aeroport_arrivee "IATA"
        string ville_depart
        string ville_arrivee
        datetime depart_le
        datetime arrivee_le
        string classe "economy | business"
        float prix
        int places_disponibles
        int places_totales
    }
    CAR_RENTALS {
        int id PK
        string marque
        string modele
        string categorie "economique | compacte | suv | van"
        string transmission "manuelle | automatique"
        string carburant
        int nb_places
        string agence
        string localisation "prise en charge"
        string ville "nullable, index (2-bis)"
        string aeroport "IATA, nullable (2-bis)"
        float prix_jour
        text photos "nullable"
        bool disponible
    }
    TRANSFERS {
        int id PK
        string depart
        string arrivee
        string ville_depart "nullable, index (2-bis)"
        string ville_arrivee "nullable, index (2-bis)"
        string aeroport_depart "IATA, nullable (2-bis)"
        string aeroport_arrivee "IATA, nullable (2-bis)"
        string type_vehicule "taxi | grand_taxi | berline | van | minibus"
        int capacite
        int bagages
        int duree "minutes"
        float prix "par vehicule"
        text description "nullable"
        bool actif
    }
    AEROPORTS {
        string code_iata PK "TUN, DJE, ORY..."
        string nom
        string ville "index, ville desservie"
        string pays "ISO 3166-1 alpha-2"
        string fuseau "IANA, ex. Africa/Tunis"
    }
    AEROPORTS ||..o{ FLIGHTS : "aeroport_depart / arrivee (logique)"
    AEROPORTS ||..o{ CAR_RENTALS : "aeroport (logique)"
    AEROPORTS ||..o{ TRANSFERS : "aeroport_depart / arrivee (logique)"
```

## 3. Base `voyara_booking` — booking-service

```mermaid
erDiagram
    PROMO_CODES {
        int id PK
        string code UK "index"
        float reduction "pourcentage"
        date date_expiration
        bool actif
    }
    BOOKINGS {
        int id PK
        int user_id "ref auth (sans FK)"
        int activity_id "ref catalog (sans FK)"
        int availability_id "ref catalog (sans FK)"
        int promo_code_id FK "nullable"
        datetime date_reservation
        enum statut "pending | confirmed | cancelled"
        string qr_code "nullable — Phase 9"
        float montant_total "prix x nb_places, promo deduit"
        int nb_places "1 a 8"
    }

    PROMO_CODES ||--o{ BOOKINGS : "remise"
```

## 4. Base `voyara_payment` — payment-service

```mermaid
erDiagram
    PAYMENTS {
        int id PK
        int booking_id "ref booking (sans FK), index"
        float montant
        enum type "full | deposit"
        string methode "stripe par defaut"
        enum statut "pending | succeeded | failed"
        string stripe_intent_id "nullable — Phase 8"
        datetime date_paiement
    }
```

## 5. Base `voyara_review` — review-service

```mermaid
erDiagram
    REVIEWS {
        int id PK
        int user_id "ref auth (sans FK), index"
        int activity_id "ref catalog (sans FK), index"
        int note "1 a 5"
        text commentaire "nullable"
        datetime date
    }
    FAVORITES {
        int id PK
        int user_id "ref auth (sans FK)"
        int activity_id "ref catalog (sans FK)"
    }
```

> `FAVORITES` : contrainte d'unicité `(user_id, activity_id)` — un favori par
> utilisateur et par activité.
>
> Étape 6 (moteur IA, module 3) : aucune table ajoutée ; la moyenne et le nombre d'avis par activité sont
> lus par le service `ai` via `GET /internal/reviews/stats/batch?ids=` (100 ids au plus, un seul appel).
> Au 30/11/2026, la table `reviews` est vide : le critère « note » de la recommandation reste inactif.

## 5 bis. Base `voyara_ai` — moteur IA (conteneur `postgres-ai`, port 5435)

> Ajoutée à l'étape 1 du moteur IA (13/10/2026, [ADR-007](architecture.md#adr-007--microservice-ai-dédié-pgvector-et-llm-hybride)).
> Modèles : `services/ai/app/models.py`. Aucune référence vers les autres bases : une activité
> du catalogue est rapprochée d'un POI par ses coordonnées GPS, jamais par clé. Un POI
> `aeroport` (étape 2-bis) porte son code IATA dans `tags.iata`, ce qui le rapproche de
> `voyara_catalog.aeroports` sans jointure.

```mermaid
erDiagram
    POIS {
        int id PK
        string type "restaurant|plage|musee|monument|souk|parc|cafe|aeroport (2-bis)"
        string nom
        string nom_en "nullable"
        string nom_ar "nullable"
        string ville "index (ville, type)"
        float latitude
        float longitude
        text horaires_ouverture "OSM opening_hours brut, nullable"
        json horaires_normalises "par jour, nullable si non analysable"
        float prix_moyen "DT, nullable"
        json tags "tags OSM complets"
        string source "osm"
        string source_id UK "node/123, way/456 : cle de l'upsert"
        datetime maj_le
    }
    METEO_CACHE {
        int id PK
        string ville "unique (ville, date)"
        date date
        float temp_min "nullable"
        float temp_max "nullable"
        float precipitations "mm, nullable"
        int code_meteo "WMO, nullable"
        datetime maj_le "expire apres 6 h"
    }
    LLM_APPELS {
        int id PK
        datetime cree_le
        string provider "claude | ollama"
        string modele
        string usage "essai, nlu, agent..."
        string statut "succes | erreur | refus | bascule | delai"
        int tokens_entree
        int tokens_sortie
        int latence_ms
        float cout_estime "USD, nullable"
        text erreur "classe + message tronque, nullable"
        int appel_parent_id "index : tentative precedente (bascule)"
    }
    DOCUMENTS_INDEX {
        int id PK
        string source "activite | hebergement | poi (jamais le transport) ; unique (source, source_id)"
        int source_id "id chez le proprietaire (catalog ou pois), sans FK"
        string type "categorie, type d'hebergement ou de POI, nullable"
        string ville "l'une des 29 villes, nullable ; index (source, ville)"
        float latitude "nullable"
        float longitude "nullable"
        float prix "DT : prix, prix_nuit ou prix_moyen, nullable"
        string titre
        string titre_en "nullable"
        string titre_ar "nullable"
        text texte_indexe "titre + description + tags, fr puis en et ar"
        text texte_fts "texte_indexe normalise (arabe, apostrophes)"
        tsvector tsv "genere : to_tsvector('voyara_simple', texte_fts) ; index GIN (BM25)"
        text texte_embedding "bloc fr + titres en/ar, encode par e5"
        vector embedding "vector(768), index HNSW cosinus"
        string modele_embedding "ex. multilingual-e5-base-bf16"
        string empreinte "sha256(modele + texte_embedding) : reindexation incrementale"
        json attributs "themes, public, niveau_marche, etoiles, capacite, osm..."
        datetime maj_le
    }
    CONVERSATIONS {
        uuid id PK "UUID : relue par l'API sans etre devinable"
        int utilisateur_id "compte auth, sans FK, nullable ; index"
        string langue "fr | en | ar"
        datetime cree_le
        datetime maj_le
    }
    MESSAGES {
        int id PK
        uuid conversation_id FK "index (conversation_id, id)"
        string role "utilisateur | assistant | outil"
        text contenu
        string outil_nom "nullable"
        json donnees "resume du resultat d'outil, nullable"
        datetime cree_le
    }
    ITINERAIRES_VERSIONS {
        int id PK
        uuid conversation_id FK "unique (conversation_id, numero_version)"
        int numero_version "1, 2, 3... jamais modifiee"
        json itineraire "contrat O1 : Itineraire"
        json contexte "candidats + composantes, Top-3 transport, choix imposes, exclus"
        string origine "construction | modification"
        text consigne "nullable"
        json changements "difference avec la version precedente, nullable"
        datetime cree_le
    }
    CONVERSATIONS ||--o{ MESSAGES : contient
    CONVERSATIONS ||--o{ ITINERAIRES_VERSIONS : versionne
```

`llm_appels` (étape 3) : une ligne par tentative d'appel LLM. Ni prompt, ni réponse, ni clé :
seulement des métadonnées de coût, de latence et de fiabilité. Une bascule Claude → Ollama donne
deux lignes chaînées par `appel_parent_id`. Un appel coupé par le délai de l'appelant (route NLU,
25 s) est journalisé avec `statut = delai` (pistes NLU, 28/11/2026). L'extension `vector` (pgvector) est activée dans
`voyara_ai` au démarrage du service.

`conversations`, `messages`, `itineraires_versions` (étape 8, module 6, lot A2) : mémoire de l'agent.
Une conversation a un identifiant **UUID**, car elle sera relue par `GET /api/ai/agent/conversations/{id}`
avec une authentification facultative (lot A3) ; si elle est liée à un compte (`utilisateur_id`, entier
sans FK), elle n'est rendue qu'à ce compte. Les clés étrangères sont internes à `voyara_ai` (suppression
en cascade). Chaque modification de l'itinéraire enregistre la **version suivante** à partir de la
dernière ; les anciennes ne sont jamais modifiées. `contexte` garde les candidats avec leurs composantes
de score (étape 6) et les options de transport, pour replanifier et justifier sans changer le contrat
`Itineraire` ; `changements` est la différence exacte avec la version précédente.

`documents_index` (étape 5, module 2) : index de la recherche hybride. Copie **dérivée** des activités
publiées et des hébergements actifs (lus via `/internal/activities/export` et `/internal/stays/export`)
et des POI de `pois` (doublons OSM fusionnés à 200 m). Les vols, voitures et transferts n'y entrent
jamais : ils sont cherchés en direct dans catalog. La table se reconstruit entièrement avec
`scripts/indexer.py --complet` ; aucune donnée n'y est saisie à la main. Le démarrage du service crée
aussi l'extension `unaccent` et la configuration plein texte `voyara_simple` (`simple` + `unaccent`).

## 6. Vue d'ensemble — relations inter-services (logiques, sans FK)

```mermaid
erDiagram
    USERS ||--o{ BOOKINGS : "reserve (user_id)"
    USERS ||--o{ REVIEWS : "note (user_id)"
    USERS ||--o{ FAVORITES : "aime (user_id)"
    ACTIVITIES ||--o{ BOOKINGS : "objet de (activity_id)"
    AVAILABILITIES ||--o{ BOOKINGS : "creneau de (availability_id)"
    ACTIVITIES ||--o{ REVIEWS : "evaluee par (activity_id)"
    ACTIVITIES ||--o{ FAVORITES : "favorite de (activity_id)"
    BOOKINGS ||--o{ PAYMENTS : "reglee par (booking_id)"

    USERS { int id PK }
    ACTIVITIES { int id PK }
    AVAILABILITIES { int id PK }
    BOOKINGS { int id PK }
    PAYMENTS { int id PK }
    REVIEWS { int id PK }
    FAVORITES { int id PK }
```

**Règles de cohérence applicative** (remplacent les FK inter-services) :
- La création d'une réservation **vérifie** l'activité et le créneau via l'API du
  catalog-service (saga, [architecture.md §4.5](architecture.md#45-saga-de-réservation-multi-voyageurs)).
- La suppression d'une activité est **refusée** s'il existe des réservations
  (garde inter-services 409).
- Le dépôt d'un avis est **refusé** si l'utilisateur n'a pas de réservation non
  annulée de l'activité (`has-booked`).
- La suppression de compte **anonymise** l'utilisateur au lieu de le supprimer :
  les `user_id` référencés ailleurs restent valides.
