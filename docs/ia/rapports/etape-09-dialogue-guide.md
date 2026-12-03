# Étape 9 (partie) — Choix de la destination et dialogue guidé question → réponse

> Date : 2026-12-03 · Branche : ia/etape-09-dialogue-guide · Modules : 1 (compréhension), 6 (agent), interface
> voyageur (accueil) · Demandé par Ons

## 1. Objectif

Deux demandes de l'équipe :

1. **API de localisation** : le voyageur choisit sa destination dans une liste de lieux réels (villes, villages,
   plages…) au lieu de la taper librement ;
2. **dialogue alterné** : après la demande, le moteur pose les questions sur ce qui manque (activités, cuisine,
   déplacement à pied ou en voiture…), **une à la fois en attendant la réponse**, puis rassemble les réponses
   pour construire l'itinéraire. Ajouts d'Ons à la validation du plan : **3 à 4 questions au plus, moins si la
   demande contient déjà l'information**, et **des formes de questions variées** (quiz, suggestions…).

Avant : l'accueil faisait un seul échange (demande → une question affichée → rien) ; la clarification ne
couvrait que 6 champs et jamais les goûts ; aucune liste de lieux.

## 2. Réalisé

| Fichier | Créé / modifié | Rôle (une ligne) |
|---|---|---|
| `services/ai/app/lieux.py` | créé | Suggestions : 29 villes du référentiel d'abord, puis Photon (OpenStreetMap) ; chaque lieu rattaché à la ville couverte la plus proche ; cache, délai, intervalle, repli |
| `services/ai/app/lieux_routes.py` | créé | `GET /api/ai/lieux/suggestions?q=` et `GET /api/ai/lieux/proche?lat=&lon=` (bouton « Ma position ») |
| `services/ai/app/dialogue/questions.py` | créé | Ordre des questions, formats par champ, choix proposés, bornes, mots clés fr/en/ar/darija |
| `services/ai/app/dialogue/moteur.py` | créé | Moteur du dialogue : au plus 4 questions, formats alternés, alternance stricte, réponses par clic ou libres, valeurs par défaut annoncées |
| `services/ai/app/dialogue/schemas.py`, `routes.py` | créés | Contrat et route `POST /api/ai/planifier/tour` (409 si l'alternance n'est pas respectée) |
| `services/ai/app/config.py`, `app/main.py` | modifiés | Réglages `PHOTON_URL`, `LIEUX_*`, `DIALOGUE_QUESTIONS_MAX = 4` ; routes branchées |
| `services/ai/app/agent/prompt.py` | modifié | L'agent (boucle A1) suit les mêmes règles : une question par message, 4 au plus, rien sur ce qui est déjà dit |
| `services/ai/tests/test_dialogue.py`, `test_lieux.py` | créés | 20 tests sans réseau ni LLM |
| `frontend/apps/client/src/components/home/DestinationPicker.tsx` | créé | Champ de destination avec suggestions (motif ARIA combobox, clavier, « Ma position ») |
| `frontend/apps/client/src/components/home/GuidedConversation.tsx` | créé | Fil de conversation : une question, sa zone de réponse selon le format, puis récapitulatif et itinéraire |
| `frontend/apps/client/src/components/home/AiTripPlanner.tsx` | modifié | La demande (et la destination choisie) ouvre le dialogue au lieu d'un seul appel à `comprendre` |
| `frontend/apps/client/src/features/ai/planifier.ts` | créé | Appels `planifier/tour`, `itineraire`, `lieux/*` (TanStack Query) |
| `frontend/packages/api/src/endpoints.ts` | modifié | Nouvelles routes de l'IA |
| `frontend/packages/i18n/src/locales/{fr,en,ar}/common.json` | modifiés | `home.aiPlanner.dialogue.*` : questions (2 tournures), choix, lieux, récapitulatif, itinéraire |
| `frontend/apps/client/src/app/globals.css` | modifié | `.entree-douce` et `.presse` (animations sobres, mouvement réduit respecté) |
| `frontend/apps/client/src/components/home/AiTripPlanner.test.tsx` | réécrit | 8 tests du dialogue et du sélecteur (réseau simulé) |

## 3. Choix techniques

