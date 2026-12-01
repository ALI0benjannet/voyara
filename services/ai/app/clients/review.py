"""Client interne vers review (`GET /internal/reviews/stats/batch`, étape 6).

Un seul appel groupé par recommandation (jamais de N+1), délai court : si review est lent ou
injoignable, `ReviewIndisponible` → le critère « note » devient non applicable (dégradation propre).
"""

import asyncio

import httpx

from voyara_common.internal import ServiceClient

TAILLE_LOT = 100  # limite de la route de review


class ReviewIndisponible(Exception):
    """review injoignable, lent, en erreur, ou clé interne refusée."""


class ClientReview:
    def __init__(self, base_url: str, timeout_s: float = 2.0,
                 transport: httpx.AsyncBaseTransport | None = None):
        self._client = ServiceClient(base_url, timeout=timeout_s, transport=transport)
        self.timeout_s = timeout_s

    async def notes(self, activite_ids: list[int]) -> dict[int, dict]:
        """`{activite_id: {"moyenne": float, "nb_avis": int}}` ; une activité sans avis est absente."""
        ids = sorted(set(activite_ids))
        if not ids:
            return {}
        lots = [ids[i:i + TAILLE_LOT] for i in range(0, len(ids), TAILLE_LOT)]
        try:
            reponses = await asyncio.wait_for(asyncio.gather(*(
                self._client.get("/internal/reviews/stats/batch", params={"ids": ",".join(map(str, lot))})
                for lot in lots)), timeout=self.timeout_s + 0.5)
        except (httpx.HTTPError, TimeoutError, ValueError) as exc:
            raise ReviewIndisponible(f"review indisponible ({type(exc).__name__})") from exc
        sortie: dict[int, dict] = {}
        for reponse in reponses:
            for cle, stats in (reponse or {}).items():
                sortie[int(cle)] = {"moyenne": float(stats["moyenne"]), "nb_avis": int(stats["nb_avis"])}
        return sortie
