# Collecte des offres — Lot 4 : scraping autorisé

> Date : 2026-12-02 · Branche : collecte/lot-1-socle (le lot 4 dépend directement du lot 1) ·
> Service : catalog · Plan : [plan-collecte-offres.md](../plan-collecte-offres.md) §2 · Responsable : Ons

## 1. Objectif

Lire les offres publiées sur le site d'une agence **qui l'a autorisé par écrit**, en respectant les règles
du plan (§2) : preuve d'autorisation, `robots.txt`, robot identifié, lenteur, arrêt sur refus, pages
publiques seulement, aucune donnée personnelle. Critère de « fini » : connecteur « poli », vérification de
`robots.txt`, extracteurs par site, **tests sur pages enregistrées, sans accès réseau**.

## 2. Réalisé

| Fichier | Créé / modifié | Rôle (une ligne) |
|---|---|---|
| `services/catalog/app/collecte/scraping.py` | créé | `ConnecteurScraping` (canal « scraping ») : règles de politesse, extraction par sélecteurs CSS, détection d'une page modifiée |
| `services/catalog/app/main.py` | modifié | `enregistrer_connecteur(ConnecteurScraping())` au démarrage |
| `services/catalog/app/config.py` | modifié | `COLLECTE_USER_AGENT` (robot identifié), délais déjà prévus au lot 1 |
| `services/catalog/requirements.txt`, `requirements-dev.txt` | modifiés | `beautifulsoup4==4.15.0` (version déjà présente dans le `.venv`) |
| `services/catalog/tests/pages/*.html` | créés | 3 pages enregistrées fictives : liste page 1, page 2, site refondu |
| `services/catalog/tests/test_collecte_scraping.py` | créé | 40 tests, transport httpx simulé, aucune attente réelle |
| `services/catalog/app/collecte/sources/*.json` | créés | 6 sources réelles : Traveltodo, Promohotel (hôtels), Carthage Land Hammamet et Tunis, parc Djerba Explore, AMVPPC (musées et monuments) |
| `services/catalog/scripts/valider_offres.py` | créé | Valide les offres en attente d'une source (même fonction que le bouton admin) |
| `services/catalog/app/collecte/pipeline.py` | modifié | `nom_hebergement` : le même hôtel sous deux noms (« HOTEL MARHABA CLUB » / « Marhaba Club ») est reconnu comme doublon |
| `services/catalog/scripts/sources_scraping.py` | créé | Enregistre les sources `sources/*.json` (mêmes règles que la route admin) et `--lancer` collecte |
| `services/catalog/tests/pages/traveltodo_carte.html` | créé | Extrait réduit de la structure des cartes Traveltodo pour tester la configuration |

## 3. Choix techniques

- **Extracteur décrit dans la configuration de la source** (sélecteur d'une offre + un sélecteur par
  champ, types `prix` / `entier` / `url`…) · alternative : une classe Python par site · écartée : ajouter
  une agence demanderait un déploiement ; ici l'admin la décrit en JSON (sans secret) et le code reste
  unique et testé. Un extracteur sur mesure reste possible (le registre est par canal).
- **BeautifulSoup + `html.parser`** · alternatives : `lxml` (binaire de plus), Scrapy (framework entier,
  planificateur concurrent du nôtre), navigateur sans tête (lourd pour le poste) · écartées : les pages
  visées sont du HTML statique ; `html.parser` est dans la bibliothèque standard.
- **`urllib.robotparser`** (bibliothèque standard), relu **à chaque passage** · règles : 404 → tout
  permis (norme), 401/403 → arrêt, erreur serveur ou injoignable → on s'abstient (on ne devine pas). Un
  `Crawl-delay` plus long que nos 5 s l'emporte.
- **Arrêt immédiat sur 403 / 429**, aucune nouvelle tentative · **redirections non suivies** (une
  redirection vers un autre site serait une page non autorisée) · **même site uniquement**, y compris pour
  la pagination, et `pages_max` borné à 50.
- **Données personnelles** : seuls les champs déclarés sont extraits, et une configuration qui nomme un
  champ personnel (e-mail, téléphone, client, auteur, CIN, passeport…) est refusée. Le test vérifie que
  l'e-mail, le téléphone et l'auteur d'avis présents sur la page enregistrée n'apparaissent dans aucune offre.
