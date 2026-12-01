# Relecture — jeu de recommandation (étape 6, `reco_cas.jsonl`)

> Générée le 30/11/2026 depuis `services/ai/data/eval/reco_cas.jsonl`, l'index `documents_index` (titres, prix, catégories et tag `public` lus en base) et `docs/ia/resultats/reco_eval.csv`. 22 profils écrits et **annotés par Claude** ([rapport](../rapports/etape-06-module3-recommandation.md)), **à relire**.

## Comment relire

Les activités pertinentes ont été choisies d'après le **titre, la ville, le prix et la catégorie** du catalogue, et le bon sens. Les tags IA (thèmes, public, niveau de marche, intérieur) ne sont pas validés (0/117) : ils n'ont pas servi à décider, mais le tag `public` figurait dans l'extraction consultée et a pu influencer l'annotation (il est rappelé ci-dessous à titre indicatif). Règle suivie : « un agent local compétent proposerait-il cette activité à ce voyageur ? » (bonne ville, envie ou activité demandée, groupe compatible, prix raisonnable pour le budget, météo si elle est simulée).

Pour chaque profil :
1. les activités annotées sont-elles vraiment pertinentes ?
2. **en manque-t-il ?** La liste « proposées mais non annotées » aide à le voir : si l'une d'elles est bonne, elle compte aujourd'hui comme une erreur du moteur (la précision@5 est alors sous-estimée) ;
3. la demande en arabe ou en darija est-elle naturelle ?

Noter la décision : `ok`, `retirer n°…`, `ajouter n°…` ou `reformuler`.

## R6-01 (fr) — Famille 2+2 à Djerba, culture et plage, budget confortable

Demande : Djerba · 4 j · 1600 TND · famille · 2 adulte(s) + 2 enfant(s) · envies : culture, plage

