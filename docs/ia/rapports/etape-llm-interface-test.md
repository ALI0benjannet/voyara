# Validation LLM — Interface « LLM test » (module 1 en direct : règles, Ollama seul, hybride)

> Date : 2026-11-28 · Branche : ia/llm-test (depuis `main`, `0967ff3`) · Module(s) : 1 (NLU) ; aperçu du module 2 (recherche de la validation DL)

## 1. Objectif

Créer une page temporaire « Validation LLM » (`/llm-test`), sur le modèle de la page « DL test ».
Un bouton « LLM test » est placé à côté de « DL test » dans l'en-tête. Page et bouton seront retirés
après la soutenance. Contenu de la page :

1. **Tester la compréhension.**
   - Une zone de texte et un menu d'exemples annotés : les 77 du dev (« peut servir à corriger les
     règles ») et les 115 du test (« démonstration uniquement »), avec l'annotation attendue.
   - Trois colonnes : Règles, Ollama seul, Hybride.
   - Pour un exemple annoté, chaque champ est vert ou rouge, selon les règles de
     `scripts/evaluer_nlu.py`.
2. **Activités proposées (aperçu).** Le `MoteurRecherche` de la validation DL (TF-IDF, e5 gelé) est
   interrogé avec la demande comprise, puis filtré sur les villes. Le résultat est marqué
   « aperçu ».
3. **Résultats mesurés** de l'étape 4 : F1 macro, F1 transport, IC 95 %, latence et conditions API.
4. **« Signaler une erreur »** : le retour est ajouté à `services/ai/data/eval/retours_demo.jsonl`.
   Il est refusé (409) pour un texte du jeu test.

Contraintes : aucun appel payant (Ollama `qwen2.5:3b` uniquement), gateway inchangé, calculs LLM en
arrière-plan avec interrogation régulière de leur état, préchauffage avec `keep_alive`.

**Critère de « fini »**, tiré de la demande :
- routes et page en place ;
- tests pytest et vitest, typecheck ;
- vérification réelle dans le navigateur avec Ollama : captures fr et ar sur la phrase de la démo,
  plus un exemple du dev et un exemple du test.

**Atteint** (§ 4).

## 2. Réalisé

