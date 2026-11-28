# Étape 5 — Module 2 : recherche sémantique hybride (RAG) et recherche structurée du transport

> Date : 2026-11-28 · Branche : ia/etape-05 · Module(s) : 2 (Recherche & collecte)

## 1. Objectif

Retrouver les activités, hébergements et POI pertinents même quand les mots diffèrent (« découvrir le
patrimoine » ↔ « musée du patrimoine de Guellala »), et trouver les vols, voitures et transferts qui
respectent **exactement** une demande, sans jamais les indexer.

Critère de « fini » du guide v2 :
- hybride > vecteur seul > BM25 seul sur le jeu de test ;
- réindexation complète < 2 min ;
- recherche transport exacte à 100 % sur le jeu de requêtes structurées.

Modèle d'embeddings : **multilingual-e5-base gelé**, choisi par la validation DL d'Ons
([etape-dl-recherche.md](etape-dl-recherche.md) : nDCG@10 0,796 sur 70 requêtes, contre 0,758 fine-tuné
et 0,626 TF-IDF ; bge-m3 à 0,827 mais 2 fois plus lourd et plus lent sur CPU). La comparaison de modèles
n'a pas été refaite.

## 2. Réalisé

| Fichier | Créé / modifié | Rôle (une ligne) |
|---|---|---|
| `services/ai/app/recherche/vecteur.py` | créé | Type SQLAlchemy `vector(n)` sans le paquet `pgvector` |
| `services/ai/app/recherche/sql.py` | créé | `preparer_base` : extensions `vector`, `unaccent`, configuration plein texte `voyara_simple` |
| `services/ai/app/recherche/texte.py` | créé | Textes indexés (BM25 trilingue, e5 bloc fr + titres), normalisation arabe, ville d'un document, empreinte |
| `services/ai/app/recherche/encodeur.py` | créé | e5 gelé partagé (une copie en mémoire, aussi pour « DL test »), préchauffage en arrière-plan |
| `services/ai/app/recherche/indexation.py` | créé | Collecte (exports catalog + POI), dédoublonnage OSM, indexation incrémentale par empreinte |
| `services/ai/app/recherche/moteur.py` | créé | Filtres durs SQL, BM25 dans PostgreSQL, cosinus HNSW, RRF, scores partiels, repli BM25 |
| `services/ai/app/recherche/{schemas,demande,routes,internes}.py` | créés | `POST /api/ai/rechercher` (texte ou DemandeVoyage), `/internal/reindexer` (202 / 409) |
| `services/ai/app/transport/{criteres,cache,service,routes}.py` | créés | Critères tirés d'une DemandeVoyage, cache TTL 5 min, appels catalog en direct, `POST /api/ai/transport/rechercher` |
| `services/ai/app/models.py` | modifié | Table `DocumentIndex` (`documents_index`) |
| `services/ai/app/main.py`, `app/config.py`, `.env.example` | modifiés | Branchement des routes et services, paramètres `RECHERCHE_*` et `TRANSPORT_*` |
| `services/ai/app/dl/recherche.py` | modifié | Chargeur e5 partagé ; ignore les requêtes sans activité pertinente |
| `services/ai/scripts/indexer.py` | créé | Indexation en ligne de commande (`--complet`, `--sources`) |
| `services/ai/scripts/evaluer_recherche.py` | créé | BM25 / vecteur / hybride : Recall@5/10, nDCG@10, MRR, latences, IC bootstrap, écarts appariés |
| `services/ai/scripts/evaluer_transport.py` | créé | Exactitude des offres (contrôle indépendant), dérivation, comportement |
| `services/ai/data/eval/recherche_requetes.jsonl` | modifié | +30 requêtes (R-071 à R-100) : 15 hébergements, 15 POI |
| `services/ai/data/eval/transport_requetes.jsonl` | créé | 26 requêtes transport à dates relatives |
| `services/ai/data/eval/README.md` | modifié | Formats des deux jeux du module 2 |
| `services/ai/tests/test_recherche_{geo,rrf,moteur,indexation,routes}.py`, `test_transport.py` | créés | 54 tests (haversine, RRF, filtres, indexation, routes, transport simulé) |
| `services/ai/tests/conftest.py`, `test_main.py` | modifiés | `preparer_base`, pas de préchauffage d'e5 en test ; liste des routes exposées |
| `docs/ia/resultats/recherche_hybride.{md,csv}`, `recherche_hybride_requetes.csv`, `transport_eval.{md,csv}` | créés | Résultats générés |
| `docs/mcd.md`, `docs/architecture.md`, `CLAUDE.md` | modifiés | Table `documents_index`, réalisation de l'étape 5 dans l'ADR-007, commandes |

