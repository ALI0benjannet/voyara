# RUN — Lancer Voyara sur ton PC (Windows)

Guide pas à pas pour faire tourner le projet en local après l'avoir cloné.
Toutes les commandes sont à taper dans **PowerShell**, à la racine du projet sauf indication contraire.

---

## 0. Prérequis à installer (une seule fois)

| Outil | Version | Lien |
|---|---|---|
| Git | récent | https://git-scm.com/download/win |
| Python | **3.12** (cocher « Add to PATH ») | https://www.python.org/downloads/ |
| Node.js | **22 LTS** ou plus | https://nodejs.org/ |
| Docker Desktop | récent (doit être **lancé**) | https://www.docker.com/products/docker-desktop/ |

Vérifier :

```powershell
git --version
python --version
node --version
npm --version
docker --version
```

Si PowerShell refuse de lancer les scripts `.ps1`, exécuter une fois :

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

---

## 1. Cloner le projet

```powershell
git clone https://github.com/ALI0benjannet/voyara.git
cd voyara
```

> Le dépôt est privé ? Ali doit d'abord t'ajouter comme collaborateur sur GitHub
> (Settings → Collaborators → Add people), puis tu acceptes l'invitation reçue par e-mail.

---

## 2. Mettre les fichiers `.env` (secrets)

Les fichiers `.env` ne sont **pas** dans Git. Ali te les envoie à part
(ne jamais les commiter ni les partager publiquement).

Il en faut **10**, chacun à sa place exacte :

```text
Voyara/
├── .env
├── gateway/.env
└── services/
    ├── admin/.env
    ├── ai/.env            ← moteur IA (modèle : services/ai/.env.example)
    ├── auth/.env
    ├── booking/.env
    ├── catalog/.env
    ├── notification/.env
    ├── payment/.env
    └── review/.env
```

Vérifier qu'ils sont tous là :

```powershell
Get-ChildItem -Recurse -Force -Filter .env -File | Where-Object { $_.FullName -notmatch 'node_modules|\.venv' } | Select-Object FullName
```