| Fichier | Créé / modifié | Rôle (une ligne) |
|---|---|---|
| `services/ai/app/llm_test/__init__.py` | créé | Paquet de la page temporaire |
| `services/ai/app/llm_test/comparaison.py` | créé | Exemples dev / test (`nlu_demandes.jsonl`) ; comparaison champ par champ en **important** `CHAMPS`, `comparer`, `vide` d'`evaluer_nlu.py` |
| `services/ai/app/llm_test/taches.py` | créé | Calculs en arrière-plan en mémoire (identifiant, état, expiration 15 min, 4 en attente au plus, un seul appel LLM à la fois) |
| `services/ai/app/llm_test/resultats.py` | créé | F1 et IC 95 % lus dans `nlu_*.csv` ; effectif, latence et conditions API lus dans `nlu_*.md` |
| `services/ai/app/llm_test/activites.py` | créé | Requête (activités + envies + destination), puis `MoteurRecherche` partagé avec DL test, filtré par ville, top 5 |
| `services/ai/app/llm_test/retours.py` | créé | Ajout horodaté (UTC) en fin de `retours_demo.jsonl`, sous verrou ; masquage des e-mails et téléphones (les dates sont gardées) |
| `services/ai/app/llm_test/routes.py` | créé | 7 routes publiques `/api/ai/llm/*` avec limiteur |
| `services/ai/app/main.py` | modifié | Inclusion du routeur `llm_test` |
| `services/ai/app/config.py`, `.env.example` | modifiés | `OLLAMA_KEEP_ALIVE = "30m"` ; délais `LLM_TEST_DELAI_{HYBRIDE,OLLAMA,PRECHAUFFAGE}_S` = 90 / 240 / 300 |
| `services/ai/app/llm/ollama.py`, `fabrique.py` | modifiés | `keep_alive` envoyé à **chaque** appel Ollama (sinon la requête suivante remet le défaut de 5 min) |
| `services/ai/tests/test_llm_test_routes.py` | créé | 26 tests (LLM et encodeur simulés, sans base ni réseau) |
| `services/ai/tests/test_main.py` | modifié | Les 7 routes ajoutées à la liste des routes exposées |
| `services/ai/data/eval/retours_demo.jsonl` | créé | Retours de la démo (versionné), vide au commit : les 2 lignes de la vérification réelle ont été supprimées (§ 6) |
| `frontend/apps/client/src/app/llm-test/page.tsx` | créé | Page `/llm-test` (non indexée) |
| `frontend/apps/client/src/components/llm-test/LlmTest.tsx` | créé | Page : saisie, exemples groupés dev / test, bandeau d'avertissement, 3 colonnes, sections 2 à 4 |
| `frontend/apps/client/src/components/llm-test/Colonne.tsx` | créé | Une méthode : état, interrogation, méthode effective, latence, repli, question, champs verts ou rouges |
| `frontend/apps/client/src/components/llm-test/ActivitesApercu.tsx` | créé | Aperçu TF-IDF et e5 gelé, relancé toutes les 5 s tant qu'e5 se charge |
| `frontend/apps/client/src/components/llm-test/ResultatsMesures.tsx` | créé | Tableau des résultats mesurés (ligne officielle surlignée, « non mesuré » si absent) |
| `frontend/apps/client/src/components/llm-test/Signalement.tsx` | créé | Formulaire de correction, désactivé pour un texte du jeu test |
| `frontend/apps/client/src/components/llm-test/LlmTest.test.tsx` | créé | 10 tests vitest |
| `frontend/apps/client/src/features/llm-test/api.ts` | créé | Types, champs notés, hooks TanStack Query (interrogation toutes les 2 s), classement des erreurs |
| `frontend/apps/client/src/components/layout/Navbar.tsx`, `routes/paths.ts` | modifiés | Bouton temporaire « LLM test » à côté de « DL test » |
| `frontend/packages/api/src/endpoints.ts` | modifié | `endpoints.ai.llm.*` |
| `frontend/packages/i18n/src/locales/{fr,en,ar}/common.json` | modifiés | Bloc `llmTest` et `nav.llmTest` ; rien d'autre ne change (vérifié par comparaison) |
| `docs/ia/rapports/img/llm-test-{fr,ar,ar-repli,jeu-test}.png` | créés | Captures réelles (Edge headless) |

## 3. Choix techniques

**Calcul en arrière-plan.**
- *Retenu* : `POST /llm/comprendre` lance le calcul et rend un identifiant, puis la page appelle
  `GET /llm/comprendre/{id}` toutes les 2 s. Chaque requête HTTP dure moins de 30 s (gateway et proxy
  Next), alors qu'Ollama seul a pris jusqu'à 102,7 s. Le gateway n'a pas été modifié.
- *Écartés* :
  - allonger le délai du gateway : la demande l'interdisait, et cela toucherait toutes les routes ;
  - le streaming (SSE) : prévu à l'étape 9, trop lourd pour une page temporaire.

**Un seul appel LLM à la fois** (`asyncio.Lock`), lancé dans l'ordre règles, hybride, Ollama seul.
- Sur CPU, deux appels simultanés se ralentissent et finiraient tous deux au-delà de leur délai.
- L'hybride passe avant Ollama seul : il est plus rapide et c'est lui qui alimente les activités.
- Au-delà de 4 calculs en attente : 429.

**Délais et repli.**
- Hybride 90 s, Ollama seul 240 s, préchauffage 300 s. Au-delà, `comprendre()` répond par les règles
  (badge « Repli sur les règles »), jamais par une erreur.
- Pour l'hybride, une note signale tout dépassement de 25 s : la route `/api/ai/comprendre` de
  l'accueil aurait alors répondu par les règles.
