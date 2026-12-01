# Relecture — jeu de VALIDATION de la recommandation (`reco_validation.jsonl`, sous-tâche MMR)

> Générée le 01/12/2026 depuis `services/ai/data/eval/reco_validation.jsonl` et l'index `documents_index` (titres, prix, catégories et tag `public` lus en base). 10 profils écrits et **annotés par Claude, à l'aveugle**, **relus par ali le 01/12/2026** (8 ok, 1 retrait, 1 ajout) : le moteur n'a jamais été lancé sur ces profils. Ce jeu sert uniquement à choisir λ parmi {0,7 ; 0,9 ; sans MMR}, **avant** le passage final sur `reco_cas.jsonl`.

## Comment relire

Même règle que pour le jeu officiel : « un agent local compétent proposerait-il cette activité à ce voyageur ? » (bonne ville, envie ou activité demandée, groupe compatible, prix raisonnable pour le budget, météo si elle est simulée). Annotation d'après le titre, la ville, le prix et la catégorie ; les tags IA ne sont pas validés (0/117).

Contrairement à `relecture_reco.md`, il n'y a **pas** de liste « proposées par le moteur » (le jeu doit rester à l'aveugle). À la place, la fiche liste **toutes les autres activités de la destination** : cochez celles qui auraient dû être annotées.

Points connus à trancher : V6-04 (le golf compte-t-il pour « détente » ?), V6-09 (la médina sous la pluie, limite), V6-01 (Monastir n'a qu'une sortie plage).

Noter la décision : `ok`, `retirer n°…`, `ajouter n°…` ou `reformuler`.

## V6-01 (fr) — Famille 2+2 à Monastir, plage et culture

Demande : Monastir · 4 j · 1400 TND · famille · 2 adulte(s) + 2 enfant(s) · envies : plage, culture

Justification : sortie en mer aux îles Kuriat, ribat et médina, mausolée, balade à vélo ; Monastir n'a qu'une sortie plage dans le catalogue

Annotées pertinentes :

- n° 63 **Ribat de Monastir et médina** — Monastir, 25 DT, Culture, public (tag non validé) : famille, couple, solo
- n° 64 **Mausolée Habib Bourguiba** — Monastir, 15 DT, Culture, public (tag non validé) : famille, couple, solo
- n° 68 **Sortie en mer aux îles Kuriat** — Monastir, 90 DT, Mer, public (tag non validé) : famille, couple, solo
- n° 70 **De Skanes à la médina de Monastir à vélo** — Monastir, 40 DT, Aventure, public (tag non validé) : famille, couple, solo

Autres activités de Monastir (non annotées) :

- n° 10 **claude** — Monastir, 200 DT, Aventure, public (tag non validé) : famille, couple, solo
- n° 72 **Dégustation d'huile d'olive du Sahel** — Monastir, 35 DT, Gastronomie, public (tag non validé) : famille, couple, solo
- n° 97 **Chien a verdure ** — Monastir, 480 DT, Culture, public (tag non validé) : famille, couple, solo
- n° 104 **Demi-journée de thalassothérapie à Skanes** — Monastir, 130 DT, Bien-être, public (tag non validé) : couple, solo, groupe
- n° 116 **Parcours au Flamingo Golf de Monastir** — Monastir, 190 DT, Golf, public (tag non validé) : couple, solo

Décision (ali, 01/12/2026) : **ok** — appliquée au jeu.

## V6-02 (fr) — Quatre amis à Tunis, gastronomie et shopping

Demande : Tunis · 3 j · 1500 TND · amis · 4 adulte(s) · envies : gastronomie, shopping

Justification : food tour, cours de cuisine, marché central, bambalouni, souks et médina

Annotées pertinentes :

- n° 5 **Food tour de la médina de Tunis** — Tunis, 60 DT, Gastronomie, public (tag non validé) : famille, couple, solo, groupe
- n° 44 **Médina de Tunis : Zitouna et Dar Ben Abdallah** — Tunis, 35 DT, Culture, public (tag non validé) : famille, couple, solo
- n° 50 **Souk des Chaouachia : la chéchia tunisienne** — Tunis, 25 DT, Culture, public (tag non validé) : famille, couple, solo
- n° 55 **Cours de cuisine tunisienne : couscous et brik** — Tunis, 95 DT, Gastronomie, public (tag non validé) : famille, couple, solo, groupe
- n° 56 **Bambalouni et thé aux pignons à Sidi Bou Saïd** — Tunis, 20 DT, Gastronomie, public (tag non validé) : famille, couple, solo
- n° 57 **Visite gourmande du marché central de Tunis** — Tunis, 45 DT, Gastronomie, public (tag non validé) : famille, couple, solo

Autres activités de Tunis (non annotées) :