- **Page modifiée** : zéro élément trouvé, ou aucun lisible, ou réponse qui n'est plus du HTML → erreur
  `PageModifiee` affichée dans l'historique · alternative : publier ce qui reste · écartée : une refonte du
  site ne doit pas vider le catalogue en silence. Un élément isolé illisible (ex. « prix sur demande ») est
  écarté et journalisé, jamais complété par une valeur inventée.
- **Client HTTP et attente injectables** : les tests vérifient l'ordre des requêtes, l'User-Agent et les
  délais demandés, en 2,8 s et sans réseau.
- **Options d'extraction ajoutées pour un vrai site** : `regex` (identifiant dans l'URL), `si` (prix promo
  seulement s'il existe un prix barré), liste de repli (prix barré sinon prix affiché), `compter` (étoiles),
  `modele` (description composée des champs extraits, sans rien inventer).
- **Choix des sites (02/12/2026, à la demande de l'équipe : autorisations portées plus tard par l'établissement)** :
  Traveltodo retenu (`robots.txt` ouvert, conditions muettes, prix dans le HTML) ; Tunisie Promo écarté
  (424 hôtels mais prix chargés par le moteur de réservation, absents de la page) ; compagnies aériennes
  écartées techniquement : les pages « offres » de Tunisair ont un prix vide (`data-price=""`, rempli en
  JavaScript), Nouvelair et Tunisair Express n'affichent aucun tarif ; leurs prix ne sortent que du moteur
  de réservation (API privée), et un « à partir de » par route n'est pas un vol (numéro, horaire) → lot 2
  (Duffel). Les sites qui interdisent l'extraction (Active Travel, pages de prix de Discover Cars) restent exclus.
- **Deuxième vague (02/12/2026, « le maximum de sites tunisiens »)** : relevé automatique poli de 45 sites
  (agences, chaînes d'hôtels, maisons d'hôtes, loueurs, parcs, compagnies) : `robots.txt` + 1 page d'accueil
  chacun. Retenus : **Promohotel** (148 hôtels, dates de promotion → `valide_jusqu_au`, la ville vient d'une
  liste JSON de la page via l'option `correspondance`), **Carthage Land** (billetterie officielle, prix
  barré / prévente) et **Djerba Explore** (tarifs publics). Écartés : sites protégés par un anti-robot
  (Tunisie Booking : défi Cloudflare ; Sixt : « Access Blocked ») — on ne contourne jamais une protection ;
  prix seulement dans des commentaires HTML périmés (Tunisair Express) ou dans des avis de visiteurs
  (données personnelles) ; voyages à l'étranger (Liberta) hors périmètre ; prix chargés en JavaScript
  (Tunisie Promo, pages villes de Promohotel et Traveltodo, compagnies aériennes) ; ~25 domaines injoignables.
- **Robustesse ajoutée après les vraies collectes** : une page secondaire en échec (302, 404) est ignorée et
  journalisée au lieu de faire échouer la source ; délai de 5 s **par site** et partagé entre deux sources du
  même site (les deux billetteries Carthage Land) ; packs « famille 4 tickets » exclus (le prix d'une
  activité est par personne).
- **Durées indicatives** des parcs (3 h, 4 h) : le site ne les donne pas ; la description dit « estimation Voyara ».
- **Troisième vague (03/12/2026)** : 28 sites de plus (patrimoine, golf, parcs aquatiques, loisirs, désert,
  loueurs). Retenu : **le site officiel de l'AMVPPC** (agence du patrimoine) — 29 musées et monuments avec
  lieu, horaires et droits d'entrée résident / non-résident. Pour le lire : suivi des liens d'une liste vers
  les fiches (`liens`), champ lu dans toute la page (`dans_la_page`) ou dans l'adresse (`depuis_url`).
  Ville tirée du titre, sinon de l'adresse, sinon de la « situation » (parfois une région). Les tarifs du
  site officiel sont antérieurs à la grille du 1er avril 2026 (Bardo 13 DT affiché, 30 DT annoncé par la
  presse) : la description le signale. Écartés : golf Citrus (prix en euros, pas de taux de change
  inventé), Camp Mars (tarifs en PDF), Chak Wak (403), parcs aquatiques et camps du désert (aucun prix
  dans les pages).
- **Photos non reprises** : ce sont des œuvres de l'agence ; une ligne de configuration les activera après accord.
- **Preuve d'autorisation honnête** : le champ indique « EN ATTENTE — demande portée par l'établissement »
  avec la date de relecture du `robots.txt` et des conditions, jamais un faux accord.
- Les offres extraites passent par **le même pipeline** que les autres canaux : avec une source en
  confiance « manuelle » (conseillée pour le scraping), tout arrive dans la file d'attente de l'admin.

## 4. Vérification

```powershell
cd services\catalog; ..\..\.venv\Scripts\python -m pytest tests\test_collecte_scraping.py
```
```
39 passed (fichier de tests du scraping)
```
Première collecte réelle (Traveltodo, 02/12/2026) :
```powershell
cd services\catalog; ..\..\.venv\Scripts\python scripts\sources_scraping.py --lancer
```
```
= source mise à jour : Traveltodo — hôtels en promotion (scraping) (n° 135)
  statut ok · lues 77 · en attente 77 · créées 0 · mises à jour 0 · rejetées 0 · doublons 0
  requêtes : 5 → https://www.traveltodo.com/robots.txt, https://www.traveltodo.com/, https://www.traveltodo.com/promos/promos-mois/, https://www.traveltodo.com/promos/ventes-flash/, https://www.traveltodo.com/sejours-en-tunisie/hotels-tunisie/hotels-recommandes/
  durée : 22.8 s
  file d'attente de la source : 77 offre(s) à valider par l'admin
```
Le premier essai a échoué (`UnicodeEncodeError` : l'User-Agent par défaut contenait « autorisée » et un
en-tête HTTP n'accepte que l'ASCII) : corrigé, et un test le garde. Publication d'une offre réelle dans
une transaction annulée : `The Russelior Hotel & Spa`, hôtel 5 étoiles, Hammamet, `prix_nuit` 209,
`prix_promo` 147, `source_url` vers la fiche Traveltodo.
```powershell
cd services\catalog; ..\..\.venv\Scripts\python -m pytest
cd gateway; ..\.venv\Scripts\python -m pytest
```
```
177 passed, 25 warnings in 17.14s
4 passed in 6.68s
```
Troisième vague (03/12/2026) :
```
AMVPPC : statut ok · lues 29 · en attente 29 · rejetées 0 · 342 s (53 requêtes)
AMVPPC — musées et monuments de Tunisie (scraping) : 29 publiée(s), 0 mise(s) à jour, 0 rejetée(s)
hébergements : 226 — collectés 199
activités : 153 — collectées 38
```
Le premier passage AMVPPC n'avait gardé que 5 fiches (liens sans `/fr/` dans la liste, titre en `h3`, ville
« Centre ») : corrigé puis rejoué. Réindexation du moteur IA (`services/ai/scripts/indexer.py --sources
activite,hebergement`, incrémentale) : 350 documents encodés en 197 s après les hôtels, puis 29 encodés et
350 inchangés en 29,5 s après le patrimoine ; `documents_index` : 153 activités, 226 hébergements.
Collecte réelle des 5 sources (02/12/2026, `scripts\sources_scraping.py --lancer`) puis validation
(`scripts\valider_offres.py --toutes-scraping`) :
```
Carthage Land Hammamet : statut ok · lues 5 · en attente 5 · rejetées 0 · doublons 0 · 12.3 s
Carthage Land Tunis    : statut ok · lues 3 · en attente 3 · rejetées 0 · doublons 0 · 5.6 s
Parc Djerba Explore    : statut ok · lues 1 · en attente 1 · rejetées 0 · doublons 0 · 7.0 s
Promohotel             : statut ok · lues 148 · mises à jour 122 · rejetées 0 · doublons 26 · 26.1 s
Traveltodo             : statut ok · lues 77 · mises à jour 77 · rejetées 0 · doublons 0 · 23.1 s
hébergements : 226 — dont collectés 199
activités : 124 — dont collectées 9
```
Un test d'expiration comptait toutes les offres de la base (et donc les vraies promos Promohotel) : il
vérifie désormais ses propres lignes.
`ruff check` sur `app/collecte` et les deux fichiers de tests : « All checks passed! ».

