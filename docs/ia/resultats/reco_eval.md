# Module 3 — recommandation et classement du transport (étape 6)

> Généré le 2026-11-30 19:08 par `scripts/evaluer_reco.py`. Jeu : `data/eval/reco_cas.jsonl` (22 profils, activités pertinentes annotées par Claude, à relire), index `documents_index` (117 activités), modèle multilingual-e5-base-bf16. IC à 95 % : bootstrap, 1000 tirages, graine 2026.

## Activités : précision@5 et ablation

| Configuration | P@5 [IC 95 %] | P@5 normalisée | Écart vs complet [IC 95 %] | Diversité | Couverture |
|---|---:|---:|---:|---:|---:|
| complet | 0.482 [0.418 ; 0.545] | 0.506 | — | 0.885 | 0.513 |
| sans_themes | 0.373 [0.291 ; 0.455] | 0.391 | -0.109 [-0.191 ; -0.036] | 0.941 | 0.453 |
| sans_prix | 0.491 [0.446 ; 0.545] | 0.521 | +0.009 [-0.082 ; +0.091] | 0.871 | 0.564 |
| sans_public | 0.473 [0.418 ; 0.527] | 0.497 | -0.009 [-0.045 ; +0.027] | 0.867 | 0.504 |
| sans_marche | 0.482 [0.418 ; 0.554] | 0.506 | +0.000 [+0.000 ; +0.000] | 0.884 | 0.513 |
| sans_distance | 0.482 [0.409 ; 0.554] | 0.512 | +0.000 [-0.045 ; +0.045] | 0.887 | 0.538 |
| sans_moment | 0.464 [0.391 ; 0.536] | 0.488 | -0.018 [-0.054 ; +0.000] | 0.891 | 0.513 |
| sans_meteo | 0.473 [0.409 ; 0.545] | 0.497 | -0.009 [-0.027 ; +0.000] | 0.886 | 0.513 |
| sans_note | 0.482 [0.409 ; 0.554] | 0.506 | +0.000 [+0.000 ; +0.000] | 0.885 | 0.513 |
| sans_mmr | 0.700 [0.609 ; 0.782] | 0.736 | +0.218 [+0.136 ; +0.309] | 0.579 | 0.615 |
| pertinence_seule | 0.664 [0.582 ; 0.737] | 0.700 | +0.182 [+0.100 ; +0.264] | 0.664 | 0.624 |
| recherche_etape5 | 0.664 [0.591 ; 0.736] | 0.700 | +0.182 [+0.100 ; +0.273] | 0.664 | 0.624 |

Lecture : un écart **négatif** quand on retire un critère signifie que ce critère aide.
`recherche_etape5` = 5 premiers de la recherche hybride seule (référence).

Latence de `recommander` (sans transport ni review, modèle chargé) : p50 307 ms, p95 419 ms, max 677 ms.

## Sensibilité à λ du MMR — EXPLORATOIRE (après la mesure officielle, mêmes profils)

λ = 0,7 était figé avant la mesure ; ce tableau ne doit pas servir à choisir λ sur ce même jeu sans le signaler.

| λ | P@5 | Diversité |
|---:|---:|---:|
| 0.5 | 0.345 | 0.968 |
| 0.7 | 0.482 | 0.885 |
| 0.8 | 0.627 | 0.760 |
| 0.85 | 0.664 | 0.722 |
| 0.9 | 0.691 | 0.680 |
| 0.95 | 0.673 | 0.646 |
| 1.0 | 0.700 | 0.579 |

## Activités : détail par profil (configuration complète)

