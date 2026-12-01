# Étape 6 — Module 3 : recommandation Top 5 et classement du transport Top 3

> Date : 2026-12-01 · Branche : ia/etape-06 · Module(s) : 3 (Recommandation personnalisée)

## 1. Objectif

Passer d'environ 50 candidats de la recherche (étape 5) aux 5 activités et 5 hébergements qui
correspondent vraiment au voyageur, et classer les vols, voitures et transferts en Top 3 par type.
Chaque proposition porte un score explicable et 2 à 3 raisons lisibles en fr / en / ar.

Critère de « fini » du guide v2 : Top 5 et Top 3 transport renvoyés en moins de 1 s avec des raisons
lisibles ; rapport avec ablation (effet de chaque composante).

Demandes de la consigne :
- précision@5 sur au moins 20 profils annotés ;
- ablation ;
- Top 1 transport conforme sur 20 cas ;
- la page « LLM test » remplace son « aperçu » par la vraie recommandation.

**Résultat en bref.**
- Le critère du guide est atteint **avec réserve** :
  - < 1 s une fois le service chaud (p50 307 ms en évaluation, 350 à 470 ms via le gateway), mais 2,3 à 3,7 s au premier appel à froid ;
  - les raisons sont lisibles dans les trois langues ;
  - l'ablation est faite.
- Le transport est conforme dans **20 cas sur 20**.
- La précision@5 de la configuration figée est de **0,482**, **inférieure** à la recherche seule (0,664). En cause : le MMR (λ = 0,7), qui coûte −0,218. Voir §5 et §6.

## 2. Réalisé