## 3. Choix techniques

Pour chaque décision : option retenue · alternatives · raison de l'écart.

**Index et texte intégral**
- **Une table `documents_index` pour les 3 sources**, contrainte unique (`source`, `source_id`), index HNSW
  (`vector_cosine_ops`), GIN sur `tsv`, B-tree (`source`, `ville`).
  - Écarté : une table par source, qui alourdit la fusion multi-source.
- **Type `vector` écrit à la main** (≈ 40 lignes).
  - Écarté : le paquet `pgvector`, une dépendance à installer pour un besoin minime.
- **Configuration `voyara_simple` = `simple` + dictionnaire `unaccent`**, colonne `tsv` générée.
  L'arabe est normalisé en Python, de la même façon pour les documents et les requêtes : diacritiques, tatweel, أ/إ/آ → ا, ى → ي, ة → ه.
  - Écarté : `unaccent()` dans la colonne générée, refusé car la fonction n'est pas IMMUTABLE.
  - Écarté : les configurations `french` et `arabic`, dont la racinisation propre à une langue casse les autres langues et la darija.
- **Vrai BM25 calculé dans PostgreSQL** (k1 = 1,2, b = 0,75, idf de Lucene).
  - tf et longueur viennent de `unnest(tsv)`, df et longueur moyenne de `ts_stat`, mis en cache jusqu'à la prochaine indexation.
  - La requête OR passe par le GIN.
  - Écarté : `ts_rank_cd`, qui n'a pas d'idf (« Djerba » pèserait autant que « plongée »).
  - Écarté : `rank_bm25` en Python, hors base, qui ne combine pas les filtres SQL.