- n° 2 **Sidi Bou Saïd & Carthage** — Tunis, 45 DT, Culture, public (tag non validé) : famille, couple, solo, groupe
- n° 43 **Musée national du Bardo : mosaïques romaines** — Tunis, 45 DT, Culture, public (tag non validé) : famille, couple, solo
- n° 45 **Carthage punique : tophet de Salammbô et ports puniques** — Tunis, 40 DT, Culture, public (tag non validé) : famille, couple, solo
- n° 46 **Amphithéâtre et villas romaines de Carthage** — Tunis, 40 DT, Culture, public (tag non validé) : famille, couple, solo
- n° 47 **Colline de Byrsa et musée national de Carthage** — Tunis, 35 DT, Culture, public (tag non validé) : famille, couple, solo
- n° 48 **Dar Ennejma Ezzahra, palais du baron d'Erlanger** — Tunis, 25 DT, Culture, public (tag non validé) : famille, couple, solo
- n° 49 **Atelier de calligraphie arabe dans la médina** — Tunis, 60 DT, Culture, public (tag non validé) : famille, couple, solo
- n° 51 **Sortie en voilier dans le golfe de Tunis** — Tunis, 110 DT, Mer, public (tag non validé) : famille, couple, solo
- n° 52 **Stand-up paddle à la plage de La Marsa** — Tunis, 45 DT, Mer, public (tag non validé) : famille, couple, solo
- n° 53 **Carthage à vélo, des thermes d'Antonin à Sidi Bou Saïd** — Tunis, 55 DT, Aventure, public (tag non validé) : famille, couple, solo
- n° 54 **Randonnée au parc national de Boukornine** — Tunis, 40 DT, Aventure, public (tag non validé) : famille, couple, solo
- n° 58 **Excursion d'une journée à Dougga** — Tunis, 170 DT, Culture, public (tag non validé) : famille, couple, solo, groupe
- n° 101 **Hammam et rituel de soins dans la médina de Tunis** — Tunis, 55 DT, Bien-être, public (tag non validé) : couple, solo
- n° 102 **Yoga au lever du soleil face au golfe de Tunis** — Tunis, 35 DT, Bien-être, public (tag non validé) : famille, couple, solo
- n° 108 **Parc du Belvédère et zoo de Tunis en famille** — Tunis, 15 DT, Famille & loisirs, public (tag non validé) : famille, enfants
- n° 109 **Cité des sciences de Tunis et séance au planétarium** — Tunis, 20 DT, Famille & loisirs, public (tag non validé) : famille, enfants

Décision (ali, 01/12/2026) : **ok** — appliquée au jeu.

## V6-03 (darija) — Solo petit budget à Djerba, culture et souk (darija)

Demande : Djerba · 3 j · 300 TND · solo · 1 adulte(s) · envies : culture · activités : souk

Justification : visites culturelles à 15-35 DT, Houmt Souk et marché de Midoun pour le souk demandé

Annotées pertinentes :

- n° 11 **Synagogue de la Ghriba et village d'Erriadh** — Djerba, 35 DT, Culture, public (tag non validé) : famille, couple, solo
- n° 12 **Parcours street art Djerbahood à Erriadh** — Djerba, 25 DT, Culture, public (tag non validé) : famille, couple, solo, enfants
- n° 14 **Musée du patrimoine de Guellala** — Djerba, 20 DT, Culture, public (tag non validé) : famille, couple, solo
- n° 15 **Visite guidée de Houmt Souk : souks, fondouks et Borj El Kebir** — Djerba, 30 DT, Culture, public (tag non validé) : famille, couple, solo
- n° 16 **Musée du patrimoine traditionnel de Djerba** — Djerba, 15 DT, Culture, public (tag non validé) : famille, couple, solo
- n° 19 **Marché hebdomadaire de Midoun** — Djerba, 20 DT, Culture, public (tag non validé) : famille, couple, solo

Autres activités de Djerba (non annotées) :