> Important : dans `services/*/.env`, `POSTGRES_PORT` doit valoir **5434**
> (c'est le port du conteneur Postgres de `docker-compose.yml`), **sauf** `services/ai/.env` :
> `POSTGRES_PORT=5435` et `POSTGRES_DB=voyara_ai` (conteneur dédié `postgres-ai` du moteur IA).

Les fichiers `.env` du frontend (`frontend/apps/*/.env.development`) sont déjà dans Git, rien à faire.

---

## 3. Installer le backend Python (une seule fois)

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\pip install -e libs/common
```

---

## 4. Démarrer la base de données (Docker)

Docker Desktop doit être ouvert.

```powershell
docker compose up -d postgres postgres-ai
docker compose ps          # attendre que postgres et postgres-ai soient "healthy"
```

`postgres-ai` (image `pgvector/pgvector:pg16`, ~150 Mo à télécharger la première fois) porte la
base `voyara_ai` du moteur IA, sur le port 5435. `dev.ps1` le démarre aussi, `stop-dev.ps1` l'arrête.

**LLM du moteur IA (facultatif).** Sans clé Anthropic, le service `ai` utilise Ollama, un modèle
local gratuit :

```powershell
docker compose --profile ollama up -d ollama
docker compose exec ollama ollama pull qwen2.5:3b     # ~1,9 Go ; qwen2.5:7b demande >= 16 Go de RAM
```

`qwen2.5:3b` a été retenu par le **banc LLM** du 02/12/2026 ([résultats](docs/ia/resultats/llm_banc.md),
[rapport](docs/ia/rapports/etape-04-llm-banc.md)) face à qwen2.5:1.5b, llama3.2:3b, gemma2:2b et phi3.5.
Réglages par défaut du service (modifiables dans `services/ai/.env`) :
- `OLLAMA_NUM_CTX=3072` (contexte d'Ollama ; à relever si un prompt grossit) ;
- `NLU_SCHEMA_MINIMAL=true` (7 champs demandés au LLM) ;
- dans `docker-compose.yml` : `OLLAMA_NUM_PARALLEL=1` et `OLLAMA_MAX_LOADED_MODELS=1`.

Si ton `services/ai/.env` fixe déjà `OLLAMA_MODEL`, `OLLAMA_NUM_CTX` ou `NLU_SCHEMA_MINIMAL`, ces lignes
l'emportent sur les valeurs par défaut.

**Poste à 8 Go de RAM : mémoire de Docker (WSL2).** Docker Desktop tourne dans une machine virtuelle
WSL2, limitée par défaut à la moitié de la RAM (3,7 Go ici). Proposition de
`C:\Users\<toi>\.wslconfig`, à créer toi-même :

```ini
[wsl2]
# Plafond de la VM Docker. Mesuré : Ollama qwen2.5:3b au pic 2,5 à 2,9 Go, les deux Postgres
# ~0,1 Go. 4 Go laissent ~0,8 Go de marge sans trop prendre à Windows.
memory=4GB
# Mémoire d'échange de la VM : un pic ralentit au lieu de tuer le modèle (cas du 7b à l'étape 3).
swap=4GB

[experimental]
# Rend progressivement à Windows le cache disque inutilisé de la VM (le fichier du modèle, ~2 Go,
# reste sinon en cache des deux côtés). C'est le réglage qui aide le plus Windows.
autoMemoryReclaim=gradual
# Le disque virtuel rend l'espace libéré (modèles supprimés) au lieu de grossir sans fin.
sparseVhd=true
```

Puis `wsl --shutdown` (ferme Docker Desktop) et relancer Docker Desktop. Le nombre de processeurs
n'est pas limité : le banc n'a montré aucun gain à fixer `num_thread`. Ce fichier ne crée pas de
RAM. Sur ce poste, le levier qui compte reste de lancer moins de choses à côté pendant une démo :
Next en dev, navigateur, et e5 du service ai (~1,1 Go, `RECHERCHE_PRECHAUFFAGE=false` si la
recherche sémantique n'est pas montrée).

Avec une clé Anthropic, la placer **toi-même** dans `services/ai/.env` (`ANTHROPIC_API_KEY=...`),
jamais dans un fichier versionné. `LLM_PROVIDER=auto` (défaut) essaie Claude puis bascule sur Ollama.

**Groq, niveau gratuit (facultatif).** Fournisseur en ligne, sans coût au niveau gratuit, utilisable
avec `LLM_PROVIDER=groq` (Groq seul) ou `auto` (Claude, puis Groq, puis Ollama en repli : quota par
minute atteint, panne, réseau). Clé à placer **toi-même** dans `services/ai/.env` (`GROQ_API_KEY=...`).
À savoir avant de l'activer : les demandes des voyageurs partent chez un tiers ; le quota gratuit est
de 8 000 jetons par minute et par modèle ; sans réseau, seul Ollama fonctionne. Mesures et
configuration recommandée : [rapport Groq](docs/ia/rapports/etape-04-llm-groq.md).

---

## 5. Première fois seulement : créer les bases, les tables et les données de démo

```powershell
# 5.1 Créer les 5 bases (voyara, voyara_catalog, voyara_booking, voyara_payment, voyara_review)
.venv\Scripts\python scripts\create_databases.py

# 5.2 Tables du service auth (migrations Alembic)
cd services\auth
..\..\.venv\Scripts\alembic upgrade head
cd ..\..

# 5.3 Démarrer tout le backend + créer le compte admin initial
.\scripts\dev.ps1 -Seed
```

Attendre ~10 secondes que les services démarrent (ils créent leurs tables), puis remplir le catalogue :

```powershell
# 5.4 Catalogue de démo (catégories, activités, créneaux, traductions, photos)
cd services\catalog
..\..\.venv\Scripts\python scripts\seed_catalog.py
..\..\.venv\Scripts\python scripts\add_translation_columns.py
..\..\.venv\Scripts\python scripts\add_places_totales.py
..\..\.venv\Scripts\python scripts\seed_translations.py
..\..\.venv\Scripts\python scripts\seed_photos.py
# Catalogue étendu pour le moteur IA : 107 activités sur 5 villes (8 catégories) + créneaux sur 28 jours
..\..\.venv\Scripts\python scripts\seed_catalogue_demo.py
# Photos de ces 107 activités (images déjà dans Git, aucun accès Internet nécessaire)
..\..\.venv\Scripts\python scripts\seed_photos_demo.py
# Offres de voyage : 27 séjours, ~630 vols sur 28 jours, 35 voitures, 32 transferts + photos (dans Git)
..\..\.venv\Scripts\python scripts\seed_offres_voyage_demo.py
# Tags IA (étape 2) : colonnes + contraintes + trigger (idempotent ; obligatoire sur une base
# créée avant l'étape 2, sans effet sur une base neuve), puis pré-étiquetage hors-ligne et import
# des propositions (non validées : la validation se fait dans l'admin, page « Tags IA »)
..\..\.venv\Scripts\python scripts\add_tags_ia_columns.py
..\..\.venv\Scripts\python scripts\pre_etiqueter.py
..\..\.venv\Scripts\python scripts\importer_propositions.py
cd ..\..

# 5.5 Codes promo de démo
cd services\booking
..\..\.venv\Scripts\python scripts\seed_promos.py
cd ..\..

# 5.6 Données du moteur IA (Internet nécessaire ; tables créées automatiquement)
cd services\ai
# POI OpenStreetMap, 29 villes (~10 min : le serveur Overpass public répond souvent 504,
# le script réessaie ; une ville en échec se relance avec --ville <nom>)
..\..\.venv\Scripts\python scripts\collecter_pois.py
# Météo Open-Meteo des 7 prochains jours (cache de 6 h)
..\..\.venv\Scripts\python scripts\rafraichir_meteo.py
cd ..\..
```

Le backend tourne déjà (étape 5.3) → passer directement à l'étape **7**.

---

## 6. Les fois suivantes : démarrer le backend

```powershell
docker compose up -d postgres
.\scripts\dev.ps1
```

Cela ouvre 8 fenêtres minimisées (auth, catalog, booking, payment, review, notification, admin, gateway).

---

## 7. Démarrer le frontend (dans un **2e terminal**)

```powershell
cd frontend
npm install        # la première fois (ou après un git pull qui change les dépendances)
npm run dev
```

---

## 8. Ouvrir l'application

| Quoi | URL |
|---|---|
| Site client | http://localhost:5173 |
| Espace admin | http://localhost:5174/admin |
| API Gateway | http://localhost:8000 |
| Santé de tous les services | http://localhost:8000/health |
| Swagger par service | http://localhost:8001/docs … http://localhost:8007/docs |

Connexion admin : les identifiants `FIRST_ADMIN_EMAIL` / `FIRST_ADMIN_PASSWORD` du fichier `.env` racine.

---

## 9. Arrêter

```powershell
# Frontend : Ctrl+C dans son terminal

# Backend
.\scripts\stop-dev.ps1

# Base de données (les données sont conservées)
docker compose stop postgres
```

---

## Récap rapide (au quotidien)

```powershell
# Terminal 1 — racine du projet
git pull
docker compose up -d postgres
.\scripts\dev.ps1

# Terminal 2
cd frontend
npm run dev
```

---

## Problèmes fréquents

| Problème | Solution |
|---|---|
| `PostgreSQL injoignable` | Docker Desktop n'est pas lancé, ou Postgres pas prêt → `docker compose up -d postgres` puis attendre 10 s |
| `Venv introuvable` | Refaire l'étape 3 |
| Port déjà utilisé (8000–8007, 5173, 5174, 5434) | `.\scripts\stop-dev.ps1`, ou fermer l'appli qui utilise le port |
| `relation "users" does not exist` | Refaire l'étape 5.2 (`alembic upgrade head`) |
| `/health` montre un service en erreur | Ouvrir sa fenêtre minimisée dans la barre des tâches pour lire l'erreur (souvent un `.env` manquant) |
| Catalogue vide sur le site | Refaire l'étape 5.4 |
| Les e-mails ne partent pas | Vérifier `MAIL_*` dans `services/notification/.env` |
| `npm install` échoue | `cd frontend`, supprimer `node_modules` puis relancer `npm install` |

## Lancer les tests

```powershell
cd services\auth
..\..\.venv\Scripts\python -m pytest

# Moteur IA (postgres-ai démarré ; Overpass, Open-Meteo, Claude, Ollama et catalog sont simulés)
cd ..\ai
..\..\.venv\Scripts\python -m pytest
# Essai manuel d'un vrai appel LLM (Ollama démarré, ou clé Claude dans services/ai/.env)
..\..\.venv\Scripts\python scripts\essai_llm.py --provider auto --mode json

# Notebook d'analyse des données (figures dans docs/ia/figures/)
cd ..\..
.venv\Scripts\jupyter nbconvert --to notebook --execute --inplace notebooks\01_eda_donnees.ipynb
```
