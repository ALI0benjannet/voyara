"""Suggestions de lieux pour choisir sa destination (étape 9, dialogue guidé).

Deux sources, dans cet ordre :
1. **le référentiel des 29 villes** (`app.villes`) : réponse immédiate, hors ligne, toujours en tête ;
2. **Photon** (géocodeur OpenStreetMap de komoot, gratuit, sans clé, conçu pour l'autocomplétion — à la
   différence de Nominatim, dont les règles d'usage interdisent l'autocomplétion) : villages, quartiers,
   plages, médinas… limités à la Tunisie (boîte englobante + code pays).

Chaque lieu est **rattaché à la ville couverte la plus proche** (« Midoun » → Djerba, « Gammarth » → Tunis) :
la destination retenue est toujours une ville du catalogue, donc des offres réelles. Un lieu à plus de
`LIEUX_RAYON_MAX_KM` de toute ville couverte est écarté.

Photon est appelé avec un User-Agent identifié, un délai court, un cache (même requête = 0 appel) et un
intervalle minimal entre deux appels. En panne, seules les villes du référentiel sont proposées, avec un
avertissement : jamais d'erreur 500.
"""

import asyncio
import logging
import math
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass
from typing import Any

import httpx

from app.config import settings
from app.villes import VILLES, Ville, normaliser

logger = logging.getLogger(__name__)

# Boîte englobante de la Tunisie (lon min, lat min, lon max, lat max), un peu élargie.
BBOX_TUNISIE = (7.4, 30.1, 11.7, 37.6)
AVERTISSEMENT_PHOTON = "photon_indisponible"


