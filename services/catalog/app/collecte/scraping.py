"""Connecteur de scraping autorisé (lot 4) — canal « scraping ».

Il lit les pages publiques d'une agence **qui a donné son accord écrit**, et seulement dans les règles :

1. **Preuve d'autorisation obligatoire** : sans `preuve_autorisation` sur la source, rien n'est lu.
2. **robots.txt relu à chaque passage** : une page interdite au robot n'est jamais demandée ; un
   `Crawl-delay` plus long que le nôtre est respecté.
3. **Robot identifié** : User-Agent `COLLECTE_USER_AGENT` (nom du robot et adresse de contact).
4. **Lent** : au moins `COLLECTE_DELAI_REQUETES_S` secondes (5 s) entre deux requêtes au même site.
5. **Arrêt immédiat sur 403 ou 429** : le site refuse ou demande de ralentir → la collecte s'arrête en erreur.
6. **Pages publiques du même site uniquement**, nombre de pages borné (`pages_max`).
7. **Aucune donnée personnelle** : seuls les champs d'offre déclarés sont extraits ; un champ au nom
   personnel (e-mail, téléphone, client…) est refusé dans la configuration.
8. **Page modifiée détectée** : si les sélecteurs ne trouvent plus d'offres, la collecte échoue avec un
   message clair (l'admin corrige la configuration) au lieu de publier des offres vides.

Les offres extraites passent ensuite par le même pipeline que les autres canaux (contrôles, file
d'attente, validation par l'admin si la source est en confiance « manuelle »).

Configuration d'une source (JSON, sans secret) :

    {
      "pages": ["https://agence.tn/sejours"],          # sinon l'URL de la source
      "type_offre": "sejour",
      "element": "article.offre",                      # un élément HTML = une offre
      "champs": {                                      # champs du contrat OffreNormalisee
        "ref_externe": {"css": "[data-ref]", "attr": "data-ref"},
        "titre": "h2", "ville": ".ville", "prix_dt": {"css": ".prix", "type": "prix"},
        "source_url": {"css": "a.detail", "attr": "href", "type": "url"}
      },
      "details": {                                     # champs propres au type d'offre
        "type": {"valeur": "hotel"}, "description": ".resume",
        "localisation": ".adresse", "capacite": {"css": ".capacite", "type": "entier"}
      },
      "page_suivante": "a.suivant",                    # facultatif : lien de pagination
      "pages_max": 5
    }

Un champ se décrit par un sélecteur CSS (texte de l'élément), par `{"css", "attr", "type"}` ou par une
valeur fixe `{"valeur": ...}`. Types : `texte` (défaut), `prix`, `entier`, `nombre`, `url`, `date`,
`compter` (nombre d'éléments trouvés, ex. les étoiles), `nom_propre` (texte en capitales remis en casse
normale). Options :
- `"regex"` : garde le 1er groupe capturé (ex. l'identifiant dans une URL) ;
- `"si"` : sélecteur qui doit exister dans l'offre, sinon le champ est vide (ex. un prix barré) ;
- une **liste** de descriptions : la première qui donne une valeur l'emporte (repli) ;
- `{"modele": "Hôtel {etoiles} étoiles à {ville}"}` : texte composé avec les champs déjà extraits
  (champs du contrat puis `details`), calculé en dernier ;
- `"correspondance": "nom_table"` : la valeur trouvée est traduite par une table construite sur la page
  entière (`"tables": {"nom_table": "regex à 2 groupes : clé, valeur"}`), ex. la ville d'un hôtel tirée
  d'une liste JSON de la page ;
- `"dans_la_page": true` : le sélecteur s'applique à toute la page, pas seulement au bloc de l'offre ;
- `"depuis_url": true` : la valeur est l'adresse de la page (à filtrer par `regex`) ;
- `"liens"` (au niveau de la configuration) : sélecteur des liens vers des pages de détail, lues ensuite
  (même site, dans la limite de `pages_max` ≤ 100), une offre par page de détail ;
- type `fin_jj_mm` : « 31/12 » → fin de journée ISO, année déduite (l'année suivante si la date est passée
  depuis plus d'un mois).
"""