## 5. Métriques

- 33 tests : 7 lectures de prix (« 1 250,500 DT », « 1.250,500 DT », « 189 TND », espaces insécables…),
  extraction d'une page enregistrée (2 offres valides, 1 écartée, liens rendus absolus, aucune donnée
  personnelle), parcours poli complet (robots.txt → page 1 → page 2, 2 attentes de 5 s, User-Agent unique,
  lien vers un autre site non suivi, offre vue deux fois gardée une fois), sans autorisation (0 requête),
  `robots.txt` interdisant le site ou notre robot, `Crawl-delay` de 12 s, robots absent / refusé (401, 403),
  arrêt sur 403 et 429 (pas de page 2), redirection non suivie, page refondue, réponse JSON, `pages_max`,
  7 configurations refusées, pages d'un autre site refusées, puis dans le pipeline sur la base réelle :
  3 offres en file d'attente, et une collecte bloquée (429) journalisée en erreur sans rien publier.
- Jeu de données des tests : 3 pages HTML fictives (agence-exemple.test) + un extrait réduit de la structure Traveltodo.
- Collecte réelle : 4 pages Traveltodo → 126 cartes (55 + 37 + 7 + 27), **77 hôtels distincts** dans 10 villes,
  0 rejet, 5 requêtes en 22,8 s.
