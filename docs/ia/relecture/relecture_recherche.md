# Relecture — requêtes de recherche R-071 à R-100 (hébergements et POI)

> Générée le 28/11/2026 depuis `services/ai/data/eval/recherche_requetes.jsonl` et l'index `documents_index` (titres, villes et types lus en base). Requêtes écrites et annotées par Claude à l'étape 5 ([rapport](../rapports/etape-05-module2-recherche-semantique.md)), **à relire**.

## Comment relire

Pour chaque requête, se demander :
1. **Les documents listés sont-ils vraiment pertinents ?** (un voyageur qui tape cette requête serait-il satisfait ?)
2. **En manque-t-il ?** Un autre hébergement ou lieu du catalogue répondrait-il aussi à la requête ? S'il manque, il sera compté comme une erreur des moteurs alors qu'il est bon.
3. **La requête est-elle naturelle** dans sa langue (surtout l'arabe et la darija) ?

Noter la décision dans la dernière colonne : `ok`, `retirer <doc>`, `ajouter <doc>` ou `reformuler`. Un même lieu présent deux fois dans OpenStreetMap (deux noms, deux identifiants) compte pour deux documents pertinents : c'est voulu.

## Hébergements (R-071 à R-085)

| Id | Langue | Requête | Documents annotés pertinents (titre — ville) | Décision |
|---|---|---|---|---|
| R-071 | fr | hôtel avec club enfants et chambres familiales à Djerba | **Hôtel Les Dunes de Midoun** — Djerba (Djerba, zone touristique de Midoun (Sidi Mahrez)) · hôtel, 320 DT/nuit, piscine, plage privée, club enfants, chambres familiales, demi-pension, wifi | |
| R-072 | fr | maison d'hôtes traditionnelle avec patio dans la médina de Tunis | **Dar Nour El Medina** — Tunis (Tunis, Médina) · maison d'hôtes, 230 DT/nuit, patio, terrasse, petit-déjeuner, wifi | |
| R-073 | fr | hôtel calme réservé aux adultes avec spa et thalasso | **Hôtel Lagune d'Aghir** — Djerba (Djerba, zone touristique d'Aghir) · hôtel, 520 DT/nuit, spa, thalasso, piscine, plage privée, adultes uniquement, wifi | |
| R-074 | fr | appartement avec cuisine équipée près de la plage pour 5 personnes | **Appartement Plage de La Marsa** — Tunis (Tunis, La Marsa) · appartement, 210 DT/nuit, cuisine équipée, balcon, climatisation, wifi, plage à 200 m | |
| R-075 | fr | dormir dans la palmeraie de Tozeur | **Gîte de la Palmeraie** — Tozeur (Tozeur, palmeraie) · maison d'hôtes, 140 DT/nuit, jardin, petit-déjeuner, vélos<br>**Hôtel Oasis des Dunes** — Tozeur (Tozeur, zone touristique) · hôtel, 360 DT/nuit, piscine, palmeraie, hammam, restaurant, chambres familiales, wifi | |
| R-076 | en | cheap studio in Houmt Souk | **Studio du Souk** — Djerba (Djerba, Houmt Souk) · appartement, 95 DT/nuit, climatisation, kitchenette, wifi | |
| R-077 | en | family hotel with kids club in Port El Kantaoui | **Hôtel Marina Kantaoui** — Sousse (Sousse, Port El Kantaoui) · hôtel, 290 DT/nuit, piscine, club enfants, plage, chambres familiales, demi-pension, wifi | |
| R-078 | en | guesthouse with a sea view terrace in Sidi Bou Said | **Dar Bleu de Sidi Bou Saïd** — Tunis (Tunis, Sidi Bou Saïd) · maison d'hôtes, 380 DT/nuit, terrasse vue mer, patio, petit-déjeuner, wifi | |
| R-079 | en | apartment in the marina of Monastir | **Résidence Marina Monastir** — Monastir (Monastir, marina) · appartement, 150 DT/nuit, cuisine équipée, balcon, climatisation, wifi | |
| R-080 | ar | فندق عائلي بمسبح في الحمامات | **Hôtel Jardins de Yasmine** — Hammamet (Hammamet, Yasmine Hammamet) · hôtel, 280 DT/nuit, piscine, club enfants, thalasso, plage, chambres familiales, wifi | |
| R-081 | ar | دار ضيافة في مدينة سوسة العتيقة | **Dar Médina Sousse** — Sousse (Sousse, Médina) · maison d'hôtes, 160 DT/nuit, patio, terrasse, petit-déjeuner, wifi | |
| R-082 | ar | شقة في مرسى ياسمين الحمامات | **Résidence Port Yasmine** — Hammamet (Hammamet, marina de Yasmine) · appartement, 190 DT/nuit, cuisine équipée, balcon vue marina, parking, climatisation | |
| R-083 | darija | n7eb nbet f dar 9dima fil 9asba mte3 l7mamet | **Dar Kasbah** — Hammamet (Hammamet, Médina) · maison d'hôtes, 220 DT/nuit, terrasse vue mer, patio, petit-déjeuner | |
| R-084 | darija | nlawej 3la hotel 5 nojoum b plage privée fi Gammarth | **Hôtel Gammarth Horizon** — Tunis (Tunis, Gammarth) · hôtel, 560 DT/nuit, spa, piscine, plage privée, restaurant gastronomique, wifi | |
| R-085 | fr | campement dans le désert près de Nefta avec piscine | **Campement de la Corbeille** — Tozeur (Tozeur, Nefta) · maison d'hôtes, 170 DT/nuit, jardin, piscine, petit-déjeuner, dîner | |

