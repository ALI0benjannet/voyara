# Étape 08 — Lot A3 : conversation avec l'agent en streaming (rapport partiel)

> Date : 2026-12-01 · Branche : ia/etape-08-streaming (créée depuis ia/etape-08-memoire-modifs) · Module(s) : 6 (agent) · Responsable : Ghayth Mahmoud

Rapport partiel de l'étape 8 : il couvre le lot A3 du plan d'équipe. Il fait suite au lot A2
([etape-08-module6-agent-A2.md](etape-08-module6-agent-A2.md)), sur lequel la branche est construite :
la PR n° 5 d'A2 n'est pas encore fusionnée dans `main`. La boucle agentique (A1 partie 2, Ons) et les
scénarios (A4, Boutheina) restent à faire. Le rapport final de l'étape sera `etape-08-module6-agent.md`.

## 1. Objectif

Exposer l'agent au site client avec une réponse qui s'affiche au fur et à mesure :
- `POST /api/ai/agent/messages` en Server-Sent Events : texte de l'agent et événement
  `itineraire_mis_a_jour` à chaque nouvelle version ;
- `GET /api/ai/agent/conversations/{id}` : historique et dernière version de l'itinéraire ;
- authentification facultative, limite d'appels plus stricte que `/comprendre`, délai compatible avec
  le gateway.

Critères d'acceptation : le texte arrive par morceaux avant la fin du calcul ; un événement
`itineraire_mis_a_jour` à chaque nouvelle version, dans le bon ordre ; la conversation se reprend par son
id ; limite d'appels et token invalide (401) testés ; tous les tests du service ai restent verts.

État de départ :
- **La boucle d'Ons n'existe pas encore** (`boucle.py` absent de `main` comme de
  `ia/etape-08-outils-boucle`). A3 est donc construit contre une interface (`BoucleAgent`) et testé avec
  une boucle simulée déterministe.
- **Le gateway ne pouvait pas faire de streaming.** Il lisait toute la réponse du service
  (`upstream_resp.content`) avant de la renvoyer, avec un délai global de 30 s. Changer le délai ne
  suffisait pas : il fallait un relais en flux.
