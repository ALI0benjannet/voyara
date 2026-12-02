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
| `services/catalog/tests/test_collecte_scraping.py` | créé | 33 tests, transport httpx simulé, aucune attente réelle |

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
- Les offres extraites passent par **le même pipeline** que les autres canaux : avec une source en
  confiance « manuelle » (conseillée pour le scraping), tout arrive dans la file d'attente de l'admin.

## 4. Vérification

```powershell
cd services\catalog; ..\..\.venv\Scripts\python -m pytest tests\test_collecte_scraping.py
```
```
33 passed, 6 warnings in 2.79s
```
```powershell
cd services\catalog; ..\..\.venv\Scripts\python -m pytest
cd gateway; ..\.venv\Scripts\python -m pytest
```
```
170 passed, 25 warnings in 10.31s
4 passed in 6.68s
```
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
- Jeu de données : 3 pages HTML fictives (agence-exemple.test), aucune page réelle d'agence.

## 6. Limites, dette technique, risques

- **Aucune agence n'a encore donné son accord écrit** : le connecteur est prêt mais ne lit aucun site réel.
  Comme prévu au plan (§5), la démo se fait sur une page de test fournie par l'équipe ; la preuve
  d'autorisation (courriel, convention) devra être saisie dans le registre avant toute vraie source.
- Pages rendues par JavaScript non prises en charge (choix assumé : pas de navigateur sans tête).
- Le délai est respecté **par collecte** ; deux sources configurées sur le même site et lancées en même
  temps ne partagent pas ce délai. À éviter dans le registre (une source par site).
- Les extracteurs « par site » sont des configurations JSON : à écrire avec l'agence quand elle aura
  donné son accord (sélecteurs à relire si elle refait son site — l'erreur `PageModifiee` le signale).

## 7. À vérifier par moi

1. `cd services\catalog; ..\..\.venv\Scripts\python -m pytest tests\test_collecte_scraping.py -v` → 33 tests verts.
2. Ouvrir `tests\pages\agence_sejours_p1.html` dans un navigateur, puis relire `CONFIG` en tête du fichier
   de tests : chaque champ correspond à un sélecteur visible dans la page.
3. Swagger catalog, `POST /api/v1/collecte/sources` avec `"canal": "scraping"`, **sans** `preuve_autorisation`,
   puis « Lancer » → collecte en `erreur` « AutorisationManquante : pas de preuve d'autorisation écrite ».

## 8. Étape suivante recommandée

Obtenir l'accord écrit d'une ou deux agences et écrire leur configuration ; lot 5 (page admin « Sources &
collectes », Ghayth) pour piloter le registre sans Swagger ; lot 7 (Ali) : avenant à l'ADR-007 sur le
scraping autorisé.