**Deux textes par document (décision prise pendant l'étape)**
- Constat : le premier essai encodait le texte trilingue complet (≈ 206 tokens par activité). La réindexation complète a pris **132,8 s**, au-dessus de la cible.
- Choix : **e5 encode le bloc français au format validé par Ons + les titres en/ar** (`texte_embedding`). **BM25 garde le texte trilingue complet** (`texte_indexe`).
- Bilan : 62 à 80 s de réindexation. Une description en/ar modifiée ne déclenche plus de réencodage.
- Contrôle a posteriori : vecteur seul, sur les activités, 0,820 (≥ 0,796 chez Ons). Le choix vient de la contrainte de temps, pas d'un réglage sur le test.
- Écarté : le vrai bf16 en mémoire, mesuré **6 fois plus lent** sur ce CPU (89 s contre 14 s pour 60 textes). Le calcul reste en float32 ; la copie bf16 sert de fichier compact (556 Mo).

**Recherche**
- **Vecteur** : préfixes `query:` / `passage:`, cosinus pgvector.
  - Les filtres sont dans la même requête, avec `hnsw.iterative_scan = relaxed_order` (pgvector 0.8.7) et un retri. Sinon, un filtre sélectif viderait la liste HNSW (testé).
- **RRF k = 60**, 50 candidats par moteur, fixés **avant toute mesure**, jamais réglés sur le test.
  - Chaque résultat expose `{bm25, rang_bm25, cosinus, rang_vecteur, rrf}`. Le score BM25 ou le cosinus manquant est complété, pour expliquer un document trouvé par un seul moteur.
- **Filtres durs**, dans SQL :
  - villes parmi les 29 (normalisées, 422 sinon) ;
  - rayon par haversine après une boîte englobante, centré sur un point ou sur l'unique ville filtrée ;
  - `prix_max`, sources, types.
  - Un document sans prix connu n'est pas exclu par `prix_max` : 99,7 % des POI n'ont pas de prix.
- **Ville d'un document** : champ `ville`, sinon préfixe de `localisation`, sinon ville la plus proche **à 15 km**.
  - À 30 km, Korbous (Cap Bon) tombait sur Sidi Bou Saïd, de l'autre côté du golfe : une ville NULL vaut mieux qu'une ville fausse.
- **Aucun LLM** dans le module 2.
  - Une `DemandeVoyage` devient la requête « activités souhaitées + libellés des thèmes + type de voyage », dans sa langue, filtrée sur la destination et les autres villes.
  - Aucun prix maximal n'est déduit du budget : la ventilation revient aux modules 3 et 5.
- **Modèle chargé en arrière-plan au démarrage** (`RECHERCHE_PRECHAUFFAGE`).
  - Tant qu'il ne l'est pas : BM25 seul + avertissement, jamais un 504 (le chargement prend 24 à 71 s sur ce poste).
  - Un seul exemplaire en mémoire, partagé avec la page « DL test ».

**Indexation**
- **Incrémentale par empreinte** : sha256(modèle + `texte_embedding`).
  - L'export **complet** est relu à chaque passage (2 appels catalog).
  - Les métadonnées sont mises à jour sans réencodage ; les documents absents de l'export sont supprimés.
  - Écarté : `modifie_depuis` seul, qui ne voit pas les suppressions (dette de l'étape 2).
- **Dédoublonnage des POI** : même nom normalisé, même ville, **à moins de 200 m** (le contour d'une plage est à ~150 m de son nœud).
  - 29 doublons fusionnés, contre 17 à 50 m. Au-delà de 200 m, ce sont des lieux distincts (chaînes, deux tronçons de la plage de Sidi Mahrez à 4,3 km).
- **`/internal/reindexer`** : un thread, réponse 202, 409 si une indexation tourne, route hors du schéma OpenAPI. Le gateway la bloque (404 vérifié).

**Transport**
- **Dérivation depuis la DemandeVoyage** :
  - passagers = adultes + enfants (sinon `nb_voyageurs`, sinon 1 avec un avertissement) ;
  - aller = `date_debut` ; retour = `date_debut + nb_nuits`, sinon `+ duree_jours`.
    - Ce repli a été **aligné pendant l'étape** sur la règle unique du module 1 (`completer_duree` : « 4 jours » → 4 nuits). J'avais d'abord écrit `duree_jours − 1` ; une même demande aurait eu deux dates de retour selon qu'elle passe ou non par `/comprendre`.
  - Aéroport de destination = POI `aeroport` le plus proche à 120 km au plus (Hammamet → NBE, Enfidha).
  - `vol_direct` → `escales_max = 0` ; `priorite = prix` → tri par prix ; `boite_auto` → transmission automatique ;
  - voiture prise à l'aéroport si un vol est demandé, sinon en ville, à 10 h ;
  - transferts aéroport → ville à 12 h le premier jour, puis l'inverse à 10 h le dernier jour ;
  - bagages = passagers ;
  - les horaires fins (atterrissage, décollage) reviennent au solveur de l'étape 7.
- **Critère manquant** (ville de départ, date, durée) : aucune recherche, champ listé dans `champs_manquants`. L'agent posera la question.
- **Appels en parallèle**, chacun avec un délai de 8 s en plus du timeout client de 5 s.
- **Cache TTL en mémoire de 5 min**, réponses réussies seulement.
  - Écarté : Redis, une infrastructure de plus pour un seul processus.
- **Dégradation propre** : 5xx ou délai → `indisponible` ; 404 → `lieu_inconnu` ; 422 ou 401 → `requete_invalide`. Toujours une liste vide et un avertissement.
- **Offres renvoyées telles quelles** (prix, places, horaires de catalog), avec le lien de la page de liste du site.
- **Post-contrôle défensif** des filtres : 0 rejet mesuré.
- **Pourquoi le transport n'est pas indexé** : un embedding ne sait pas filtrer « ≥ 2 places le 10/12 » et devient faux dès qu'un vol se remplit. Ici, chaque offre vient de catalog au moment de la demande et se vérifie (exactitude 100 %, §5).

## 4. Vérification

Préparation (catalog n'avait plus de vols futurs : l'horizon du seed s'était terminé le 16/11) :
```
services\catalog> python scripts\seed_catalogue_demo.py
Horizon des créneaux : 2026-11-29 -> 2026-12-26
Terminé : 0 activité(s) créée(s), 0 traduction(s) complétée(s), 4820 créneau(x) ajouté(s).
services\catalog> python scripts\seed_offres_voyage_demo.py
Vols : 632 ajouté(s) (2026-11-29 -> 2026-12-26).
services\ai> python scripts\dl_convertir_e5_bf16.py
Converti : ...\modeles\multilingual-e5-base-bf16 (556 Mo)
```

Indexation (sortie réelle, extraits) :
```
> python scripts\indexer.py --complet        # 1er essai, texte trilingue encodé : refusé
Indexation complète : 132.8 s (hors chargement du modèle) · 1162 encodé(s)
> python scripts\indexer.py --complet        # texte_embedding = bloc fr + titres
Modèle : multilingual-e5-base-bf16 (chargé en 70.9 s)
Indexation complète : 62.4 s (hors chargement du modèle) · 1162 encodé(s), 0 métadonnées, 0 inchangé(s), 0 supprimé(s)
> python scripts\indexer.py
Indexation incrémentale : 1.5 s (hors chargement du modèle) · 0 encodé(s), 0 métadonnées, 1162 inchangé(s), 0 supprimé(s)
> python scripts\indexer.py --sources poi    # après le seuil de doublons à 200 m
Indexation incrémentale : 1.0 s (hors chargement du modèle) · 0 encodé(s), 0 métadonnées, 1006 inchangé(s), 12 supprimé(s)
```

Réindexation complète **par la route interne**, avec le service en marche et le modèle chargé :
```
POST http://127.0.0.1:8008/internal/reindexer?complet=true  → 202, en_cours=True
2e lancement pendant l'indexation : HTTP 409
via le gateway : HTTP 404
{"documents":1150,"encodes":1150,"doublons_poi_ignores":29,"par_source":{"activite":117,"hebergement":27,"poi":1006},
 "duree_collecte_s":0.34,"duree_encodage_s":76.86,"duree_totale_s":80.44,"modele":"multilingual-e5-base-bf16","complet":true}
```

Tests :
```
services\ai> ..\..\.venv\Scripts\python -m pytest -q -p no:warnings
414 passed in 20.49s
```
(360 avant l'étape, 54 nouveaux. Deux échecs pendant l'écriture, corrigés :
- un vrai bug : `cache or CacheTTL()` remplaçait un cache vide, évalué comme faux, par un cache par défaut, et ignorait `TRANSPORT_CACHE_S` ;
- la route interne lisait `app.state.catalog` avant de tester le 409.)

Après l'alignement de la date de retour : `pytest tests/test_transport.py` → `15 passed`.
`ruff --select F,E9` sur les nouveaux fichiers : `All checks passed!`

Appels réels via le gateway (scénario 4 : « On part de Tunis en avion le 10 décembre, 4 jours à Djerba,
1200 DT à deux, avec une voiture. On aime la plage et la culture. ») :
```
comprendre : 2,3 s · methode=regles  → Djerba, départ Tunis, 2026-12-10, 4 jours, 2 adultes, vol=oui, voiture=oui
rechercher (demande, sources=activite) : 189 ms · requete='plage, culture et patrimoine' · villes=Djerba · mode=hybride
  1 Musée du patrimoine de Guellala · 20.0 DT · /activities/14 · bm25=6.96 (rang 1) cos=0.839 (rang 2)
  3 Stand-up paddle à la plage de la Seguia · 40.0 DT · /activities/31 · bm25=4.08 (rang 7) cos=0.841 (rang 1)
transport : 288 ms
  vol_aller [ok, catalog] TUN->DJE 2026-12-10T07:00+01:00 escales=0 384.0 DT (192.0/pers) places=38 /flights
  vol_retour [ok, catalog] DJE->TUN 2026-12-14T08:45+01:00 escales=0 368.0 DT (184.0/pers) places=24 /flights
  voiture [ok, catalog] Kia Picanto, agence aéroport Djerba-Zarzis, 4 j × 95.0 = 380.0 DT /car-rentals
transport (2e appel) : 26 ms · sources=cache,cache,cache
```
La 1ʳᵉ recherche en texte libre via le gateway a répondu en 793 ms (e5 déjà préchauffé, mode hybride).
Dans PowerShell 5.1, l'affichage des réponses abîme les accents (décodage d'`Invoke-RestMethod`) ; les données sont correctes.

## 5. Métriques

**Jeu de recherche** (`recherche_requetes.jsonl`, 100 requêtes) :
- 70 requêtes d'Ons sur les activités ;
- 30 nouvelles (15 hébergements, 15 POI) ;
- par langue : fr 47, en 22, ar 17, darija 14.

**Index** : 1 150 documents (117 activités, 27 hébergements, 1 006 POI). Recherche sans filtre, 50 premiers résultats.
IC à 95 % par bootstrap (1 000 tirages, graine 2026).

| Index complet (100 requêtes) | Recall@5 | Recall@10 | nDCG@10 [IC 95 %] | MRR |
|---|---:|---:|---:|---:|
| BM25 seul | 0,645 | 0,733 | 0,616 [0,538 ; 0,696] | 0,615 |
| Vecteur seul (e5 gelé) | 0,675 | 0,733 | 0,634 [0,553 ; 0,714] | 0,621 |
| **Hybride (RRF)** | **0,735** | **0,783** | **0,689** [0,614 ; 0,764] | **0,698** |

**Écarts appariés de nDCG@10** :

| Écart | Moyenne | IC 95 % | Lecture |
|---|---:|---:|---|
| hybride − vecteur | +0,055 | [0,004 ; 0,111] | significatif |
| vecteur − BM25 | +0,017 | [−0,067 ; 0,097] | **non significatif** (64,6 % des tirages > 0) |
| hybride − BM25 | +0,072 | [0,020 ; 0,123] | significatif |

**Ordre** : hybride > vecteur > BM25 tient sur les moyennes, et sur toutes les métriques sauf Recall@10, où vecteur = BM25 (0,733).

**nDCG@10 par langue, sur l'index complet** :

| Langue | BM25 | Vecteur | Hybride |
|---|---:|---:|---:|
| fr | 0,628 | 0,757 | 0,790 |
| en | 0,721 | 0,758 | 0,793 |
| ar | 0,642 | 0,357 | 0,565 |
| darija | 0,383 | 0,359 | 0,336 |

**nDCG@10 par type de document cherché** :

| Type | BM25 | Vecteur | Hybride |
|---|---:|---:|---:|
| Activités | 0,543 | 0,575 | 0,640 |
| Hébergements | 0,732 | 0,690 | 0,724 |
| POI | 0,844 | 0,853 | 0,882 |

**Activités seules** (filtre `sources=activite`, 70 requêtes, comparable à la validation DL) :

| Méthode | nDCG@10 |
|---|---:|
| BM25 | 0,699 |
| Vecteur | **0,820** (Ons : 0,796 sur 115 activités et son texte) |
| Hybride | 0,807 |

Ici, hybride − vecteur = −0,014 [−0,065 ; 0,039], non significatif.

**Latence par requête** (modèle chargé, CPU 12 threads, poste à 7,7 Go de RAM dont 0,7 Go libres) :

| Passage | BM25 p50 / p95 | Vecteur p50 / p95 | Hybride p50 / p95 |
|---|---:|---:|---:|
| 1er (20:15) | 27 / 58 ms | 142 / 189 ms | 153 / 231 ms |
| 2e (20:28), e5 aussi en mémoire dans le service | 31 / 79 ms | 160 / 837 ms | 176 / 649 ms |

**Réindexation complète** (1 150 à 1 162 documents) :
- **62,4 s** (script, modèle chargé), **80,4 s** (route interne) ;
- en ajoutant le chargement du modèle à froid, 140 s au total (chargement de 24 à 71 s selon la mémoire libre) ;
- incrémentale : 1 à 1,5 s.

**Transport** (`transport_requetes.jsonl`, 26 requêtes : 12 DemandeVoyage, 14 critères explicites, dates relatives au 28/11/2026, catalog réel) :

| Mesure | Résultat |
|---|---:|
| **Exactitude des offres** | **67 / 67 = 100,0 %** |
| Écarts de dérivation | 0 |
| Comportements conformes | 35 / 35 |
| Offres écartées par le post-contrôle | 0 |

- Le contrôleur qui mesure l'exactitude est écrit indépendamment du service. Un test vérifie qu'il **détecte** une offre fautive : places, date, destination, prix total, classe.
- Comportements vérifiés : offres présentes, liste vide légitime, lieu inconnu, champ manquant.

## 6. Limites, dette technique, risques

- **Critère de « fini » atteint avec réserve.**
  - L'ordre hybride > vecteur > BM25 tient en moyenne sur le jeu de test, mais **vecteur > BM25 n'est pas significatif** (IC [−0,067 ; 0,097]).
  - Sur les activités seules, **l'hybride ne bat pas le vecteur** (−0,014, non significatif).
  - Le gain de l'hybride vient surtout de l'index mixte.
- **Effet « hub » des POI.**
  - Environ 1 000 textes très courts (≈ 26 tokens) obtiennent des cosinus élevés avec presque toute requête. Exemple : « circuit des oasis en 4x4 » en arabe, en vecteur seul, renvoie des cafés de Sousse.
  - Le vecteur passe de 0,820 (activités seules) à 0,575 (index complet), et à 0,357 en arabe.
  - Conséquence pour les modules suivants : **filtrer `sources`** selon l'intention (activités pour un programme, POI pour « un restaurant »). Ce que fait l'appel avec `sources=["activite"]` dans la démo.
  - Piste à évaluer sur un jeu de développement, pas sur ce test : enrichir le texte des POI (quartier, description OSM) ou normaliser les scores par source.
- **La darija reste faible** (≈ 0,34 à 0,38 sur l'index complet), pour les trois méthodes.
- **Jeu de test** :
  - les 30 nouvelles requêtes ont été **écrites et annotées par Claude** à partir des attributs du catalogue, sans regarder les classements ;
  - l'annotation n'est exhaustive que sur l'attribut visé ;
  - le jeu d'Ons n'est toujours **pas relu par Boutheina** ;
  - 100 requêtes, IC larges.
- **Réindexation sous 2 min, mais de peu sur ce poste** (62 à 80 s). Le chargement du modèle à froid (24 à 71 s) n'est pas compté : dans le service, il est fait une fois au démarrage.
- **Mémoire** : e5 (≈ 1,1 Go en float32 une fois chargé, même depuis la copie bf16) s'ajoute à Ollama. Le préchauffage se coupe avec `RECHERCHE_PRECHAUFFAGE=false`.
- **Liens** :
  - seules les activités ont une page détail (`/activities/{id}`) ;
  - hébergements, vols, voitures et transferts renvoient vers la page de liste ;
  - un POI n'a pas de lien.
- **Données** :
  - aucun transfert ville → aéroport à Djerba, aucun vers l'aéroport d'Enfidha : « transfert_depart » est vide (attendu « non » dans le jeu) ;
  - POI seulement pour 8 villes ;
  - activité « Randonnée au Cap Bon » sans ville (Korbous) ;
  - les 2 activités de test publiées (« claude », « Chien a verdure ») sont indexées.
- **Jeu transport** : sa validité dépend des seeds de catalog (horizon de 28 jours). Relancer les seeds avant une démo ou une évaluation.
- **Cache transport** : un prix peut avoir jusqu'à 5 min de retard ; le prix final est celui du tunnel de réservation.
- **Horaires fixes** des voitures et transferts (10 h / 12 h) : ils seront remplacés par les horaires des vols à l'étape 7.

## 7. À vérifier par moi

1. `docker compose up -d postgres`, puis `.\scripts\dev.ps1`. Si la démo a lieu plus de 4 semaines après le 28/11 : `cd services\catalog`, puis `python scripts\seed_catalogue_demo.py` et `python scripts\seed_offres_voyage_demo.py`.
2. `cd services\ai`, puis `..\..\.venv\Scripts\python scripts\indexer.py`. Attendu : « 0 encodé(s) » si l'index est à jour ; sinon, lancer `--complet` et vérifier que la durée reste sous 120 s.
3. `..\..\.venv\Scripts\python -m pytest -q` → 414 passed.
4. `..\..\.venv\Scripts\python scripts\evaluer_recherche.py` : les nDCG@10 doivent redonner 0,616 / 0,634 / 0,689 sur le même index ; les latences varient.
5. `..\..\.venv\Scripts\python scripts\evaluer_transport.py` : 100 % attendu.
6. **Relire les 30 nouvelles requêtes** R-071 à R-100 de `data/eval/recherche_requetes.jsonl` : les documents pertinents sont-ils les bons, en manque-t-il ?
7. Dans `http://127.0.0.1:8008/docs`, essayer `POST /api/ai/rechercher` :
   - `{"texte": "musée", "filtres": {"villes": ["Tunis"], "rayon_km": 3, "sources": ["poi"]}}` : distance_km et scores partiels ;
   - puis `{"demande": <sortie de /api/ai/comprendre>, "filtres": {"sources": ["activite"]}}`.
8. `POST /api/ai/transport/rechercher` avec la même demande : vérifier sur `/flights` du site que le vol proposé existe au même prix ; arrêter catalog et vérifier `statut: indisponible`, avec une liste vide.

## 8. Étape suivante recommandée

**Étape 6 — Module 3 : recommandation Top-5 et Top-3 transport.**
- Le score explicable peut partir des scores partiels de `/rechercher` (pertinence) et des `attributs` de l'index (thèmes, public, niveau de marche, étoiles, capacité). Viennent s'y ajouter budget, distance, notes et favoris (routes internes de review à créer), puis le MMR.
- `app/transport/classement.py` classera les offres de `/transport/rechercher`.
- Prérequis conseillés :
  - choisir les `sources` selon l'intention (effet hub) ;
  - relire le jeu de recherche ;
  - garder le seed de catalog à jour pour l'évaluation transport.
