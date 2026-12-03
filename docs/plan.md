
<aside>
🎯

Plan de réalisation complet de **Voyara**, plateforme de réservation d'activités touristiques.
Architecture : **microservices FastAPI** (backend) + **micro-frontends** (client Next.js SSR/SEO + admin Vite).
Chaque phase est découpée en tâches concrètes à cocher. Détail technique : [architecture.md](architecture.md).

</aside>

## 🧭 Comment lire ce plan

Chaque tâche **restante** porte deux étiquettes :

- **Effort** — `S` (≤ ½ journée) · `M` (1–2 jours) · `L` (3 jours et +)
- **Priorité** — `must` (indispensable pour la soutenance) · `should` (forte valeur, à faire si le rythme tient) · `nice` (bonus, uniquement si de l'avance)

Les tâches jugées **surdimensionnées pour un PFE solo** ont été déplacées en fin de document
(section « Reporté après la soutenance ») : elles restent des perspectives, pas des objectifs.

## 🗓️ Jalons (soutenance visée : semaine du 21 septembre 2026 — à confirmer)

| Jalon | Date cible | Objectif démontrable | Contenu principal |
| --- | --- | --- | --- |
| **J1 — L'admin gère son catalogue** | ven. 21/08 | Créer une activité avec photos depuis l'admin et la voir sur le site | Fin de Phase 6 (CRUD catégories/activités/créneaux) + écrans admin (Phase 11) + upload photos |
| **J2 — Réservation payée de bout en bout** | ven. 04/09 | Parcours complet : réservation → paiement Stripe test → confirmation → e-mail + QR code | Validation promo, Phase 8 (Stripe back+front), e-mail de confirmation, QR (Phase 9) |
| **J3 — Qualité démontrable** | ven. 11/09 | Suite de tests verte en CI, parcours E2E automatisé, robustesse inter-services | Phase 12 (pytest saga, E2E Playwright), CI GitHub Actions, timeouts/retry, expiration des réservations non payées |
| **J4 — Gel & dossier** | ven. 18/09 | **Gel fonctionnel.** Rapport complet, démo scriptée, jeu de données de démo | Phase 14 finalisée : rapport, diagrammes, guide d'utilisation, slides |
| **Semaine 6** | 21–25/09 | Répétitions de la soutenance, corrections mineures uniquement | Buffer — aucune nouvelle fonctionnalité |

> ⚠️ **Le rapport ne se rédige pas en semaine 6.** Réserver ~1 jour/semaine à la Phase 14
> dès maintenant : le cahier des charges et les diagrammes servent aussi à cadrer le développement.

## 🔀 Ordre des phases restantes — justification

1. **CRUD admin du catalogue d'abord (J1)** — aucune dépendance technique n'oblige à le faire avant
   Stripe, mais il débloque tout le reste de la démo : photos réelles côté client, créneaux gérables
   pour tester le tunnel, et c'est le manque le plus visible pour un jury (un admin qui ne peut pas
   créer d'activité n'est pas un admin).
2. **Validation des codes promo avant Stripe** — le `create-intent` applique le promo au montant :
   l'endpoint de validation est donc un **prérequis** du tunnel de paiement, pas une tâche annexe.
3. **Stripe ensuite (J2)**, puis e-mail de confirmation et QR code **après** Stripe : les deux sont
   déclenchés par le webhook `payment_intent.succeeded` (passage `pending → confirmed`).
4. **Tests, CI et robustesse (J3) avant le gel** — tester après Stripe évite de réécrire les tests,
   mais ne pas repousser en semaine 6 : une démo qui casse la veille de la soutenance est le pire scénario.