- Tout passe par `comprendre()`, donc par `ClientLLM.generer` (`usage = nlu`).

**Préchauffage et `keep_alive`.**
- À l'ouverture de la page, `POST /llm/prechauffer` lance un appel **hybride** neutre, sans attendre
  sa fin. Il construit le cache de prompt de l'hybride ; l'étape 4 a montré qu'un appel coupé ne le
  construit pas.
- `keep_alive = 30m` est ajouté à toutes les requêtes Ollama, en réglage du service. Il profite aussi
  à l'accueil (prérequis de l'étape 9). Il est envoyé à chaque appel, car Ollama applique la valeur
  de la dernière requête.

**Comparaison vert / rouge.**
- *Retenu* : importer les fonctions d'`evaluer_nlu.py`. Un champ est vert si et seulement si
  l'évaluation le compte exact (tolérance de 0,5 sur les nombres, ordre des listes indifférent,
  appariement des activités par mots).
- *Écarté* : réécrire la comparaison en TypeScript, au risque de diverger de la métrique publiée.
- Un exemple annoté est compris à **sa** `date_reference`, comme à l'évaluation : les dates relatives
  (« samedi ») tombent juste.

**Exemples dev et test** (décision de l'utilisateur).
- Deux groupes dans le menu.
- Le bandeau d'avertissement n'apparaît que pour un exemple du test.
- Afficher les erreurs individuelles du test rompt l'engagement de l'étape 4 (« aucune erreur
  individuelle du test regardée »). Le bandeau le rappelle : ces erreurs ne doivent pas servir à
  corriger les règles ou le prompt.

**Signalement** (décision de l'utilisateur).
- Refusé côté serveur (409) quand le texte, casse et espaces ignorés, est une demande du test ;
  désactivé dans la page dans ce cas. Sinon, une demande du test passerait dans le futur jeu de
  validation (fuite du test).
- Autorisé pour le dev, avec `exemple_dev` renseigné, et pour les phrases libres.
- Exige au moins un champ corrigé ou un commentaire (sinon 422).
- Données enregistrées : horodatage UTC, source, texte, méthode, sortie, correction, champs corrigés,
  commentaire. Ni IP, ni compte, ni navigateur (vérifié par un test). E-mails et téléphones masqués,
  dates gardées.
- Fichier versionné (décision de l'utilisateur).

**Résultats mesurés.**
- Le F1 macro, le F1 transport et les IC 95 % sont lus en **fin de CSV**. Je croyais au départ qu'ils
  n'étaient que dans le Markdown : ils sont aussi dans le CSV.
- L'effectif, la latence et les conditions API n'existent que dans le `.md`.
- Les deux sources donnent les mêmes valeurs sur les 5 runs mesurés (comparaison faite).
- « Ollama seul » sur le test complet n'a jamais été mesuré : la page affiche « Non mesuré ».

**Activités.**
- Le `MoteurRecherche` est **l'instance de DL test** : e5 n'est jamais chargé deux fois en mémoire.
- La recherche porte sur tout le catalogue de `activites.json`, puis le résultat est filtré sur la
  destination et les autres villes.
- « Sidi Bou Saïd » est ramené à « Tunis » : ville du catalogue de démonstration.
- *Écarté* : interroger catalog en direct. Ce serait le travail de l'étape 5 (index, BM25, RRF), et
  la page affiche explicitement un aperçu.

## 4. Vérification

**Tests** (avec `postgres-ai` démarré) :

```text
PS services\ai> ..\..\.venv\Scripts\python -m pytest -q
321 passed, 13 warnings in 14.64s            # 295 avant la tâche + 26 nouveaux
PS frontend> npm run test
 Test Files  3 passed (3)
      Tests  22 passed (22)                  # 12 avant + 10 nouveaux
PS frontend> npm run typecheck
> @voyara/client@0.0.0 typecheck > tsc --noEmit
> @voyara/admin@0.0.0 typecheck > tsc --noEmit      (aucune erreur)
```

Les 26 tests pytest passent du premier coup. Ils couvrent :
- le vert et le rouge (tolérance numérique, ordre des listes, activités, champ manquant, phrase libre
  sans couleur) ;
- les 77 + 115 exemples ;
- les résultats lus sur les vrais fichiers (0,841 [0,810 ; 0,867], 20/115) et les fichiers absents ;
- le cycle d'une tâche ;
- le schéma complet pour Ollama seul ;
- le délai dépassé et la panne, qui finissent en repli sans erreur ;
- la file pleine (429) et un seul appel LLM à la fois ;
- l'expiration des tâches ;
- le préchauffage, puis « prêt », et Ollama injoignable ;
- `keep_alive` dans la requête ;
- les activités filtrées par ville et e5 chargé en arrière-plan ;
- le signalement : ajout en fin de fichier, horodatage, masquage, aucun champ personnel, 409 pour le
  test, 201 pour le dev, 422 sans correction.

Les tests vitest couvrent :
- les 3 colonnes, l'ordre de lancement et l'interrogation ;
- les classes vert et rouge, avec « Attendu » ;
- l'absence de couleur pour une phrase libre ;
- le bandeau, l'annotation et le refus pour un exemple du test ;
- le signalement d'une phrase libre et le 409 affiché ;
- les erreurs 429 et 503 ;
- le tableau des résultats ;
- `estVide` ;
- la parité des clés fr / en / ar.

**Vérification réelle.**
- Services lancés par l'utilisateur ; `docker compose --profile ollama up -d ollama` (Ollama 0.40.6,
  `qwen2.5:3b`).
- Edge headless piloté par un script Node (protocole de débogage, WebSocket natif), en dehors du dépôt.
- `GET /api/ai/llm/exemples` via le gateway : dev 77, test 115 ; `/llm-test` → 200.

**1. Phrase de la démo, interface en français** :

```text
[7.0 s]  bouton d'en-tête : DL test | LLM test
[90.7 s] état Ollama : Ollama prêt (qwen2.5:3b)          # préchauffage (llm_appels n° 569 : 80,4 s)
[93.1 s] colonne-regles=fini colonne-ollama=occupe colonne-hybride=occupe
[111.2 s] … colonne-hybride=fini
[211.7 s] … colonne-ollama=fini
Règles    0 s     : Tunis + Hammamet · 4 j · 1200 TND · 4 voyageurs (2 adultes, 2 enfants) · famille · plage · voiture non · transfert oui
Hybride   17,2 s  : identique aux règles
Ollama seul 102,7 s : destination Hammamet, 5 voyageurs (3 enfants), vol oui → question « De quelle ville partirait votre vol ? »
Activités (hybride, requête « plage Tunis », villes Tunis, Hammamet) :
  TF-IDF : Stand-up paddle à la plage de La Marsa · Balade à cheval entre plage et orangeraies (Hammamet) · …
  e5 gelé : Sortie en voilier dans le golfe de Tunis · Stand-up paddle à la plage de La Marsa · …
Signalement (commentaire seul) : « Merci, signalement enregistré (champs corrigés : —) »
```

![LLM test, français](img/llm-test-fr.png)

**2. Exemple du dev H-017** (mobilité réduite, Monastir) : pas de bandeau ; l'annotation attendue
s'affiche.

```text
Règles   0 s    : 13 champ(s) juste(s) sur 13
Hybride  22,1 s : 13 sur 13
Ollama seul 42,9 s : 13 sur 14 — « Adultes : 2 · Attendu : — » en rouge (nombre inventé)
Signalement : enregistré, exemple_dev = H-017
```

**3. Exemple du test H-006** (transfert depuis l'aéroport de Monastir) :

```text
bandeau test : true
Règles   0 s    : 10 sur 13 — voyageurs et adultes manquants (rouge), question sur les voyageurs
Hybride  19,2 s : 12 sur 13 — type « Famille » inventé (attendu : vide)
Ollama seul 42,5 s : 11 sur 15 — date manquante, type « Entre amis », vol « oui » inventés
signalement refusé affiché : « Signalement désactivé : ce texte appartient au jeu test… »
POST http://127.0.0.1:8000/api/ai/llm/signaler (texte de H-006) :
  409 {"success":false,"detail":"Texte du jeu test : il ne doit pas alimenter le jeu de validation."}
```

Mon premier essai de ce 409 envoyait l'URL en relatif depuis :5173, et elle a reçu un 404 : ce
n'est pas la bonne URL du proxy, et rien n'a été écrit. L'essai refait sur le gateway donne bien 409.
Ce cas reste un exemple de démonstration : je n'ai pas lu d'autres erreurs du test et je n'en ai
corrigé aucune.

![LLM test, exemple du jeu test](img/llm-test-jeu-test.png)

**4. Phrase de la démo, interface en arabe.**
- Le **premier** passage a donné une capture décalée. Il ne s'agissait pas d'un débordement : la
  largeur du document était égale à celle de la fenêtre sur `/llm-test` comme sur `/dl-test`. La
  cause était le script, qui forçait la taille de la fenêtre en RTL. La capture est désormais cadrée
  sur le contenu.
- Le **deuxième** passage a fini en **repli sur les règles pour les deux méthodes LLM** :

  ```text
  Hybride 90,3 s « رجوع إلى القواعد » · Ollama seul 240,2 s « رجوع إلى القواعد »
  journal Ollama : 500 | 1m30s POST /api/chat · 500 | 4m0s POST /api/chat   (appels coupés par les délais)
  RAM libre : 0,6 Go ; ollama ps : qwen2.5:3b chargé, 100 % CPU, 29 min restantes
  ```

  Ollama était chargé, mais il ne restait que 0,6 Go de RAM libre juste après la recompilation
  par Next des fichiers i18n modifiés. La page est restée utilisable et a affiché les règles. Capture
  conservée : `img/llm-test-ar-repli.png`.
- Le **troisième** passage, sans aucune modification, a réussi :

  ```text
  page chargée · html lang = ar · dir = rtl
  bouton d'en-tête : اختبار التعلّم العميق | اختبار LLM
  Règles 0 ث · Ollama seul 45,4 ث (Hammamet, 5 voyageurs, vol oui) · Hybride 16,9 ث (identique aux règles)
  ```

![LLM test, arabe (RTL)](img/llm-test-ar.png)

**Journal `llm_appels`** pendant la vérification : 12 appels Ollama `nlu`, n° 569 à 580, tous en
`succes`, `cout_estime = 0`.
- Préchauffages : 80,4 s et 28,9 s.
- Hybride : 16,8 à 22,9 s.
- Ollama seul : 42,4 à 102,6 s.
- Les 2 appels coupés du passage en repli **n'y figurent pas** (limite connue depuis l'étape 4).

## 5. Métriques

Non applicable : aucune nouvelle évaluation. La page affiche les chiffres de l'étape 4 sans les
recalculer. Les sorties en direct ci-dessus concernent 4 demandes : elles illustrent les méthodes et
ne mesurent rien. Coût : 0 DT, aucun appel Claude.

## 6. Limites, dette technique, risques

- **Erreurs du test visibles** : la page montre le vert et le rouge sur les 115 demandes du test.
  Toute correction des règles ou du prompt inspirée de ces exemples biaiserait le résultat officiel
  (0,841). Le bandeau le rappelle, mais rien ne l'empêche techniquement.
- **Mémoire** (poste de 7,7 Go, 0,6 à 1 Go libres pendant les essais) : un passage sur trois en arabe
  a fini en repli complet. La démo reste possible, mais il vaut mieux fermer les autres applications
  et éviter toute recompilation de Next juste avant.
- **Appels coupés non journalisés** : les 2 appels coupés par les délais n'apparaissent pas dans
  `llm_appels`. C'est la piste « statut `delai` » de l'étape 4, non traitée ici.
- **Tâches en mémoire** : elles sont perdues au redémarrage du service, ou au rechargement d'uvicorn
  si un fichier Python change pendant un calcul.
- **Routes publiques sans authentification**, à retirer avec la page. Elles exposent les
  192 demandes annotées, qui sont déjà dans le dépôt.
- **`retours_demo.jsonl` est vide au commit** : les 2 lignes écrites pendant la vérification réelle
  (la phrase de la démo et H-017, commentaire seul, aucun champ corrigé) ont été supprimées à la
  demande de l'utilisateur, car elles n'apportaient rien au jeu de validation.
- **Particularité de la métrique** : dans `evaluer_nlu.py`, `0 in (None, "indifferent", False)` est
  vrai en Python. « 0 enfant » attendu compte donc comme « rien d'extrait ». La page reproduit ce
  comportement (`estVide`) pour rester fidèle à la métrique publiée. La métrique n'est pas modifiée.
- **`keep_alive` à 30 min** : Ollama garde environ 2,2 Go en mémoire après chaque appel, accueil et
  évaluation compris. Pour le désactiver, laisser `OLLAMA_KEEP_ALIVE` vide.
- **Le conteneur Ollama** démarré pour la vérification tourne encore.
- **Aperçu des activités** : catalogue de `activites.json` (115 activités du seed), ni budget ni
  créneaux. Une demande sans envie ni activité donne une requête réduite à la ville (« Monastir »).
- **Retrait après la soutenance** :
  - le lien dans `Navbar.tsx` et `paths.llmTest` ;
  - `endpoints.ai.llm` ;
  - les dossiers `app/llm-test`, `components/llm-test` et `features/llm-test` ;
  - le bloc i18n `llmTest` et `nav.llmTest` ;
  - `services/ai/app/llm_test` et son `include_router`, ainsi que `LLM_TEST_*` ;
  - `test_llm_test_routes.py` et la liste de `test_main.py`.

  `keep_alive` est à garder (étape 9).

## 7. À vérifier par moi

1. `docker compose --profile ollama up -d ollama`, `.\scripts\dev.ps1`, `cd frontend; npm run dev`.
2. Ouvrir http://localhost:5173 et cliquer « LLM test » (à côté de « DL test »). Attendre « Ollama
   prêt », de 30 s à 1 min 30 au premier chargement.
3. Coller la phrase de la démo, puis « Comprendre avec les 3 méthodes ».
   - Les règles répondent tout de suite.
   - Puis l'hybride (environ 20 s) : 4 voyageurs, famille, transfert oui.
   - Puis Ollama seul (45 à 100 s) : Hammamet, 5 voyageurs.
   - Les activités sont à Tunis et Hammamet.
4. Menu : choisir H-017 (groupe Dev). Il n'y a pas de bandeau, les champs sont verts, et
   « Signaler une erreur » est disponible.
5. Choisir H-006 (groupe Test) : bandeau orange, vert et rouge, signalement désactivé.
6. Langue عربي : page en miroir, libellés traduits.
7. Faire un signalement sur une phrase libre, puis ouvrir `services/ai/data/eval/retours_demo.jsonl`
   (vide au départ) : une ligne horodatée, sans IP ni compte.
8. `cd services\ai; ..\..\.venv\Scripts\python -m pytest -q` → 321 passed ;
   `cd frontend; npm run test; npm run typecheck`.

## 8. Étape suivante recommandée

Écrire le **jeu de validation NLU** (pistes de l'étape 4), en partant des signalements de
`retours_demo.jsonl` relus par l'équipe et jamais des exemples du test. Y journaliser les appels
coupés (`statut = delai`). Ensuite, **étape 5** : recherche sémantique, RAG et recherche transport.
La page est à retirer après la soutenance, avec « DL test ».