import json
import logging
import re
import time
from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import Any
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import httpx
from bs4 import BeautifulSoup, Tag
from pydantic import ValidationError

from app.collecte.contrat import OffreNormalisee, SourceDonnees
from app.collecte.pipeline import maintenant
from app.config import settings

logger = logging.getLogger(__name__)

CHAMPS_PERSONNELS = ("email", "mail", "telephone", "tel", "phone", "client", "auteur", "avis_nom",
                     "adresse_client", "passeport", "cin")
CHAMPS_CONTRAT = ("ref_externe", "titre", "ville", "prix_dt", "prix_promo_dt", "promo_debut", "promo_fin",
                  "valide_jusqu_au", "source_url")
TYPES_OFFRE = ("activite", "sejour", "vol", "voiture", "transfert")


class ErreurScraping(RuntimeError):
    """Erreur de collecte par scraping : le message est affiché tel quel dans l'historique admin."""


class AutorisationManquante(ErreurScraping):
    pass


class InterditParRobots(ErreurScraping):
    pass


class ScrapingBloque(ErreurScraping):
    """Le site a répondu 403 ou 429 : on s'arrête, on ne réessaie pas."""


class PageModifiee(ErreurScraping):
    """Les sélecteurs ne trouvent plus rien : la structure du site a changé."""


class ConfigurationInvalide(ErreurScraping):
    pass


# --------------------------------------------------------------------------- configuration


def verifier_configuration(configuration: dict[str, Any]) -> None:
    """Refuse une configuration incomplète ou qui demanderait des données personnelles."""
    if configuration.get("type_offre") not in TYPES_OFFRE:
        raise ConfigurationInvalide(f"« type_offre » doit valoir l'un de : {', '.join(TYPES_OFFRE)}")
    if not configuration.get("element"):
        raise ConfigurationInvalide("« element » (sélecteur CSS d'une offre) est obligatoire")
    champs = configuration.get("champs") or {}
    for requis in ("ref_externe", "titre", "ville", "prix_dt"):
        if requis not in champs:
            raise ConfigurationInvalide(f"le champ « {requis} » doit être décrit dans « champs »")
    inconnus = [c for c in champs if c not in CHAMPS_CONTRAT]
    if inconnus:
        raise ConfigurationInvalide(f"champs hors contrat dans « champs » : {', '.join(inconnus)} "
                                    "(les mettre dans « details »)")
    noms = list(champs) + list(configuration.get("details") or {})
    personnels = [n for n in noms if any(p in n.lower() for p in CHAMPS_PERSONNELS)]
    if personnels:
        raise ConfigurationInvalide(f"données personnelles interdites : {', '.join(personnels)}")
    for page in _pages_initiales(configuration, None):
        if urlsplit(page).scheme not in ("http", "https"):
            raise ConfigurationInvalide(f"adresse de page invalide : {page}")


def _pages_initiales(configuration: dict[str, Any], url_source: str | None) -> list[str]:
    pages = configuration.get("pages") or ([url_source] if url_source else [])
    return [p for p in pages if p]


# --------------------------------------------------------------------------- extraction


def lire_prix(texte: str) -> float:
    """« 1 250,500 DT » → 1250.5 ; « 89 TND » → 89.0."""
    brut = re.sub(r"[^\d,.]", "", texte.replace(" ", " "))
    if not brut:
        raise ValueError(f"prix illisible : « {texte.strip()} »")
    if "," in brut and "." in brut:  # 1.250,500 → séparateur de milliers = le premier rencontré
        brut = brut.replace("." if brut.index(".") < brut.index(",") else ",", "")
    return float(brut.replace(",", "."))


