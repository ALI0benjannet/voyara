# Comparaison des planificateurs (étape 7, lot O2)

60 demandes (graine 2026), 36 activités de Djerba du seed de catalog (scores par l'étape 6), transport de démonstration. Objectif = Σ score − 0,01 × km − 0,2 × déséquilibre entre les jours − 0,001 × coût du transport (DT), calculé de la même façon pour les trois planificateurs. La simulation (lot A2) ne tient pas compte du budget : construction.py retire ensuite des activités ; ici, elle est mesurée seule.

## Demandes au budget possible (46/60)

| Planificateur | Objectif moyen | Score moyen | Activités moy. | Budget respecté | Part du budget (méd.) | km moy. | Temps médian | Temps max | Objectif ≥ CP-SAT |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| cp-sat | 2.678 | 3.960 | 5.57 | 46/46 | 0.86 | 80.4 | 254 ms | 2035 ms | 46/46 |
| glouton | 2.461 | 3.903 | 5.22 | 46/46 | 0.87 | 95.1 | 34 ms | 148 ms | 4/46 |
| simulation | 3.101 | 4.749 | 6.37 | 31/46 | 0.87 | 119.2 | 3 ms | 4 ms | 16/46 |

## Budget impossible même sans activité (14/60)

Transport, hébergement et repas (forfait de 25 DT par personne et par repas) dépassent déjà le plafond. CP-SAT et glouton ne gardent que les activités gratuites ; construction.py signale le dépassement.

| Planificateur | Objectif moyen | Score moyen | Activités moy. | Budget respecté | Part du budget (méd.) | km moy. | Temps médian | Temps max | Objectif ≥ CP-SAT |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| cp-sat | -0.194 | 0.000 | 0.00 | 1/14 | 1.57 | 0.0 | 34 ms | 152 ms | 14/14 |
| glouton | -0.194 | 0.000 | 0.00 | 1/14 | 1.57 | 0.0 | 8 ms | 50 ms | 14/14 |
| simulation | 3.824 | 5.590 | 8.00 | 0/14 | 5.19 | 152.8 | 3 ms | 3 ms | 14/14 |

## À retenir

- CP-SAT ≥ glouton sur 46/46 demandes possibles, strictement meilleur sur 42 ; écart moyen +0.2170, max +0.6886.
- Sur les 31 demandes possibles où la simulation respecte aussi le budget : écart CP-SAT − simulation moyen +0.3139 ; CP-SAT ≥ simulation sur 29/31.
- La simulation dépasse le budget sur 15/46 demandes possibles ; CP-SAT et glouton jamais.
- Replis du CP-SAT sur le glouton (aucune solution à temps) : 0/60.