@dataclass(frozen=True)
class Suggestion:
    libelle: str        # ce que voit le client : « Midoun, Djerba »
    ville: str          # ville couverte du catalogue, à mettre dans la demande
    latitude: float
    longitude: float
    source: str         # « referentiel » ou « photon »
    distance_km: float  # distance entre le lieu et le centre de la ville couverte


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distance orthodromique (haversine)."""
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def ville_la_plus_proche(lat: float, lon: float) -> tuple[Ville, float]:
    return min(((v, distance_km(lat, lon, v.latitude, v.longitude)) for v in VILLES), key=lambda c: c[1])


def depuis_referentiel(q: str, limite: int) -> list[Suggestion]:
    """Villes couvertes dont le nom commence par la saisie, puis celles qui la contiennent."""
    cle = normaliser(q)
    if not cle:
        return []
    debut = [v for v in VILLES if normaliser(v.nom).startswith(cle)]
    milieu = [v for v in VILLES if cle in normaliser(v.nom) and v not in debut]
    return [Suggestion(v.nom, v.nom, v.latitude, v.longitude, "referentiel", 0.0) for v in (debut + milieu)[:limite]]


def depuis_photon(donnees: dict[str, Any], rayon_max_km: float) -> list[Suggestion]:
    """Réponse GeoJSON de Photon → suggestions rattachées à une ville couverte (Tunisie seulement)."""
    sortie: list[Suggestion] = []
    for f in donnees.get("features") or []:
        props, geo = f.get("properties") or {}, f.get("geometry") or {}
        if (props.get("countrycode") or "").upper() != "TN":
            continue
        try:
            lon, lat = (float(x) for x in geo["coordinates"][:2])
        except (KeyError, TypeError, ValueError):
            continue
        ville, d = ville_la_plus_proche(lat, lon)
        if d > rayon_max_km:
            continue
        nom = props.get("name") or props.get("city") or ""
        if not nom:
            continue
        precision = props.get("city") or props.get("county") or props.get("state")
        libelle = nom if normaliser(nom) == normaliser(ville.nom) else f"{nom}, {precision or ville.nom}"
        sortie.append(Suggestion(libelle, ville.nom, round(lat, 5), round(lon, 5), "photon", round(d, 1)))
    return sortie


class ServiceLieux:
    """Suggestions avec cache et limitation des appels à Photon. `appeler` est injectable (tests sans réseau)."""

    def __init__(self, appeler: Callable[[str, int], Awaitable[dict[str, Any]]] | None = None,
                 taille_cache: int = 500, ttl_s: float | None = None, intervalle_s: float | None = None) -> None:
        self._appeler = appeler or self._appeler_photon
        self._cache: OrderedDict[tuple[str, int], tuple[float, list[Suggestion]]] = OrderedDict()
        self._taille = taille_cache
        self._ttl = settings.LIEUX_CACHE_S if ttl_s is None else ttl_s
        self._intervalle = settings.LIEUX_INTERVALLE_S if intervalle_s is None else intervalle_s
        self._dernier_appel = 0.0
        self._verrou = asyncio.Lock()
        self.appels_photon = 0

    async def _appeler_photon(self, q: str, limite: int) -> dict[str, Any]:
        params = {"q": q, "limit": limite, "lang": "fr", "bbox": ",".join(str(x) for x in BBOX_TUNISIE)}
        async with httpx.AsyncClient(timeout=settings.LIEUX_DELAI_S,
                                     headers={"User-Agent": settings.LIEUX_USER_AGENT}) as client:
            reponse = await client.get(settings.PHOTON_URL, params=params)
            reponse.raise_for_status()
            return reponse.json()

    async def suggerer(self, q: str, limite: int = 8) -> tuple[list[Suggestion], list[str]]:
        """→ (suggestions, avertissements). Référentiel d'abord ; Photon pour 3 caractères et plus."""
        q = " ".join(q.split())[:100]
        locales = depuis_referentiel(q, limite)
        if len(normaliser(q)) < 3 or not settings.LIEUX_PHOTON_ACTIF:
            return locales, []
        distantes, avertissements = await self._photon_cache(q, limite)
        vus = {(s.ville, normaliser(s.libelle)) for s in locales}
        fusion = list(locales)
        for s in distantes:
            if (s.ville, normaliser(s.libelle)) not in vus and normaliser(s.libelle) != normaliser(s.ville):
                vus.add((s.ville, normaliser(s.libelle)))
                fusion.append(s)
        return fusion[:limite], avertissements

    async def _photon_cache(self, q: str, limite: int) -> tuple[list[Suggestion], list[str]]:
        cle = (normaliser(q), limite)
        trouve = self._cache.get(cle)
        if trouve and time.monotonic() - trouve[0] < self._ttl:
            self._cache.move_to_end(cle)
            return trouve[1], []
        async with self._verrou:  # un appel à la fois, espacés d'au moins `intervalle` secondes
            attente = self._intervalle - (time.monotonic() - self._dernier_appel)
            if attente > 0:
                await asyncio.sleep(attente)
            try:
                self.appels_photon += 1
                donnees = await self._appeler(q, limite * 2)
            except Exception as exc:  # noqa: BLE001 — réseau, délai, 4xx/5xx, JSON illisible : référentiel seul
                logger.warning("Photon indisponible (%s) : référentiel seul", type(exc).__name__)
                return [], [AVERTISSEMENT_PHOTON]
            finally:
                self._dernier_appel = time.monotonic()
        suggestions = depuis_photon(donnees, settings.LIEUX_RAYON_MAX_KM)
        self._cache[cle] = (time.monotonic(), suggestions)
        while len(self._cache) > self._taille:
            self._cache.popitem(last=False)
        return suggestions, []


def ville_proche(lat: float, lon: float) -> dict[str, Any] | None:
    """Ville couverte la plus proche d'une position (bouton « Ma position ») ; aucun appel externe."""
    ville, d = ville_la_plus_proche(lat, lon)
    if d > settings.LIEUX_RAYON_MAX_KM:
        return None
    return asdict(Suggestion(ville.nom, ville.nom, ville.latitude, ville.longitude, "referentiel", round(d, 1)))