- n° 8 **Croisière au couchant à Djerba** — Djerba, 85 DT, Mer, public (tag non validé) : famille, couple, solo
- n° 13 **Atelier de poterie à Guellala** — Djerba, 40 DT, Culture, public (tag non validé) : famille, couple, solo
- n° 17 **Circuit des mosquées ibadites : Fadhloun et El May** — Djerba, 45 DT, Culture, public (tag non validé) : famille, couple, solo, groupe
- n° 18 **Musée Lalla Hadria et parc Djerba Explore** — Djerba, 35 DT, Culture, public (tag non validé) : famille, couple, solo, enfants
- n° 20 **Sur les traces de Star Wars à Ajim** — Djerba, 50 DT, Culture, public (tag non validé) : famille, couple, solo, groupe
- n° 21 **Site antique de Meninx et chaussée d'El Kantara** — Djerba, 40 DT, Culture, public (tag non validé) : famille, couple, solo
- n° 22 **Tour de Djerba à vélo : menzels et huileries souterraines** — Djerba, 55 DT, Aventure, public (tag non validé) : famille, couple, solo
- n° 23 **Randonnée douce à Mahboubine et El May** — Djerba, 30 DT, Aventure, public (tag non validé) : famille, couple, solo
- n° 24 **Bateau pirate vers l'île aux Flamants (Ras Rmel)** — Djerba, 60 DT, Mer, public (tag non validé) : famille, couple, solo, groupe, enfants
- n° 25 **Initiation au kitesurf sur la lagune de Bin El Ouedian** — Djerba, 180 DT, Mer, public (tag non validé) : famille, couple, solo
- n° 26 **Baptême de plongée au large de la zone touristique** — Djerba, 140 DT, Mer, public (tag non validé) : famille, couple, solo, enfants
- n° 27 **Jet-ski à la plage de Sidi Mahrez** — Djerba, 80 DT, Mer, public (tag non validé) : famille, couple, solo
- n° 28 **Parachute ascensionnel à la plage de Sidi Mahrez** — Djerba, 70 DT, Mer, public (tag non validé) : famille, couple, solo
- n° 29 **Pêche traditionnelle à la charfia avec les pêcheurs d'Ajim** — Djerba, 65 DT, Mer, public (tag non validé) : famille, couple, solo
- n° 30 **Kayak de mer le long de la côte d'Aghir** — Djerba, 50 DT, Mer, public (tag non validé) : famille, couple, solo, enfants
- n° 31 **Stand-up paddle à la plage de la Seguia** — Djerba, 40 DT, Mer, public (tag non validé) : famille, couple, solo
- n° 32 **Balade à dromadaire sur la plage de Sidi Mahrez** — Djerba, 40 DT, Aventure, public (tag non validé) : famille, couple, solo, enfants
- n° 33 **Balade à cheval sur la plage d'Aghir** — Djerba, 55 DT, Aventure, public (tag non validé) : famille, couple, solo
- n° 34 **Quad dans l'arrière-pays de Midoun** — Djerba, 90 DT, Aventure, public (tag non validé) : couple, solo
- n° 35 **Observation des oiseaux à la lagune de Bin El Ouedian** — Djerba, 35 DT, Aventure, public (tag non validé) : famille, couple, solo
- n° 36 **Excursion de 2 jours à Ksar Ghilane** — Djerba, 320 DT, Désert, public (tag non validé) : famille, couple, solo, groupe
- n° 37 **Journée à Matmata et aux ksour de Tataouine** — Djerba, 150 DT, Désert, public (tag non validé) : famille, couple, solo, groupe
- n° 38 **Cours de cuisine djerbienne chez l'habitant** — Djerba, 90 DT, Gastronomie, public (tag non validé) : famille, couple, solo, groupe
- n° 39 **Dégustation d'huile d'olive et huilerie souterraine** — Djerba, 35 DT, Gastronomie, public (tag non validé) : famille, couple, solo
- n° 40 **Criée aux poissons et dégustation au port de Houmt Souk** — Djerba, 45 DT, Gastronomie, public (tag non validé) : famille, couple, solo
- n° 41 **Atelier pain tabouna et brik dans un menzel** — Djerba, 50 DT, Gastronomie, public (tag non validé) : famille, couple, solo
- n° 42 **Dîner traditionnel djerbien dans un menzel** — Djerba, 70 DT, Gastronomie, public (tag non validé) : famille, couple, solo
- n° 98 **Demi-journée thalasso à Djerba : parcours marin, hammam et enveloppement** — Djerba, 150 DT, Bien-être, public (tag non validé) : couple, solo, groupe
- n° 99 **Hammam traditionnel et gommage au kassa à Houmt Souk** — Djerba, 40 DT, Bien-être, public (tag non validé) : couple, solo
- n° 100 **Massage en duo à l'huile d'argan à Aghir** — Djerba, 120 DT, Bien-être, public (tag non validé) : couple
- n° 114 **Parcours de golf au Djerba Golf Club** — Djerba, 210 DT, Golf, public (tag non validé) : couple, solo

Décision (ali, 01/12/2026) : **ok** — appliquée au jeu.

## V6-04 (en) — Couple à Hammamet, détente (anglais)

Demande : Hammamet · 3 j · 1500 TND · couple · 2 adulte(s) · envies : detente

Justification : thalasso et hammam, jardins de Dar Sebastian, balade à cheval entre plage et orangeraies, golf (discutable pour « détente », à trancher)

Annotées pertinentes :

- n° 74 **Dar Sebastian et le Centre culturel international** — Hammamet, 20 DT, Culture, public (tag non validé) : famille, couple, solo
- n° 82 **Balade à cheval entre plage et orangeraies** — Hammamet, 55 DT, Aventure, public (tag non validé) : famille, couple, solo
- n° 105 **Thalasso et hammam à Yasmine Hammamet** — Hammamet, 145 DT, Bien-être, public (tag non validé) : couple, solo
- n° 115 **Green-fee au golf Citrus de Hammamet** — Hammamet, 200 DT, Golf, public (tag non validé) : couple, solo