| Fichier | Créé / modifié | Rôle (une ligne) |
|---|---|---|
| `services/ai/app/recommandation/parametres.toml` | créé | Poids et paramètres figés le 30/11/2026, avant toute mesure (modifiables à l'étape 10) |
| `services/ai/app/recommandation/parametres.py` | créé | Schéma Pydantic validé des paramètres, `sans(critere)` pour l'ablation |
| `services/ai/app/recommandation/requete.py` | créé | Requêtes **en français** depuis la DemandeVoyage, lexique ar / darija / en → fr des activités |
| `services/ai/app/recommandation/budget.py` | créé | Budget en DT, déduction du Top 1 transport, cibles par activité et par nuit |
| `services/ai/app/recommandation/criteres.py` | créé | Critères purs (valeur dans [0, 1] ou non applicable) et agrégation renormalisée |
| `services/ai/app/recommandation/diversite.py` | créé | MMR, similarité explicable (thèmes, catégorie, proximité) |
| `services/ai/app/recommandation/raisons.py` | créé | Modèles de phrases fr / en / ar remplis avec les faits du score |
| `services/ai/app/recommandation/meteo_cache.py` | créé | Météo lue dans le cache, sans attendre Open-Meteo (rafraîchissement en arrière-plan) |
| `services/ai/app/recommandation/reformulation.py` | créé | Reformulation facultative par `ClientLLM.generer`, délai, rejet si un nombre change |
| `services/ai/app/recommandation/moteur.py` | créé | Orchestration (recherche, review, transport, météo) et `classer` pur |
| `services/ai/app/recommandation/{schemas,routes,__init__}.py` | créés | `POST /api/ai/recommander`, `POST /api/ai/recommander/reformuler` |
| `services/ai/app/transport/classement.py` | créé | Top 3 par recherche (vol, voiture, transfert), Top 1 imposé par la priorité, raisons fr / en / ar |
| `services/ai/app/clients/review.py` | créé | Client de la route interne groupée de review (délai 2 s, erreur typée) |
| `services/review/app/main.py` | modifié | `GET /internal/reviews/stats/batch?ids=` (`require_internal_key`, 100 ids au plus) |
| `services/review/tests/{conftest,test_internes}.py` | créés | 3 tests de la route interne (base réelle, transaction annulée) |
| `services/ai/app/main.py`, `app/config.py`, `.env.example` | modifiés | Branchement du module 3, réglages `RECO_*` et `REVIEW_*` |
| `services/ai/app/llm_test/activites.py` | supprimé | Ancien aperçu des activités |
| `services/ai/app/llm_test/routes.py` | modifié | Route `POST /llm/activites` retirée |
| `services/ai/scripts/evaluer_reco.py` | créé | Précision@5, ablation, sensibilité λ (exploratoire), latence, capture et évaluation transport |
| `services/ai/data/eval/reco_cas.jsonl` | créé | 22 profils annotés (fr 14, en 4, ar 2, darija 2) |
| `services/ai/data/eval/transport_classement_cas.jsonl` | créé | 20 cas, offres réelles de catalog figées, Top 1 acceptables par règles indépendantes |
| `services/ai/data/eval/README.md` | modifié | Formats des deux jeux du module 3 |
| `services/ai/tests/test_reco_{criteres,mmr_raisons,moteur,reformulation}.py`, `test_transport_classement.py` | créés | 67 tests du module 3 |
| `services/ai/tests/test_main.py`, `test_llm_test_routes.py` | modifiés | Routes exposées ; tests de l'aperçu retirés (3) |
| `frontend/apps/client/src/features/recommandation/api.ts` | créé | Types et hooks `useRecommander`, `useReformuler` (réutilisables à l'étape 9) |
| `frontend/apps/client/src/components/llm-test/Recommandation.tsx` | créé | Top 5, raisons, détail du score, Top 3 transport, budget, avertissements, reformulation |
| `frontend/apps/client/src/components/llm-test/ActivitesApercu.tsx` | supprimé | Ancien aperçu |
| `frontend/apps/client/src/components/llm-test/LlmTest.tsx`, `LlmTest.test.tsx`, `features/llm-test/api.ts` | modifiés | DemandeVoyage complète envoyée à la recommandation ; 2 tests vitest ajoutés |
| `frontend/packages/api/src/endpoints.ts` | modifié | `ai.recommander`, `ai.reformuler` ; `llm.activites` retiré |
| `frontend/packages/i18n/src/locales/{fr,en,ar}/common.json` | modifiés | Bloc `llmTest.reco` (remplace `llmTest.activities`) |
| `docs/ia/resultats/reco_eval.{md,csv}`, `reco_ablation.csv`, `reco_sensibilite_mmr.csv`, `transport_classement.csv` | créés | Résultats générés |
| `docs/ia/relecture/relecture_reco.md` | créé | Fiche de relecture des 22 profils |
| `docs/ia/rapports/img/reco-{fr,ar}.png` | créés | Captures réelles de la page (Edge headless) |
| `CLAUDE.md`, `docs/architecture.md`, `docs/mcd.md` | modifiés | Commandes, réalisation de l'étape 6 dans l'ADR-007, route interne de review |

## 3. Choix techniques

Pour chaque décision : option retenue · alternatives · raison de l'écart.

**Score**
- **Moyenne pondérée sur les seuls critères applicables.** Un critère sans donnée (pas de préférence, pas de budget, aucun avis, tag absent) vaut « non applicable » et sort de la moyenne ; les poids sont renormalisés.
  - Écarté : une valeur neutre de 0,5, qui tire tous les scores vers le milieu et rend les raisons fausses (« prix moyen » sans budget).
- **Applicabilité décidée par demande, pas par candidat.** Tous les candidats sont notés sur les mêmes critères ; seul un tag manquant retire le critère d'un candidat.
- **Critères des activités (9)** : pertinence (RRF normalisé, rang en repli BM25), thèmes ↔ préférences, prix ↔ budget restant, public ↔ type de voyage, marche ↔ contraintes, distance, moment idéal ↔ horaires demandés, météo des jours du séjour, note bayésienne.
- **Critères des hébergements (5)** : pertinence, prix par nuit ↔ budget hébergement, équipements ↔ type de voyage, distance au centre, étoiles.
- **Poids** (pertinence 0,30 ; thèmes 0,15 ; prix 0,15 ; public 0,10 ; marche 0,10 ; distance 0,08 ; moment, météo et note 0,04 chacun) :
  - fixés le 30/11/2026, **avant toute mesure**, et validés par l'utilisateur ;
  - **non réglés sur le jeu**.
- **Formule du prix changée avant toute mesure** (écart au plan) :
  - le plan prévoyait une décroissance linéaire jusqu'à 0 à deux fois la cible ;
  - au premier essai (Djerba, 3 jours, 300 DT, famille de 4), la cible valait 3,1 DT par activité et **toutes** les activités tombaient à 0 : le critère ne départageait plus rien ;
  - formule retenue : c = min(1, cible / prix), sans falaise ;
  - paramètre `prix_tolerance` supprimé.
- **Budget** :
  - converti en DT (taux indicatifs EUR, USD, GBP, avec un avertissement) ;
  - le Top 1 transport est déduit si `budget_inclut_transport` ;
  - le reste est réparti en parts fixes (hébergement 45 %, repas 25 %, activités 25 %, déplacements 5 %, 2 activités par jour), en attendant le solveur de l'étape 7.
  - Écarté : la ventilation par optimisation, qui relève de l'étape 7.

**Filtres durs (décision de l'utilisateur, 30/11/2026)**
- Exclusion **seulement sur des faits du catalogue** : capacité de l'hébergement inférieure au groupe ; « adultes uniquement » avec des enfants ; mobilité réduite + activité de marche 3.
- Un niveau de marche au-dessus du souhait est **fortement pénalisé** (0,1) et **toujours signalé** par une mise en garde, sans exclusion, parce que les tags ne sont pas validés (0/117).
- Conséquence assumée : aucun hébergement du catalogue n'accueille plus de 5 personnes ; au-delà, un avertissement est renvoyé.

**Écarts avec le guide (acceptés par l'utilisateur)**
- **Poids dans un fichier TOML** (`parametres.toml`, lu par `tomllib`, validé par Pydantic), au lieu de la table `parametres_ia`.
  - Le schéma est plat et validé : l'étape 10 pourra le stocker en base sans toucher au score.
- **Ni popularité, ni favoris, ni historique.** Ils ne sont pas dans la liste de la consigne, et les données ne mesurent rien : 5 réservations, 1 favori.
- **Note des voyageurs inactive** : la table `reviews` est vide (0 avis au 30/11/2026). Le critère et la route interne existent, mais aucun faux avis n'a été créé.

**Recherche des candidats**
- **Activités et hébergements cherchés séparément** (`sources=["activite"]`, puis `["hebergement"]`), jamais avec les POI. Leçon de l'étape 5 : effet « hub » des POI, 0,820 → 0,575.
- **Requête en français** depuis la DemandeVoyage : libellés français des thèmes et du type de voyage, et un lexique d'environ 40 entrées pour les activités recopiées en arabe, darija ou anglais (« ghats » → plongée). Leçon de l'étape 5 : la darija est faible en recherche.
- **Repli par rayon** (ajouté pendant l'étape) :
  - les offres de Sidi Bou Saïd et de Carthage sont rattachées à « Tunis » dans l'index ;
  - une destination « Sidi Bou Saïd » filtrée par ville ramenait donc 0 activité ;
  - désormais, moins de 3 candidats déclenchent une recherche dans un rayon de 30 km autour de la destination, avec un avertissement.

**Diversité**
- **MMR** : λ·score − (1 − λ)·similarité maximale avec les résultats déjà retenus. λ = 0,7 a été figé avant la mesure.
- La similarité est explicable et sans embedding : 0,4 Jaccard des thèmes + 0,3 même catégorie + 0,3 moins de 1 km.
  - Écarté : le cosinus e5, peu lisible pour justifier « pourquoi pas cette activité ».
- **Mesuré ensuite : à λ = 0,7, le MMR dégrade fortement la précision** (§5). Je ne change pas λ après avoir vu le test ; la décision revient à l'utilisateur (§8).

**Raisons**
- Modèles de phrases, jamais le LLM. Les faits (prix, cible, km, niveau, note, jours de pluie) viennent du détail du score.
- 2 à 3 phrases : les critères qui contribuent le plus (valeur ≥ 0,7), plus au plus une mise en garde, en dernier — la plus coûteuse pour le score, sauf la marche, toujours prioritaire.
- Arabe : chiffres occidentaux, pas de pluriel dépendant d'un nombre (« عدد التقييمات: 12 »), ل + ال → لل.
- **Reformulation par le LLM sur une route séparée** (`/recommander/reformuler`) :
  - délai de 25 s, sous les 30 s du gateway ;
  - rejet si le nombre de phrases ou un nombre change (virgule et chiffres arabo-indiens ramenés), puis repli sur les phrases d'origine ;
  - `/recommander` reste ainsi sans LLM et sous la seconde.

**Données externes**
- **Notes** : une seule route groupée dans review, propriétaire de la donnée (database-per-service). Délai de 2 s ; en cas de panne, critère ignoré et avertissement.
- **Météo** : lecture de `meteo_cache` sur les jours du séjour (horizon de 16 jours) ou sur le jour même sans date.
  - Si le cache manque : critère non applicable, et rafraîchissement lancé en arrière-plan (session dédiée).
  - Écarté : appeler `obtenir_meteo` en ligne, jusqu'à 2 × 15 s.
- **Transport** : recherches de l'étape 5 (10 offres par recherche) lancées en parallèle de la recherche sémantique.

**Classement du transport**
- Composantes :
  - vol : prix relatif, durée relative, escales (direct 1 ; 1 escale 0,4), horaires (départ avant 6 h, retour avant 9 h, arrivée après 22 h pénalisés) ;
  - voiture : prix, confort (catégorie selon le groupe, places en plus, boîte automatique), lieu (agence à l'aéroport si un vol est demandé) ;
  - transfert : prix, durée, confort (type de véhicule, marge de places et de bagages).
- Poids par type et par priorité (prix, équilibre, confort) dans le TOML.
- **Top 1 imposé par la priorité** (décision de l'utilisateur) : prix → l'offre la moins chère ; confort → le meilleur score sans le prix. Les rangs 2 et 3 suivent le score pondéré.

**Évaluation**
- La recherche est faite une fois par profil ; l'ablation rejoue le classement pur (`moteur.classer`).
- Météo **simulée** dans les profils qui en ont une ; aucune sinon. Résultats reproductibles.
- Jeu transport : offres **réelles** figées par `--capturer-transport`. Il ne dépend plus de l'horizon des seeds.
- Top 1 acceptables calculés par des règles écrites **dans le script d'évaluation**, indépendamment de `classement.py`.
  - Limite : les deux traduisent la même intuition du confort (§6).

## 4. Vérification

Préparation : Docker Desktop arrêté (redémarrage du poste), relancé ; `docker compose up -d postgres postgres-ai`.

Tests :
```
services\review> ..\..\.venv\Scripts\python -m pytest -q -p no:warnings
3 passed in 0.44s
services\ai> ..\..\.venv\Scripts\python -m pytest -q -p no:warnings
478 passed in 53.72s
services\catalog> ..\..\.venv\Scripts\python -m pytest -q -p no:warnings
88 passed in 5.21s
frontend> npm run test
      Tests  24 passed (24)
frontend> npm run typecheck        (client et admin : tsc --noEmit, aucune erreur)
ruff check --select F,E9 (nouveaux fichiers) → All checks passed!
```
Service ai : 414 tests avant l'étape, − 3 tests de l'aperçu retirés, + 67 nouveaux = 478. Vitest : 22 → 24.

Échecs rencontrés pendant l'étape, signalés tels quels :
- deux tests de note faux (attente de la phrase de note, alors que son poids de 0,04 ne la place pas dans les 2-3 raisons ; puis note lissée mal calculée par moi), corrigés dans le test ;
- le test vitest arabe cherchait le champ par son libellé français ;
- `evaluer_reco.py` : clé `id` absente des itinéraires de vol, puis lecture de la météo simulée ; corrigés.

Capture des cas de transport (catalog démarré) :
```
> python scripts\evaluer_reco.py --capturer-transport      # 1er essai : 4 cas à 0 ou 1 offre
T-06 : 1 offre(s), statut ok — cas à revoir
T-09 : 0 offre(s), statut vide — cas à revoir
```
Les correspondances sont rares dans le seed. Seul ORY → DJE offre certains jours 1 direct + 1 escale, et ORY → TUN 2 directs + 1 escale. Cas refaits sur ces routes, deuxième capture : 20 cas, 2 à 7 offres chacun.

Évaluation (2 passages identiques, extrait) :
```
> python scripts\evaluer_reco.py
Modèle : multilingual-e5-base-bf16 (chargé en 35.2 s)
complet            P@5 0.482 [0.418 ; 0.545]  écart +0.000 [+0.000 ; +0.000]  div 0.885  couv 0.513
sans_themes        P@5 0.373 [0.291 ; 0.455]  écart -0.109 [-0.191 ; -0.036]  div 0.941  couv 0.453
sans_mmr           P@5 0.700 [0.609 ; 0.782]  écart +0.218 [+0.136 ; +0.309]  div 0.579  couv 0.615
recherche_etape5   P@5 0.664 [0.591 ; 0.736]  écart +0.182 [+0.100 ; +0.273]  div 0.664  couv 0.624
Latence recommander : p50 307 ms, p95 419 ms
Transport : Top 1 conforme 20 / 20
```

Appels réels via le gateway (:8000), scénario 4 (« On part de Tunis en avion le 10 décembre, 4 jours à Djerba, 1200 DT à deux, avec une voiture. On aime la plage et la culture. ») :
```
comprendre : 26.3 s · methode=regles      (poste saturé : RAM libre 0,0 Go, Ollama + e5 en mémoire)
recommander #1 : HTTP 200 · 3699 ms  ·  #2 : 894 ms  ·  #3 : 559 ms · mode hybride
budget : total 1200 DT, transport déduit 1136 DT, reste 64 DT
vol_aller : 1 « Le moins cher : 192 DT par personne (384 DT au total). » « Vol direct, 1 h 00. »
vol_retour : 3 « Attention : départ tôt (08:45). »
voiture : 1 Kia Picanto, 95 DT par jour, 380 DT pour 4 jours (le moins cher), prise à l'aéroport
reformuler (fr) : repli, « délai de 25 s dépassé »
```
Après redémarrage du service (correction de l'ordre des raisons) et préchauffage d'Ollama (prêt en 112,2 s) :
```
latences recommander via gateway (ms) : [2303, 471, 459, 365, 348, 356]
reformuler fr : 25.9 s → repli (délai de 25 s dépassé)
reformuler ar : 19.5 s → acceptée (ollama), mêmes nombres :
  « تتضمن تكاليفه 85 دينار للشخص: أكثر من الميزانية المستهدفة بـ84 دينار. »
```

Navigateur réel (Edge headless piloté par le protocole de débogage, script hors du dépôt), page `/llm-test` :
- **fr** : recommandation affichée 30 s après le clic, `dir = ltr`. Capture `img/reco-fr.png` : 5 activités, 5 hébergements, Top 3 des vols aller et retour et de la voiture, raisons, détail du score.
- **ar** : `dir = rtl`. Capture `img/reco-ar.png`.
- Défauts vus sur la première capture arabe, corrigés puis revérifiés :
  - ligne de vol mal ordonnée (LTR et RTL mêlés) → parties techniques isolées dans `<bdi dir="ltr">` ;
  - « manuelle » et « hybride » non traduits → clés `gearbox`, `vehicles`, `modes`.
- Piège rencontré : Next 16 bloque ses ressources de dev demandées depuis `127.0.0.1`, et la page ne s'hydrate pas. Il faut l'ouvrir sur `localhost:5173` (ajouté à CLAUDE.md).
- Sur cette capture, l'hybride a compris « à deux » comme `type_voyage = amis` (« Adapté aux groupes d'amis ») : c'est une erreur du module 1, pas du module 3.

## 5. Métriques

**Jeu activités** (`reco_cas.jsonl`) :
- 22 profils : fr 14, en 4, ar 2, darija 2 ; 9 destinations ; deux villes dans un profil ; budget en euros ; mobilité réduite ; 2 profils de pluie simulée ; 1 profil « coucher du soleil » ; Sidi Bou Saïd ;
- 3 à 8 activités pertinentes par profil, **annotées par Claude, à relire** ;
- index : 117 activités, modèle e5-base gelé (bf16) ;
- IC à 95 % : bootstrap, 1 000 tirages, graine 2026.

| Configuration | P@5 [IC 95 %] | Écart vs complet [IC 95 %] | Diversité | Couverture |
|---|---:|---:|---:|---:|
| **complet (paramètres figés)** | **0,482** [0,418 ; 0,545] | — | 0,885 | 0,513 |
| sans thèmes | 0,373 [0,291 ; 0,455] | **−0,109** [−0,191 ; −0,036] | 0,941 | 0,453 |
| sans prix | 0,491 [0,446 ; 0,545] | +0,009 [−0,082 ; +0,091] | 0,871 | 0,564 |
| sans public | 0,473 [0,418 ; 0,527] | −0,009 [−0,045 ; +0,027] | 0,867 | 0,504 |
| sans marche | 0,482 | 0,000 | 0,884 | 0,513 |
| sans distance | 0,482 | 0,000 [−0,045 ; +0,045] | 0,887 | 0,538 |
| sans moment | 0,464 | −0,018 [−0,054 ; 0,000] | 0,891 | 0,513 |
| sans météo | 0,473 | −0,009 [−0,027 ; 0,000] | 0,886 | 0,513 |
| sans note | 0,482 | 0,000 (aucun avis) | 0,885 | 0,513 |
| **sans MMR** | **0,700** [0,609 ; 0,782] | **+0,218** [+0,136 ; +0,309] | 0,579 | 0,615 |
| pertinence seule | 0,664 [0,582 ; 0,737] | +0,182 [+0,100 ; +0,264] | 0,664 | 0,624 |
| recherche seule (étape 5) | 0,664 [0,591 ; 0,736] | +0,182 [+0,100 ; +0,273] | 0,664 | 0,624 |

Lecture :
- **Le MMR à λ = 0,7 coûte −0,218 de P@5** (significatif) pour une diversité de 0,885 au lieu de 0,579. Il fait entrer des activités différentes mais hors sujet (randonnée douce n° 23, thalasso n° 98, golf n° 118). Raison : les scores sont serrés (≈ 0,5 à 0,8), donc la pénalité de redondance (jusqu'à 0,3) pèse plus que l'écart de score.
- **Les thèmes sont le seul critère dont l'apport est significatif** (+0,109).
  - Prix, public, distance, moment et météo : effets de 0 à 0,02, non significatifs. La météo ne joue que sur 2 profils, la marche sur 1.
  - Note : aucun avis, effet nul par construction.
- **Sans MMR, le score pondéré (0,700) fait un peu mieux que la recherche seule (0,664)**, soit +0,036. L'IC de cet écart n'a pas été calculé (seul l'écart au « complet » l'est).
- P@5 normalisée (sur min(5, nb pertinents)) : complet 0,506, sans MMR 0,736.

**Sensibilité à λ — exploratoire, décidée après la mesure officielle, sur les mêmes profils** (ne pas en tirer λ sans le signaler) :

| λ | 0,5 | 0,7 (figé) | 0,8 | 0,85 | 0,9 | 0,95 | 1,0 |
|---|---:|---:|---:|---:|---:|---:|---:|
| P@5 | 0,345 | 0,482 | 0,627 | 0,664 | 0,691 | 0,673 | 0,700 |
| Diversité | 0,968 | 0,885 | 0,760 | 0,722 | 0,680 | 0,646 | 0,579 |

**Latence** :
- `recommander` en processus, modèle chargé, sans transport ni review (22 profils) : p50 307 ms, p95 419 ms, max 677 ms ;
- via le gateway, avec transport et review : premier appel 2,3 à 3,7 s, puis 348 à 894 ms.

**Transport** (`transport_classement_cas.jsonl`, 20 cas, offres réelles de catalog capturées le 30/11/2026 ; 12 vols, 5 voitures, 3 transferts ; 7 « prix », 8 « confort », 5 « équilibre ») :

| Mesure | Résultat |
|---|---:|
| **Top 1 conforme** | **20 / 20 (100 %)** |
| Cas où toutes les offres sont acceptables (sans pouvoir discriminant) | 2 (T-02, T-12) |

## 6. Limites, dette technique, risques

- **Critère de « fini » atteint avec réserve.**
  - < 1 s à chaud, mais 2,3 à 3,7 s au premier appel : première requête e5, appels catalog sans cache, poste à 7,7 Go de RAM saturé quand Ollama et e5 sont chargés.
  - Surtout, **la configuration figée (avec MMR) fait moins bien que la recherche seule** en précision@5. Telle quelle, la recommandation est plus diversifiée mais moins précise.
- **Annotation par Claude, non relue** (`relecture_reco.md`) :
  - l'annotation suit les titres et catégories, ce qui tend à produire des listes homogènes (« musées ») et désavantage par construction toute diversification ;
  - le tag `public` (non validé) figurait dans l'extraction consultée ;
  - 22 profils seulement, donc des IC larges.
- **Tags IA non validés (0/117)** : thèmes, public, niveau de marche, intérieur et moment idéal viennent du pré-étiquetage par règles de l'étape 2. Thèmes, public, marche, moment et météo reposent sur eux.
- **Note inactive** (0 avis) ; popularité, favoris et historique non utilisés.
- **Jeu transport** :
  - les règles d'annotation et le classeur sont écrits séparément mais traduisent la même idée du confort et des horaires : 20/20 mesure surtout la cohérence et le respect de la priorité ;
  - 2 cas sur 20 n'ont aucun pouvoir discriminant ;
  - correspondances rares dans le seed.
- **Budget** :
  - répartition en parts fixes, provisoire jusqu'à l'étape 7 ;
  - quand le transport absorbe presque tout le budget (scénario 4 : 64 DT restants pour 4 nuits), toutes les offres sont « au-dessus du budget ». Les raisons le disent, mais aucun avertissement global n'est émis.
- **Distance** : mesurée jusqu'au premier hébergement proposé ; une activité d'une seconde ville (`autres_villes`) est donc pénalisée.
- **Créneaux non vérifiés** : une activité recommandée peut ne pas avoir de place aux dates (rôle du solveur de l'étape 7).
- **Repli par rayon** : 30 km autour de la destination peuvent ramener des offres d'une ville voisine (Monastir → Sousse) ; c'est signalé.
- **Reformulation** : avec `qwen2.5:3b` sur ce poste, la version française a dépassé 25 s (repli), l'arabe a été acceptée en 19,5 s mais avec une formulation maladroite. À réserver aux démonstrations, poste préchauffé.
- **Hébergements** : aucun n'accueille plus de 5 personnes, donc aucun hébergement pour un groupe de 6 ou plus (avertissement) ; précision des hébergements non mesurée (6 candidats au plus par ville).
- **Mémoire** : e5 (≈ 1,1 Go) et Ollama (2,3 Go dans Docker) ensemble saturent ce poste (`comprendre` en repli règles à 26,3 s pendant la mesure).

## 7. À vérifier par moi

1. `docker compose up -d postgres postgres-ai`, puis `.\scripts\dev.ps1` (catalog, review, ai et gateway au minimum).
2. `cd services\review` puis `..\..\.venv\Scripts\python -m pytest -q` → 3 passed. Ensuite `cd ..\ai` et `..\..\.venv\Scripts\python -m pytest -q` → 478 passed.
3. `..\..\.venv\Scripts\python scripts\evaluer_reco.py` : les P@5 doivent redonner 0,482 (complet), 0,700 (sans MMR), 0,664 (recherche) et 20/20 pour le transport ; seules les latences varient. Ne relancer `--capturer-transport` que pour renouveler les offres (les Top 1 acceptables seront recalculés).
4. **Relire `docs/ia/relecture/relecture_reco.md`** : pertinence des activités annotées, activités oubliées (la liste « proposées mais non annotées » aide), naturel des demandes en arabe et en darija.
5. Dans `http://127.0.0.1:8008/docs`, `POST /api/ai/recommander` avec la sortie de `/api/ai/comprendre` :
   - vérifier sur le site, via le lien, que le prix d'une activité recommandée est le même ;
   - ouvrir « Détail du score » ;
   - arrêter review et vérifier l'avertissement « notes des voyageurs indisponibles ».
6. Site : `cd frontend`, `npm run dev`, puis **`http://localhost:5173/llm-test`** (pas `127.0.0.1`). Taper la phrase du scénario 4, passer en arabe : sens de lecture, raisons, Top 3 des vols. Essayer « Reformuler (Ollama) ».
7. **Décider du MMR** (§8) avant l'étape 7.

## 8. Étape suivante recommandée

**Décision à prendre d'abord (MMR)**, au choix :
- (a) garder λ = 0,7 (diversité, P@5 0,482) ;
- (b) le désactiver par défaut (P@5 0,700) ;
- (c) choisir un λ intermédiaire (0,85 à 0,9 en exploratoire) **après relecture du jeu**, et le valider sur un jeu de développement distinct de `reco_cas.jsonl` pour ne pas sur-ajuster.

Piste complémentaire, à évaluer de la même façon : normaliser les scores (min-max sur les candidats) avant le MMR, pour que λ ait le même sens d'une demande à l'autre.

**Puis l'étape 7 — modules 4 et 5 : itinéraire et optimisation sous contraintes** (OR-Tools CP-SAT + glouton). Elle prendra :
- les Top 5 activités, avec leurs scores, comme valeur de l'objectif ;
- le Top 3 transport comme choix de vols, voiture ou transferts ;
- le budget restant, pour en faire une vraie ventilation ;
- la vérification des créneaux.

Prérequis : relancer les seeds de catalog si la démonstration a lieu après le 26/12/2026 ; valider les tags IA dans l'admin (0/117).