- **`ClientLLM.generer` (couche d'Ali) renvoie la réponse entière.** Décision validée par l'utilisateur :
  streaming **étape par étape** (texte intermédiaire, outils, réponse finale), sans modifier la couche
  LLM. Le mot par mot est une suite possible.

## 2. Réalisé

| Fichier | Créé / modifié | Rôle (une ligne) |
|---|---|---|
| `services/ai/app/agent/flux.py` | créé | Interface `BoucleAgent` et événements `Texte`, `OutilDebut`, `OutilFin`, `Fin` (contrat proposé à A1) |
| `services/ai/app/agent/routes.py` | créé | `POST /agent/messages` (SSE), `GET /agent/conversations/{id}`, auth facultative, limites, délai, ping |
| `services/ai/app/agent/simulation.py` | modifié | `BoucleSimulee` : scénario fixe qui appelle les vrais outils (tests) |
| `services/ai/app/main.py` | modifié | Routeur de l'agent ; `app.state.boucle = None` tant que A1 n'est pas livré |
| `services/ai/app/config.py` | modifié | `AGENT_LIMITE_MESSAGES`, `AGENT_LIMITE_LECTURE`, `AGENT_DELAI_TOUR_S`, `AGENT_SSE_PING_S` |
| `services/ai/tests/test_agent_routes.py` | créé | 10 tests, dont un vrai serveur uvicorn pour le flux |
| `services/ai/tests/test_main.py` | modifié | Les 2 routes de l'agent dans la liste des routes exposées |
| `gateway/app/main.py`, `gateway/app/config.py` | modifiés | Relais en flux des préfixes `PROXY_PREFIXES_FLUX`, délais propres |
| `gateway/tests/test_proxy_flux.py`, `gateway/pytest.ini` | créés | 4 tests du gateway (il n'en avait aucun) |
| `infra/nginx/web.conf` | modifié | Route SSE sans tampon, `proxy_read_timeout 180s` |
| `docs/architecture.md`, `CLAUDE.md` | modifiés | Relais en flux du gateway ; commande des tests du gateway |
| `docs/plan.md`, `docs/ia/journal.md`, `docs/ia/README.md` | modifiés | Sous-tâche cochée, ligne de journal, index des rapports |

Événements SSE, dans l'ordre :

| Événement | Données |
|---|---|
| `conversation` | `id`, `langue`, `version` (dernière connue), toujours en premier |
| `texte` | `morceau`, dès qu'il est produit |
| `outil` | `etat` (`debut` / `fin`), `nom`, puis `statut` et `duree_ms` |
| `itineraire_mis_a_jour` | une fois par nouvelle version : `version`, `version_precedente`, `origine`, `consigne`, `changements`, `itineraire` |
| `fin` | `texte` complet, `nb_iterations`, `version` |
| `erreur` | `code` (`agent_indisponible`, `delai`, `erreur_agent`) et `message`, à la place de `fin` |

## 3. Choix techniques

- **Streaming étape par étape, pas mot par mot** (décision de l'utilisateur). La couche LLM d'Ali ne
  rend que des réponses complètes. Le texte arrive donc à chaque itération de la boucle : texte
  intermédiaire, annonce de chaque outil, réponse finale. Autre option : ajouter une génération en flux
  dans `app/llm/` (Ollama et Claude le permettent). Écartée pour A3 : c'est la couche d'Ali, et la
  démo n'en dépend pas.
- **La boucle produit des événements, l'endpoint fait le SSE et la mémoire.** La boucle (A1) n'a besoin
  de connaître ni le format SSE ni les tables. C'est l'endpoint qui enregistre les messages et détecte
  les nouvelles versions en comparant le dernier numéro en base. Ainsi, une version créée par
  `construire_itineraire` (O2 + A1) ou par `modifier_itineraire` (A2) est signalée sans que l'outil ait
  à le faire.
- **Détection des versions dans la tâche qui fait tourner la boucle, juste après chaque outil.**
  Première version : la boucle tournait dans une tâche, et le flux lisait une file sans limite pour
  détecter les versions. **Le test d'ordre a échoué** : la boucle avait déjà exécuté le deuxième
  `modifier_itineraire` avant que le flux ne lise la fin du premier, si bien que les versions 2 et 3
  étaient attribuées au premier outil. Correction : la tâche productrice enregistre le résumé de
  l'outil et lit les nouvelles versions avant de reprendre la boucle. Elle dépose ensuite des
  événements SSE déjà formés. L'ordre ne dépend plus de la vitesse du client.
- **Une conversation inconnue donne un vrai 404, pas un événement.** La conversation est reprise ou
  créée *avant* d'ouvrir le flux. Un identifiant inconnu, ou celui d'une conversation d'un autre compte,
  donne 404 ; un UUID mal formé donne 422 en POST et 404 en GET. Le message du voyageur est enregistré
  avant de lancer la boucle.
- **Production sans la boucle d'Ons : événement `erreur` `agent_indisponible`** (décision de
  l'utilisateur). La boucle simulée ne sert qu'aux tests : on ne présente jamais une conversation
  scriptée comme une vraie réponse.
- **Délais.** Le tour est limité à `AGENT_DELAI_TOUR_S` = 170 s ; au-delà, l'événement est `erreur`
  `delai`. Un commentaire `: ping` part après 15 s sans événement. Si le client se déconnecte, la tâche
  de la boucle est annulée, pour ne pas consommer d'appels LLM inutiles.
- **Limites d'appels** (slowapi, par IP comme `/comprendre`, lues dans la configuration) :
  `6/minute` pour les messages, car un tour coûte plusieurs appels LLM, contre `20/minute` pour
  `/comprendre` ; `30/minute` pour la relecture.
- **Gateway : relais en flux limité à une liste de préfixes.** Autre option : relayer toutes les
  réponses en flux. Écartée : ce serait changer le comportement de toutes les routes de la plateforme
  pour un seul besoin. Pour cette route, il y a deux délais : 60 s entre deux morceaux (les pings
  arrivent toutes les 15 s) et 180 s au total. Le blocage de `/internal` reste prioritaire (testé).
- **nginx** : `proxy_buffering off`, plus l'en-tête `X-Accel-Buffering: no` envoyé par le service et
  par le gateway (sans doublon).
- **Tests de flux sur de vrais serveurs uvicorn.** Le `TestClient` de Starlette attend la fin de la
  réponse avant de la rendre (vérifié dans son code : `BytesIO`, `portal.call` bloquant) : il ne peut
  pas prouver un flux. Les deux tests de flux (service ai, puis gateway) démarrent uvicorn dans un
  thread et lisent la réponse en HTTP réel. Le service amont **attend que le client ait reçu le premier
  morceau** pour finir son calcul.

## 4. Vérification

Tests du lot :

```
PS> cd services\ai; ..\..\.venv\Scripts\python -m pytest -q -p no:cacheprovider tests/test_agent_routes.py
10 passed, 1 warning in 5.23s

PS> cd gateway; ..\.venv\Scripts\python -m pytest -q -p no:cacheprovider
4 passed in 1.84s
```

Suite complète du service ai :

```
PS> cd services\ai; ..\..\.venv\Scripts\python -m pytest -q -p no:cacheprovider
609 passed, 21 warnings in 14.36s
```

609 = 599 (fin du lot A2) + 10. Un premier lancement complet avait donné `1 failed, 608 passed` :
`test_main.py::test_routes_exposees` liste les routes publiques et ne connaissait pas les 2 nouvelles
routes. Je les y ai ajoutées et le test passe. Les avertissements sont des
`StarletteDeprecationWarning` (422) déjà présents avant ce lot.

Contrôles complémentaires :
- **Le test d'ordre a trouvé un vrai défaut** au premier lancement (versions 2 et 3 émises après le
  premier outil, cf. §3) : corrigé, puis `10 passed`.
- **Les tests de flux détectent une réponse mise en tampon** :
  - côté service ai, avec un flux modifié pour tout accumuler avant d'envoyer, le test échoue
    (`'erreur' != 'texte'` : le premier morceau n'arrive jamais pendant le calcul). Restauré : vert ;
  - côté gateway, avec `PROXY_PREFIXES_FLUX='[]'` (ancien relais en tampon), le test échoue
    (`assert 503 == 200`, après 10 s sans rien recevoir).
- **Bout en bout réel** : service ai sur :8008 (`postgres-ai` démarré, préchauffages désactivés) et
  gateway sur :8000, appel par `curl -N` :
  ```
  HTTP/1.1 200 OK
  content-type: text/event-stream; charset=utf-8
  x-accel-buffering: no
  transfer-encoding: chunked

  event: conversation
  data: {"id": "a04f74b2-…", "langue": "fr", "version": 0}

  event: erreur
  data: {"code": "agent_indisponible", "message": "L'agent n'est pas encore branché (boucle du lot A1)."}
  ```
  Token invalide via le gateway : `401`. `GET /api/ai/agent/conversations/{id}` via le gateway :
  l'historique contient le message du voyageur. L'en-tête `x-accel-buffering` apparaissait 2 fois
  (service, puis gateway) : corrigé, 1 seule fois après redémarrage. Deux conversations anonymes de
  test sont restées dans la base de dev `voyara_ai`.
- `nginx -t` (image `nginx:alpine`, `web.conf` monté) : `syntax is ok`, `test is successful`.
- `ruff check` sur les fichiers du lot : seules restent des remarques B008 (`Depends` dans les
  arguments). C'est l'usage de FastAPI, et ces remarques sont aussi présentes dans les routes existantes
  (`nlu/routes.py`, `recherche/routes.py`).

## 5. Métriques

Non applicable : aucune mesure de latence de l'agent n'est possible sans la boucle réelle (A1). Les
indicateurs (appels d'outils par tour, durée, réponses sans valeur inventée) sont prévus au lot A4.

## 6. Limites, dette technique, risques

- **Boucle réelle absente** : en production, l'endpoint répond `agent_indisponible` jusqu'à la
  livraison de la boucle d'Ons. Il suffira alors de poser `app.state.boucle` au démarrage, si son
  interface suit `BoucleAgent` (à valider avec elle).
- **Pas de texte mot par mot** : avec Ollama (> 25 s par appel), le voyageur verra les annonces d'outils
  puis la réponse en bloc. Pour faire mieux, il faut une génération en flux dans la couche LLM d'Ali.
- **Le proxy de dev de Next.js** (`rewrites` vers le gateway) n'a pas été vérifié en SSE : à contrôler
  à l'étape 9 (page « Planifier »). Le site pourra au besoin appeler le gateway directement.
- **Limite d'appels par IP** (comme le reste du service) : derrière un même NAT, plusieurs voyageurs
  partagent la limite de 6 messages par minute.
- **Conversation anonyme** lisible par quiconque connaît son UUID (non devinable) : c'est voulu pour
  la reprise sans compte. La purge RGPD des conversations est prévue à l'étape 12.
- **Le message du voyageur est enregistré même si l'agent échoue** (voulu, pour pouvoir le rejouer). La
  réponse en erreur, elle, n'est pas enregistrée.
- **Les doublons d'en-têtes `date` et `server`** viennent du proxy du gateway, pour toutes les routes et
  depuis avant ce lot. Je ne les ai pas modifiés.

## 7. À vérifier par moi

1. `docker compose up -d postgres-ai`, puis
   `cd services\ai; ..\..\.venv\Scripts\python -m pytest -q tests/test_agent_routes.py` → `10 passed`.
2. `cd gateway; ..\.venv\Scripts\python -m pytest -q` → `4 passed`.
3. Démarrer le service ai et le gateway (`.\scripts\dev.ps1`), puis :
   `curl.exe -N -X POST http://localhost:8000/api/ai/agent/messages -H "Content-Type: application/json" --data "{\"texte\":\"Bonjour\"}"`
   → `event: conversation`, puis `event: erreur` (`agent_indisponible`) tant que la boucle n'est pas branchée.
4. Relire le contrat `BoucleAgent` (`app/agent/flux.py`) avec Ons.
5. Valider avec l'équipe les limites (`6/minute`) et les délais (170 s côté service, 180 s côté gateway).

## 8. Étape suivante recommandée

- **A1 partie 2 (Ons)** : boucle conforme à `BoucleAgent` et posée dans `app.state.boucle` ; outil
  `construire_itineraire` qui enregistre la version 1 (l'endpoint émettra alors `itineraire_mis_a_jour`
  pour la v1 aussi).
- **A4 (Boutheina)** : les 4 scénarios peuvent passer par `POST /api/ai/agent/messages` avec une boucle
  à LLM simulé ; `tests/test_agent_routes.py` montre comment lire le flux (vrai serveur ou `TestClient`).
- **Étape 9** : page « Planifier » qui consomme le SSE (`fetch` + lecture du flux, car `EventSource`
  ne fait pas de POST).
