# Recherche transport — module 2 (étape 5)

> Généré le 2026-11-28 20:25 par `services/ai/scripts/evaluer_transport.py` · jeu `data/eval/transport_requetes.jsonl` (26 requêtes, dates relatives résolues au 2026-11-28) · catalog réel (seeds sur 28 jours).

| Mesure | Résultat |
|---|---:|
| **Exactitude des offres** (chaque offre respecte tous les filtres) | **67 / 67 = 100.0 %** |
| Dérivation DemandeVoyage → critères (écarts) | 0 écart(s) |
| Comportement attendu (offres / liste vide / lieu inconnu / aucune recherche) | 35 / 35 |
| Offres écartées par le post-contrôle du service | 0 |

| Requête | Recherche | Attendu | Statut | Offres (exactes) | Source | OK | Avertissement |
|---|---|---|---|---:|---|---|---|
| T-01 | vol_aller | oui | ok | 3 (3) | catalog | oui |  |
| T-01 | vol_retour | oui | ok | 3 (3) | catalog | oui |  |
| T-01 | voiture | oui | ok | 5 (5) | catalog | oui |  |
| T-02 | vol_aller | indifferent | ok | 3 (3) | catalog | oui |  |
| T-02 | vol_retour | indifferent | ok | 2 (2) | catalog | oui |  |
| T-02 | transfert_arrivee | oui | ok | 2 (2) | catalog | oui |  |
| T-02 | transfert_depart | non | vide | 0 (0) | catalog | oui | aucune offre de transferts ne correspond à ces critères |
| T-03 | vol_aller | oui | ok | 3 (3) | catalog | oui |  |
| T-03 | vol_retour | oui | ok | 3 (3) | catalog | oui |  |
| T-04 | vol_aller | oui | ok | 4 (4) | catalog | oui |  |
| T-04 | vol_retour | oui | ok | 3 (3) | catalog | oui |  |
| T-05 | voiture | oui | ok | 1 (1) | catalog | oui |  |
| T-06 | transfert_arrivee | oui | ok | 3 (3) | catalog | oui |  |
| T-06 | transfert_depart | non | vide | 0 (0) | catalog | oui | aucune offre de transferts ne correspond à ces critères |
| T-07 | — | aucune | aucune recherche | 0 (0) | — | oui | manquants : ['ville_depart'] |
| T-08 | — | aucune | aucune recherche | 0 (0) | — | oui | manquants : ['date_debut'] |
| T-09 | — | aucune | aucune recherche | 0 (0) | — | oui | manquants : ['duree_jours'] |
| T-10 | — | aucune | aucune recherche | 0 (0) | — | oui | aucun besoin de transport exprimé (vol, voiture ou transfert); manquants : [] |
| T-11 | voiture | oui | ok | 5 (5) | catalog | oui |  |
| T-12 | vol_aller | oui | ok | 4 (4) | catalog | oui | nombre de voyageurs inconnu : recherche pour 1 personne |
| T-12 | vol_retour | oui | ok | 3 (3) | catalog | oui | nombre de voyageurs inconnu : recherche pour 1 personne |
| T-13 | vol_1 | non | vide | 0 (0) | catalog | oui | aucune offre de vols ne correspond à ces critères |
| T-14 | vol_1 | oui | ok | 5 (5) | catalog | oui |  |
| T-15 | vol_1 | lieu_inconnu | lieu_inconnu | 0 (0) | — | oui | Lieu inconnu : Atlantis |
| T-16 | vol_1 | oui | ok | 3 (3) | catalog | oui |  |
| T-17 | vol_1 | oui | ok | 1 (1) | catalog | oui |  |
| T-18 | vol_1 | non | vide | 0 (0) | catalog | oui | aucune offre de vols ne correspond à ces critères |
| T-19 | voiture_1 | non | vide | 0 (0) | catalog | oui | aucune offre de voitures ne correspond à ces critères |
| T-20 | voiture_1 | oui | ok | 3 (3) | catalog | oui |  |
| T-21 | voiture_1 | oui | ok | 3 (3) | catalog | oui |  |
| T-22 | voiture_1 | non | vide | 0 (0) | catalog | oui | aucune offre de voitures ne correspond à ces critères |
| T-23 | transfert_1 | oui | ok | 2 (2) | catalog | oui |  |
| T-24 | transfert_1 | oui | ok | 2 (2) | catalog | oui |  |
| T-25 | transfert_1 | oui | ok | 1 (1) | catalog | oui |  |
| T-26 | transfert_1 | non | vide | 0 (0) | catalog | oui | aucune offre de transferts ne correspond à ces critères |
