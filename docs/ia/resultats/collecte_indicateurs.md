# Collecte des offres — indicateurs de qualité et de fraîcheur (démo du lot 6)

Scénario simulé du 01/12/2026 au 08/12/2026 (heure de Tunis), 49 collectes, joué dans une transaction annulée de `voyara_catalog` : aucun appel réseau, aucune donnée gardée. Généré par `services/catalog/scripts/indicateurs_collecte.py --demo`.

Sources : page Traveltodo enregistrée (scraping), agence partenaire **CONSTRUITE** pour la démo, réponse Duffel enregistrée (en panne simulée du jour 3 au jour 5), API partenaire fictive.

## Indicateurs au 08/12/2026 00:00

| Source | Canal | Collectes (erreurs) | Lues | Taux de rejet | Taux de doublons | Offres publiées | Âge moyen (h) | Expirées | Doublons entre canaux | En retard |
|---|---|---|---|---|---|---|---|---|---|---|
| DÉMO Traveltodo (page enregistrée) | scraping | 7 (0) | 14 | 0,0 % | 0,0 % | 2 | 23,0 | 0 | 2 | non |
| DÉMO Agence partenaire (CONSTRUIT) | partenaire | 7 (0) | 56 | 37,5 % | 25,0 % | 3 | 22,0 | 0 | 2 | non |
| DÉMO Duffel (réponse enregistrée) | api | 27 (12) | 45 | 66,7 % | 0,0 % | 1 | 6,0 | 0 | 0 | non |
| DÉMO API partenaire fictive | api | 7 (0) | 49 | 57,1 % | 0,0 % | 3 | 21,0 | 0 | 0 | non |

## Retard (relevés toutes les 6 h)

- DÉMO Duffel (réponse enregistrée) : en retard sur 11 relevé(s), du 03/12 12:00 au 06/12 00:00

## Doublons entre canaux

| Canal A | Canal B | Offres communes |
|---|---|---|
| partenaire | scraping | 2 |

## Effet de chaque contrôle du lot 6 (offres distinctes reçues)

| Contrôle | Actif | Offres refusées | Exemple |
|---|---|---|---|
| dates | oui | 0 |  |
| aeroports | oui | 0 |  |
| vol | oui | 0 |  |
| prix | oui | 1 | Palais Démo hors de prix → prix de 9500 DT hors des bornes pour un(e) séjour (20–3000 DT par nuit) |
| remise | oui | 1 | Dar Démo remise → remise de 90 % au-delà du maximum (80 %) |
| promo_validite | oui | 0 |  |
| promo_sans_fin | non (réglable) | 2 | Djerba Plaza Thalasso & Spa → promotion sans date de fin |
| ville | non (réglable) | 0 |  |

## Motifs de rejet

Les rejets du connecteur sont additionnés sur toutes les collectes de la semaine ; ceux du pipeline sont l'état actuel de chaque offre (une ligne par offre dans `offres_importees`, mise à jour à chaque collecte).

| Source | Origine | Famille | Offres |
|---|---|---|---|
| DÉMO Agence partenaire (CONSTRUIT) | pipeline | prix de N DT hors des bornes pour un(e) séjour | 1 |
| DÉMO Agence partenaire (CONSTRUIT) | pipeline | remise de N % au-delà du maximum | 1 |
| DÉMO API partenaire fictive | connecteur | champ « prix_dt » absent (chemin tarif.montant) | 7 |
| DÉMO API partenaire fictive | connecteur | prix promo supérieur ou égal au prix normal | 7 |
| DÉMO API partenaire fictive | connecteur | ref_externe SEJ-N en double dans la réponse | 7 |
| DÉMO API partenaire fictive | connecteur | élément qui n'est pas un objet JSON | 7 |
| DÉMO Agence partenaire (CONSTRUIT) | connecteur | « prix_dt » absent (chemin tarif) | 7 |
| DÉMO Duffel (réponse enregistrée) | connecteur | devise JPY absente des taux de change | 16 |
| DÉMO Duffel (réponse enregistrée) | connecteur | vol avec N correspondance(s) alors que max_connexions = N | 16 |

## Vérification : aucune donnée gardée

| Table | Avant | Après |
|---|---|---|
| sources_donnees | 0 | 0 |
| collectes | 0 | 0 |
| offres_importees | 0 | 0 |
| stays | 27 | 27 |
| flights | 632 | 632 |
| activities | 95 | 95 |
| car_rentals | 35 | 35 |
| transfers | 32 | 32 |
| categories | 5 | 5 |
| aeroports | 14 | 14 |