def _convertir(valeur: str, type_champ: str, page: str) -> Any:
    valeur = " ".join(valeur.split())
    if type_champ == "prix":
        return lire_prix(valeur)
    if type_champ == "entier":
        chiffres = re.search(r"-?\d+", valeur)
        if not chiffres:
            raise ValueError(f"nombre entier illisible : « {valeur} »")
        return int(chiffres.group())
    if type_champ == "nombre":
        return lire_prix(valeur)
    if type_champ == "url":
        return urljoin(page, valeur)
    if type_champ == "nom_propre":  # « HOTEL LE CORAIL » / « carthage » → « Hotel Le Corail » / « Carthage »
        return valeur.title() if valeur.isupper() or valeur.islower() else valeur
    if type_champ == "fin_jj_mm":
        jour, mois = (int(x) for x in re.search(r"(\d{1,2})/(\d{1,2})", valeur).groups())
        aujourd_hui = maintenant().date()
        annee = aujourd_hui.year
        if date(annee, mois, jour) < aujourd_hui - timedelta(days=31):  # « 15/01 » lu en décembre → janvier suivant
            annee += 1
        return f"{annee}-{mois:02d}-{jour:02d}T23:59:59+01:00"
    return valeur  # texte, date (ISO laissée au contrat)


def extraire_champ(element: Tag, spec: Any, page: str, tables: dict[str, dict[str, str]] | None = None) -> Any:
    """Valeur d'un champ dans l'élément d'une offre ; None si absent."""
    if isinstance(spec, list):  # repli : la première description qui donne une valeur
        for variante in spec:
            valeur = extraire_champ(element, variante, page, tables)
            if valeur is not None:
                return valeur
        return None
    if isinstance(spec, dict) and "valeur" in spec:
        return spec["valeur"]
    if isinstance(spec, dict) and "modele" in spec:
        return None  # composé après coup (voir `_composer`)
    css, attr, type_champ = (spec, None, "texte") if isinstance(spec, str) else (
        spec.get("css"), spec.get("attr"), spec.get("type", "texte"))
    if isinstance(spec, dict) and spec.get("si") and element.select_one(spec["si"]) is None:
        return None
    racine = element
    if isinstance(spec, dict) and spec.get("dans_la_page"):  # champ hors du bloc de l'offre (ex. le titre)
        while racine.parent is not None:
            racine = racine.parent
    if type_champ == "compter":
        return len(racine.select(css)) or None
    if isinstance(spec, dict) and spec.get("depuis_url"):  # ex. l'identifiant dans l'adresse de la page
        brut = page
    else:
        cible = racine.select_one(css) if css else racine
        if cible is None:
            return None
        brut = cible.get(attr) if attr else cible.get_text(" ", strip=True)
    if isinstance(brut, list):
        brut = " ".join(brut)
    if brut in (None, ""):
        return None
    if isinstance(spec, dict) and spec.get("regex"):
        trouve = re.search(spec["regex"], str(brut))
        if trouve is None:
            return None
        brut = trouve.group(1) if trouve.groups() else trouve.group(0)
    if isinstance(spec, dict) and spec.get("correspondance"):
        brut = (tables or {}).get(spec["correspondance"], {}).get(str(brut))
        if brut is None:
            return None
    return _convertir(str(brut), type_champ, page)


def construire_tables(html: str, configuration: dict[str, Any]) -> dict[str, dict[str, str]]:
    """Tables de correspondance de la page : {nom: {clé: valeur}} (échappements JSON décodés)."""
    tables: dict[str, dict[str, str]] = {}
    for nom, motif in (configuration.get("tables") or {}).items():
        table: dict[str, str] = {}
        for cle, valeur in re.findall(motif, html):
            try:
                valeur = json.loads(f'"{valeur}"')
            except ValueError:
                pass
            table.setdefault(cle, valeur)
        tables[nom] = table
    return tables


def _composer(specs: dict[str, Any], cible: dict[str, Any], connus: dict[str, Any]) -> None:
    """Remplit les champs `{"modele": ...}` avec les valeurs déjà extraites (absentes → champ vide)."""
    valeurs = {k: v for k, v in connus.items() if v is not None}
    for nom, spec in specs.items():
        if cible.get(nom) is not None:
            continue  # déjà trouvé par un sélecteur (repli de liste)
        variantes = spec if isinstance(spec, list) else [spec]
        for variante in variantes:
            if isinstance(variante, dict) and "modele" in variante:
                try:
                    cible[nom] = variante["modele"].format(**valeurs)
                    break
                except (KeyError, IndexError, ValueError):
                    cible[nom] = None  # un champ du modèle manque : variante suivante