## Points d'intérêt (R-086 à R-100)

| Id | Langue | Requête | Documents annotés pertinents (titre — ville) | Décision |
|---|---|---|---|---|
| R-086 | fr | musée des mosaïques romaines du Bardo | **Musée national du Bardo** / المتحف الوطني بباردو — Tunis · musée · OSM `relation/2401476` | |
| R-087 | fr | les bassins des Aghlabides à Kairouan | **Aghlabiden Bassins** / فسقيات الأغالبة — Kairouan · monument · OSM `way/94481650`<br>**Les Bassins des Aglabides** / فسقيات الأغالبة — Kairouan · monument · OSM `node/2105741557` | |
| R-088 | fr | visiter le ribat de Monastir | **Le Ribat** / رباط المنستير — Monastir · monument · OSM `way/29152256`<br>**Ribat Assaida** — Monastir · monument · OSM `node/2935199283`<br>**Ribat Sidi Dhouib** — Monastir · monument · OSM `way/666774260` | |
| R-089 | fr | musée archéologique de Sousse | **Musée archéologique de Sousse** / المتحف الأثري بسوسة — Sousse · musée · OSM `node/2094066071`<br>**Sousse Archaeological Museum** — Sousse · musée · OSM `way/95206060` | |
| R-090 | fr | souk des chéchias dans la médina de Tunis | **Souq des Chechias** — Tunis · souk · OSM `way/95130046` | |
| R-091 | en | airport in Djerba | **Aéroport international de Djerba-Zarzis** / مطار جربة جرجيس — Djerba · aéroport · OSM `way/183797360` | |
| R-092 | en | zoo in Tozeur | **Zoo du Sahara** / حديقة حيوانات الصحراء — Tozeur · parc · OSM `node/6413656385`<br>**Zoo El Tijani** — Tozeur · parc · OSM `way/748948527` | |
| R-093 | en | Roman baths of Antoninus in Carthage | **Thermes d'Antonin** / الحمامات أنطونيس العامة — Sidi Bou Saïd · monument · OSM `way/26335647`<br>**Thermes d'Antonin de Carthage** / حمامات أنطونيس — Sidi Bou Saïd · monument · OSM `way/131384753` | |
| R-094 | en | Belvedere park in Tunis | **Parc du Belvédère** / منتزه البلفيدير — Tunis · parc · OSM `way/48720329` | |
| R-095 | ar | متحف القبة في سوسة | **Musée el Kobba des arts et costumes traditionels** / متحف القبة — Sousse · musée · OSM `node/5090298621`<br>**Museum El-Kobba** — Sousse · musée · OSM `relation/18159494` | |
| R-096 | ar | شاطئ القراعية بالمنستير | **Plage el Karraiya** / شاطئ القراعية — Monastir · plage · OSM `way/251483533` | |
| R-097 | ar | سوق الصاغة في تونس | **Souk des Orfèvres** / سوق الصاغة — Tunis · souk · OSM `node/5669487637` | |
| R-098 | darija | win nal9a café des nattes fi sidi bou said | **Café des Nattes** — Sidi Bou Saïd · café · OSM `way/153090103` | |
| R-099 | darija | nheb nzour dar chebbi f tozeur | **Maison de Abou El Kacem Chebbi** — Tozeur · musée · OSM `node/13732184601` | |
| R-100 | fr | plage de Ras Rmel, l'île aux flamants à Djerba | **Plage El Hachen (Ras Rmel)** — Djerba · plage · OSM `node/10059918621`<br>**Flamingo Island** — Djerba · plage · OSM `node/10057192013` | |

## Traductions des requêtes en arabe et en darija (aide à la relecture)

| Id | Requête | Sens visé |
|---|---|---|
| R-080 | فندق عائلي بمسبح في الحمامات | hôtel familial avec piscine à Hammamet |
| R-081 | دار ضيافة في مدينة سوسة العتيقة | maison d'hôtes dans la médina de Sousse |
| R-082 | شقة في مرسى ياسمين الحمامات | appartement à la marina de Yasmine Hammamet |
| R-083 | n7eb nbet f dar 9dima fil 9asba mte3 l7mamet | je veux dormir dans une maison ancienne dans la kasbah de Hammamet |
| R-084 | nlawej 3la hotel 5 nojoum b plage privée fi Gammarth | je cherche un hôtel 5 étoiles avec plage privée à Gammarth |
| R-095 | متحف القبة في سوسة | musée El Kobba à Sousse |
| R-096 | شاطئ القراعية بالمنستير | plage El Karraiya à Monastir |
| R-097 | سوق الصاغة في تونس | souk des orfèvres à Tunis |
| R-098 | win nal9a café des nattes fi sidi bou said | où trouver le café des Nattes à Sidi Bou Saïd |
| R-099 | nheb nzour dar chebbi f tozeur | je veux visiter la maison de Chebbi à Tozeur |