Autres activités de Hammamet (non annotées) :

- n° 73 **Médina et Kasbah de Hammamet** — Hammamet, 25 DT, Culture, public (tag non validé) : famille, couple, solo
- n° 75 **Site archéologique de Pupput** — Hammamet, 15 DT, Culture, public (tag non validé) : famille, couple, solo
- n° 76 **Marché du vendredi et poterie de Nabeul** — Hammamet, 40 DT, Culture, public (tag non validé) : famille, couple, solo, groupe
- n° 77 **Excursion à Kerkouane et au fort de Kélibia** — Hammamet, 120 DT, Culture, public (tag non validé) : famille, couple, solo, groupe
- n° 78 **Bateau pirate à Yasmine Hammamet** — Hammamet, 55 DT, Mer, public (tag non validé) : famille, couple, solo, groupe, enfants
- n° 79 **Parachute ascensionnel à Yasmine Hammamet** — Hammamet, 70 DT, Mer, public (tag non validé) : famille, couple, solo
- n° 80 **Baptême de plongée à Hammamet** — Hammamet, 140 DT, Mer, public (tag non validé) : famille, couple, solo, enfants
- n° 81 **Journée au parc Carthage Land** — Hammamet, 45 DT, Aventure, public (tag non validé) : famille, couple, solo, groupe, enfants
- n° 83 **Cours de cuisine du Cap Bon : couscous au poisson et harissa** — Hammamet, 90 DT, Gastronomie, public (tag non validé) : famille, couple, solo, groupe
- n° 84 **Dégustation de harissa et produits du Cap Bon à Nabeul** — Hammamet, 35 DT, Gastronomie, public (tag non validé) : famille, couple, solo
- n° 110 **Friguia Park : animaux d'Afrique en famille** — Hammamet, 45 DT, Famille & loisirs, public (tag non validé) : famille, groupe, enfants

