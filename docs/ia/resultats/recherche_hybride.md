# Recherche hybride — module 2 (étape 5)

> Généré le 2026-11-28 20:28 par `services/ai/scripts/evaluer_recherche.py`.
> Modèle : `multilingual-e5-base-bf16` (e5-base gelé) · RRF k = 60 · 50 candidats par moteur · index : {'activite': 117, 'hebergement': 27, 'poi': 1006} · profondeur 50 (MRR) · bootstrap 1000 tirages, graine 2026.
> Latence : encodage de la requête sur CPU + SQL (BM25 dans PostgreSQL, HNSW pgvector), modèle chargé.

### Index complet, sans filtre (100 requêtes)

| Méthode | Recall@5 | Recall@10 | nDCG@10 [IC 95 %] | MRR | p50 | p95 |
|---|---:|---:|---:|---:|---:|---:|
| bm25 | 0,645 | 0,733 | **0,616** [0,538 ; 0,696] | 0,615 | 31 ms | 79 ms |
| vecteur | 0,675 | 0,733 | **0,634** [0,553 ; 0,714] | 0,621 | 160 ms | 837 ms |
| hybride | 0,735 | 0,783 | **0,689** [0,614 ; 0,764] | 0,698 | 176 ms | 649 ms |

Écarts appariés de nDCG@10 (bootstrap, mêmes requêtes tirées pour les deux méthodes) :

| Écart | Moyenne | IC 95 % | Tirages où l'écart > 0 |
|---|---:|---:|---:|
| hybride − vecteur | 0,055 | [0,004 ; 0,111] | 98.5 % |
| vecteur − bm25 | 0,017 | [-0,067 ; 0,097] | 64.6 % |
| hybride − bm25 | 0,072 | [0,020 ; 0,123] | 99.6 % |

### nDCG@10 par langue (index complet)

| Méthode | ar (17) | darija (14) | en (22) | fr (47) |
|---|---:|---:|---:|---:|
| bm25 | 0,642 | 0,383 | 0,721 | 0,628 |
| vecteur | 0,357 | 0,359 | 0,758 | 0,757 |
| hybride | 0,565 | 0,336 | 0,793 | 0,790 |

### nDCG@10 par type de document cherché (index complet)

| Méthode | activite (70) | hebergement (15) | poi (15) |
|---|---:|---:|---:|
| bm25 | 0,543 | 0,732 | 0,844 |
| vecteur | 0,575 | 0,690 | 0,853 |
| hybride | 0,640 | 0,724 | 0,882 |

### Activités seules (filtre sources=activite, comparable à la validation DL) (70 requêtes)

| Méthode | Recall@5 | Recall@10 | nDCG@10 [IC 95 %] | MRR | p50 | p95 |
|---|---:|---:|---:|---:|---:|---:|
| bm25 | 0,715 | 0,789 | **0,699** [0,607 ; 0,783] | 0,719 | 17 ms | 30 ms |
| vecteur | 0,855 | 0,920 | **0,820** [0,745 ; 0,884] | 0,809 | 127 ms | 225 ms |
| hybride | 0,838 | 0,898 | **0,807** [0,734 ; 0,873] | 0,817 | 136 ms | 208 ms |

Écarts appariés de nDCG@10 (bootstrap, mêmes requêtes tirées pour les deux méthodes) :

| Écart | Moyenne | IC 95 % | Tirages où l'écart > 0 |
|---|---:|---:|---:|
| hybride − vecteur | -0,014 | [-0,065 ; 0,039] | 32.8 % |
| vecteur − bm25 | 0,121 | [0,040 ; 0,210] | 99.8 % |
| hybride − bm25 | 0,108 | [0,057 ; 0,167] | 100.0 % |

### nDCG@10 par langue (activités seules)

| Méthode | ar (11) | darija (10) | en (14) | fr (35) |
|---|---:|---:|---:|---:|
| bm25 | 0,594 | 0,453 | 0,771 | 0,774 |
| vecteur | 0,669 | 0,654 | 0,918 | 0,876 |
| hybride | 0,676 | 0,682 | 0,898 | 0,847 |