- Promohotel : 274 cartes → **148 hôtels** dans 16 villes, dont 26 reconnus comme doublons de Traveltodo →
  **122 nouveaux** ; 0 rejet.
- Activités : **9 billets** (Carthage Land Hammamet 5, Tunis 3, Djerba Explore 1), prix normal et prévente.
- Patrimoine (AMVPPC) : **29 musées et monuments** (Bardo, Carthage, El Jem, Kairouan, Sousse, Monastir, Mahdia,
  Djerba, Douz, Kef…), tarifs non-résident 5 à 13 DT.
- Catalogue après validation : **199 hébergements collectés** (226 au total, 27 avant), **38 activités collectées**
  (153 au total) ; 73 sites relevés, 6 sources actives ; moteur IA réindexé.

## 6. Limites, dette technique, risques

- **Traveltodo n'a pas encore donné son accord écrit** : la collecte tourne à la demande de l'équipe, la
  demande étant portée par l'établissement. Remplacer la mention « EN ATTENTE » par la référence de l'accord
  dès réception ; en cas de refus, désactiver la source (`actif = false`) et rejeter ses offres.
- Prix « à partir de », par personne et par nuit en chambre double (convention du site) : enregistré en
  `prix_nuit` avec `capacite = 2` ; ce n'est pas le prix d'une chambre à une date précise (dit dans la description).
- Pas de vols par scraping (voir §3) ni de location de voitures (loueurs tunisiens injoignables, en « bientôt
  en ligne », ou derrière un anti-robot) : ces offres viendront des lots 2 (API) et 3 (partenaires).
- Le moteur IA ne voit les nouvelles offres qu'après réindexation (`services/ai/scripts/indexer.py`), faite le
  03/12/2026 ; à relancer après chaque collecte (ou à planifier).
- Doublons d'activités entre le catalogue de démo et les sources (ex. « Musée national du Bardo : mosaïques
  romaines » et « Musée National du Bardo ») : noms différents, non fusionnés ; c'est le lot 6.
- Toutes les sources sont en « EN ATTENTE » d'accord : en cas de refus d'un site, `actif = false` et rejet
  de ses offres (désactivation des lignes publiées à prévoir dans la page admin du lot 5).
- Pages rendues par JavaScript non prises en charge (choix assumé : pas de navigateur sans tête).
- Le délai est respecté **par collecte** ; deux sources configurées sur le même site et lancées en même
  temps ne partagent pas ce délai. À éviter dans le registre (une source par site).
- Les extracteurs « par site » sont des configurations JSON : à écrire avec l'agence quand elle aura
  donné son accord (sélecteurs à relire si elle refait son site — l'erreur `PageModifiee` le signale).

## 7. À vérifier par moi

1. `cd services\catalog; ..\..\.venv\Scripts\python -m pytest tests\test_collecte_scraping.py -v` → 35 tests verts.
2. `..\..\.venv\Scripts\python scripts\sources_scraping.py --lancer` (connexion Internet) → environ 77 offres en attente.
3. Swagger catalog : `GET /api/v1/collecte/offres-importees?etat=en_attente`, puis valider une offre →
   elle apparaît dans les hébergements du site.
4. Ouvrir `tests\pages\agence_sejours_p1.html` dans un navigateur, puis relire `CONFIG` en tête du fichier
   de tests : chaque champ correspond à un sélecteur visible dans la page.
5. Swagger catalog, `POST /api/v1/collecte/sources` avec `"canal": "scraping"`, **sans** `preuve_autorisation`,
   puis « Lancer » → collecte en `erreur` « AutorisationManquante : pas de preuve d'autorisation écrite ».

## 8. Étape suivante recommandée

Obtenir l'accord écrit d'une ou deux agences et écrire leur configuration ; lot 5 (page admin « Sources &
collectes », Ghayth) pour piloter le registre sans Swagger ; lot 7 (Ali) : avenant à l'ADR-007 sur le
scraping autorisé.