- **Photon (komoot, OpenStreetMap) pour les lieux** · alternatives : Nominatim (ses règles d'usage interdisent
  l'autocomplétion), Google Places (payant, clé et compte), référentiel seul (pas de villages ni de plages) ·
  Photon est gratuit, sans clé, fait pour l'autocomplétion ; il est limité à la Tunisie (boîte + code pays),
  mis en cache 24 h, appelé au plus toutes les 0,5 s, avec un User-Agent identifié, et seulement à partir de
  3 caractères (les villes couvertes répondent dès la 1re lettre, sans réseau).
- **Rattachement à la ville couverte la plus proche** (haversine, 80 km au plus) : « Midoun » → Djerba. La
  destination envoyée est toujours une des 29 villes du catalogue (validateur de `DemandeVoyage`), donc des
  offres réelles ; le lieu exact reste affiché au voyageur (« près de Djerba · 10 km »).
- **Dialogue déterministe, LLM seulement pour lire une réponse libre** · alternative : laisser l'agent LLM
  choisir ses questions · écartée pour l'alternance et la limite de 4, qu'un LLM ne garantit pas ; principe du
  projet « le LLM comprend, il ne décide pas ». Les réponses par clic sont lues sans LLM ; une réponse libre
  passe par `comprendre` (règles + LLM, repli sur les règles) et peut remplir plusieurs informations d'un coup.
- **Alternance garantie des deux côtés** : le site bloque la saisie pendant un tour ; le serveur refuse (409)
  une réponse à une autre question que celle posée, un tour sans réponse, une réponse au premier tour, ou un
  tour après la fin. Le serveur ne garde aucun état (le site renvoie demande + état).
- **3 à 4 questions** : `DIALOGUE_QUESTIONS_MAX = 4`, reformulations comprises ; on ne pose que ce qui manque.
  Ordre : destination ; ville de départ et date si vol ; durée ; **activités ; déplacement ; cuisine** ;
  voyageurs ; budget. Les goûts passent avant voyageurs et budget, qui ont un défaut sûr (2 adultes, budget
  libre) **annoncé** dans le récapitulatif (« par défaut »). Une demande riche ne déclenche qu'1 ou 2 questions.
- **Formes alternées** : quiz (choix unique), suggestions à cocher, curseur, compteurs, champ de lieu, date,
  texte libre ; le moteur prend la première forme différente de la question précédente ; une question reposée
  (réponse incomprise) change de forme. Deux tournures de texte par question, alternées.
- **Cuisine et déplacement sans changer le contrat `DemandeVoyage`** (utilisé par la recommandation,
  l'itinéraire et l'agent) : la cuisine ajoute le thème « gastronomie » et des activités souhaitées courtes
  (« poisson et fruits de mer »…) ; le déplacement règle `besoins_transport.voiture/transfert` et
  `contraintes.niveau_marche_max`. Les mots clés de la demande initiale (« en voiture », « poisson ») sont lus
  aussi, pour ne pas reposer la question ; correspondance par mot entier (« car » ne prend pas « Carthage »),
  arabe compris (article « ال », préfixe « و »).
- **Textes traduits côté site** (règle i18n du projet) : le serveur renvoie champ, format, variante et
  identifiants de choix ; `@voyara/i18n` affiche fr / en / ar (RTL par les propriétés logiques `ms`/`me`/`ps`).
- **Animations** (skill emil-design-eng) : entrée d'une question 220 ms ease-out par `@starting-style`, retour
  au toucher `scale(.97)` 160 ms, propriétés précises (jamais `transition: all`), survol réservé aux pointeurs
  fins, mouvement retiré si `prefers-reduced-motion` ; aucune animation sur la navigation au clavier.

## 4. Vérification

```powershell
cd services\ai; ..\..\.venv\Scripts\python -m pytest -q tests/test_dialogue.py tests/test_lieux.py
```
```
20 passed, 1 warning in 11.83s
```
```powershell
cd services\ai; ..\..\.venv\Scripts\python -m pytest -q tests/test_agent_boucle.py tests/test_agent_scenarios.py
```
```
19 passed in 17.04s
```
```powershell
cd services\ai; ..\..\.venv\Scripts\python -m pytest -q        # suite complète
```
```
FAILED tests/test_main.py::test_routes_exposees
1 failed, 748 passed, 1 skipped, 23 warnings in 104.29s
```
Le test liste les routes publiques du service : les 3 nouvelles y ont été ajoutées (`etape9`), puis
`tests/test_main.py tests/test_dialogue.py tests/test_lieux.py` → `22 passed`.
```powershell
cd frontend; npm run test ; npm run typecheck
```
```
 Test Files  3 passed (3)
      Tests  24 passed (24)
(typecheck : 0 erreur, client et admin)
```
Essai manuel de la route (règles seules) : « Je veux partir à Djerba avec ma femme » → destination et voyageurs
déjà connus ; 4 questions (durée · curseur, activités · suggestions, budget · curseur, déplacement · quiz),
jamais deux formes identiques de suite ; réponse au mauvais champ → 409 ; tour sans réponse → 409 ;
`lieux/suggestions?q=dj` → Djerba ; position de Midoun → Djerba (10,4 km). Premiers échecs corrigés : un champ
pydantic nommé `date` masquait le type `date` ; « en voiture » et l'arabe « الحوت » n'étaient pas reconnus.

## 5. Métriques

- Questions posées : 4 pour une demande vide, **1** pour « Djerba 3 jours pour 2 adultes avec 800 dinars, plage
  et culture, en voiture » (seule la cuisine manquait), 0 erreur d'alternance acceptée.
- 7 formes de question ; 9 informations couvertes ; 2 tournures × 9 questions × 3 langues sur le site.
- Tests : 20 (back, sans réseau ni LLM) + 8 (site) ; suite complète du service ai et du site relancée (§4).

## 6. Limites, dette technique, risques

- **Non vérifié dans un navigateur** ni avec un vrai LLM (aucun sur le poste d'Ons) : les réponses libres ont
  été testées avec les règles seules ; l'affichage n'a pas été regardé en vrai (fr / en / ar, mobile).
- **Photon** est un service public gratuit (« usage raisonnable ») : pour la production, héberger Photon ou
  prévoir un fournisseur payant ; en panne, seules les 29 villes sont proposées (avertissement affiché).
- L'itinéraire affiché en fin de dialogue est **compact** (heure, type d'étape, coût, lien « Voir » vers
  l'activité) : les noms des activités, la carte et la frise complète restent l'objet de l'étape 9
  (interface « Planifier mon voyage », proposée à Ghayth).
- La route `POST /api/ai/itineraire` renvoie 503 si l'index de recherche n'est pas construit : le site affiche
  alors un message d'erreur clair.
- La cuisine n'est pas encore un critère de la recommandation (étape 6) : elle oriente la recherche par les
  activités souhaitées et le thème « gastronomie ».
- `AiUnderstanding.tsx` (carte « Ce que nous avons compris ») n'est plus utilisée par l'accueil ; gardée pour
  la page de l'étape 9 ou à supprimer.

## 7. À vérifier par moi

1. `cd services\ai; ..\..\.venv\Scripts\python -m pytest -q tests/test_dialogue.py tests/test_lieux.py` → 20 passed.
2. `cd frontend; npm run test` → 24 passed ; `npm run typecheck` → aucune erreur.
3. Démarrer Docker, `.\scripts\dev.ps1` et `cd frontend; npm run dev`, ouvrir `http://localhost:5173` :
   - taper « Midoun » dans « Destination (facultatif) » → « Midoun, Djerba · près de Djerba » ;
   - écrire « Je pars en couple » puis « Générer mon voyage » → « Question 1 sur 4 », une seule question ;
   - répondre : la question suivante n'apparaît qu'après la réponse, sous une autre forme ; au plus 4 ;
   - récapitulatif (« par défaut » sur ce qui n'a pas été demandé), puis « Construire mon itinéraire » ;
   - refaire en anglais et en arabe (sens de lecture inversé).

## 8. Étape suivante recommandée

Étape 9 complète (Ghayth) : frise jour par jour avec les noms d'activités, carte et budget détaillé, à partir de
la `demande` produite par ce dialogue ; puis brancher le même dialogue dans la conversation SSE de l'agent.
