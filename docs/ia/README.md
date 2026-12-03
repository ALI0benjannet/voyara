# Moteur IA de Voyara

> Projet IA & Cognition — 5DS Data Science (ESPRIM) · équipe TravelMinds.
> Sources : [présentation](../../AgentIA_Voyara/PresProjCom.pdf) ·
> [guide de réalisation v2 — transport intégré](../../AgentIA_Voyara/Guide_Moteur_IA_Voyara.pdf)
> (la [version HTML](../../AgentIA_Voyara/Guide_Moteur_IA_Voyara.html) est la v1) ·
> décision d'architecture : [ADR-007](../architecture.md#adr-007--microservice-ai-dédié-pgvector-et-llm-hybride) ·
> avancement : [plan.md — Phase Moteur IA](../plan.md#-phase-moteur-ia--projet-ia--cognition-5ds) ·
> historique : [journal.md](journal.md)

## 1. Vision

**Problématique** : comment utiliser l'IA pour transformer une demande touristique exprimée
naturellement en un itinéraire **personnalisé, cohérent et adaptable** ?

> « Je vais à Djerba pendant 3 jours. J'ai 300 DT. Je voyage avec ma famille.
> Je veux découvrir la culture et profiter de la plage. »
>
> « On part de Tunis en avion, 4 jours à Djerba, 1200 DT à deux, avec une voiture. » *(v2)*

Aujourd'hui le voyageur cherche les activités, compare les prix, vérifie les distances, organise
les horaires et construit lui-même son itinéraire. Le moteur IA ajoute **une couche d'intelligence**
au-dessus de la plateforme de réservation existante : il ne la remplace pas, il transforme une
intention de voyage en plan d'action réservable.

**Principe directeur — éviter les hallucinations par construction :**

| Rôle | Qui le tient |
|---|---|
| Comprendre la demande, expliquer les choix | **LLM** (Claude API, Ollama en secours) |
| Faits (prix, horaires, places, coordonnées — y compris des vols) | **Bases de données** (catalog, review, booking, `voyara_ai`) |
| Classement des expériences | **Score mesurable** et explicable (module 3) |
| Planning jour par jour, budget | **Solveur d'optimisation** (OR-Tools CP-SAT, glouton en secours) |

L'agent **propose** ; il ne réserve et ne paie jamais seul (le bouton « Réserver » renvoie vers le
tunnel existant booking + Stripe).

## 2. Les 6 modules (v2 — transport intégré)