def extraire_offres(html: str, page: str, configuration: dict[str, Any], source_id: int,
                    instant: datetime) -> tuple[list[OffreNormalisee], int, list[str]]:
    """Offres d'une page → (offres valides, nombre d'éléments trouvés, motifs des éléments écartés)."""
    soupe = BeautifulSoup(html, "html.parser")
    elements = soupe.select(configuration["element"])
    tables = construire_tables(html, configuration)
    offres: list[OffreNormalisee] = []
    ecartes: list[str] = []
    for i, element in enumerate(elements, start=1):
        try:
            valeurs = {nom: extraire_champ(element, spec, page, tables)
                       for nom, spec in configuration["champs"].items()}
            details = {nom: extraire_champ(element, spec, page, tables)
                       for nom, spec in (configuration.get("details") or {}).items()}
            _composer(configuration["champs"], valeurs, valeurs)
            _composer(configuration.get("details") or {}, details, valeurs | details)
            valeurs = {k: v for k, v in valeurs.items() if v is not None}
            valeurs.setdefault("source_url", page)
            offres.append(OffreNormalisee(type_offre=configuration["type_offre"], source_id=source_id,
                                          collecte_le=instant, details={k: v for k, v in details.items()
                                                                        if v is not None}, **valeurs))
        except (ValueError, ValidationError) as exc:  # ValidationError hérite de ValueError en pydantic 2
            ecartes.append(f"offre n° {i} de {page} : {str(exc).splitlines()[0]}")
    return offres, len(elements), ecartes


# --------------------------------------------------------------------------- connecteur