Justification : musées et visites adaptés aux enfants, sorties mer familiales (bateau pirate, kayak d'Aghir)

Annotées pertinentes :

- n° 11 **Synagogue de la Ghriba et village d'Erriadh** — Djerba, 35 DT, Culture, public : famille, couple, solo
- n° 12 **Parcours street art Djerbahood à Erriadh** — Djerba, 25 DT, Culture, public : famille, couple, solo, enfants
- n° 14 **Musée du patrimoine de Guellala** — Djerba, 20 DT, Culture, public : famille, couple, solo
- n° 15 **Visite guidée de Houmt Souk : souks, fondouks et Borj El Kebir** — Djerba, 30 DT, Culture, public : famille, couple, solo
- n° 16 **Musée du patrimoine traditionnel de Djerba** — Djerba, 15 DT, Culture, public : famille, couple, solo
- n° 18 **Musée Lalla Hadria et parc Djerba Explore** — Djerba, 35 DT, Culture, public : famille, couple, solo, enfants
- n° 24 **Bateau pirate vers l'île aux Flamants (Ras Rmel)** — Djerba, 60 DT, Mer, public : famille, couple, solo, groupe, enfants
- n° 30 **Kayak de mer le long de la côte d'Aghir** — Djerba, 50 DT, Mer, public : famille, couple, solo, enfants

Proposées par le moteur (complet, sans MMR ou recherche seule) mais **non annotées** :

- n° 23 **Randonnée douce à Mahboubine et El May** — Djerba, 30 DT, Aventure, public : famille, couple, solo
- n° 37 **Journée à Matmata et aux ksour de Tataouine** — Djerba, 150 DT, Désert, public : famille, couple, solo, groupe
- n° 8 **Croisière au couchant à Djerba** — Djerba, 85 DT, Mer, public : famille, couple, solo
- n° 19 **Marché hebdomadaire de Midoun** — Djerba, 20 DT, Culture, public : famille, couple, solo
- n° 32 **Balade à dromadaire sur la plage de Sidi Mahrez** — Djerba, 40 DT, Aventure, public : famille, couple, solo, enfants

Décision : 

## R6-02 (fr) — Couple à Djerba, détente et gastronomie

Demande : Djerba · 3 j · 1500 TND · couple · 2 adulte(s) · envies : detente, gastronomie

Justification : bien-être (thalasso, hammam, massage en duo) et expériences culinaires ; croisière au couchant pour un couple

Annotées pertinentes :

- n° 8 **Croisière au couchant à Djerba** — Djerba, 85 DT, Mer, public : famille, couple, solo
- n° 38 **Cours de cuisine djerbienne chez l'habitant** — Djerba, 90 DT, Gastronomie, public : famille, couple, solo, groupe
- n° 39 **Dégustation d'huile d'olive et huilerie souterraine** — Djerba, 35 DT, Gastronomie, public : famille, couple, solo
- n° 41 **Atelier pain tabouna et brik dans un menzel** — Djerba, 50 DT, Gastronomie, public : famille, couple, solo
- n° 42 **Dîner traditionnel djerbien dans un menzel** — Djerba, 70 DT, Gastronomie, public : famille, couple, solo
- n° 98 **Demi-journée thalasso à Djerba : parcours marin, hammam et enveloppement** — Djerba, 150 DT, Bien-être, public : couple, solo, groupe
- n° 99 **Hammam traditionnel et gommage au kassa à Houmt Souk** — Djerba, 40 DT, Bien-être, public : couple, solo
- n° 100 **Massage en duo à l'huile d'argan à Aghir** — Djerba, 120 DT, Bien-être, public : couple

Proposées par le moteur (complet, sans MMR ou recherche seule) mais **non annotées** :

- n° 19 **Marché hebdomadaire de Midoun** — Djerba, 20 DT, Culture, public : famille, couple, solo
- n° 23 **Randonnée douce à Mahboubine et El May** — Djerba, 30 DT, Aventure, public : famille, couple, solo
- n° 31 **Stand-up paddle à la plage de la Seguia** — Djerba, 40 DT, Mer, public : famille, couple, solo
- n° 40 **Criée aux poissons et dégustation au port de Houmt Souk** — Djerba, 45 DT, Gastronomie, public : famille, couple, solo

Décision : 

## R6-03 (fr) — Solo sportif à Djerba, kitesurf et plongée

Demande : Djerba · 5 j · 1200 TND · solo · 1 adulte(s) · envies : aventure, nature · activités : kitesurf, plongée

Justification : activités demandées (kitesurf, plongée) et activités sportives ou de nature

Annotées pertinentes :

- n° 22 **Tour de Djerba à vélo : menzels et huileries souterraines** — Djerba, 55 DT, Aventure, public : famille, couple, solo
- n° 23 **Randonnée douce à Mahboubine et El May** — Djerba, 30 DT, Aventure, public : famille, couple, solo
- n° 25 **Initiation au kitesurf sur la lagune de Bin El Ouedian** — Djerba, 180 DT, Mer, public : famille, couple, solo
- n° 26 **Baptême de plongée au large de la zone touristique** — Djerba, 140 DT, Mer, public : famille, couple, solo, enfants
- n° 30 **Kayak de mer le long de la côte d'Aghir** — Djerba, 50 DT, Mer, public : famille, couple, solo, enfants
- n° 33 **Balade à cheval sur la plage d'Aghir** — Djerba, 55 DT, Aventure, public : famille, couple, solo
- n° 34 **Quad dans l'arrière-pays de Midoun** — Djerba, 90 DT, Aventure, public : couple, solo
- n° 35 **Observation des oiseaux à la lagune de Bin El Ouedian** — Djerba, 35 DT, Aventure, public : famille, couple, solo

Proposées par le moteur (complet, sans MMR ou recherche seule) mais **non annotées** :

- n° 15 **Visite guidée de Houmt Souk : souks, fondouks et Borj El Kebir** — Djerba, 30 DT, Culture, public : famille, couple, solo
- n° 98 **Demi-journée thalasso à Djerba : parcours marin, hammam et enveloppement** — Djerba, 150 DT, Bien-être, public : couple, solo, groupe
- n° 32 **Balade à dromadaire sur la plage de Sidi Mahrez** — Djerba, 40 DT, Aventure, public : famille, couple, solo, enfants

Décision : 

## R6-04 (darija) — Bande d'amis à Djerba, jet ski et quad (darija)

Demande : Djerba · 3 j · 1200 TND · amis · 4 adulte(s) · envies : nautique, aventure · activités : jet ski, quad

Justification : activités demandées et sports nautiques à sensation

Annotées pertinentes :

- n° 25 **Initiation au kitesurf sur la lagune de Bin El Ouedian** — Djerba, 180 DT, Mer, public : famille, couple, solo
- n° 26 **Baptême de plongée au large de la zone touristique** — Djerba, 140 DT, Mer, public : famille, couple, solo, enfants
- n° 27 **Jet-ski à la plage de Sidi Mahrez** — Djerba, 80 DT, Mer, public : famille, couple, solo
- n° 28 **Parachute ascensionnel à la plage de Sidi Mahrez** — Djerba, 70 DT, Mer, public : famille, couple, solo
- n° 30 **Kayak de mer le long de la côte d'Aghir** — Djerba, 50 DT, Mer, public : famille, couple, solo, enfants
- n° 34 **Quad dans l'arrière-pays de Midoun** — Djerba, 90 DT, Aventure, public : couple, solo

Proposées par le moteur (complet, sans MMR ou recherche seule) mais **non annotées** :

- n° 23 **Randonnée douce à Mahboubine et El May** — Djerba, 30 DT, Aventure, public : famille, couple, solo
- n° 38 **Cours de cuisine djerbienne chez l'habitant** — Djerba, 90 DT, Gastronomie, public : famille, couple, solo, groupe
- n° 36 **Excursion de 2 jours à Ksar Ghilane** — Djerba, 320 DT, Désert, public : famille, couple, solo, groupe
- n° 20 **Sur les traces de Star Wars à Ajim** — Djerba, 50 DT, Culture, public : famille, couple, solo, groupe
- n° 24 **Bateau pirate vers l'île aux Flamants (Ras Rmel)** — Djerba, 60 DT, Mer, public : famille, couple, solo, groupe, enfants
- n° 33 **Balade à cheval sur la plage d'Aghir** — Djerba, 55 DT, Aventure, public : famille, couple, solo
- n° 35 **Observation des oiseaux à la lagune de Bin El Ouedian** — Djerba, 35 DT, Aventure, public : famille, couple, solo
- n° 32 **Balade à dromadaire sur la plage de Sidi Mahrez** — Djerba, 40 DT, Aventure, public : famille, couple, solo, enfants

Décision : 

## R6-05 (ar) — Famille avec une personne à mobilité réduite à Djerba, culture (arabe)

Demande : Djerba · 3 j · 900 TND · famille · 2 adulte(s) + 1 enfant(s) · envies : culture · activités : متحف · contraintes : {"niveau_marche_max": 1, "mobilite_reduite": true}

Justification : musées et sorties accessibles avec très peu de marche (titre et description : visite assise ou en salle)

Annotées pertinentes :

- n° 8 **Croisière au couchant à Djerba** — Djerba, 85 DT, Mer, public : famille, couple, solo
- n° 14 **Musée du patrimoine de Guellala** — Djerba, 20 DT, Culture, public : famille, couple, solo
- n° 16 **Musée du patrimoine traditionnel de Djerba** — Djerba, 15 DT, Culture, public : famille, couple, solo
- n° 24 **Bateau pirate vers l'île aux Flamants (Ras Rmel)** — Djerba, 60 DT, Mer, public : famille, couple, solo, groupe, enfants
- n° 39 **Dégustation d'huile d'olive et huilerie souterraine** — Djerba, 35 DT, Gastronomie, public : famille, couple, solo

Proposées par le moteur (complet, sans MMR ou recherche seule) mais **non annotées** :

- n° 42 **Dîner traditionnel djerbien dans un menzel** — Djerba, 70 DT, Gastronomie, public : famille, couple, solo
- n° 23 **Randonnée douce à Mahboubine et El May** — Djerba, 30 DT, Aventure, public : famille, couple, solo
- n° 29 **Pêche traditionnelle à la charfia avec les pêcheurs d'Ajim** — Djerba, 65 DT, Mer, public : famille, couple, solo
- n° 19 **Marché hebdomadaire de Midoun** — Djerba, 20 DT, Culture, public : famille, couple, solo
- n° 18 **Musée Lalla Hadria et parc Djerba Explore** — Djerba, 35 DT, Culture, public : famille, couple, solo, enfants
- n° 17 **Circuit des mosquées ibadites : Fadhloun et El May** — Djerba, 45 DT, Culture, public : famille, couple, solo, groupe

Décision : 

## R6-06 (en) — Couple à Tunis, histoire et culture (anglais)

Demande : Tunis · 3 j · 1500 TND · couple · 2 adulte(s) · envies : histoire, culture

Justification : Bardo, Carthage, médina, Dougga

Annotées pertinentes :

- n° 2 **Sidi Bou Saïd & Carthage** — Tunis, 45 DT, Culture, public : famille, couple, solo, groupe
- n° 43 **Musée national du Bardo : mosaïques romaines** — Tunis, 45 DT, Culture, public : famille, couple, solo
- n° 44 **Médina de Tunis : Zitouna et Dar Ben Abdallah** — Tunis, 35 DT, Culture, public : famille, couple, solo
- n° 45 **Carthage punique : tophet de Salammbô et ports puniques** — Tunis, 40 DT, Culture, public : famille, couple, solo
- n° 46 **Amphithéâtre et villas romaines de Carthage** — Tunis, 40 DT, Culture, public : famille, couple, solo
- n° 47 **Colline de Byrsa et musée national de Carthage** — Tunis, 35 DT, Culture, public : famille, couple, solo
- n° 48 **Dar Ennejma Ezzahra, palais du baron d'Erlanger** — Tunis, 25 DT, Culture, public : famille, couple, solo
- n° 58 **Excursion d'une journée à Dougga** — Tunis, 170 DT, Culture, public : famille, couple, solo, groupe

Proposées par le moteur (complet, sans MMR ou recherche seule) mais **non annotées** :

- n° 53 **Carthage à vélo, des thermes d'Antonin à Sidi Bou Saïd** — Tunis, 55 DT, Aventure, public : famille, couple, solo
- n° 56 **Bambalouni et thé aux pignons à Sidi Bou Saïd** — Tunis, 20 DT, Gastronomie, public : famille, couple, solo
- n° 101 **Hammam et rituel de soins dans la médina de Tunis** — Tunis, 55 DT, Bien-être, public : couple, solo

Décision : 

## R6-07 (fr) — Famille 2+2 à Tunis, culture et nature

Demande : Tunis · 3 j · 900 TND · famille · 2 adulte(s) + 2 enfant(s) · envies : culture, nature

Justification : zoo, cité des sciences, grands musées et Carthage, adaptés aux enfants

Annotées pertinentes :

- n° 2 **Sidi Bou Saïd & Carthage** — Tunis, 45 DT, Culture, public : famille, couple, solo, groupe
- n° 43 **Musée national du Bardo : mosaïques romaines** — Tunis, 45 DT, Culture, public : famille, couple, solo
- n° 47 **Colline de Byrsa et musée national de Carthage** — Tunis, 35 DT, Culture, public : famille, couple, solo
- n° 108 **Parc du Belvédère et zoo de Tunis en famille** — Tunis, 15 DT, Famille & loisirs, public : famille, enfants
- n° 109 **Cité des sciences de Tunis et séance au planétarium** — Tunis, 20 DT, Famille & loisirs, public : famille, enfants

Proposées par le moteur (complet, sans MMR ou recherche seule) mais **non annotées** :

- n° 49 **Atelier de calligraphie arabe dans la médina** — Tunis, 60 DT, Culture, public : famille, couple, solo
- n° 56 **Bambalouni et thé aux pignons à Sidi Bou Saïd** — Tunis, 20 DT, Gastronomie, public : famille, couple, solo
- n° 53 **Carthage à vélo, des thermes d'Antonin à Sidi Bou Saïd** — Tunis, 55 DT, Aventure, public : famille, couple, solo
- n° 44 **Médina de Tunis : Zitouna et Dar Ben Abdallah** — Tunis, 35 DT, Culture, public : famille, couple, solo
- n° 50 **Souk des Chaouachia : la chéchia tunisienne** — Tunis, 25 DT, Culture, public : famille, couple, solo
- n° 58 **Excursion d'une journée à Dougga** — Tunis, 170 DT, Culture, public : famille, couple, solo, groupe

Décision : 

## R6-08 (fr) — Solo petit budget à Tunis, gastronomie et shopping

Demande : Tunis · 2 j · 300 TND · solo · 1 adulte(s) · envies : gastronomie, shopping

Justification : food tour, marché central, souks et médina à prix modéré ; le cours de cuisine à 95 DT est jugé trop cher pour 300 DT en 2 jours

Annotées pertinentes :

- n° 5 **Food tour de la médina de Tunis** — Tunis, 60 DT, Gastronomie, public : famille, couple, solo, groupe
- n° 44 **Médina de Tunis : Zitouna et Dar Ben Abdallah** — Tunis, 35 DT, Culture, public : famille, couple, solo
- n° 49 **Atelier de calligraphie arabe dans la médina** — Tunis, 60 DT, Culture, public : famille, couple, solo
- n° 50 **Souk des Chaouachia : la chéchia tunisienne** — Tunis, 25 DT, Culture, public : famille, couple, solo
- n° 56 **Bambalouni et thé aux pignons à Sidi Bou Saïd** — Tunis, 20 DT, Gastronomie, public : famille, couple, solo
- n° 57 **Visite gourmande du marché central de Tunis** — Tunis, 45 DT, Gastronomie, public : famille, couple, solo

Proposées par le moteur (complet, sans MMR ou recherche seule) mais **non annotées** :

- n° 108 **Parc du Belvédère et zoo de Tunis en famille** — Tunis, 15 DT, Famille & loisirs, public : famille, enfants
- n° 53 **Carthage à vélo, des thermes d'Antonin à Sidi Bou Saïd** — Tunis, 55 DT, Aventure, public : famille, couple, solo
- n° 55 **Cours de cuisine tunisienne : couscous et brik** — Tunis, 95 DT, Gastronomie, public : famille, couple, solo, groupe

Décision : 

## R6-09 (fr) — Famille 2+2 à Sousse, plage et activités nautiques

Demande : Sousse · 5 j · 2000 TND · famille · 2 adulte(s) + 2 enfant(s) · envies : plage, nautique

Justification : bateau pirate, Hannibal Park, baptême de plongée ouvert aux enfants, balade à cheval sur la plage

Annotées pertinentes :

- n° 65 **Bateau pirate au départ de Port El Kantaoui** — Sousse, 55 DT, Mer, public : famille, couple, solo, groupe, enfants
- n° 66 **Baptême de plongée à Port El Kantaoui** — Sousse, 140 DT, Mer, public : famille, couple, solo, enfants
- n° 67 **Jet-ski à Port El Kantaoui** — Sousse, 80 DT, Mer, public : famille, couple, solo
- n° 69 **Balade à cheval à Chott Meriem** — Sousse, 55 DT, Aventure, public : famille, couple, solo
- n° 107 **Sortie au Hannibal Park de Port El Kantaoui** — Sousse, 30 DT, Famille & loisirs, public : famille, enfants

Proposées par le moteur (complet, sans MMR ou recherche seule) mais **non annotées** :

- n° 61 **Catacombes de Sousse** — Sousse, 20 DT, Culture, public : famille, couple, solo
- n° 71 **Cours de cuisine du Sahel tunisien** — Sousse, 85 DT, Gastronomie, public : famille, couple, solo, groupe
- n° 118 **Initiation au golf à El Kantaoui** — Sousse, 80 DT, Golf, public : famille, couple, solo, enfants
- n° 60 **Musée archéologique de Sousse** — Sousse, 25 DT, Culture, public : famille, couple, solo

Décision : 

## R6-10 (en) — Couple à Sousse, histoire et détente (anglais)

Demande : Sousse · 4 j · 2500 TND · couple · 2 adulte(s) · envies : histoire, detente

Justification : médina, musée, catacombes, El Jem et thalasso

Annotées pertinentes :

- n° 59 **Médina de Sousse : Grande Mosquée et Ribat** — Sousse, 30 DT, Culture, public : famille, couple, solo
- n° 60 **Musée archéologique de Sousse** — Sousse, 25 DT, Culture, public : famille, couple, solo
- n° 61 **Catacombes de Sousse** — Sousse, 20 DT, Culture, public : famille, couple, solo
- n° 62 **Excursion à l'amphithéâtre d'El Jem** — Sousse, 110 DT, Culture, public : famille, couple, solo, groupe
- n° 103 **Thalasso à Port El Kantaoui : bassin d'eau de mer et soins** — Sousse, 140 DT, Bien-être, public : couple, solo

Proposées par le moteur (complet, sans MMR ou recherche seule) mais **non annotées** :

- n° 118 **Initiation au golf à El Kantaoui** — Sousse, 80 DT, Golf, public : famille, couple, solo, enfants
- n° 65 **Bateau pirate au départ de Port El Kantaoui** — Sousse, 55 DT, Mer, public : famille, couple, solo, groupe, enfants
- n° 69 **Balade à cheval à Chott Meriem** — Sousse, 55 DT, Aventure, public : famille, couple, solo
- n° 117 **Green-fee au golf d'El Kantaoui** — Sousse, 200 DT, Golf, public : couple, solo

Décision : 

## R6-11 (fr) — Solo à Monastir puis Sousse, culture et histoire (deux villes)

Demande : Monastir · + Sousse · 3 j · 600 TND · solo · 1 adulte(s) · envies : culture, histoire

Justification : ribat, mausolée, médinas et musées des deux villes demandées

Annotées pertinentes :

- n° 59 **Médina de Sousse : Grande Mosquée et Ribat** — Sousse, 30 DT, Culture, public : famille, couple, solo
- n° 60 **Musée archéologique de Sousse** — Sousse, 25 DT, Culture, public : famille, couple, solo
- n° 61 **Catacombes de Sousse** — Sousse, 20 DT, Culture, public : famille, couple, solo
- n° 62 **Excursion à l'amphithéâtre d'El Jem** — Sousse, 110 DT, Culture, public : famille, couple, solo, groupe
- n° 63 **Ribat de Monastir et médina** — Monastir, 25 DT, Culture, public : famille, couple, solo
- n° 64 **Mausolée Habib Bourguiba** — Monastir, 15 DT, Culture, public : famille, couple, solo
- n° 70 **De Skanes à la médina de Monastir à vélo** — Monastir, 40 DT, Aventure, public : famille, couple, solo

Proposées par le moteur (complet, sans MMR ou recherche seule) mais **non annotées** :

- n° 65 **Bateau pirate au départ de Port El Kantaoui** — Sousse, 55 DT, Mer, public : famille, couple, solo, groupe, enfants
- n° 97 **Chien a verdure ** — Monastir, 480 DT, Culture, public : famille, couple, solo

Décision : 

## R6-12 (fr) — Famille 2+3 à Hammamet, plage et nature

Demande : Hammamet · 4 j · 1800 TND · famille · 2 adulte(s) + 3 enfant(s) · envies : plage, nature

Justification : bateau pirate, Carthage Land, Friguia Park, balade à cheval plage et orangeraies

Annotées pertinentes :

- n° 78 **Bateau pirate à Yasmine Hammamet** — Hammamet, 55 DT, Mer, public : famille, couple, solo, groupe, enfants
- n° 80 **Baptême de plongée à Hammamet** — Hammamet, 140 DT, Mer, public : famille, couple, solo, enfants
- n° 81 **Journée au parc Carthage Land** — Hammamet, 45 DT, Aventure, public : famille, couple, solo, groupe, enfants
- n° 82 **Balade à cheval entre plage et orangeraies** — Hammamet, 55 DT, Aventure, public : famille, couple, solo
- n° 110 **Friguia Park : animaux d'Afrique en famille** — Hammamet, 45 DT, Famille & loisirs, public : famille, groupe, enfants

Proposées par le moteur (complet, sans MMR ou recherche seule) mais **non annotées** :

- n° 74 **Dar Sebastian et le Centre culturel international** — Hammamet, 20 DT, Culture, public : famille, couple, solo
- n° 83 **Cours de cuisine du Cap Bon : couscous au poisson et harissa** — Hammamet, 90 DT, Gastronomie, public : famille, couple, solo, groupe

Décision : 

## R6-13 (ar) — Couple à Hammamet, gastronomie et culture (arabe)

Demande : Hammamet · 3 j · 1400 TND · couple · 2 adulte(s) · envies : gastronomie, culture · activités : كورس طبخ

Justification : cours de cuisine demandé, dégustation, médina, sites culturels du Cap Bon

Annotées pertinentes :

- n° 73 **Médina et Kasbah de Hammamet** — Hammamet, 25 DT, Culture, public : famille, couple, solo
- n° 74 **Dar Sebastian et le Centre culturel international** — Hammamet, 20 DT, Culture, public : famille, couple, solo
- n° 75 **Site archéologique de Pupput** — Hammamet, 15 DT, Culture, public : famille, couple, solo
- n° 76 **Marché du vendredi et poterie de Nabeul** — Hammamet, 40 DT, Culture, public : famille, couple, solo, groupe
- n° 77 **Excursion à Kerkouane et au fort de Kélibia** — Hammamet, 120 DT, Culture, public : famille, couple, solo, groupe
- n° 83 **Cours de cuisine du Cap Bon : couscous au poisson et harissa** — Hammamet, 90 DT, Gastronomie, public : famille, couple, solo, groupe
- n° 84 **Dégustation de harissa et produits du Cap Bon à Nabeul** — Hammamet, 35 DT, Gastronomie, public : famille, couple, solo

Proposées par le moteur (complet, sans MMR ou recherche seule) mais **non annotées** :

- n° 78 **Bateau pirate à Yasmine Hammamet** — Hammamet, 55 DT, Mer, public : famille, couple, solo, groupe, enfants
- n° 82 **Balade à cheval entre plage et orangeraies** — Hammamet, 55 DT, Aventure, public : famille, couple, solo
- n° 105 **Thalasso et hammam à Yasmine Hammamet** — Hammamet, 145 DT, Bien-être, public : couple, solo

Décision : 

## R6-14 (fr) — Couple à Tozeur, désert et aventure, montgolfière et quad

Demande : Tozeur · 3 j · 1500 TND · couple · 2 adulte(s) · envies : desert, aventure · activités : montgolfière, quad

Justification : activités demandées et grands classiques du désert de Tozeur

Annotées pertinentes :

- n° 7 **Montgolfière sur les oasis de Tozeur** — Tozeur, 210 DT, Désert, public : famille, couple, solo
- n° 89 **Oasis de montagne en 4x4 : Chebika, Tamerza et Mides** — Tozeur, 120 DT, Désert, public : famille, couple, solo, groupe
- n° 90 **Lever du soleil sur le Chott el-Jérid** — Tozeur, 70 DT, Désert, public : famille, couple, solo
- n° 91 **Décors de Star Wars et rocher d'Ong Jemel** — Tozeur, 80 DT, Désert, public : famille, couple, solo
- n° 92 **Balade à dromadaire au coucher du soleil à Tozeur** — Tozeur, 45 DT, Désert, public : famille, couple, solo
- n° 93 **Quad dans les dunes autour de Tozeur** — Tozeur, 100 DT, Aventure, public : couple, solo
- n° 94 **Randonnée dans les gorges de Mides** — Tozeur, 60 DT, Aventure, public : famille, couple, solo

Proposées par le moteur (complet, sans MMR ou recherche seule) mais **non annotées** :

- n° 88 **Calèche dans la palmeraie de Tozeur** — Tozeur, 30 DT, Désert, public : famille, couple, solo
- n° 86 **Musée Dar Cherait** — Tozeur, 20 DT, Culture, public : famille, couple, solo
- n° 113 **Zoo du Paradis, le zoo du désert de Tozeur** — Tozeur, 12 DT, Famille & loisirs, public : famille, enfants

Décision : 

## R6-15 (darija) — Famille 2+2 à Tozeur, désert et nature, dromadaire (darija)

Demande : Tozeur · 3 j · 900 TND · famille · 2 adulte(s) + 2 enfant(s) · envies : desert, nature · activités : jmel

Justification : dromadaire demandé, parcs et zoo pour enfants, calèche, palmeraie ; la randonnée des gorges de Mides est trop sportive avec des enfants

Annotées pertinentes :

- n° 88 **Calèche dans la palmeraie de Tozeur** — Tozeur, 30 DT, Désert, public : famille, couple, solo
- n° 89 **Oasis de montagne en 4x4 : Chebika, Tamerza et Mides** — Tozeur, 120 DT, Désert, public : famille, couple, solo, groupe
- n° 92 **Balade à dromadaire au coucher du soleil à Tozeur** — Tozeur, 45 DT, Désert, public : famille, couple, solo
- n° 95 **Dégustation de dattes Deglet Nour dans une palmeraie** — Tozeur, 30 DT, Gastronomie, public : famille, couple, solo
- n° 111 **Chak Wak, le parc de la préhistoire et des civilisations** — Tozeur, 25 DT, Famille & loisirs, public : famille, enfants
- n° 112 **Eden Palm : le palmier dattier raconté en famille** — Tozeur, 20 DT, Famille & loisirs, public : famille, enfants
- n° 113 **Zoo du Paradis, le zoo du désert de Tozeur** — Tozeur, 12 DT, Famille & loisirs, public : famille, enfants

Proposées par le moteur (complet, sans MMR ou recherche seule) mais **non annotées** :

- n° 86 **Musée Dar Cherait** — Tozeur, 20 DT, Culture, public : famille, couple, solo
- n° 90 **Lever du soleil sur le Chott el-Jérid** — Tozeur, 70 DT, Désert, public : famille, couple, solo
- n° 7 **Montgolfière sur les oasis de Tozeur** — Tozeur, 210 DT, Désert, public : famille, couple, solo

Décision : 

## R6-16 (fr) — Solo très petit budget à Tozeur, culture

Demande : Tozeur · 2 j · 250 TND · solo · 1 adulte(s) · envies : culture

Justification : visites culturelles bon marché (quartier Ouled El Hadef, Dar Cherait, Nefta)

Annotées pertinentes :

- n° 85 **Quartier Ouled El Hadef et ses façades de briques** — Tozeur, 25 DT, Culture, public : famille, couple, solo
- n° 86 **Musée Dar Cherait** — Tozeur, 20 DT, Culture, public : famille, couple, solo
- n° 87 **Nefta : la Corbeille et les zaouïas** — Tozeur, 45 DT, Culture, public : famille, couple, solo

Proposées par le moteur (complet, sans MMR ou recherche seule) mais **non annotées** :

- n° 112 **Eden Palm : le palmier dattier raconté en famille** — Tozeur, 20 DT, Famille & loisirs, public : famille, enfants
- n° 91 **Décors de Star Wars et rocher d'Ong Jemel** — Tozeur, 80 DT, Désert, public : famille, couple, solo
- n° 106 **Soins aux dattes et hammam dans un spa de l'oasis** — Tozeur, 90 DT, Bien-être, public : couple, solo, groupe

Décision : 

## R6-17 (en) — Groupe de 8 amis à Djerba, budget en euros, désert et culture, Star Wars (anglais)

Demande : Djerba · 3 j · 3000 EUR · amis · 8 adulte(s) · envies : desert, culture · activités : Star Wars

Justification : Star Wars demandé, excursions désert au départ de Djerba, visites culturelles pour un groupe

Annotées pertinentes :

- n° 11 **Synagogue de la Ghriba et village d'Erriadh** — Djerba, 35 DT, Culture, public : famille, couple, solo
- n° 15 **Visite guidée de Houmt Souk : souks, fondouks et Borj El Kebir** — Djerba, 30 DT, Culture, public : famille, couple, solo
- n° 17 **Circuit des mosquées ibadites : Fadhloun et El May** — Djerba, 45 DT, Culture, public : famille, couple, solo, groupe
- n° 20 **Sur les traces de Star Wars à Ajim** — Djerba, 50 DT, Culture, public : famille, couple, solo, groupe
- n° 36 **Excursion de 2 jours à Ksar Ghilane** — Djerba, 320 DT, Désert, public : famille, couple, solo, groupe
- n° 37 **Journée à Matmata et aux ksour de Tataouine** — Djerba, 150 DT, Désert, public : famille, couple, solo, groupe

Proposées par le moteur (complet, sans MMR ou recherche seule) mais **non annotées** :

- n° 33 **Balade à cheval sur la plage d'Aghir** — Djerba, 55 DT, Aventure, public : famille, couple, solo
- n° 24 **Bateau pirate vers l'île aux Flamants (Ras Rmel)** — Djerba, 60 DT, Mer, public : famille, couple, solo, groupe, enfants
- n° 98 **Demi-journée thalasso à Djerba : parcours marin, hammam et enveloppement** — Djerba, 150 DT, Bien-être, public : couple, solo, groupe
- n° 18 **Musée Lalla Hadria et parc Djerba Explore** — Djerba, 35 DT, Culture, public : famille, couple, solo, enfants
- n° 14 **Musée du patrimoine de Guellala** — Djerba, 20 DT, Culture, public : famille, couple, solo

Décision : 

## R6-18 (fr) — Couple à Djerba sous la pluie (météo simulée), plage et culture

Demande : Djerba · 3 j · 1200 TND · couple · 2 adulte(s) · envies : plage, culture · météo simulée : {"jours_pluie": 3, "nb_jours": 3, "temp_max": 17.0}

Justification : 3 jours de pluie à 17 °C : visites et ateliers en intérieur plutôt que la plage

Annotées pertinentes :

- n° 13 **Atelier de poterie à Guellala** — Djerba, 40 DT, Culture, public : famille, couple, solo
- n° 14 **Musée du patrimoine de Guellala** — Djerba, 20 DT, Culture, public : famille, couple, solo
- n° 16 **Musée du patrimoine traditionnel de Djerba** — Djerba, 15 DT, Culture, public : famille, couple, solo
- n° 18 **Musée Lalla Hadria et parc Djerba Explore** — Djerba, 35 DT, Culture, public : famille, couple, solo, enfants
- n° 39 **Dégustation d'huile d'olive et huilerie souterraine** — Djerba, 35 DT, Gastronomie, public : famille, couple, solo
- n° 41 **Atelier pain tabouna et brik dans un menzel** — Djerba, 50 DT, Gastronomie, public : famille, couple, solo
- n° 99 **Hammam traditionnel et gommage au kassa à Houmt Souk** — Djerba, 40 DT, Bien-être, public : couple, solo

Proposées par le moteur (complet, sans MMR ou recherche seule) mais **non annotées** :

- n° 31 **Stand-up paddle à la plage de la Seguia** — Djerba, 40 DT, Mer, public : famille, couple, solo
- n° 23 **Randonnée douce à Mahboubine et El May** — Djerba, 30 DT, Aventure, public : famille, couple, solo
- n° 98 **Demi-journée thalasso à Djerba : parcours marin, hammam et enveloppement** — Djerba, 150 DT, Bien-être, public : couple, solo, groupe
- n° 19 **Marché hebdomadaire de Midoun** — Djerba, 20 DT, Culture, public : famille, couple, solo
- n° 8 **Croisière au couchant à Djerba** — Djerba, 85 DT, Mer, public : famille, couple, solo
- n° 12 **Parcours street art Djerbahood à Erriadh** — Djerba, 25 DT, Culture, public : famille, couple, solo, enfants
- n° 17 **Circuit des mosquées ibadites : Fadhloun et El May** — Djerba, 45 DT, Culture, public : famille, couple, solo, groupe

Décision : 

## R6-19 (fr) — Famille 2+2 à Tunis sous la pluie (météo simulée), culture

Demande : Tunis · 3 j · 900 TND · famille · 2 adulte(s) + 2 enfant(s) · envies : culture · météo simulée : {"jours_pluie": 2, "nb_jours": 3, "temp_max": 16.0}

Justification : musées et lieux couverts, dont la cité des sciences pour les enfants

Annotées pertinentes :

- n° 43 **Musée national du Bardo : mosaïques romaines** — Tunis, 45 DT, Culture, public : famille, couple, solo
- n° 44 **Médina de Tunis : Zitouna et Dar Ben Abdallah** — Tunis, 35 DT, Culture, public : famille, couple, solo
- n° 47 **Colline de Byrsa et musée national de Carthage** — Tunis, 35 DT, Culture, public : famille, couple, solo
- n° 48 **Dar Ennejma Ezzahra, palais du baron d'Erlanger** — Tunis, 25 DT, Culture, public : famille, couple, solo
- n° 109 **Cité des sciences de Tunis et séance au planétarium** — Tunis, 20 DT, Famille & loisirs, public : famille, enfants

Proposées par le moteur (complet, sans MMR ou recherche seule) mais **non annotées** :

- n° 56 **Bambalouni et thé aux pignons à Sidi Bou Saïd** — Tunis, 20 DT, Gastronomie, public : famille, couple, solo
- n° 108 **Parc du Belvédère et zoo de Tunis en famille** — Tunis, 15 DT, Famille & loisirs, public : famille, enfants
- n° 49 **Atelier de calligraphie arabe dans la médina** — Tunis, 60 DT, Culture, public : famille, couple, solo
- n° 50 **Souk des Chaouachia : la chéchia tunisienne** — Tunis, 25 DT, Culture, public : famille, couple, solo
- n° 58 **Excursion d'une journée à Dougga** — Tunis, 170 DT, Culture, public : famille, couple, solo, groupe

Décision : 

## R6-20 (fr) — Couple à Djerba qui veut profiter du coucher du soleil, détente et plage

Demande : Djerba · 3 j · 1500 TND · couple · 2 adulte(s) · envies : detente, plage · contraintes : {"horaires": "coucher du soleil"}

Justification : croisière au couchant, dromadaire et dîner le soir, massage en duo, thalasso

Annotées pertinentes :

- n° 8 **Croisière au couchant à Djerba** — Djerba, 85 DT, Mer, public : famille, couple, solo
- n° 32 **Balade à dromadaire sur la plage de Sidi Mahrez** — Djerba, 40 DT, Aventure, public : famille, couple, solo, enfants
- n° 42 **Dîner traditionnel djerbien dans un menzel** — Djerba, 70 DT, Gastronomie, public : famille, couple, solo
- n° 98 **Demi-journée thalasso à Djerba : parcours marin, hammam et enveloppement** — Djerba, 150 DT, Bien-être, public : couple, solo, groupe
- n° 100 **Massage en duo à l'huile d'argan à Aghir** — Djerba, 120 DT, Bien-être, public : couple

Proposées par le moteur (complet, sans MMR ou recherche seule) mais **non annotées** :

- n° 99 **Hammam traditionnel et gommage au kassa à Houmt Souk** — Djerba, 40 DT, Bien-être, public : couple, solo
- n° 31 **Stand-up paddle à la plage de la Seguia** — Djerba, 40 DT, Mer, public : famille, couple, solo
- n° 114 **Parcours de golf au Djerba Golf Club** — Djerba, 210 DT, Golf, public : couple, solo
- n° 41 **Atelier pain tabouna et brik dans un menzel** — Djerba, 50 DT, Gastronomie, public : famille, couple, solo
- n° 30 **Kayak de mer le long de la côte d'Aghir** — Djerba, 50 DT, Mer, public : famille, couple, solo, enfants
- n° 27 **Jet-ski à la plage de Sidi Mahrez** — Djerba, 80 DT, Mer, public : famille, couple, solo

Décision : 

## R6-21 (en) — Solo à Hammamet, plongée et sports nautiques (anglais)

Demande : Hammamet · 3 j · 900 TND · solo · 1 adulte(s) · envies : nautique · activités : scuba diving

Justification : plongée demandée et sorties en mer

Annotées pertinentes :

- n° 78 **Bateau pirate à Yasmine Hammamet** — Hammamet, 55 DT, Mer, public : famille, couple, solo, groupe, enfants
- n° 79 **Parachute ascensionnel à Yasmine Hammamet** — Hammamet, 70 DT, Mer, public : famille, couple, solo
- n° 80 **Baptême de plongée à Hammamet** — Hammamet, 140 DT, Mer, public : famille, couple, solo, enfants

Proposées par le moteur (complet, sans MMR ou recherche seule) mais **non annotées** :

- n° 73 **Médina et Kasbah de Hammamet** — Hammamet, 25 DT, Culture, public : famille, couple, solo
- n° 84 **Dégustation de harissa et produits du Cap Bon à Nabeul** — Hammamet, 35 DT, Gastronomie, public : famille, couple, solo
- n° 82 **Balade à cheval entre plage et orangeraies** — Hammamet, 55 DT, Aventure, public : famille, couple, solo
- n° 74 **Dar Sebastian et le Centre culturel international** — Hammamet, 20 DT, Culture, public : famille, couple, solo
- n° 76 **Marché du vendredi et poterie de Nabeul** — Hammamet, 40 DT, Culture, public : famille, couple, solo, groupe

Décision : 

## R6-22 (fr) — Couple à Sidi Bou Saïd, culture (offres rattachées à Tunis)

Demande : Sidi Bou Saïd · 2 j · 800 TND · couple · 2 adulte(s) · envies : culture

Justification : Sidi Bou Saïd et Carthage voisine : palais d'Erlanger, sites puniques et romains, vélo jusqu'à Sidi Bou Saïd, bambalouni

Annotées pertinentes :

- n° 2 **Sidi Bou Saïd & Carthage** — Tunis, 45 DT, Culture, public : famille, couple, solo, groupe
- n° 45 **Carthage punique : tophet de Salammbô et ports puniques** — Tunis, 40 DT, Culture, public : famille, couple, solo
- n° 46 **Amphithéâtre et villas romaines de Carthage** — Tunis, 40 DT, Culture, public : famille, couple, solo
- n° 47 **Colline de Byrsa et musée national de Carthage** — Tunis, 35 DT, Culture, public : famille, couple, solo
- n° 48 **Dar Ennejma Ezzahra, palais du baron d'Erlanger** — Tunis, 25 DT, Culture, public : famille, couple, solo
- n° 53 **Carthage à vélo, des thermes d'Antonin à Sidi Bou Saïd** — Tunis, 55 DT, Aventure, public : famille, couple, solo
- n° 56 **Bambalouni et thé aux pignons à Sidi Bou Saïd** — Tunis, 20 DT, Gastronomie, public : famille, couple, solo

Proposées par le moteur (complet, sans MMR ou recherche seule) mais **non annotées** :

- n° 101 **Hammam et rituel de soins dans la médina de Tunis** — Tunis, 55 DT, Bien-être, public : couple, solo
- n° 50 **Souk des Chaouachia : la chéchia tunisienne** — Tunis, 25 DT, Culture, public : famille, couple, solo
- n° 58 **Excursion d'une journée à Dougga** — Tunis, 170 DT, Culture, public : famille, couple, solo, groupe
- n° 49 **Atelier de calligraphie arabe dans la médina** — Tunis, 60 DT, Culture, public : famille, couple, solo

Décision : 