Depuis le [guide v2](../../AgentIA_Voyara/Guide_Moteur_IA_Voyara.pdf) (étape 2-bis), le moteur couvre
aussi les **vols, voitures de location et transferts** du catalogue. Règle : le transport **n'est
jamais vectorisé** ; il est cherché par critères exacts, en direct, dans catalog
([avenant à l'ADR-007](../architecture.md#avenant-v2-à-ladr-007--transport-intégré-20102026-étape-2-bis)).

```text
          « On part de Tunis en avion, 4 jours à Djerba, 1200 DT à deux, avec une voiture »
                                            │
                                            ▼
 ┌────────────────────────────────────────────────────────────────────────────────────────┐
 │ MODULE 6 — AGENT INTELLIGENT (étape 8)                                                 │
 │ boucle LLM à outils : analyser_demande, rechercher, rechercher_transport, recommander, │
 │ construire_itineraire, modifier_itineraire, justifier_choix, meteo,                    │
 │ proposer_reservation (activité, hébergement, vol, voiture, transfert → lien du site)   │
 │ garde-fous : max itérations, budget tokens, aucune action payante, aucun passeport     │
 │                                                                                        │
 │ ┌───────────────┐  ┌────────────────────┐  ┌───────────────┐  ┌──────────────────────┐ │
 │ │ MODULE 1      │  │ MODULE 2           │  │ MODULE 3      │  │ MODULES 4 & 5        │ │
 │ │ Compréhension │─▶│ Recherche &        │─▶│ Recommandation│─▶│ Itinéraire + budget  │ │
 │ │ étape 4       │  │ collecte           │  │ étape 6       │  │ étape 7              │ │
 │ │ DemandeVoyage │  │ étapes 1, 2, 2-bis,│  │ Top-5 score   │  │ CP-SAT : jour        │ │
 │ │ + ville_depart│  │ 5                  │  │ explicable +  │  │ d'arrivée / départ,  │ │
 │ │ + besoins     │  │ sémantique (RAG) : │  │ MMR           │  │ transferts, voiture  │ │
 │ │   transport   │  │ activités, héberg.,│  │ + Top-3       │  │ OU transferts ;      │ │
 │ │ (vol, voiture,│  │ POI                │  │   transport   │  │ budget : vols,       │ │
 │ │ transfert)    │  │ + STRUCTURÉE       │  │ par type (prix│  │ transferts, voiture, │ │
 │ │ question si   │  │   transport : vols,│  │ durée,escales,│  │ hébergement, repas,  │ │
 │ │ départ/date   │  │   voitures,        │  │ horaires,     │  │ activités,           │ │
 │ │ manquant      │  │   transferts       │  │ capacité)     │  │ déplacements         │ │
 │ └───────────────┘  └─────────┬──────────┘  └───────────────┘  └──────────────────────┘ │
 └──────────────────────────────┼─────────────────────────────────────────────────────────┘
                                │ lit via /internal/* (jamais de jointure SQL)
     ┌───────────────────────┬──┴──────────────────────┬──────────────────┬─────────────────┐
     ▼                       ▼                         ▼                  ▼                 ▼
 catalog : export       catalog : recherche       review /internal  booking /internal  collecte web :
 activités + tags,      EN DIRECT vols, voitures, notes, favoris    historique,        OSM (POI +
 hébergements           transferts, aéroports     (étape 6)         popularité         aéroports),
 (→ index pgvector)     (aucun index)                                                  Open-Meteo
                                            │
                                            ▼
   Itinéraire jour par jour, du vol aller au vol retour (arrivée · transfert · activités · repas ·
   départ) + ventilation du budget + carte (aéroport, trajets) + bouton Réserver vers le site
```

| Module (présentation) | Ce qu'il fait | Place du transport (v2) | Étapes du guide |
|---|---|---|---|
| 1 · Compréhension du besoin | Extrait destination, durée, budget, type de voyage, préférences, contraintes ; pose une question au lieu d'inventer | `ville_depart`, `besoins_transport` (vol, voiture, transfert : oui / non / indifférent), `preferences_transport` (vol direct, boîte auto, priorité prix ou confort), `budget_inclut_transport` ; question si un vol est demandé sans ville de départ ou sans date | 4 |
| 2 · Recherche & collecte | Collecte POI + météo, enrichit le catalogue, recherche hybride sémantique + lexicale | **Recherche structurée** en direct via catalog (`/internal/{flights,car-rentals,transfers}/search`) ; hébergements ajoutés à l'index via `/internal/stays/export` ; aéroports localisés (POI `aeroport`) | 1, 2, **2-bis**, 5 |
| 3 · Recommandation personnalisée | Passe de ~50 candidats aux 5 meilleurs, avec raisons lisibles | **Top-3 transport** par type demandé : prix vs budget, durée, escales, compatibilité horaire, capacité / bagages, préférences | 6 |
| 4 · Construction de l'itinéraire | Planning cohérent jour par jour | Jours d'**arrivée et de départ** (aucune activité avant l'atterrissage ni après le décollage), **transferts** aéroport ↔ hébergement, choix voiture ou transferts | 7 |
| 5 · Budget & optimisation | Respect du budget total, du temps, des distances, des horaires | **Nouveaux postes** : vols, transferts, location de voiture (en plus d'hébergement, repas, activités, déplacements) | 7 |
| 6 · Agent intelligent / adaptation | Orchestre les modules, modifie et justifie en conversation | **Nouveaux outils** : `rechercher_transport`, `proposer_reservation` étendu (vol, voiture, transfert) ; « pourquoi ce vol ? », « finalement pas de voiture » | 8 |

**Collecte de données web.** La présentation mentionne un « web scraper » pour les données
touristiques. Il est remplacé par une **collecte automatisée de données web** à partir de sources
ouvertes : **OpenStreetMap** (API Overpass, licence ODbL — restaurants, plages, musées, monuments,
souks, aéroports) et **Open-Meteo** (météo, sans clé). Raison : le scraping de sites commerciaux
(TripAdvisor, Google) viole leurs CGU et leurs licences, et casse à chaque changement de page ;
les API ouvertes sont légales, reproductibles et défendables devant un jury. Le module 2 de la
présentation reste donc entièrement couvert. Pour le transport, la source est le **catalogue
Voyara** lui-même (pas d'API de compagnies externes : voir l'avenant à l'ADR-007).

## 3. Les 4 scénarios de démonstration

| # | Le voyageur dit | Le moteur fait |
|---|---|---|
| 1 · Planifier | « 3 jours à Djerba, 300 DT, famille, culture + plage » | comprend → recherche → vérifie → construit l'itinéraire et le budget |
| 2 · Modifier | « Je préfère moins marcher » | baisse `niveau_marche_max`, remplace les activités concernées, recalcule distances et planning, liste les changements |
| 3 · Justifier | « Pourquoi le village de Guellala ? » | répond à partir des composantes réelles du score (budget respecté, distance à l'activité précédente, thème) |
| 4 · Transport *(v2)* | « On part de Tunis en avion, 4 jours à Djerba, 1200 DT à deux, avec une voiture » | cherche les vols Tunis → Djerba et retour, la voiture à l'aéroport, construit l'itinéraire entre l'atterrissage et le décollage, ventile vols + voiture dans le budget, justifie « pourquoi ce vol ? » ; propose les liens de réservation sans réserver |

## 4. Périmètre et perspectives

**MVP (présentation, diapo 15)** : saisie de la demande, recherche d'activités, recommandations,
itinéraire personnalisé, gestion du budget, modification de l'itinéraire — couverts par les
étapes 1 à 9 ; le guide v2 y ajoute le **transport** (étapes 2-bis et 4 à 9).

**Perspectives (hors périmètre de la phase IA)** : interface Prestataires (gestion des offres par
les partenaires), application mobile, interaction vocale, extension multi-destinations, agent plus
autonome, apprentissage des préférences. La réservation et le paiement existent déjà dans la
plateforme : l'IA y renvoie sans les automatiser.

## 5. Arborescence de travail

```text
docs/ia/
├── README.md          ← ce fichier (vision, modules, modèle de rapport)
├── journal.md         ← une ligne par étape terminée
├── rapports/          ← un rapport par étape : etape-NN-<sujet>.md
├── resultats/         ← (à partir de l'étape 4) métriques générées, CSV + Markdown
└── figures/           ← (à partir de l'étape 1) figures exportées pour le rapport de PFE
```

## 6. Modèle de rapport d'étape

Chaque étape se termine par `docs/ia/rapports/etape-NN-<sujet>.md`, avec exactement ces sections :

```markdown
# Étape NN — <titre>

> Date : AAAA-MM-JJ · Branche : ia/etape-NN · Module(s) : …

## 1. Objectif
Ce que l'étape devait accomplir (et son critère de « fini » dans le guide).

## 2. Réalisé
| Fichier | Créé / modifié | Rôle (une ligne) |
|---|---|---|

## 3. Choix techniques
Pour CHAQUE décision : option retenue · alternatives envisagées · pourquoi elles sont écartées.

## 4. Vérification
Commandes PowerShell exécutées et **sortie réelle** (extraits). Jamais « les tests passent » sans
la sortie ; tout échec est signalé tel quel.

## 5. Métriques
Chiffres obtenus + jeu de données utilisé (taille, provenance, version). « Non applicable » sinon.

## 6. Limites, dette technique, risques
Cas non gérés, raccourcis assumés, risques pour la démo.

## 7. À vérifier par moi
Pas à pas manuel, reproductible, pour l'étudiant.

## 8. Étape suivante recommandée
Étape suivante du guide et prérequis éventuels.
```

Règles : aucune clé API dans un rapport ; les chiffres d'un rapport doivent provenir de commandes
réellement exécutées ; les rapports sont la matière première du chapitre « Moteur IA » du rapport
de PFE (étape 13).

## 7. Index des rapports

| Étape | Rapport |
|---|---|
| 0 · Cadrage | [etape-00-cadrage.md](rapports/etape-00-cadrage.md) |
| 1 · Seed du catalogue (sous-tâche) | [etape-01-seed-catalogue.md](rapports/etape-01-seed-catalogue.md) |
| 1 · Photos du catalogue (sous-tâche) | [etape-01-photos-catalogue.md](rapports/etape-01-photos-catalogue.md) |
| 1 · Offres de voyage et nouvelles catégories (sous-tâche) | [etape-01-offres-voyage.md](rapports/etape-01-offres-voyage.md) |
| 1 · POI, météo et EDA (clôture de l'étape) | [etape-01-poi-meteo.md](rapports/etape-01-poi-meteo.md) |
| 2 · Enrichissement sémantique du catalogue | [etape-02-enrichissement-catalogue.md](rapports/etape-02-enrichissement-catalogue.md) |
| 2-bis · Hébergements et offres de transport pour l'IA | [etape-02bis-transport-catalogue.md](rapports/etape-02bis-transport-catalogue.md) |
| 3 · Service `ai` et couche LLM hybride | [etape-03-service-ai-llm-hybride.md](rapports/etape-03-service-ai-llm-hybride.md) |
| 4 · Module 1 : comprendre le voyageur (NLU) — livrée avec réserve | [etape-04-module1-comprehension.md](rapports/etape-04-module1-comprehension.md) |
| 4 · Accueil branché sur `/api/ai/comprendre` (sous-tâche) | [etape-04-accueil-comprendre.md](rapports/etape-04-accueil-comprendre.md) |
| 4 · Pistes NLU : jeu de validation, priorité des règles (variante B), statut `delai`, préchauffage (sous-tâche) | [etape-04-pistes-nlu.md](rapports/etape-04-pistes-nlu.md) |
| 4 · Banc LLM : optimisation d'Ollama, schéma minimal, choix du modèle gratuit (sous-tâche) | [etape-04-llm-banc.md](rapports/etape-04-llm-banc.md) |
| 4 · Exemples few-shot dynamiques (e5, k plus proches du dev) : non retenus, configuration actuelle conservée (sous-tâche) | [etape-04-llm-fewshot.md](rapports/etape-04-llm-fewshot.md) |
| 5 · Module 2 : recherche hybride (BM25 + e5 + RRF) et transport en direct — livrée avec réserve | [etape-05-module2-recherche-semantique.md](rapports/etape-05-module2-recherche-semantique.md) |
| 6 · Module 3 : recommandation Top 5 et classement du transport Top 3 — livrée avec réserve (MMR à trancher) | [etape-06-module3-recommandation.md](rapports/etape-06-module3-recommandation.md) |
| 6 · Choix du λ du MMR sur un jeu de validation (sous-tâche) | [etape-06-mmr.md](rapports/etape-06-mmr.md) |
| Validation DL · Recherche d'activités (e5 gelé vs fine-tuné) | [etape-dl-recherche.md](rapports/etape-dl-recherche.md) |
| Validation DL · Interface « DL test » (résultats + tests en direct, sans LLM) | [etape-dl-interface-test.md](rapports/etape-dl-interface-test.md) |
| Validation LLM · Interface « LLM test » (module 1 en direct : règles, Ollama seul, hybride) | [etape-llm-interface-test.md](rapports/etape-llm-interface-test.md) |
| 7 · Lot O1 : contrat de l'itinéraire, budget ventilé, solution assouplie (rapport partiel) | [etape-07-o1-modeles-budget.md](rapports/etape-07-o1-modeles-budget.md) |
| 7 · Modules 4 et 5 : endpoint de l'itinéraire, tests de propriétés et cas de référence (lot O3 — planificateur simulé en attendant O2) | [etape-07-modules4-5-itineraire-budget.md](rapports/etape-07-modules4-5-itineraire-budget.md) |
| 8 · Lot A1 (partie 1) : contrat des outils de l'agent | [etape-08-a1-contrat-outils.md](rapports/etape-08-a1-contrat-outils.md) |
| 8 · Lot A2 : mémoire, modifications incrémentales et justifications (rapport partiel) | [etape-08-module6-agent-A2.md](rapports/etape-08-module6-agent-A2.md) |
| 8 · Lot A3 : conversation avec l'agent en streaming (SSE) et relais en flux du gateway (rapport partiel) | [etape-08-module6-agent-A3.md](rapports/etape-08-module6-agent-A3.md) |
| 8 · Lot A4 : 4 scénarios de bout en bout, script de démo et évaluation (boucle simulée en attendant A1) | [etape-08-module6-agent-A4.md](rapports/etape-08-module6-agent-A4.md) |
| 7 · Lot O2 : solveur CP-SAT et glouton de secours | [etape-07-o2-solveur.md](rapports/etape-07-o2-solveur.md) |
| 8 · Lot A1 (partie 2) : boucle agentique | [etape-08-a1-boucle.md](rapports/etape-08-a1-boucle.md) |
| Collecte · Lot 2 : connecteurs API officielles (Duffel, API partenaire) | [etape-collecte-lot-2.md](rapports/etape-collecte-lot-2.md) |
| Collecte · Lot 6 : qualité et fraîcheur (contrôles, rejets des connecteurs, indicateurs, notebook 06) | [etape-collecte-lot-6-qualite.md](rapports/etape-collecte-lot-6-qualite.md) |
| 8 · Préparation de la validation : itinéraires réels avec CP-SAT, plan B de l'agent | [etape-08-demo-validation.md](rapports/etape-08-demo-validation.md) |
| Collecte · Lot 1 : socle de collecte des offres | [etape-collecte-lot-1-socle.md](rapports/etape-collecte-lot-1-socle.md) |
| Collecte · Lot 4 : scraping autorisé | [etape-collecte-lot-4-scraping.md](rapports/etape-collecte-lot-4-scraping.md) |
| 9 · Choix de la destination (API de lieux) et dialogue guidé question → réponse | [etape-09-dialogue-guide.md](rapports/etape-09-dialogue-guide.md) |
| 9 · Frise complète et carte de l'itinéraire (noms et positions des étapes) | [etape-09-frise-carte.md](rapports/etape-09-frise-carte.md) |
