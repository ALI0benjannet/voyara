"""Recherche structurée du transport (vols, voitures, transferts) en direct dans catalog.

Jamais d'offre inventée : chaque offre renvoyée est une ligne de catalog, passée telle quelle (prix,
places, horaires), plus le lien de la page du site où le voyageur réserve lui-même.
Dégradation propre : catalog injoignable, lent ou lieu inconnu → liste vide + avertissement.
"""

import asyncio
import json
import logging
from typing import Any

from app.clients.catalog import (CatalogAccesRefuse, CatalogIndisponible, CatalogLieuInconnu,
                                 CatalogRequeteInvalide, ClientCatalog)
from app.transport.cache import CacheTTL
from app.transport.criteres import (CriteresTransfert, CriteresVoiture, CriteresVol, RechercheTransport,
                                    ResultatRechercheTransport)

logger = logging.getLogger(__name__)

LIENS = {"vol": "/flights", "voiture": "/car-rentals", "transfert": "/transfers"}
NOMS = {"vol": "vols", "voiture": "voitures", "transfert": "transferts"}


def violations(type_: str, criteres: Any, offre: dict[str, Any]) -> list[str]:
    """Post-contrôle défensif : filtres que l'offre ne respecte pas (attendu : aucun)."""
    v = []
    if type_ == "vol":
        if (offre.get("places_restantes") or 0) < criteres.nb_passagers:
            v.append("places")
        if (offre.get("escales") or 0) > criteres.escales_max:
            v.append("escales")
        if criteres.classe and offre.get("classe") != criteres.classe:
            v.append("classe")
        if abs(offre.get("ecart_jours") or 0) > criteres.tolerance_jours:
            v.append("date")
    elif type_ == "voiture":
        if (offre.get("nb_places") or 0) < criteres.nb_places:
            v.append("places")
        if criteres.transmission and offre.get("transmission") != criteres.transmission:
            v.append("transmission")
        if criteres.categorie and offre.get("categorie") != criteres.categorie:
            v.append("categorie")
    elif type_ == "transfert":
        if (offre.get("capacite") or 0) < criteres.nb_passagers:
            v.append("capacite")
        if (offre.get("bagages") or 0) < criteres.bagages:
            v.append("bagages")
    return v


class ServiceTransport:
    def __init__(self, catalog: ClientCatalog, cache: CacheTTL | None = None, delai_s: float = 8.0):
        self.catalog = catalog
        self.cache = cache if cache is not None else CacheTTL()  # un cache vide est « faux » (__len__)
        self.delai_s = delai_s

    def _appel(self, recherche: RechercheTransport, taille: int):
        c = recherche.criteres
        if isinstance(c, CriteresVol):
            return self.catalog.rechercher_vols(c.origine, c.destination, c.date, c.tolerance_jours,
                                                c.nb_passagers, c.classe, c.escales_max, c.tri, size=taille)
        if isinstance(c, CriteresVoiture):
            return self.catalog.rechercher_voitures(c.lieu_prise, c.prise_le, c.retour_le, c.lieu_retour,
                                                    c.nb_places, c.transmission, c.categorie, size=taille)
        if isinstance(c, CriteresTransfert):
            return self.catalog.rechercher_transferts(c.depart, c.arrivee, c.date_heure, c.nb_passagers,
                                                      c.bagages, size=taille)
        raise TypeError(type(c))

    async def executer_une(self, recherche: RechercheTransport, taille: int = 5) -> ResultatRechercheTransport:
        criteres = recherche.criteres.model_dump(mode="json")
        base = {"cle": recherche.cle, "type": recherche.type, "criteres": criteres}
        nom = NOMS[recherche.type]
        cle_cache = (recherche.type, json.dumps(criteres, sort_keys=True), taille)
        reponse, source = self.cache.lire(cle_cache), "cache"
        if reponse is None:
            source = "catalog"
            try:
                reponse = await asyncio.wait_for(self._appel(recherche, taille), timeout=self.delai_s)
            except (CatalogIndisponible, TimeoutError):
                return ResultatRechercheTransport(**base, statut="indisponible",
                                                  avertissement=f"catalog indisponible : {nom} non vérifiés")
            except CatalogLieuInconnu as exc:
                return ResultatRechercheTransport(**base, statut="lieu_inconnu", avertissement=str(exc))
            except (CatalogRequeteInvalide, CatalogAccesRefuse) as exc:
                logger.error("Recherche transport refusée par catalog (%s) : %s", recherche.cle, exc)
                return ResultatRechercheTransport(**base, statut="requete_invalide",
                                                  avertissement=f"recherche de {nom} refusée par catalog")
            self.cache.ecrire(cle_cache, reponse)

        offres, rejets = [], 0
        for offre in reponse.get("items", []):
            if violations(recherche.type, recherche.criteres, offre):
                rejets += 1
                continue
            offres.append(offre | {"lien": LIENS[recherche.type]})
        if rejets:
            logger.warning("Post-contrôle transport : %d offre(s) écartée(s) pour %s", rejets, recherche.cle)
        return ResultatRechercheTransport(
            **base, statut="ok" if offres else "vide", source=source, total=reponse.get("total", len(offres)),
            offres=offres, rejets_controle=rejets,
            avertissement=None if offres else f"aucune offre de {nom} ne correspond à ces critères")

    async def executer(self, recherches: list[RechercheTransport], taille: int = 5,
                       ) -> list[ResultatRechercheTransport]:
        """Toutes les recherches en parallèle ; chacune a son délai, aucune ne bloque les autres."""
        return list(await asyncio.gather(*(self.executer_une(r, taille) for r in recherches)))
