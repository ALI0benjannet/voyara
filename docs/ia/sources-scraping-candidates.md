# Sites candidats pour le scraping autorisé (lot 4)

> Relevé du 2026-12-02 (Ons) · règles : [plan-collecte-offres.md](plan-collecte-offres.md) §2 ·
> connecteur : `services/catalog/app/collecte/scraping.py`

Une source n'entre dans le registre qu'avec **une preuve d'autorisation** : un accord écrit de l'agence,
ou des CGU et un `robots.txt` qui le permettent, **relus et datés**. Un `robots.txt` ouvert et des CGU
muettes ne valent pas un accord : la voie recommandée reste le courriel de l'agence, archivé dans
`preuve_autorisation`. Ce relevé n'est pas un avis juridique.

## Résultat

| Site | Offres | `robots.txt` (lu le 02/12/2026) | CGU / CGV (lues le 02/12/2026) | Verdict |
|---|---|---|---|---|
| [Traveltodo](https://www.traveltodo.com) | hôtels, séjours, voyages | `User-agent: *` → `Allow: /` (seuls panier, compte, inscription fermés) ; robots d'IA explicitement autorisés | [conditions de vente](https://www.traveltodo.com/condition-vente/) : aucune clause sur l'extraction | **Candidat n° 1** — demander l'accord écrit ([contact](https://www.traveltodo.com/contact/), « Espace entreprises ») |
| [Tunisie Promo](https://www.tunisiepromo.tn) | hôtels, circuits, vols | `Allow: /` (admin et login fermés) | [conditions de ventes](https://www.tunisiepromo.tn/article/conditions-de-ventes) : aucune clause sur l'extraction | **Candidat n° 2** — demander l'accord écrit ([contact](https://www.tunisiepromo.tn/contact)) |
| [Tunisie Booking](https://www.tunisiebooking.com) | hôtels | `Allow: /` mais `Content-Signal: ai-train=no, use=reference` ; robots d'IA bloqués | mentions légales non lues | Accord écrit **obligatoire** avant tout passage |
| [Active Travel](https://activetravel.com.tn) | séjours, circuits | `Allow: /` | [CGU](https://activetravel.com.tn/infospratiques/conditionvente) : contenus et bases de données interdits à des fins commerciales sans autorisation préalable | **Interdit sans accord écrit** (info@activetravel.com.tn) |
| [Civitatis](https://www.civitatis.com/fr/) | activités, excursions (Djerba, Sahara) | `Allow` sauf panier | non trouvées | Préférer leur programme d'affiliation à du scraping |
| [TUI Musement](https://www.tuimusement.com/fr/) | activités, excursions | `/search` et plusieurs pages fermées | [conditions](https://www.tuimusement.com/fr/information/?tab=terms_and_conditions) : aucune clause sur l'extraction | Passer par le [programme partenaire](https://partner.tuimusement.com/) (lot 2 : API) |
| [Discover Cars](https://www.discovercars.com) | location de voitures | pages de recherche et `car-offer` **interdites** | — | **Exclu** : les prix sont sur les pages interdites |
| [VIP Cars](https://www.vipcars.com) | location de voitures (comparateur) | aucune règle (tout permis) | non lues | Comparateur de prix d'autres loueurs : accord écrit obligatoire |
| tunisiarentcar.com | — | — | le domaine est à vendre | **Exclu** (site disparu) |
| Booking, Expedia, TripAdvisor, compagnies aériennes | — | — | interdisent l'extraction | **Exclus par le plan** |

## Sources réutilisables sans scraping (licence ou API explicite)

- **OpenStreetMap** (ODbL) : déjà utilisé pour les POI (étape 1).
- **Wikivoyage** (CC BY-SA, citer la source) : descriptions de villes et d'activités.
- **Duffel** (vols, mode test) et programmes partenaires (TUI Musement, Civitatis) : lot 2 (Boutheina).

## Décision du 02/12/2026

L'équipe a demandé de collecter sans attendre les accords (l'établissement s'en charge). Résultat :

- **Traveltodo : source active** (`services/catalog/app/collecte/sources/traveltodo.json`) — 4 pages, 77 hôtels
  distincts en file d'attente, mention « EN ATTENTE » dans `preuve_autorisation`, photos non reprises.
- **Tunisie Promo : écarté techniquement** — les prix ne sont pas dans la page (chargés par le moteur de réservation).
- **Compagnies aériennes (Tunisair, Nouvelair, Tunisair Express) : écartées techniquement** — aucun prix dans
  le HTML (Tunisair : `data-price=""` rempli en JavaScript) ; les vols passent par une API (lot 2, Duffel).
- Les sites dont les conditions ou le `robots.txt` interdisent l'extraction restent exclus.

## Deuxième vague du 02/12/2026 : 45 sites tunisiens relevés

Relevé poli (`robots.txt` + page d'accueil, User-Agent `VoyaraBot`, pauses entre requêtes) :

| Site | Catégorie | Constat | Décision |
|---|---|---|---|
| promohotel.tn | agence (hôtels) | 274 cartes avec prix et dates de promo ; `robots.txt` vide ; conditions : propriété des contenus, rien sur la lecture | **Source active** (148 hôtels) |
| tickets.inthemedina.com.tn (Carthage Land) | activités | billets en HTML (prix barré / prévente) ; seuls panier et paiement fermés | **2 sources actives** (Hammamet, Tunis : 8 billets) |
| djerbaexplore.com | activités | tarifs publics (37 DT adulte, 24 DT enfant) | **Source active** (1 billet) |
| tn.tunisiebooking.com | agence | défi anti-robot Cloudflare (403) | **Exclu** : on ne contourne pas une protection |
| sixt.tn | voitures | « Access Blocked » | **Exclu** (même raison) |
| tunisairexpress.net | vols | prix uniquement dans des commentaires HTML (offres retirées) | Exclu (prix non affichés) |
| liberta.travel | agence | voyages à l'étranger (Omra, circuits) | Hors périmètre du catalogue |
| marhabahotels.tn, goldenyasmin.com, elmouradi.com, thalassa-hotels.com, medplaya.com, darbengacem.com, darfatma.com, europcar.com/fr-tn, voyages2000.com.tn, nouvelair.com | hôtels, voitures, agences, vols | aucun prix dans le HTML (moteur de réservation) | Exclus techniquement |
| ~25 autres domaines (loueurs, agences, maisons d'hôtes, excursions) | — | injoignables, en vente ou « bientôt en ligne » | — |

## Troisième vague du 03/12/2026 : patrimoine et loisirs

| Site | Catégorie | Constat | Décision |
|---|---|---|---|
| patrimoinedetunisie.com.tn (AMVPPC, officiel) | musées, monuments | fiches avec situation, horaires, droits d'entrée ; `robots.txt` ferme seulement `/typo3/` | **Source active** (29 lieux) |
| citrusgolfclub.com | golf | green fees publiés en euros (122 € les 18 trous) | Écarté : pas de taux de change inventé |
| campmars.com | désert | tarifs 2026 dans un PDF | Écarté (le connecteur lit du HTML) |
| chakwak.com | loisirs | 403 | Exclu |
| acquapalace.com, flipper.tn, ksarghilane.com | aquaparcs, désert | aucun prix dans les pages | Écartés |
| djerbaaquaresort.com | aquaparc | `robots.txt` interdit la page d'accueil au robot | **Exclu** (interdiction respectée) |
| ~15 autres domaines (golfs, loueurs, désert) | — | injoignables | — |

## Prochaines étapes

1. Envoyer une demande d'accord à **Traveltodo** et **Tunisie Promo** : projet étudiant, robot identifié
   `VoyaraBot`, 1 passage par jour, 5 s entre deux pages, offres publiques seulement, lien vers leur site.
2. À la réponse : archiver le courriel, saisir la source (canal `scraping`, confiance `manuelle`,
   `preuve_autorisation` = référence du courriel), écrire la configuration (sélecteurs CSS) de leurs pages.
3. Pas de réponse avant la démo : démonstration sur la page de test (`services/catalog/tests/pages/`).
4. Location de voitures : aucun loueur tunisien direct trouvé avec un site exploitable ; à demander via
   l'Espace prestataire (lot 3, Ghayth).