5. **L'IA (Phase 10) passe en dernier** — dans le plan initial elle précédait l'espace admin, alors
   qu'elle n'a aucune dépendance entrante et une valeur de démo faible comparée au paiement. Version
   « règles » uniquement, et seulement si J3 est atteint en avance.
   *(Màj 11/10/2026 : remplacée par la [phase Moteur IA](#-phase-moteur-ia--projet-ia--cognition-5ds),
   qui a son propre calendrier, indépendant des jalons J1–J4.)*

---

## 🧱 Stack technique (en place)

| Couche | Technologie | Rôle |
| --- | --- | --- |
| Site client | **Next.js 16 (App Router) + TypeScript** | SSR/SEO : catalogue indexable, metadata, sitemap, JSON-LD |
| Espace admin | React + Vite + TypeScript | SPA privée servie sous `/admin`, login admin dédié |
| Packages front | npm workspace `@voyara/{ui,api,auth,i18n}` | Design system, axios+refresh, session, i18n — partagés Vite/Next |
| UI | Tailwind CSS v4 (+ thème maquette 08/2026) | Palette sable/sarcelle/terracotta, Marcellus + Albert Sans |
| État / data | TanStack Query + Axios + Zustand | Cache API, intercepteur refresh sur 401, session persistée |
| i18n | react-i18next | FR / EN / AR (+ RTL) |
| Backend | **7 microservices Python + FastAPI** | auth · catalog · booking · payment · review · notification · admin (BFF) |
| Gateway | FastAPI + httpx | Point d'entrée unique :8000, routage, CORS, blocage `/internal` |
| Code partagé | `libs/common` (`voyara_common`) | JWT, sécurité, pagination, appels inter-services |
| ORM | SQLAlchemy 2 + Alembic (auth) | **Une base PostgreSQL par service** (database-per-service) |
| Base de données | PostgreSQL 16 (Docker, port 5434) | `voyara` + `voyara_{catalog,booking,payment,review}` |
| Auth | JWT HS256 partagé (python-jose) + passlib | Access 30 min + refresh rotatif hashé en base |
| Paiement | Stripe (SDK Python + Stripe.js) | *À intégrer — Phase 8 (jalon J2)* |
| Cartes | Carte interactive OSM (MapLibre GL + OpenFreeMap) | **Fait** — libellés fr / en / ar |
| E-mail | notification-service (fastapi-mail + SMTP Gmail) | Vérification de compte, reset mot de passe |
| QR Code | `qrcode` (Python) | *À intégrer — Phase 9 (jalon J2)* |
| IA | Service `ai` (FastAPI) + pgvector + LLM hybride Claude API / Ollama + OR-Tools | *Phase Moteur IA — étapes 0 à 13 (ADR-007)* |
| Déploiement | Docker Compose (11 conteneurs) + nginx | ✅ en place · CI/CD GitHub Actions à faire (J3) |
| Dossier PFE | Rapport + UML/C4 + slides + guide | *Phase 14 — en continu, ~1 j/semaine* |

---

## 🏗️ Phase A — Refonte d'architecture (août 2026) ✅

- [x]  Migration du monolithe FastAPI vers **7 microservices** + API Gateway (12/08)
    - [x]  Database-per-service, endpoints `/internal/*` protégés par clé partagée
    - [x]  admin-service en **BFF agrégateur** (asyncio.gather + endpoints `/batch`)
    - [x]  **Saga de réservation** : réservation atomique des places + compensation
    - [x]  Suppression des endpoints de debug hérités du monolithe
- [x]  Frontend découpé en **micro-frontends** (workspace npm apps/ + packages/) (13/08)
    - [x]  App admin autonome (`/admin`, login admin dédié — ex-Phase 5)
    - [x]  Packages partagés `@voyara/{ui,api,auth,i18n}` importés en source
- [x]  **Design system** appliqué depuis la maquette Claude Design (13/08)
    - [x]  Palette sable/sarcelle/terracotta + polices Marcellus & Albert Sans
    - [x]  Seed du catalogue : 5 catégories, 8 activités géolocalisées, ~88 créneaux
- [x]  Site client migré sur **Next.js (App Router)** pour le SEO (13/08)
    - [x]  SSR accueil/catalogue/détail, `generateMetadata`, ISR 60 s
    - [x]  `sitemap.xml` + `robots.txt` générés, JSON-LD `TouristAttraction`
- [x]  Docker Compose complet : Postgres + 8 conteneurs backend + client Next standalone + nginx (origine unique :8080)

---

## 📅 Phase 0 — Initialisation du projet ✅

- [x]  Créer le dépôt Git (monorepo)
- [x]  Définir la convention de branches (main, develop, feature/*) — ⚠ à re-vérifier : seule la branche `main` existe sur le dépôt
- [x]  Rédiger le `README.md` avec l'architecture générale
- [x]  Créer les fichiers `.gitignore` (Python + Node)
- [x]  Choisir et documenter la stack définitive (ci-dessus)

---

## 🗄️ Phase 1 — Conception & base de données ✅

- [x]  Modèle de données (MCD) : diagrammes ER Mermaid par service générés depuis les modèles réels — [docs/mcd.md](mcd.md)
- [x]  Tables principales : `users`, `activities`, `categories`, `bookings`, `payments`, `reviews`, `availabilities`, `promo_codes`, `favorites`
- [x]  Définir les rôles utilisateurs (touriste, administrateur)
- [x]  PostgreSQL (Docker) + bases par service créées automatiquement
- [x]  SQLAlchemy + Alembic (historique conservé sur la base auth)

---

## ⚙️ Phase 2 — Backend : fondations ✅

- [x]  Structure FastAPI par service (`app/`, `models`, `schemas`, `routers`, `services`)
- [x]  Connexion base par service (SQLAlchemy session, `libs/common.database`)
- [x]  Configuration par variables d'environnement (Pydantic Settings, `.env` par service)
- [x]  CORS (géré au gateway)
- [x]  Documentation auto Swagger (`/docs` par service)
- [x]  Logging + gestion centralisée des erreurs (`voyara_common`)

### 🔐 Authentification ✅

- [x]  Modèle `User` + schémas Pydantic
- [x]  `POST /auth/register` (hash pbkdf2_sha256)
- [x]  `POST /auth/login` (JWT access + refresh)
- [x]  Vérification du JWT **sans DB** dans tous les services (`get_current_identity`)
- [x]  Gestion des rôles (`require_admin`)
- [x]  `GET /auth/me`

---

## 📧 Phase 3 — Backend : authentification complète ✅

- [x]  notification-service dédié (SMTP via variables d'env, envoi asynchrone)
- [x]  Templates HTML : confirmation de compte, réinitialisation de mot de passe
- [x]  `is_active` / `is_verified` / `email_verified_at` sur `User`
- [x]  Table `email_verification_tokens` (hashé, expiration, usage unique)
- [x]  E-mail de confirmation à l'inscription + `POST /auth/verify-email` + `resend-verification` (rate-limité)
- [x]  Login bloqué tant que l'e-mail n'est pas vérifié
- [x]  Table `password_reset_tokens` + `forgot-password` (anti-énumération) + `reset-password` + `change-password`
- [x]  Refresh tokens **rotatifs** + `POST /auth/refresh` + `POST /auth/logout` + invalidation après reset
- [x]  Rate limiting sur les routes sensibles
- [x]  `PATCH /auth/me` + avatar (upload/suppression)
- [x]  Seed du compte administrateur (`scripts/seed_admin.py`)
- [x]  Tests pytest du parcours auth complet (register → verify → login → forgot → reset)

---

## ⚛️ Phase 4 — Frontend : fondations ✅

- [x]  Workspace npm : apps (client Next, admin Vite) + packages partagés
- [x]  Routing : App Router (client) / react-router (admin)
- [x]  Axios + intercepteurs (JWT, refresh auto sur 401) — `@voyara/api`
- [x]  TanStack Query (cache et requêtes)
- [x]  Design system (`@voyara/ui`, thème Tailwind v4 de la maquette)
- [x]  Layout responsive + Navbar 2 rangées / Footer (design)
- [x]  i18n FR / EN / AR + RTL + sélecteur de langue (pilules)
- [x]  **Contenu métier traduit en base** : colonnes `titre_en/ar`, `description_en/ar`, `nom_en/ar` (repli automatique sur le français) + champs de traduction dans le formulaire admin
- [x]  **Interface admin traduite** (10 pages, sélecteur de langue, RTL) — 116 clés
- [x]  Audit : 0 clé i18n manquante sur les 290 utilisées (client + admin)
- [x]  Session (`@voyara/auth` : store persisté, AuthProvider, useAuth)
- [x]  Gardes : `RequireAuth` / `GuestOnly` (client Next) · `AdminRoute` (admin)
- [x]  Erreurs globales + toasts (sonner) + états de chargement
- [x]  `.env` par app + proxys dev `/api` (rewrites Next / proxy Vite)

---

## 👤 Phase 5 — Frontend : parcours d'authentification ✅

### Espace client

- [x]  Inscription (validation zod : e-mail, mot de passe fort, confirmation)
- [x]  Écran « Vérifiez votre boîte mail » + renvoi avec cooldown
- [x]  Confirmation de compte (`/verify-email`) : succès, token expiré/invalide
- [x]  Connexion (erreurs : identifiants invalides, compte non vérifié) + `?next=`
- [x]  Mot de passe oublié + réinitialisation (`/reset-password`, code + robustesse)
- [x]  Déconnexion + persistance de session au rechargement (refresh token)
- [x]  Page profil : informations + mot de passe + avatar
- [x]  Traduction FR / EN / AR des écrans d'auth (dont RTL) — AR complété le 14/08 (11/11 sections)

### Espace administrateur

- [x]  Page de connexion admin dédiée (`/admin/login`)
- [x]  Un admin navigue librement sur le site public ; accès admin via menu/footer
- [x]  Layout admin (sidebar + protection de toutes les routes `/admin/*`)
- [x]  Page 403 / accès refusé

---

## 🧩 Phase 6 — Backend : modules métier (API REST) ✅ *(sauf 2 items liés au paiement)*

### Activités & catégories

- [x]  `GET /categories` (liste)
- [x]  CRUD admin des catégories (POST/PUT/DELETE, garde si activités liées)
- [x]  `GET /activities` : recherche (titre/lieu), filtre catégorie, pagination
- [x]  `GET /activities/{id}` (détail)
- [x]  Coordonnées GPS (latitude/longitude) en base — seed géolocalisé
- [x]  CRUD admin des activités (garde inter-services : refus si réservations existantes)
- [x]  Upload de photos d'activités (multipart → `/static/activities/`, servi par catalog via le gateway)

### Disponibilités

- [x]  Modèle `Availability` (date, heure, places) + `GET /activities/{id}/availabilities`
- [x]  Vérification + **décrément atomique** des places à la réservation (`/internal/…/reserve|release`)
- [x]  CRUD admin des créneaux (création/modification/suppression) — modifier « places » ajuste la **capacité** : le delta est reporté sur les places restantes, les réservations déjà prises restent décomptées
- [x]  `places_totales` : capacité d'origine figée à la création, exposée par l'API (« 6 places sur 8 ») et référence du contrôle de cohérence
- [x]  **Réconciliation catalog ↔ booking** (`booking/scripts/reconcile_seats.py`) : détecte places fantômes, places en trop et réservations orphelines ; `--fix` réaligne. Validé sur incohérences injectées (−3 et +4 places)

### Favoris ✅

- [x]  Ajouter / retirer / lister (review-service, contrainte d'unicité)

### Réservations

- [x]  Modèle `Booking` (activité, créneau, statut, `nb_places`, montant)
- [x]  `POST /bookings` : saga avec vérification de disponibilité, **multi-voyageurs** (1-8)
- [x]  Historique du touriste (`GET /bookings`, titres enrichis via catalog)
- [x]  Statuts (pending / confirmed / cancelled) + annulation avec libération des places
- [x]  Passage `pending → confirmed` déclenché par le paiement (webhook/simulation → confirm interne)
- [x]  **Concurrence durcie** (3 correctifs, validés par tests à 8 threads simultanés) :
    - Annulation : transition `→ cancelled` par UPDATE conditionnel — évitait 8 libérations pour une seule annulation (places fantômes)
    - Confirmation : transition `pending → confirmed` atomique — un seul e-mail même si Stripe rejoue le webhook
    - Anti-doublon : index unique partiel `uq_booking_active_user_slot` — un double-clic renvoie la réservation existante au lieu d'en créer deux
- [x]  **Expiration des réservations `pending` non payées** : tâche de fond (`app/expiry.py`) qui annule après **3 h** et rend les places au catalogue. Transition par UPDATE conditionnel → un paiement en cours gagne toujours la course, et des balayages répétés ne libèrent jamais deux fois. Réglable (`BOOKING_EXPIRY_MINUTES`), déclenchable à la demande (`POST /internal/bookings/expire-pending`). *(3/3 tests de concurrence)*

### Codes promo

- [x]  Modèle `PromoCode` (valeur, expiration, actif)
- [x]  Validation d'un code promo (`POST /bookings/validate-promo`, insensible à la casse) + application au montant à la réservation (`promo_code_id` stocké) — seeds `BIENVENUE10`/`ETE2026`

### Avis & notes

- [x]  Modèle `Review` + déposer / consulter les avis (`/reviews?activity_id=`)
- [x]  Dépôt d'avis restreint aux clients ayant réservé (appel interne review → booking `has-booked`, 403 sinon)
- [x]  Notes moyennes ★ sur cartes/détail (`GET /reviews/stats`, rendu SSR + `aggregateRating` JSON-LD)

### Données personnelles (RGPD) — *tâches ajoutées*

- [x]  Suppression de compte (`DELETE /auth/me` : anonymisation, révocation des sessions, purge des tokens, bouton page profil)
- [x]  Page « Politique de confidentialité » (`/privacy`, SSR indexable, liée au footer)

---

## 🖼️ Phase 7 — Frontend : catalogue & découverte ✅ *(périmètre retenu terminé ; panier volontairement reporté)*

- [x]  Accueil : hero + recherche (destination/date/voyageurs), destinations, activités populaires
- [x]  Page activités : recherche, chips catégories, tri prix, pagination serveur
- [x]  ~~Vue carte stylisée (pins positionnés par lat/lng)~~ → remplacée par la vraie carte ci-dessous
- [x]  Carte interactive OpenStreetMap (MapLibre GL + tuiles vectorielles OpenFreeMap : pins de prix cliquables, mini-carte sur la page détail, **libellés traduits fr / en / ar**)
- [x]  Page détail : description, catégorie, durée, réservation (créneaux réels + voyageurs)
- [x]  Bouton favoris (cœur) + page « Mes favoris »
- [x]  Sélection du créneau (liste des disponibilités avec places restantes)
- [x]  Page « Mes réservations » (statuts, montants, annulation)
- [x]  Photos réelles des activités : upload admin opérationnel + affichage automatique (placeholder dégradé sinon) + jeu de démo libre de droits (`seed_photos.py`) et page `/credits`
- [ ]  ~~Panier / réservation de plusieurs activités en une fois~~ → **reporté après la soutenance** (complexifie la saga et le paiement pour une valeur de démo faible)

---

## 💳 Phase 8 — Paiement en ligne — **J2 ATTEINT le 14/08** ✅ *(mode simulation ; clés Stripe test à brancher)*

> **Décision de cadrage proposée : paiement du montant total uniquement.** Le mode « avance /
> acompte » double les cas de test (webhook, remboursement, affichage) pour un gain de démo nul.
> À garder en perspective.

### Backend (payment-service)

- [ ]  Compte Stripe (mode test) + coller les clés dans `services/payment/.env` `S · must` *(seule étape restante — le code bascule automatiquement de la simulation au vrai Stripe)*
- [x]  `POST /payments/create-intent` (montant remisé de la réservation ; anti-doublon ; EUR car Stripe ne supporte pas le TND — documenté)
- [x]  Webhook `payment_intent.succeeded` : signature vérifiée + **idempotence** (table `processed_events`) + gestion `payment_failed`
- [x]  Route webhook via le gateway (`/api/v1/payments/webhook`, sans JWT — l'auth est la signature Stripe)
- [x]  Confirmation `pending → confirmed` via appel interne booking (idempotent, génère le QR, déclenche l'e-mail)
- [x]  Paiement en base (statut, montant, `stripe_intent_id`) — visible dans le dashboard admin (CA réel)

### Frontend (client Next)

- [x]  Tunnel `/bookings/{id}/pay` : récapitulatif → paiement → écran de confirmation avec QR
- [x]  Stripe.js Payment Element (mode réel) + bouton « Simuler le paiement » étiqueté démo (mode simulation) ; promo appliqué dès la réservation
- [x]  Écran de confirmation + QR code SVG (endpoint authentifié) + boutons Payer/QR dans « Mes réservations »
- [ ]  Historique enrichi (paiements liés aux réservations) `S · should`

---

## 📧 Phase 9 — Services externes (réservation) → jalon J2 (sauf mention)

- [x]  E-mail de confirmation après paiement (template `booking_confirmed.html`, envoyé en tâche de fond)
- [x]  **Notification e-mail aux administrateurs à chaque nouvelle réservation** (template `admin_new_booking.html`, destinataires = admins actifs via `/internal/admins`) *(ajouté le 14/08)*
- [x]  QR code de validation (`TB-{id}-{aléa}`, SVG via `GET /bookings/{id}/qrcode`, affiché après paiement)
- [ ]  Endpoint admin de scan / validation du QR Code sur place `M · should` *(J3 — bel effet en démo, mais pas bloquant)*
- [ ]  ~~Cartographie avancée (itinéraire, clustering de marqueurs)~~ → **reporté** (la carte de Phase 7 suffit)

---

## 🤖 Phase 10 — Fonctionnalités intelligentes — ~~recadrée `nice`~~ → **remplacée par la phase Moteur IA (ADR-007)**

> 🔁 **Remplacée le 11/10/2026 par la [phase Moteur IA](#-phase-moteur-ia--projet-ia--cognition-5ds)
> ([ADR-007](architecture.md#adr-007--microservice-ai-dédié-pgvector-et-llm-hybride)).** Conservée
> ci-dessous pour l'historique : le cadrage « règles dans catalog, pas de 8ᵉ service » ne s'applique plus.

> *(Historique)* **Surdimensionné pour 6 semaines.** À ne lancer que si J3 est atteint en avance. La version
> « règles » se démontre aussi bien que du ML, s'explique mieux au jury, et ne demande ni données
> d'entraînement (8 activités !) ni pipeline. Si la « recommandation IA » figure dans ton cahier des
> charges initial, la v1 règles y répond ; sinon, présenter la Phase 10 en « perspectives ».

- [ ]  Activités similaires sur la page détail (règles : même catégorie, prix proche) `M · nice`
- [ ]  Section « recommandations » sur l'accueil (règles : catégories des réservations/favoris de l'utilisateur) `M · nice`
- [ ]  ~~`GET /recommendations` en service dédié~~ → endpoint dans catalog-service (pas de 8ᵉ service)
- [ ]  ~~ML scikit-learn (filtrage collaboratif)~~ → **reporté** (aucune donnée réelle pour l'entraîner)

---

## 🛠️ Phase 11 — Frontend : Espace Administrateur — **J1 ATTEINT le 14/08** ✅ *(reste les gestions `should/nice`)*

- [x]  Tableau de bord : stats agrégées en temps réel (réservations, CA, clients, activités, dernières réservations)
- [x]  Consultation des utilisateurs (recherche + pagination)
- [x]  Consultation des réservations, activités (avec nb de réservations), paiements
- [x]  Gestion des activités : formulaire créer/modifier, suppression avec garde, upload photo (`/activities/new`, `/activities/:id/edit`)
- [x]  Gestion des catégories (page dédiée : ajout, renommage inline, suppression protégée)
- [x]  Gestion des disponibilités (section créneaux du formulaire activité : ajout, places éditables, suppression)
- [ ]  Gestion des réservations (changer le statut) `S · should` — scan QR `M · should` *(J3)*
- [ ]  Gestion des utilisateurs (activer/désactiver) `S · should` — gestion des rôles `S · nice`
- [ ]  Gestion des promotions et codes de réduction (CRUD) `S · should` *(la validation côté client, elle, est `must` — Phase 6)*
- [ ]  Gestion des avis (consultation / suppression) `S · should`

---

## 🧪 Phase 12 — Tests & qualité — EN COURS → jalon J3

- [x]  Tests pytest du parcours auth (isolation par transaction, 5 tests)
- [x]  Tests unitaires frontend (vitest — redirections post-login)
- [x]  Typecheck strict TypeScript sur les 2 apps + packages (0 erreur)
- [ ]  Tests pytest catalog + booking : **saga nominale, compensation, concurrence sur les places** (2 réservations simultanées sur le dernier créneau) `M · must` *(logique déjà validée hors pytest : 8 threads simultanés sur annulation / confirmation / doublon + expiration + réconciliation, tous verts — reste à formaliser en suite pytest rejouable en CI)*
- [ ]  Tests pytest payment : webhook (signature valide/invalide, idempotence) `S · must`
- [ ]  Tests pytest admin : agrégation BFF (services mockés) `S · should`
- [ ]  Test end-to-end (Playwright) du parcours nominal : inscription → confirmation → réservation → paiement test → QR `M · must` *(un seul parcours E2E solide vaut mieux que dix fragiles)*
- [ ]  Audit responsive + compatibilité navigateurs (Chrome/Firefox/mobile) `S · should`
- [ ]  Audit Lighthouse (performance, accessibilité, SEO) sur accueil/catalogue/détail + corrections rapides `S · should` *(tâche ajoutée — chiffres très valorisables dans le rapport)*
- [ ]  Passe accessibilité de base : labels de formulaires, contrastes, navigation clavier, `alt` des images `S · should` *(tâche ajoutée)*

---

## 🚀 Phase 13 — Déploiement & robustesse → jalon J3

- [x]  Dockeriser tous les services (`Dockerfile` par service + gateway + client Next standalone + nginx)
- [x]  `docker-compose.yml` complet (Postgres, 8 backend, client SSR, web :8080)
- [ ]  CI GitHub Actions : lint + tests backend/frontend + build des images à chaque push `M · must` *(pipeline simple mais vert — très apprécié des jurys)*
- [ ]  Timeouts + retry sur les appels inter-services (`ServiceClient`) + healthchecks/restart dans compose `S · must` *(voir architecture.md §12)*
- [ ]  Logs corrélés : `X-Request-ID` propagé gateway → services `S · should`
- [ ]  Script de sauvegarde/restauration PostgreSQL (`pg_dump` par base + procédure de restore documentée et **testée une fois**) `S · must` *(tâche ajoutée — question classique du jury)*
- [ ]  Déploiement en ligne (VPS + HTTPS + nom de domaine) `M · nice` *(la démo docker-compose locale suffit pour la soutenance — à confirmer avec l'encadrant ; si exigé, passe en `must` et se planifie en J3)*
- [ ]  ~~PostgreSQL managé~~ · ~~monitoring complet (logs centralisés, traces)~~ → **reportés après la soutenance**

---

## 🎓 Phase 14 — Dossier PFE & soutenance — *phase ajoutée, en continu* → jalon J4

> C'est la phase la plus rentable du plan : une grande partie de la note se joue sur le rapport et
> la soutenance, pas sur le code. ~1 jour/semaine dès maintenant.

### Rapport

- [ ]  Cahier des charges : contexte, objectifs, acteurs, besoins fonctionnels / non fonctionnels `M · must`
- [ ]  État de l'art / benchmark : plateformes existantes (GetYourGuide, Viator, acteurs locaux), positionnement de Voyara `S · should`
- [ ]  Diagrammes UML : cas d'utilisation (touriste/admin), diagramme de classes ou MCD par service `M · must`
- [ ]  Diagrammes de séquence : saga de réservation, authentification (repris d'architecture.md, déjà en Mermaid) `S · must`
- [ ]  Diagramme C4 (contexte + conteneurs) — l'ASCII d'architecture.md mis au propre `S · must`
- [ ]  Chapitre architecture : justification des choix (reprendre les ADR d'architecture.md) `M · must`
- [ ]  Chapitre réalisation : captures d'écran, extraits de code significatifs (saga, gateway, SSR) `M · must`
- [ ]  Chapitre tests & qualité : stratégie, résultats, chiffres Lighthouse `S · must`
- [ ]  Section données personnelles / RGPD : données collectées, minimisation, hachage, suppression de compte `S · should`
- [ ]  Perspectives (reprendre la section « Reporté après la soutenance ») `S · must`

### Soutenance

- [ ]  Guide d'utilisation (client + admin, avec captures) `S · must`
- [ ]  Jeu de données de démo soigné : activités avec vraies photos, comptes de test, réservations d'exemple `S · must`
- [ ]  Scénario de démo scripté (parcours client → paiement → QR → vue admin) + plan B (vidéo de secours enregistrée) `M · must`
- [ ]  Slides de soutenance `M · must`
- [ ]  Répétition chronométrée (au moins une à blanc) `S · must`

---

## 🧠 Phase Moteur IA — projet IA & Cognition 5DS

> **Date de présentation IA : à confirmer.**
> Les jalons J1–J4 ci-dessus concernent la **soutenance de la plateforme**, pas cette phase :
> elle n'a pas de date cible tant que la présentation IA n'est pas fixée (seuls les efforts sont estimés).
>
> Décision d'architecture : [ADR-007](architecture.md#adr-007--microservice-ai-dédié-pgvector-et-llm-hybride) ·
> vision, modules, modèle de rapport : [docs/ia/README.md](ia/README.md) · historique : [docs/ia/journal.md](ia/journal.md) ·
> source des étapes : [Guide_Moteur_IA_Voyara.pdf](../AgentIA_Voyara/Guide_Moteur_IA_Voyara.pdf)
> (**v2, transport intégré** : vols, voitures, transferts ; nouvelle étape 2-bis) +
> [PresProjCom.pdf](../AgentIA_Voyara/PresProjCom.pdf).
> Chaque étape = une branche `ia/etape-NN` + un rapport dans `docs/ia/rapports/`.
> MVP de la présentation : étapes 0, 1, 2, 2-bis, 3 à 9 (+ la version réduite de l'étape 11).

- [x]  **0 — Cadrage, conventions et architecture cible** (CLAUDE.md, docs/ia/, ADR-007, cette phase) `S · must` — [rapport](ia/rapports/etape-00-cadrage.md)
- [x]  **1 — Données : points d'intérêt, météo et catalogue de démo** (module 2) — table `pois` dans `voyara_ai`, collecte automatisée de données web OSM/Overpass (≥ 300 POI, ≥ 5 villes) + Open-Meteo avec cache, notebook d'EDA `L · must` — **1 030 POI sur 8 villes**, météo des 8 villes (cache 6 h), conteneur dédié `postgres-ai` (5435), `notebooks/01_eda_donnees.ipynb` + 7 figures, 55 tests — [rapport](ia/rapports/etape-01-poi-meteo.md)
    - [x]  **Seed réaliste et idempotent du catalogue** (décision du 11/10/2026 — 8 activités ne suffisent pas pour évaluer recherche, recommandation et solveur) : **≥ 30 activités à Djerba**, **60 à 100 au total sur 5 villes**, avec coordonnées GPS, prix en DT, durées, catégories et **créneaux sur 4 semaines**, traduits **fr / en / ar** (`titre_en/ar`, `description_en/ar`). Script dans `services/catalog/scripts/` (catalog reste propriétaire de ses données), sans écraser les activités existantes `must` — `seed_catalogue_demo.py` : 86 activités (32 à Djerba), 3 664 créneaux — [rapport](ia/rapports/etape-01-seed-catalogue.md)
    - [x]  **Photos du catalogue de démo** — `seed_photos_demo.py` : 86 photos Wikimedia Commons sous licence libre, versionnées dans `static/activities/demo/`, crédits sur `/credits` — [rapport](ia/rapports/etape-01-photos-catalogue.md)
    - [x]  **Offres de voyage et nouvelles catégories** (19/10/2026) — `seed_offres_voyage_demo.py` : 27 séjours (solo / couple / famille dans chaque zone), 632 vols sur 28 jours (18 lignes réelles), 35 voitures, 32 transferts, 40 photos ; 3 catégories d'activités (Bien-être, Famille & loisirs, Golf) et 21 activités de plus (107 au total) ; données de test « sahra » / « touzer » supprimées — [rapport](ia/rapports/etape-01-offres-voyage.md)
- [x]  **2 — Enrichissement sémantique du catalogue** (modules 2 & 3) — attributs IA dans catalog (thèmes, public, `niveau_marche`, intérieur, moment idéal), `/internal/activities/export`, pré-étiquetage LLM + validation admin `M · must` — 8 colonnes + 5 contraintes CHECK (migration idempotente), export paginé avec `modifie_depuis`, pré-étiquetage par règles hors-ligne (Claude / Ollama prêts), page admin « Tags IA » fr/en/ar, 51 tests — [rapport](ia/rapports/etape-02-enrichissement-catalogue.md)
    - [ ]  **Validation humaine des tags** dans l'admin (critère de « fini » du guide : 100 % des activités actives validées) — 0 / 117 au 19/10/2026 `S · must`
    - [ ]  Supprimer ou dépublier les 2 activités de test publiées (« claude » n° 10, « Chien a verdure » n° 97) `S · must`
- [x]  **2-bis — Hébergements et offres de transport pour l'IA** (module 2 + architecture, guide v2) — export interne des hébergements, recherche structurée **en direct** vols / voitures / transferts (sans index vectoriel), aéroports localisés, architecture et documentation à jour `M · must` — référentiel `aeroports` (14) + 7 colonnes (migration idempotente `add_transport_ia.py`, 27/632/35/32 lignes conservées, 99/99 libellés de lieu résolus), 5 routes `/internal/*` (correspondances à 1 escale, durée réelle par fuseau), 5 POI `aeroport` (OSM), 37 + 9 tests (catalog 88, ai 64) ; 51 tests de l'étape 2 toujours verts — [rapport](ia/rapports/etape-02bis-transport-catalogue.md)
    - [ ]  Exposer les nouvelles colonnes de lieu (ville, code aéroport) dans les formulaires admin des voitures et transferts (aujourd'hui déduites du libellé) `S · should`
    - [ ]  Compléter le seed : transferts retour (hébergement → aéroport) pour chaque zone — 3 seulement aujourd'hui, aucun à Djerba `S · should`
- [x]  **3 — Service `ai` et couche LLM hybride** — scaffold :8008 (`app/main.py` sur les modèles, config et base déjà créés à l'étape 1), gateway `/api/ai`, `LLMProvider` Claude/Ollama + fallback, table `llm_appels`, **client catalog (`ServiceClient`) prêt pour les routes de l'étape 2-bis** (timeouts, erreurs typées, URL en `127.0.0.1`) ; sans clé Anthropic, `LLM_PROVIDER=ollama` suffit `M · must` — service FastAPI + pgvector 0.8.7, `/api/ai/health` via gateway, SDK `anthropic` 2.3.0 (`claude-sonnet-5-5`, pas de `temperature`, repli serveur sur refus), Ollama `qwen2.5:3b` (le 7b ne tient pas en RAM sur ce poste), mode `auto` sans bascule sur refus, `llm_appels`, `ClientCatalog` à erreurs typées, URL inter-services en `127.0.0.1` (282 → 29 ms), 111 tests ai ; vrais appels Ollama json / texte / outil réussis (58 à 237 s) — [rapport](ia/rapports/etape-03-service-ai-llm-hybride.md)
    - [ ]  Premier appel **Claude réel** : **non prévu (pas de budget)** — le code reste compatible via `ClientLLM`, seul Ollama est utilisé `S · could`
    - [x]  Rendre Ollama utilisable en démo sur ce poste : plus de RAM pour Docker (`.wslconfig`) ou une autre machine ; `OLLAMA_TIMEOUT_S` adapté `S · should` — banc LLM (02/12/2026) : schéma minimal, num_ctx 3072, `OLLAMA_NUM_PARALLEL=1` ; par la route, pile lancée, **0/29 replis** (11/29 avant, surtout à cause d'un préchauffage raté), p95 23,9 s (marge mince sous 25 s) ; `.wslconfig` proposé dans RUN.md, non appliqué — [rapport](ia/rapports/etape-04-llm-banc.md)
    - ✅ **Décidé à l'étape 1 (13/10/2026)** : conteneur Postgres **dédié** `postgres-ai` (`pgvector/pgvector:pg16`, port hôte **5435**, base `voyara_ai`) ; les 5 bases du conteneur `postgres` restent intactes — [ADR-007](architecture.md#adr-007--microservice-ai-dédié-pgvector-et-llm-hybride), [rapport](ia/rapports/etape-01-poi-meteo.md)
- [x]  **4 — Module 1 : comprendre le voyageur (NLU)** — `DemandeVoyage` **+ bloc transport** (`ville_depart`, `besoins_transport` vol/voiture/transfert, `preferences_transport`, `budget_inclut_transport`), `POST /api/ai/comprendre`, question si un vol est demandé sans ville de départ ni date ; 100 demandes annotées (≥ 20 ar/darija, **≥ 25 avec transport**), F1 par champ ≥ 0,85 (champs transport compris) `L · must` — **livrée avec réserve : F1 macro 0,841 [0,810 ; 0,867] et transport 0,831 [0,753 ; 0,890] sur le test, critère 0,85 non atteint en valeur ponctuelle mais compris dans l'IC 95 % ; amélioration prévue via un jeu de validation (pistes NLU)** — [rapport](ia/rapports/etape-04-module1-comprehension.md)
    - [x]  **Ajout de la ville Tabarka** (09/11/2026) — moteur IA (POI, météo) et jeu NLU ; G-023 réannotée — [rapport](ia/rapports/etape-04-ajout-tabarka.md) `S · should`
    - [ ]  Tabarka : collecter POI et météo, ajouter séjours/transport au catalogue (puis TBJ dans `AEROPORTS_REFERENCE` et carte d'accueil), ajouter un cas hors catalogue (Bizerte) au jeu dev `S · should`
    - [x]  **Villes de toute la Tunisie** (09/11/2026) — 29 villes (24 gouvernorats) dans le moteur IA et le jeu NLU ; G-131 réannotée, G-137/G-138 hors catalogue ajoutées — [rapport](ia/rapports/etape-04-villes-tunisie.md) `S · should`
    - [x]  **14 écarts de relecture + G-137/G-138** (10/11/2026) — 4 erreurs et 10 avertissements tranchés dans les Excel, G-137/G-138 ajoutées, relectures appliquées (184 valide, 8 corrige, 0 erreur), κ moyen 0,919 — [rapport](ia/rapports/etape-04-module1-comprehension.md) `S · must`
    - [x]  **Module 1 NLU** (10/11/2026) : hybride v1 sur le test (115) F1 macro **0,841** [0,810 ; 0,867], transport **0,831** [0,753 ; 0,890] ; v2 (transport par le LLM, décidée après le test) écartée sur le dev (0,945 < 0,99) ; garde-fou anti-invention des voyageurs ajouté ensuite (mesuré sur le dev seulement) ; `POST /api/ai/comprendre` opérationnel (hybride 14-17 s après préchauffage, repli règles sinon) — [rapport](ia/rapports/etape-04-module1-comprehension.md) `L · must`
    - [x]  **Accueil branché sur `POST /api/ai/comprendre`** (10/11/2026) — zone « Curation intelligente » : envoi via le gateway (auth facultative, délai 35 s), carte « Ce que nous avons compris » + question de clarification + badge de méthode, erreurs 429 / 503, fr/en/ar + RTL ; 8 tests vitest ; captures réelles — [rapport](ia/rapports/etape-04-accueil-comprendre.md) `S · should`
    - [x]  **Correctifs des règles signalés en démo** (28/11/2026) — « deux petites enfants » et « 4jrs / jr / 5 nhar » compris par les règles ; 6 tests ; dev inchangé (0,997) — [rapport](ia/rapports/etape-04-correctifs-regles.md) `S · should`
    - [x]  **Interface « LLM test »** (28/11/2026) — bouton temporaire + page `/llm-test` : règles / Ollama seul / hybride en direct (calcul en arrière-plan, gateway inchangé), vert/rouge sur les exemples dev et test (règles d'`evaluer_nlu.py`), aperçu des activités (TF-IDF, e5 gelé), résultats de l'étape 4, signalements vers `retours_demo.jsonl` (409 pour le test), `keep_alive` Ollama 30 min ; ai 321 passed, vitest 22 ; captures fr/ar réelles ; à retirer après la soutenance — [rapport](ia/rapports/etape-llm-interface-test.md) `S · should`
    - [x]  **Pistes NLU** (28/11/2026) — jeu de validation de 29 demandes (écrites par Claude en connaissant les règles, relues par ali ; phrases de l'équipe abandonnées sur décision de l'utilisateur) ; variante B (priorité des règles sur `type_voyage` et `niveau_marche_max`) retenue sur ce jeu : F1 macro 0,837 contre 0,831, `type_voyage` 0,773 contre 0,667 ; passage final unique sur le test : hybride B **0,842** [0,807 ; 0,870] (officiel 0,841), critère 0,85 toujours non atteint ; `statut = delai` dans `llm_appels` ; préchauffage Ollama au démarrage (replis à froid 29/29 → 12/29) ; ai 360 passed — [rapport](ia/rapports/etape-04-pistes-nlu.md) `M · should`
    - [x]  **Banc LLM** (02/12/2026) — correctif du cache d'évaluation (par modèle et par schéma) ; optimisation d'Ollama mesurée sur la validation (num_ctx 3072, num_predict 150, num_thread par défaut, **schéma minimal** : F1 0,837 → 0,851, p50 12,5 → 10,2 s) ; banc de 5 modèles gratuits (critère fixé avant la mesure) → **qwen2.5:3b conservé** (0,851, 9,8 s ; qwen2.5:1.5b 0,831 en 5,5 s ; gemma2:2b et phi3.5 écartés à 3/29 replis) ; `docs/ia/resultats/llm_banc.md` ; ai 517 passed — [rapport](ia/rapports/etape-04-llm-banc.md) `M · should`
    - [x]  **Fournisseur Groq, niveau gratuit** (03/12/2026) — `app/llm/groq.py` (sortie JSON stricte, outils, 429 → repli, garde-fou du plan payant, coût 0) ; `LLM_PROVIDER=groq`, `auto` = Claude → Groq → Ollama ; défauts et `.env` inchangés (démo) ; banc sur la validation (critère fixé avant la mesure) : **gpt-oss-20b 0,842, p95 1,1 s** contre qwen2.5:3b 0,851 / 12,0 s → **Groq recommandé pour la NLU** (de justesse, IC recouvrants), activation laissée à l'utilisateur ; agent : **0/4 vraiment réussis** (questions de la règle 3 du prompt, 429 dès le 4e appel) ; `docs/ia/resultats/llm_groq.md` ; ai 846 passed — [rapport](ia/rapports/etape-04-llm-groq.md) `S · could`
    - [x]  **Exemples few-shot dynamiques** (03/12/2026) — correctif de la clé du cache (exemples) ; k demandes du dev les plus proches par e5, repli sur les 5 exemples fixes ; banc sur la validation (2 modèles × fixes / k=3 / k=5 × 2 passages, critère fixé avant la mesure) : aucune variante ne bat qwen2.5:3b fixes (0,851, p95 18,6 s) → **configuration actuelle conservée**, `NLU_EXEMPLES=fixes` ; le prompt dynamique casse le cache de prompt d'Ollama (évaluation 1,5 s → 10-23 s) ; `docs/ia/resultats/llm_fewshot.md` ; ai 749 passed — [rapport](ia/rapports/etape-04-llm-fewshot.md) `S · could`
    - [ ]  Suites des 29 villes : collecter POI et météo des 20 nouvelles villes (une à la fois, avec pause), ajouter du contenu au catalogue dans les nouvelles villes (puis SFA/GAE/GAF dans `AEROPORTS_REFERENCE`) `M · should`
- [x]  **5 — Module 2 : recherche sémantique, RAG et recherche transport** — `documents_index` pgvector (activités **+ hébergements** via `/internal/stays/export` + POI), BM25 + embeddings + RRF, `POST /api/ai/rechercher`, Recall@k / nDCG / MRR ; **`app/transport/` + `POST /api/ai/transport/rechercher`** : appels en direct aux routes 2-bis, cache 5 min, dégradation propre, ≥ 20 requêtes transport (exactitude 100 %) — **livrée avec réserve** (28/11/2026) : nDCG@10 sur 100 requêtes, index complet, BM25 0,616 < vecteur 0,634 < **hybride 0,689** (vecteur − BM25 non significatif ; activités seules : hybride 0,807 ≈ vecteur 0,820) ; réindexation complète 62-80 s ; transport 67/67 offres exactes (26 requêtes) ; ai 414 passed — [rapport](ia/rapports/etape-05-module2-recherche-semantique.md) `L · must`
    - [x]  **Validation DL : embeddings pour la recherche d'activités** (15/11/2026, Ons) — Transfer Learning vs Fine-Tuning de `multilingual-e5-base` sur 70 requêtes fr/en/ar/darija : nDCG@10 e5 gelé **0,796**, fine-tuné 0,758 (3 graines), TF-IDF 0,626 ; e5 gelé retenu pour l'étape 5 — [rapport](ia/rapports/etape-dl-recherche.md) `M · must`
    - [ ]  Suites : relecture du jeu de test par Boutheina, paires rééquilibrées (fr, darija, négatifs difficiles), modèle sur Drive, 5 slides `S · should`
    - [x]  **Interface « DL test »** (16/11/2026) — bouton temporaire + page `/dl-test` : résultats et tests en direct de la recherche (Ons) et de la classification (Boutheina), sans LLM ; à retirer après la soutenance — [rapport](ia/rapports/etape-dl-interface-test.md) `S · should`
- [x]  **6 — Module 3 : recommandation Top-5 et Top-3 transport** — score explicable pondéré + MMR, `POST /api/ai/recommander` ; **`app/transport/classement.py`** : Top-3 par type (prix, durée, escales, horaires, capacité, préférences) avec raisons fr/en/ar ; précision@5 + ablation, Top-1 transport conforme sur 20 cas `L · must` — **livrée avec réserve** (01/12/2026) : < 1 s à chaud (p50 307 ms), 2,3-3,7 s à froid ; raisons fr/en/ar ; transport **20/20** ; P@5 sur 22 profils annotés par Claude : complet **0,482** < recherche seule 0,664, sans MMR 0,700 (MMR λ = 0,7 : −0,218) ; poids dans un fichier TOML, note inactive (0 avis) ; ai 478 passed — [rapport](ia/rapports/etape-06-module3-recommandation.md)
    - [x]  **Trancher le MMR** (01/12/2026) — jeu de validation de 10 profils relu, critère fixé avant la mesure : **λ = 0,9** retenu (validation 0,720 ; sans MMR 0,740 à 0,04 près mais moins diversifié) ; passage final unique sur `reco_cas.jsonl` : P@5 **0,691** contre 0,664 pour la recherche seule (écart non significatif) — [rapport](ia/rapports/etape-06-mmr.md) `S · must`
    - [ ]  Relire `docs/ia/relecture/relecture_reco.md` (22 profils annotés par Claude) `S · must`
- [ ]  **7 — Modules 4 & 5 : itinéraire et optimisation sous contraintes** — OR-Tools CP-SAT + glouton de secours ; étapes **vol, transfert, location_voiture** ; aucune activité avant l'arrivée ni après le départ ; choix voiture ou transferts ; budget ventilé (vols, transferts, voiture, hébergement, repas, activités, déplacements) ; `POST /api/ai/itineraire`, tests de propriétés (Djerba 3 j / 300 DT / famille **et** Tunis → Djerba en avion / 4 j / 1200 DT / couple avec voiture) `L · must`
    - [x]  **Lot O1 : contrat de l'itinéraire, budget ventilé, solution assouplie** (28/11/2026, Boutheina) — `app/itineraire/` : `modeles.py` (Itineraire, Jour, Creneau, Etape, Budget), `budget.py` (7 postes, transport inclus/exclu), `relaxation.py` (4 leviers ordonnés, jamais d'erreur) ; 56 tests purs — [rapport](ia/rapports/etape-07-o1-modeles-budget.md) `M · must`
    - [x]  **Lot O2 : solveur CP-SAT et glouton de secours** (02/12/2026, Ons) — `app/itineraire/solveur.py` : `PlanificateurCPSAT` (interface `Planificateur` d'A2, branché dans `main.py` à la place de la simulation) et `PlanificateurGlouton` ; scénarios vol aller × retour du Top-3 × mobilité, CP-SAT par scénario (créneaux, `moment_ideal`, niveau de marche, fenêtre de vol, logistique, budget en contrainte dure), limite 2 s ; banc de 60 demandes : CP-SAT ≥ glouton 46/46 (budget possible), budget respecté 46/46 contre 31/46 pour la simulation, 254 ms en médiane, 0 repli ; tests de propriétés d'O3 verts pour les 3 planificateurs ; ai 677 passed — [rapport](ia/rapports/etape-07-o2-solveur.md) `L · must`
    - [x]  **Lot O3 : endpoint, tests de propriétés et cas de référence** (01/12/2026, Boutheina) — `POST /api/ai/itineraire` (`app/itineraire/construction.py` : candidats, hébergement Top-3 « le mieux classé qui laisse le budget atteignable », planification, relaxation O1 puis replanification ; 503 si activités indisponibles, dégradation sinon, repli sur la simulation) ; hypothesis : 5 propriétés pour tout planificateur, 0 contre-exemple hors un défaut documenté de la simulation (voiture + transfert « oui ») ; Tunis → Djerba 1 077,71 ≤ 1 200 DT en 3 ms, Djerba 300 DT infaisable (repas 600 DT) → assoupli + avertissement ; **planificateur = simulation en attendant O2** ; convention « N jours = N − 1 nuits » (étape 5, O1, simulation), hébergement « une activité par jour », démo réelle Tunis → Djerba 2 200 DT en 1,4 s ; ai 650 passed — [rapport](ia/rapports/etape-07-modules4-5-itineraire-budget.md) `M · must`
- [ ]  **8 — Module 6 : agent intelligent** — boucle à outils (+ `rechercher_transport`, `proposer_reservation` étendu), conversations persistées, SSE `POST /api/ai/agent/messages`, **4 scénarios** (planifier, modifier, justifier, transport) ; l'agent ne réserve ni ne paie jamais `L · must`
    - [x]  **Lot A1, partie 1 : contrat des 9 outils** (29/11/2026, Ons) — arguments + réponse de chaque outil, 5 branchés (analyser_demande, rechercher, rechercher_transport, obtenir_meteo, proposer_reservation), 4 à brancher (recommander, construire_itineraire, modifier_itineraire, justifier_choix) ; logique des routes de l'étape 5 partagée ; ai 430 passed — [rapport](ia/rapports/etape-08-a1-contrat-outils.md) `M · must`
    - [x]  **Lot A1, partie 2 : boucle agentique** (02/12/2026, Ons) — `app/agent/boucle.py` (`BoucleLLM`, contrat `flux.BoucleAgent` d'A3) + `prompt.py` ; 8 itérations au plus, budget de 60 000 jetons, 4 outils par réponse, conclusion forcée sans outil, refus poli sans bascule ; outils rejoués en texte (Claude et Ollama) ; branchée dans `main.py` (`app.state.boucle`) ; 10 tests avec LLM simulé dont un de bout en bout par l'endpoint SSE ; ai 673 passed ; **pas encore jouée avec un vrai LLM** — test prêt : `scripts/essai_agent_reel.py` (03/12/2026) — [rapport](ia/rapports/etape-08-a1-boucle.md) `M · must`
    - [x]  **Lot A1 : correctifs après l'essai réel** (03/12/2026, Ons ; essai d'Ali avec Ollama) — chaînage analyse → construction avec défauts annoncés, appels écrits en texte exécutés, critère « réussi » par attendu (outil + version), `_sources_demo` corrigé ; essai d'Ali relu : réellement 0/4 avant correctifs ; à rejouer — [rapport](ia/rapports/etape-08-a1-llm-reel.md) `M · must`
    - [x]  **Lot A2 : mémoire, modifications incrémentales et justifications** (01/12/2026, Ghayth) — tables `conversations` (UUID), `messages`, `itineraires_versions` (version suivante sous verrou, base périmée refusée) ; « moins marcher », « pas de voiture », « un vol plus tôt » par règles fr/en/ar/darija, toujours depuis la dernière version ; différence exacte entre versions (étapes, transport, 7 postes, demande) ; justifications à partir des composantes réelles de l'étape 6, aucun nombre inventé (testé) ; outils `modifier_itineraire` et `justifier_choix` branchés ; solveur O2 remplacé par un planificateur simulé derrière une interface ; ai 599 passed — [rapport](ia/rapports/etape-08-module6-agent-A2.md) `L · must`
    - [x]  **Lot A3 : conversation en streaming** (01/12/2026, Ghayth) — `POST /api/ai/agent/messages` en SSE (conversation, texte, outils, `itineraire_mis_a_jour` à chaque nouvelle version, fin/erreur, ping 15 s), `GET /api/ai/agent/conversations/{id}` ; auth facultative (401), 6/minute ; interface `BoucleAgent` proposée à A1 (boucle simulée dans les tests, `agent_indisponible` en production) ; gateway : relais en flux des routes SSE (60 s entre morceaux, 180 s au total) + nginx sans tampon ; flux prouvé sur vrais serveurs uvicorn ; ai 609 passed, gateway 4 passed — [rapport](ia/rapports/etape-08-module6-agent-A3.md) `M · must`
    - [x]  **Lot A4 : 4 scénarios de bout en bout, script de démo, évaluation** (01/12/2026, Boutheina) — planifier, moins marcher, justifier (activité, vol), vol + voiture puis transferts, par la route SSE ; contrôles par tour : fin en ≤ 8 itérations, aucune réservation (lien seul), aucune valeur inventée (montants, horaires, vols, dates comparés aux résultats d'outils) ; outil `construire_itineraire` branché (O3 + A2, commit à relire par Ons) ; **boucle simulée déterministe `BoucleScenario` en attendant la boucle A1**, planificateur simulé ; `scripts/scenario_demo.py` (boucle A1 si présente) : 4/4 réussis ; ai 663 passed — [rapport](ia/rapports/etape-08-module6-agent-A4.md) `M · must`
    - [x]  **Préparation de la validation** (02/12/2026, Boutheina) — 3 itinéraires réels rejoués avec `PlanificateurCPSAT` (couple 2 200 DT : 2 198,91 DT, 1 · 2 · 2 · 1 ; famille 1 500 DT : 1 476,86 DT, 1 · 1 · 2 sans relaxation ; famille 300 DT : avertissement chiffré) ; `scenario_demo.py --boucle {auto,reelle,simulee}` (plan B ; `auto` réparé : 4/4 en échec depuis la fusion d'A1) ; aucun LLM sur le poste, boucle simulée 4/4 ; ai 703 passed — [rapport](ia/rapports/etape-08-demo-validation.md) `S · must`
- [ ]  **9 — Interface voyageur « Planifier mon voyage »** — (prérequis issu de l'étape 4 : `keep_alive` Ollama + appel de préchauffage, streaming ou délai `/api/ai` propre au gateway — 17 % des appels NLU dépassent 25 s) — page `/planifier` (Next), chat streaming, timeline **avec étapes vol / transfert / voiture**, carte (aéroport + trajets), budget avec les nouveaux postes, partage, feedback, fr/en/ar + RTL `L · must`
    - [x]  **Choix de la destination et dialogue guidé** (03/12/2026, Ons) — API de lieux (29 villes + Photon/OpenStreetMap, rattachement à la ville couverte, « Ma position ») ; `POST /api/ai/planifier/tour` : une question à la fois, au plus 4 (moins si la demande est complète), formes alternées, activités / déplacement / cuisine, alternance garantie, récapitulatif avec valeurs par défaut annoncées, itinéraire compact ; accueil fr/en/ar ; 28 tests — [rapport](ia/rapports/etape-09-dialogue-guide.md) `M · must`
    - [x]  **Frise complète, carte et budget détaillé** (03/12/2026, Ghayth) — chaque étape porte son nom et sa position (`nom`, `latitude`, `longitude`, ajoutés au contrat O1) posés après la planification à partir des faits connus (candidats, vols, agence, aéroports OSM), aussi dans les versions modifiées par l'agent ; frise jour par jour et par moment, carte MapLibre (repères numérotés par jour, un repère par lieu, trajets, hébergement), sélection étape ↔ repère, budget par poste ; aucune position inventée ; fr/en/ar ; ai 772 passed, site 41 passed — [rapport](ia/rapports/etape-09-frise-carte.md) `L · must`
- [ ]  **10 — Back-office : paramétrage et analytics IA** — paramètres (dont **poids et paramètres transport**), statistiques, qualité ; agrégation BFF admin ; écrans Vite `M · should`
- [ ]  **11 — Évaluation globale, tests et CI** `M`
    - [ ]  Version réduite : évaluations **NLU, recherche (dont transport) et itinéraire** chiffrées et reproductibles (`docs/ia/resultats/`) `must`
    - [ ]  Reste : bout en bout sur 30 scénarios (**≥ 10 avec transport** : cohérence horaire vol ↔ activités), LLM-as-judge + évaluation humaine, comparaison Claude vs Ollama complète, CI GitHub Actions du service `ai` `should`
- [ ]  **12 — Sécurité, coûts et RGPD du moteur IA** — jeu adversarial d'injection de prompt, plafonds tokens/coût, masquage PII, **aucun passeport ni permis demandé**, suppression RGPD étendue aux conversations `M · should`
- [ ]  **13 — Démo, rapport et soutenance** — seed de démo (dont vols Tunis ↔ Djerba, voitures et transferts à Djerba), `docs/ia/demo.md` (4 scénarios) + plan B hors-ligne, diagrammes, chapitre « Moteur IA » dans `rapport.tex` `M · must`
- [ ]  **Collecte des offres : 2e source de données** — connecteurs (API officielles, flux des partenaires, scraping autorisé) → contrôles → file d'attente → publication / mise à jour / expiration automatiques ; plan : [plan-collecte-offres.md](ia/plan-collecte-offres.md) `L · should`
    - [x]  **Lot 1 : socle de collecte** (02/12/2026, Ons, contrat de Boutheina) — tables `sources_donnees`, `collectes`, `offres_importees` ; provenance et promo sur les 5 tables d'offres (migration idempotente, 55 instructions) ; pipeline contrôles → empreinte → doublons → file d'attente (confiance manuelle) ou publication → expiration par les champs existants ; planificateur (registre des connecteurs, journal, `COLLECTE_AUTO`) ; routes admin `/api/v1/collecte/*` + gateway ; 22 tests ; catalog 170 passed — [rapport](ia/rapports/etape-collecte-lot-1-socle.md) `L · should`
    - [x]  **Lot 2 — Connecteurs API officielles** (02/12/2026, Boutheina) — `ConnecteurDuffel` (mode test, `ref_externe` stable par segments, validité = collecte + 2 × fréquence bornée au départ, prix en DT par taux datés, jeton de production refusé) et `ConnecteurApiPartenaire` (correspondance par chemins pointés, pagination page/curseur, élément invalide écarté avec motif) ; erreurs → `ErreurCollecte`, rien de publié à moitié ; 59 tests sans réseau (réponses construites d'après la doc) ; catalog 174 passed ; **branché sur le pipeline du lot 1 le 03/12/2026** (aiguilleur `ConnecteurApi` du canal « api », `places_par_defaut` = 9 marquées estimées, vols avec escale écartés, source de test `sources/api/duffel_test_tun_dje.json` inactive ; critères 1 et 2 vérifiés sur la réponse enregistrée : vol visible dans `/offres/vols` et `/internal/flights/search`, 2e collecte = mise à jour sans doublon ; catalog 253 passed) ; essai réel Duffel en attente d'accord — [rapport](ia/rapports/etape-collecte-lot-2.md) `M · must`
    - [x]  **Lot 3 : flux des partenaires** (03/12/2026, Ghayth) — une source `partenaire` par prestataire ; formulaire « Publier un séjour », import CSV/JSON (rapport ligne par ligne) et API avec clé (`X-Api-Key`, empreinte SHA-256 seule) → **pipeline et file d'attente du lot 1** (modération unique), offre déjà validée mise à jour directement ; « Offres envoyées » (état, motif) ; promotions datées affichées et facturées (prix du jour) ; 2 ajustements du lot 1 (activité rattachée au prestataire, sources partenaires non planifiées) ; fr/en/ar ; catalog 286 passed (base vierge), client 38, admin 20 — [rapport](ia/rapports/etape-collecte-lot-3.md) `L · should`
    - [x]  **Lot 4 : scraping autorisé** (02/12/2026, Ons) — `ConnecteurScraping` : preuve d'autorisation obligatoire, `robots.txt` relu à chaque passage (Crawl-delay respecté), robot identifié, 5 s entre requêtes, arrêt sur 403/429, même site, aucune donnée personnelle, page modifiée détectée ; extracteur décrit en JSON par source ; 35 tests sur pages enregistrées, sans réseau ; **6 sources réelles sur 73 sites relevés : Traveltodo, Promohotel, Carthage Land (2), Djerba Explore, AMVPPC → 199 hébergements et 38 activités publiés, moteur IA réindexé** (accords écrits en attente, portés par l'établissement) ; vols : pas de prix dans les pages des compagnies → lot 2 — [rapport](ia/rapports/etape-collecte-lot-4-scraping.md) `M · should`
    - [x]  **Lot 5 : page admin « Sources & collectes »** (03/12/2026, Ghayth) — écrans Vite branchés sur les routes du lot 1 (`/api/v1/collecte`) : registre (fréquence, confiance, configuration JSON sans secret, preuve + date d'accord), une source de scraping ne s'active qu'avec un **accord daté** (« EN ATTENTE » ne suffit pas ; bandeau pour les sources actives sans accord), « Lancer maintenant » et historique, file d'attente (valider / rejeter avec motif, doublons) ; fr/en/ar ; tests admin ajoutés (20) ; contrat vérifié sur les vraies routes — [rapport](ia/rapports/etape-collecte-lot-5.md) `M · should`
    - [x]  **Lot 6 : qualité et fraîcheur** (03/12/2026, Boutheina, périmètre réduit) — contrôles métier dans `app/collecte/qualite.py` appelés par le pipeline (remise > 80 %, promo hors validité, aéroports hors référentiel, dates et durée de vol, prix hors bornes par type ; promo sans date de fin et ville inconnue codées mais désactivées dans `qualite_seuils.toml` en attente de `controles_qualite.py --rejouer` sur les données d'Ons) ; rejets des connecteurs comptés dans `collectes.lues` / `rejetees` ; indicateurs par source (fraîcheur, retard > 2 × fréquence, taux de rejet et de doublons, motifs, âge, expirées, doublons entre canaux) : route admin `/api/v1/collecte/indicateurs` et `scripts/indicateurs_collecte.py` ; démo de 7 jours en transaction annulée, `collecte_*.csv`, notebook `06_qualite_collecte.ipynb` ; 51 tests, catalog 304 passed ; **reporté** : priorité entre canaux et colonne `rejets_connecteur` — [rapport](ia/rapports/etape-collecte-lot-6-qualite.md) `M · should`
    - [ ]  Lot 7 : avenant ADR-007 et vérification côté moteur IA — Ali `S · should`

---

## ✅ Livrables attendus

- [x]  Application web responsive multilingue (FR/EN/AR + RTL)
- [x]  API REST documentée (Swagger par microservice)
- [x]  Espace client + espace administrateur fonctionnels
- [x]  Authentification complète (inscription, confirmation e-mail, login, mot de passe oublié)
- [x]  Site public **optimisé SEO** (SSR, sitemap, robots, JSON-LD)
- [x]  Documentation technique ([architecture.md](architecture.md))
- [x]  Gestion complète du catalogue depuis l'admin (J1 — atteint le 14/08, une semaine d'avance)
- [ ]  Paiement Stripe opérationnel (montant total) + e-mail + QR code (J2)
- [ ]  Suite de tests + CI verte (J3)
- [ ]  Rapport de PFE + guide d'utilisation + slides (J4)
- [ ]  ~~Recommandations v1 par règles~~ → remplacé par le moteur IA (voir la [phase Moteur IA](#-phase-moteur-ia--projet-ia--cognition-5ds))

---

## 🗃️ Reporté après la soutenance (perspectives)

Volontairement **coupé** du périmètre PFE — à présenter comme perspectives dans le rapport :

- Panier / réservation multi-activités (saga multi-lignes + paiement groupé)
- Paiement par avance/acompte + gestion des remboursements Stripe
- Broker de messages (RabbitMQ/Redis) pour l'asynchrone
- RS256 + JWKS (remplacement du secret HS256 partagé)
- Alembic généralisé à tous les services (aujourd'hui : auth seulement, `AUTO_CREATE_TABLES` ailleurs)
- Routes localisées `/fr|/en|/ar` + hreflang (SEO multilingue)
- PostgreSQL managé, monitoring/observabilité complets (traces distribuées)
- Cartographie avancée (itinéraires, clusters de marqueurs)
- Moteur IA — perspectives de la présentation : **interface Prestataires** (gestion des offres par les
  partenaires), **application mobile**, **interaction vocale**, extension multi-destinations,
  apprentissage des préférences

> *Retiré le 11/10/2026* : les lignes IA/ML (« ML scikit-learn — filtrage collaboratif ») ne sont plus
> des perspectives, car le projet est désormais aussi un projet **IA & Cognition 5DS** dont le moteur IA
> est le livrable principal ([phase Moteur IA](#-phase-moteur-ia--projet-ia--cognition-5ds)).