| Profil | Langue | P@5 | Top 5 | Pertinents |
|---|---|---:|---|---|
| R6-01 | fr | 0.6 | 16 30 23 37 14 | 11 12 14 15 16 18 24 30 |
| R6-02 | fr | 0.4 | 39 98 19 23 31 | 8 38 39 41 42 98 99 100 |
| R6-03 | fr | 0.6 | 23 25 35 15 98 | 22 23 25 26 30 33 34 35 |
| R6-04 | darija | 0.2 | 27 23 38 36 20 | 25 26 27 28 30 34 |
| R6-05 | ar | 0.4 | 16 14 42 23 29 | 8 14 16 24 39 |
| R6-06 | en | 0.4 | 44 53 47 56 101 | 2 43 44 45 46 47 48 58 |
| R6-07 | fr | 0.4 | 108 49 109 56 53 | 2 43 47 108 109 |
| R6-08 | fr | 0.6 | 5 56 50 108 53 | 5 44 49 50 56 57 |
| R6-09 | fr | 0.4 | 65 61 71 69 118 | 65 66 67 69 107 |
| R6-10 | en | 0.4 | 59 118 65 69 61 | 59 60 61 62 103 |
| R6-11 | fr | 0.8 | 63 70 61 59 65 | 59 60 61 62 63 64 70 |
| R6-12 | fr | 0.6 | 82 74 78 83 110 | 78 80 81 82 110 |
| R6-13 | ar | 0.6 | 73 84 74 78 82 | 73 74 75 76 77 83 84 |
| R6-14 | fr | 0.4 | 88 93 86 113 89 | 7 89 90 91 92 93 94 |
| R6-15 | darija | 0.8 | 113 88 86 112 92 | 88 89 92 95 111 112 113 |
| R6-16 | fr | 0.6 | 86 112 85 91 87 | 85 86 87 |
| R6-17 | en | 0.4 | 20 37 33 24 98 | 11 15 17 20 36 37 |
| R6-18 | fr | 0.4 | 14 31 23 16 98 | 13 14 16 18 39 41 99 |
| R6-19 | fr | 0.6 | 109 44 56 108 48 | 43 44 47 48 109 |
| R6-20 | fr | 0.2 | 32 99 31 114 41 | 8 32 42 98 100 |
| R6-21 | en | 0.2 | 78 73 84 82 74 | 78 79 80 |
| R6-22 | fr | 0.6 | 48 47 101 50 56 | 2 45 46 47 48 53 56 |

## Transport : Top 1 conforme

**20 / 20** cas conformes (100 %).

| Cas | Type | Priorité | Offres | Top 1 | Acceptables | Conforme |
|---|---|---|---:|---:|---|---|
| T-01 | vol | prix | 3 | 1420 | 1420 | oui |
| T-02 | vol | confort | 3 | 1420 | 1420 1532 1476 | oui |
| T-03 | vol | equilibre | 3 | 1420 | 1420 | oui |
| T-04 | vol | prix | 3 | 1429 | 1429 | oui |
| T-05 | vol | confort | 3 | 1541 | 1541 1485 | oui |
| T-06 | vol | prix | 2 | 1780 | 1780 | oui |
| T-07 | vol | confort | 2 | 1780 | 1780 | oui |
| T-08 | vol | equilibre | 2 | 1782 | 1782 | oui |
| T-09 | vol | prix | 3 | 1638 | 1638 | oui |
| T-10 | vol | confort | 3 | 1638 | 1638 1639 | oui |
| T-11 | vol | equilibre | 2 | 1738 | 1738 | oui |
| T-12 | vol | confort | 3 | 1546 | 1546 1490 1434 | oui |
| T-13 | voiture | prix | 6 | 10 | 10 | oui |
| T-14 | voiture | confort | 6 | 13 | 13 | oui |
| T-15 | voiture | equilibre | 6 | 10 | 10 | oui |
| T-16 | voiture | confort | 6 | 5 | 5 | oui |
| T-17 | voiture | confort | 3 | 35 | 35 | oui |
| T-18 | transfert | prix | 7 | 1 | 1 | oui |
| T-19 | transfert | confort | 7 | 4 | 4 | oui |
| T-20 | transfert | equilibre | 5 | 9 | 9 | oui |