class ConnecteurScraping:
    """Connecteur du canal « scraping ». Client HTTP et attente injectables (tests sans réseau)."""

    canal = "scraping"

    def __init__(self, client: httpx.Client | None = None, attendre: Callable[[float], None] = time.sleep,
                 user_agent: str | None = None, delai_s: float | None = None) -> None:
        self._client = client
        self._attendre = attendre
        self.user_agent = user_agent or settings.COLLECTE_USER_AGENT
        self.delai_s = settings.COLLECTE_DELAI_REQUETES_S if delai_s is None else delai_s
        self._dernieres: dict[str, float] = {}  # par site : le délai vaut aussi entre deux sources du même site
        self.requetes: list[str] = []  # adresses demandées lors du dernier passage (contrôle, tests)

    # ---- HTTP poli

    def _http(self) -> httpx.Client:
        if self._client is None:
            self._client = httpx.Client(timeout=settings.COLLECTE_DELAI_HTTP_S, follow_redirects=False)
        return self._client

    def _get(self, url: str, delai_s: float) -> httpx.Response:
        hote = urlsplit(url).netloc
        if hote in self._dernieres:
            reste = delai_s - (time.monotonic() - self._dernieres[hote])
            if reste > 0:
                self._attendre(reste)
        self.requetes.append(url)
        try:
            reponse = self._http().get(url, headers={"User-Agent": self.user_agent,
                                                     "Accept": "text/html,text/plain;q=0.9"})
        finally:
            self._dernieres[hote] = time.monotonic()
        if reponse.status_code in (403, 429):
            raise ScrapingBloque(f"le site a répondu {reponse.status_code} sur {url} : collecte arrêtée, "
                                 "rien n'est réessayé")
        return reponse

    def _robots(self, origine: str) -> RobotFileParser:
        """robots.txt relu à chaque passage. Absent (404) → tout est permis ; refusé (401/403) → rien ;
        injoignable ou erreur serveur → on s'abstient."""
        robots = RobotFileParser()
        url = f"{origine}/robots.txt"
        try:
            reponse = self._get(url, self.delai_s)
        except ScrapingBloque as exc:
            raise ScrapingBloque(f"robots.txt refusé ({exc})") from exc
        except httpx.HTTPError as exc:
            raise ErreurScraping(f"robots.txt injoignable ({type(exc).__name__}) : collecte annulée") from exc
        if reponse.status_code in (401, 403):
            robots.disallow_all = True
        elif 400 <= reponse.status_code < 500:
            robots.allow_all = True
        elif reponse.status_code >= 300:
            raise ErreurScraping(f"robots.txt indisponible (HTTP {reponse.status_code}) : collecte annulée")
        else:
            robots.parse(reponse.text.splitlines())
        return robots

    # ---- collecte

    def collecter(self, source: SourceDonnees) -> list[OffreNormalisee]:
        if not (getattr(source, "preuve_autorisation", None) or "").strip():
            raise AutorisationManquante("pas de preuve d'autorisation écrite de l'agence : le scraping de "
                                        "cette source est interdit")
        configuration = source.configuration or {}
        verifier_configuration(configuration)
        pages = _pages_initiales(configuration, getattr(source, "url", None))
        if not pages:
            raise ConfigurationInvalide("aucune page à lire (« pages » ou URL de la source)")
        hote = urlsplit(pages[0]).netloc
        if any(urlsplit(p).netloc != hote for p in pages):
            raise ConfigurationInvalide("toutes les pages doivent appartenir au même site")
        origine = f"{urlsplit(pages[0]).scheme}://{hote}"
        pages_max = max(1, min(int(configuration.get("pages_max", 5)), 100))

        self.requetes = []
        robots = self._robots(origine)
        delai = max(self.delai_s, float(robots.crawl_delay(self.user_agent) or 0))
        instant = maintenant()

        a_lire, vues = list(pages), set()
        offres: dict[str, OffreNormalisee] = {}
        elements_trouves, ecartes = 0, []
        while a_lire and len(vues) < pages_max:
            page = a_lire.pop(0)
            if page in vues:
                continue
            vues.add(page)
            if not robots.can_fetch(self.user_agent, page):
                raise InterditParRobots(f"robots.txt interdit {page} au robot : collecte arrêtée")
            reponse = self._get(page, delai)
            if reponse.status_code != 200:
                if page == pages[0]:  # la page principale doit répondre
                    raise ErreurScraping(f"HTTP {reponse.status_code} sur {page}")
                ecartes.append(f"page ignorée : HTTP {reponse.status_code} sur {page}")  # page secondaire
                continue
            if "html" not in reponse.headers.get("content-type", "text/html"):
                raise PageModifiee(f"{page} ne renvoie plus de HTML ({reponse.headers.get('content-type')})")
            trouvees, nb, motifs = extraire_offres(reponse.text, page, configuration, source.id, instant)
            elements_trouves += nb
            ecartes += motifs
            for offre in trouvees:
                offres.setdefault(offre.ref_externe, offre)  # une offre vue sur deux pages n'est gardée qu'une fois
            if configuration.get("liens"):  # pages de détail : une offre par page
                for lien in BeautifulSoup(reponse.text, "html.parser").select(configuration["liens"]):
                    cible = urljoin(page, str(lien.get("href") or "")).split("#")[0]
                    if urlsplit(cible).netloc == hote and cible not in vues and cible not in a_lire:
                        a_lire.append(cible)
            suivante = configuration.get("page_suivante")
            if suivante:
                lien = BeautifulSoup(reponse.text, "html.parser").select_one(suivante)
                if lien is not None and lien.get("href"):
                    cible = urljoin(page, str(lien.get("href")))
                    if urlsplit(cible).netloc == hote and cible not in vues:
                        a_lire.append(cible)

        if elements_trouves == 0:
            raise PageModifiee(f"aucune offre trouvée avec « {configuration['element']} » : la page a "
                               "probablement changé, vérifier la configuration de la source")
        if not offres:
            raise PageModifiee(f"{elements_trouves} élément(s) trouvé(s) mais aucun lisible : "
                               + " ; ".join(ecartes[:3]))
        for motif in ecartes:
            logger.warning("Source %s : %s", source.nom, motif)
        return list(offres.values())