Décision (ali, 01/12/2026) : **retirer n° 115 (le golf n'est pas de la « détente » au sens du README)** — appliquée au jeu.

## V6-05 (fr) — Solo à Sousse, aventure et activités nautiques

Demande : Sousse · 3 j · 800 TND · solo · 1 adulte(s) · envies : aventure, nautique

Justification : plongée, jet-ski, sortie en mer, balade à cheval à Chott Meriem

Annotées pertinentes :

- n° 65 **Bateau pirate au départ de Port El Kantaoui** — Sousse, 55 DT, Mer, public (tag non validé) : famille, couple, solo, groupe, enfants
- n° 66 **Baptême de plongée à Port El Kantaoui** — Sousse, 140 DT, Mer, public (tag non validé) : famille, couple, solo, enfants
- n° 67 **Jet-ski à Port El Kantaoui** — Sousse, 80 DT, Mer, public (tag non validé) : famille, couple, solo
- n° 69 **Balade à cheval à Chott Meriem** — Sousse, 55 DT, Aventure, public (tag non validé) : famille, couple, solo

Autres activités de Sousse (non annotées) :

- n° 59 **Médina de Sousse : Grande Mosquée et Ribat** — Sousse, 30 DT, Culture, public (tag non validé) : famille, couple, solo
- n° 60 **Musée archéologique de Sousse** — Sousse, 25 DT, Culture, public (tag non validé) : famille, couple, solo
- n° 61 **Catacombes de Sousse** — Sousse, 20 DT, Culture, public (tag non validé) : famille, couple, solo
- n° 62 **Excursion à l'amphithéâtre d'El Jem** — Sousse, 110 DT, Culture, public (tag non validé) : famille, couple, solo, groupe
- n° 71 **Cours de cuisine du Sahel tunisien** — Sousse, 85 DT, Gastronomie, public (tag non validé) : famille, couple, solo, groupe
- n° 103 **Thalasso à Port El Kantaoui : bassin d'eau de mer et soins** — Sousse, 140 DT, Bien-être, public (tag non validé) : couple, solo
- n° 107 **Sortie au Hannibal Park de Port El Kantaoui** — Sousse, 30 DT, Famille & loisirs, public (tag non validé) : famille, enfants
- n° 117 **Green-fee au golf d'El Kantaoui** — Sousse, 200 DT, Golf, public (tag non validé) : couple, solo
- n° 118 **Initiation au golf à El Kantaoui** — Sousse, 80 DT, Golf, public (tag non validé) : famille, couple, solo, enfants

Décision (ali, 01/12/2026) : **ok** — appliquée au jeu.

## V6-06 (fr) — Famille 2+2 à Tozeur, culture et histoire

Demande : Tozeur · 3 j · 1200 TND · famille · 2 adulte(s) + 2 enfant(s) · envies : culture, histoire

Justification : quartier Ouled El Hadef, musée Dar Cherait, Nefta, parc de la préhistoire et Eden Palm conçus pour les enfants

Annotées pertinentes :

- n° 85 **Quartier Ouled El Hadef et ses façades de briques** — Tozeur, 25 DT, Culture, public (tag non validé) : famille, couple, solo
- n° 86 **Musée Dar Cherait** — Tozeur, 20 DT, Culture, public (tag non validé) : famille, couple, solo
- n° 87 **Nefta : la Corbeille et les zaouïas** — Tozeur, 45 DT, Culture, public (tag non validé) : famille, couple, solo
- n° 111 **Chak Wak, le parc de la préhistoire et des civilisations** — Tozeur, 25 DT, Famille & loisirs, public (tag non validé) : famille, enfants
- n° 112 **Eden Palm : le palmier dattier raconté en famille** — Tozeur, 20 DT, Famille & loisirs, public (tag non validé) : famille, enfants

Autres activités de Tozeur (non annotées) :

- n° 7 **Montgolfière sur les oasis de Tozeur** — Tozeur, 210 DT, Désert, public (tag non validé) : famille, couple, solo
- n° 88 **Calèche dans la palmeraie de Tozeur** — Tozeur, 30 DT, Désert, public (tag non validé) : famille, couple, solo
- n° 89 **Oasis de montagne en 4x4 : Chebika, Tamerza et Mides** — Tozeur, 120 DT, Désert, public (tag non validé) : famille, couple, solo, groupe
- n° 90 **Lever du soleil sur le Chott el-Jérid** — Tozeur, 70 DT, Désert, public (tag non validé) : famille, couple, solo
- n° 91 **Décors de Star Wars et rocher d'Ong Jemel** — Tozeur, 80 DT, Désert, public (tag non validé) : famille, couple, solo
- n° 92 **Balade à dromadaire au coucher du soleil à Tozeur** — Tozeur, 45 DT, Désert, public (tag non validé) : famille, couple, solo
- n° 93 **Quad dans les dunes autour de Tozeur** — Tozeur, 100 DT, Aventure, public (tag non validé) : couple, solo
- n° 94 **Randonnée dans les gorges de Mides** — Tozeur, 60 DT, Aventure, public (tag non validé) : famille, couple, solo
- n° 95 **Dégustation de dattes Deglet Nour dans une palmeraie** — Tozeur, 30 DT, Gastronomie, public (tag non validé) : famille, couple, solo
- n° 96 **Atelier khobz mella, le pain cuit dans le sable** — Tozeur, 45 DT, Gastronomie, public (tag non validé) : famille, couple, solo
- n° 106 **Soins aux dattes et hammam dans un spa de l'oasis** — Tozeur, 90 DT, Bien-être, public (tag non validé) : couple, solo, groupe
- n° 113 **Zoo du Paradis, le zoo du désert de Tozeur** — Tozeur, 12 DT, Famille & loisirs, public (tag non validé) : famille, enfants

Décision (ali, 01/12/2026) : **ok** — appliquée au jeu.

## V6-07 (darija) — Groupe de 6 amis à Djerba, aventure et désert, quad (darija)

Demande : Djerba · 3 j · 2400 TND · groupe · 6 adulte(s) · envies : aventure, desert · activités : quad

Justification : quad demandé, excursions désert au départ de Djerba (Ksar Ghilane, Matmata), dromadaire, cheval, tour à vélo

Annotées pertinentes :

- n° 22 **Tour de Djerba à vélo : menzels et huileries souterraines** — Djerba, 55 DT, Aventure, public (tag non validé) : famille, couple, solo
- n° 32 **Balade à dromadaire sur la plage de Sidi Mahrez** — Djerba, 40 DT, Aventure, public (tag non validé) : famille, couple, solo, enfants
- n° 33 **Balade à cheval sur la plage d'Aghir** — Djerba, 55 DT, Aventure, public (tag non validé) : famille, couple, solo
- n° 34 **Quad dans l'arrière-pays de Midoun** — Djerba, 90 DT, Aventure, public (tag non validé) : couple, solo
- n° 36 **Excursion de 2 jours à Ksar Ghilane** — Djerba, 320 DT, Désert, public (tag non validé) : famille, couple, solo, groupe
- n° 37 **Journée à Matmata et aux ksour de Tataouine** — Djerba, 150 DT, Désert, public (tag non validé) : famille, couple, solo, groupe

Autres activités de Djerba (non annotées) :

- n° 8 **Croisière au couchant à Djerba** — Djerba, 85 DT, Mer, public (tag non validé) : famille, couple, solo
- n° 11 **Synagogue de la Ghriba et village d'Erriadh** — Djerba, 35 DT, Culture, public (tag non validé) : famille, couple, solo
- n° 12 **Parcours street art Djerbahood à Erriadh** — Djerba, 25 DT, Culture, public (tag non validé) : famille, couple, solo, enfants
- n° 13 **Atelier de poterie à Guellala** — Djerba, 40 DT, Culture, public (tag non validé) : famille, couple, solo
- n° 14 **Musée du patrimoine de Guellala** — Djerba, 20 DT, Culture, public (tag non validé) : famille, couple, solo
- n° 15 **Visite guidée de Houmt Souk : souks, fondouks et Borj El Kebir** — Djerba, 30 DT, Culture, public (tag non validé) : famille, couple, solo
- n° 16 **Musée du patrimoine traditionnel de Djerba** — Djerba, 15 DT, Culture, public (tag non validé) : famille, couple, solo
- n° 17 **Circuit des mosquées ibadites : Fadhloun et El May** — Djerba, 45 DT, Culture, public (tag non validé) : famille, couple, solo, groupe
- n° 18 **Musée Lalla Hadria et parc Djerba Explore** — Djerba, 35 DT, Culture, public (tag non validé) : famille, couple, solo, enfants
- n° 19 **Marché hebdomadaire de Midoun** — Djerba, 20 DT, Culture, public (tag non validé) : famille, couple, solo
- n° 20 **Sur les traces de Star Wars à Ajim** — Djerba, 50 DT, Culture, public (tag non validé) : famille, couple, solo, groupe
- n° 21 **Site antique de Meninx et chaussée d'El Kantara** — Djerba, 40 DT, Culture, public (tag non validé) : famille, couple, solo
- n° 23 **Randonnée douce à Mahboubine et El May** — Djerba, 30 DT, Aventure, public (tag non validé) : famille, couple, solo
- n° 24 **Bateau pirate vers l'île aux Flamants (Ras Rmel)** — Djerba, 60 DT, Mer, public (tag non validé) : famille, couple, solo, groupe, enfants
- n° 25 **Initiation au kitesurf sur la lagune de Bin El Ouedian** — Djerba, 180 DT, Mer, public (tag non validé) : famille, couple, solo
- n° 26 **Baptême de plongée au large de la zone touristique** — Djerba, 140 DT, Mer, public (tag non validé) : famille, couple, solo, enfants
- n° 27 **Jet-ski à la plage de Sidi Mahrez** — Djerba, 80 DT, Mer, public (tag non validé) : famille, couple, solo
- n° 28 **Parachute ascensionnel à la plage de Sidi Mahrez** — Djerba, 70 DT, Mer, public (tag non validé) : famille, couple, solo
- n° 29 **Pêche traditionnelle à la charfia avec les pêcheurs d'Ajim** — Djerba, 65 DT, Mer, public (tag non validé) : famille, couple, solo
- n° 30 **Kayak de mer le long de la côte d'Aghir** — Djerba, 50 DT, Mer, public (tag non validé) : famille, couple, solo, enfants
- n° 31 **Stand-up paddle à la plage de la Seguia** — Djerba, 40 DT, Mer, public (tag non validé) : famille, couple, solo
- n° 35 **Observation des oiseaux à la lagune de Bin El Ouedian** — Djerba, 35 DT, Aventure, public (tag non validé) : famille, couple, solo
- n° 38 **Cours de cuisine djerbienne chez l'habitant** — Djerba, 90 DT, Gastronomie, public (tag non validé) : famille, couple, solo, groupe
- n° 39 **Dégustation d'huile d'olive et huilerie souterraine** — Djerba, 35 DT, Gastronomie, public (tag non validé) : famille, couple, solo
- n° 40 **Criée aux poissons et dégustation au port de Houmt Souk** — Djerba, 45 DT, Gastronomie, public (tag non validé) : famille, couple, solo
- n° 41 **Atelier pain tabouna et brik dans un menzel** — Djerba, 50 DT, Gastronomie, public (tag non validé) : famille, couple, solo
- n° 42 **Dîner traditionnel djerbien dans un menzel** — Djerba, 70 DT, Gastronomie, public (tag non validé) : famille, couple, solo
- n° 98 **Demi-journée thalasso à Djerba : parcours marin, hammam et enveloppement** — Djerba, 150 DT, Bien-être, public (tag non validé) : couple, solo, groupe
- n° 99 **Hammam traditionnel et gommage au kassa à Houmt Souk** — Djerba, 40 DT, Bien-être, public (tag non validé) : couple, solo
- n° 100 **Massage en duo à l'huile d'argan à Aghir** — Djerba, 120 DT, Bien-être, public (tag non validé) : couple
- n° 114 **Parcours de golf au Djerba Golf Club** — Djerba, 210 DT, Golf, public (tag non validé) : couple, solo

Décision (ali, 01/12/2026) : **ok** — appliquée au jeu.

## V6-08 (ar) — Solo à Tunis, culture et détente, musée (arabe)

Demande : Tunis · 2 j · 600 TND · solo · 1 adulte(s) · envies : culture, detente · activités : متحف

Justification : musées demandés (Bardo, Byrsa), médina, palais d'Erlanger, Sidi Bou Saïd et Carthage, hammam de la médina pour la détente

Annotées pertinentes :

- n° 2 **Sidi Bou Saïd & Carthage** — Tunis, 45 DT, Culture, public (tag non validé) : famille, couple, solo, groupe
- n° 43 **Musée national du Bardo : mosaïques romaines** — Tunis, 45 DT, Culture, public (tag non validé) : famille, couple, solo
- n° 44 **Médina de Tunis : Zitouna et Dar Ben Abdallah** — Tunis, 35 DT, Culture, public (tag non validé) : famille, couple, solo
- n° 47 **Colline de Byrsa et musée national de Carthage** — Tunis, 35 DT, Culture, public (tag non validé) : famille, couple, solo
- n° 48 **Dar Ennejma Ezzahra, palais du baron d'Erlanger** — Tunis, 25 DT, Culture, public (tag non validé) : famille, couple, solo
- n° 101 **Hammam et rituel de soins dans la médina de Tunis** — Tunis, 55 DT, Bien-être, public (tag non validé) : couple, solo

Autres activités de Tunis (non annotées) :

- n° 5 **Food tour de la médina de Tunis** — Tunis, 60 DT, Gastronomie, public (tag non validé) : famille, couple, solo, groupe
- n° 45 **Carthage punique : tophet de Salammbô et ports puniques** — Tunis, 40 DT, Culture, public (tag non validé) : famille, couple, solo
- n° 46 **Amphithéâtre et villas romaines de Carthage** — Tunis, 40 DT, Culture, public (tag non validé) : famille, couple, solo
- n° 49 **Atelier de calligraphie arabe dans la médina** — Tunis, 60 DT, Culture, public (tag non validé) : famille, couple, solo
- n° 50 **Souk des Chaouachia : la chéchia tunisienne** — Tunis, 25 DT, Culture, public (tag non validé) : famille, couple, solo
- n° 51 **Sortie en voilier dans le golfe de Tunis** — Tunis, 110 DT, Mer, public (tag non validé) : famille, couple, solo
- n° 52 **Stand-up paddle à la plage de La Marsa** — Tunis, 45 DT, Mer, public (tag non validé) : famille, couple, solo
- n° 53 **Carthage à vélo, des thermes d'Antonin à Sidi Bou Saïd** — Tunis, 55 DT, Aventure, public (tag non validé) : famille, couple, solo
- n° 54 **Randonnée au parc national de Boukornine** — Tunis, 40 DT, Aventure, public (tag non validé) : famille, couple, solo
- n° 55 **Cours de cuisine tunisienne : couscous et brik** — Tunis, 95 DT, Gastronomie, public (tag non validé) : famille, couple, solo, groupe
- n° 56 **Bambalouni et thé aux pignons à Sidi Bou Saïd** — Tunis, 20 DT, Gastronomie, public (tag non validé) : famille, couple, solo
- n° 57 **Visite gourmande du marché central de Tunis** — Tunis, 45 DT, Gastronomie, public (tag non validé) : famille, couple, solo
- n° 58 **Excursion d'une journée à Dougga** — Tunis, 170 DT, Culture, public (tag non validé) : famille, couple, solo, groupe
- n° 102 **Yoga au lever du soleil face au golfe de Tunis** — Tunis, 35 DT, Bien-être, public (tag non validé) : famille, couple, solo
- n° 108 **Parc du Belvédère et zoo de Tunis en famille** — Tunis, 15 DT, Famille & loisirs, public (tag non validé) : famille, enfants
- n° 109 **Cité des sciences de Tunis et séance au planétarium** — Tunis, 20 DT, Famille & loisirs, public (tag non validé) : famille, enfants

Décision (ali, 01/12/2026) : **ok** — appliquée au jeu.

## V6-09 (fr) — Famille 2+1 à Sousse sous la pluie (météo simulée), culture et plage

Demande : Sousse · 3 j · 1000 TND · famille · 2 adulte(s) + 1 enfant(s) · envies : culture, plage · météo simulée : {"jours_pluie": 3, "nb_jours": 3, "temp_max": 16.0}

Justification : 3 jours de pluie à 16 °C : musée archéologique, catacombes, cours de cuisine en intérieur ; médina (souks en partie couverts, limite)

Annotées pertinentes :

- n° 59 **Médina de Sousse : Grande Mosquée et Ribat** — Sousse, 30 DT, Culture, public (tag non validé) : famille, couple, solo
- n° 60 **Musée archéologique de Sousse** — Sousse, 25 DT, Culture, public (tag non validé) : famille, couple, solo
- n° 61 **Catacombes de Sousse** — Sousse, 20 DT, Culture, public (tag non validé) : famille, couple, solo
- n° 71 **Cours de cuisine du Sahel tunisien** — Sousse, 85 DT, Gastronomie, public (tag non validé) : famille, couple, solo, groupe

Autres activités de Sousse (non annotées) :

- n° 62 **Excursion à l'amphithéâtre d'El Jem** — Sousse, 110 DT, Culture, public (tag non validé) : famille, couple, solo, groupe
- n° 65 **Bateau pirate au départ de Port El Kantaoui** — Sousse, 55 DT, Mer, public (tag non validé) : famille, couple, solo, groupe, enfants
- n° 66 **Baptême de plongée à Port El Kantaoui** — Sousse, 140 DT, Mer, public (tag non validé) : famille, couple, solo, enfants
- n° 67 **Jet-ski à Port El Kantaoui** — Sousse, 80 DT, Mer, public (tag non validé) : famille, couple, solo
- n° 69 **Balade à cheval à Chott Meriem** — Sousse, 55 DT, Aventure, public (tag non validé) : famille, couple, solo
- n° 103 **Thalasso à Port El Kantaoui : bassin d'eau de mer et soins** — Sousse, 140 DT, Bien-être, public (tag non validé) : couple, solo
- n° 107 **Sortie au Hannibal Park de Port El Kantaoui** — Sousse, 30 DT, Famille & loisirs, public (tag non validé) : famille, enfants
- n° 117 **Green-fee au golf d'El Kantaoui** — Sousse, 200 DT, Golf, public (tag non validé) : couple, solo
- n° 118 **Initiation au golf à El Kantaoui** — Sousse, 80 DT, Golf, public (tag non validé) : famille, couple, solo, enfants

Décision (ali, 01/12/2026) : **ok (médina gardée, souks en partie couverts)** — appliquée au jeu.

## V6-10 (en) — Quatre amis à Hammamet, budget en euros, nautique et aventure, parachute ascensionnel (anglais)

Demande : Hammamet · 3 j · 600 EUR · amis · 4 adulte(s) · envies : nautique, aventure · activités : parasailing

Justification : parachute ascensionnel demandé, plongée, bateau pirate, parc Carthage Land

Annotées pertinentes :

- n° 78 **Bateau pirate à Yasmine Hammamet** — Hammamet, 55 DT, Mer, public (tag non validé) : famille, couple, solo, groupe, enfants
- n° 79 **Parachute ascensionnel à Yasmine Hammamet** — Hammamet, 70 DT, Mer, public (tag non validé) : famille, couple, solo
- n° 80 **Baptême de plongée à Hammamet** — Hammamet, 140 DT, Mer, public (tag non validé) : famille, couple, solo, enfants
- n° 81 **Journée au parc Carthage Land** — Hammamet, 45 DT, Aventure, public (tag non validé) : famille, couple, solo, groupe, enfants

Autres activités de Hammamet (non annotées) :

- n° 73 **Médina et Kasbah de Hammamet** — Hammamet, 25 DT, Culture, public (tag non validé) : famille, couple, solo
- n° 74 **Dar Sebastian et le Centre culturel international** — Hammamet, 20 DT, Culture, public (tag non validé) : famille, couple, solo
- n° 75 **Site archéologique de Pupput** — Hammamet, 15 DT, Culture, public (tag non validé) : famille, couple, solo
- n° 76 **Marché du vendredi et poterie de Nabeul** — Hammamet, 40 DT, Culture, public (tag non validé) : famille, couple, solo, groupe
- n° 77 **Excursion à Kerkouane et au fort de Kélibia** — Hammamet, 120 DT, Culture, public (tag non validé) : famille, couple, solo, groupe
- n° 82 **Balade à cheval entre plage et orangeraies** — Hammamet, 55 DT, Aventure, public (tag non validé) : famille, couple, solo
- n° 83 **Cours de cuisine du Cap Bon : couscous au poisson et harissa** — Hammamet, 90 DT, Gastronomie, public (tag non validé) : famille, couple, solo, groupe
- n° 84 **Dégustation de harissa et produits du Cap Bon à Nabeul** — Hammamet, 35 DT, Gastronomie, public (tag non validé) : famille, couple, solo
- n° 105 **Thalasso et hammam à Yasmine Hammamet** — Hammamet, 145 DT, Bien-être, public (tag non validé) : couple, solo
- n° 110 **Friguia Park : animaux d'Afrique en famille** — Hammamet, 45 DT, Famille & loisirs, public (tag non validé) : famille, groupe, enfants
- n° 115 **Green-fee au golf Citrus de Hammamet** — Hammamet, 200 DT, Golf, public (tag non validé) : couple, solo

Décision (ali, 01/12/2026) : **ajouter n° 82 (balade à cheval : « Aventure », demandée par le profil)** — appliquée au jeu.

## Traductions des demandes en arabe et en darija

| Profil | Champ | Valeur | Sens |
|---|---|---|---|
| V6-03 | activité | souk | souk (darija et français) |
| V6-07 | activité | quad | quad (darija et français) |
| V6-08 | activité | متحف | musée |
