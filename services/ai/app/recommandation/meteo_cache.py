"""Météo pour la recommandation : lecture du cache `meteo_cache` SANS attendre Open-Meteo.

La recommandation doit répondre en moins d'une seconde : on lit le cache (frais ou périmé) ; s'il
manque des jours, le critère météo est non applicable pour cette réponse et un rafraîchissement
est lancé en arrière-plan (`obtenir_meteo`, session dédiée) pour les demandes suivantes.
Jours pris en compte : le séjour (date_debut, durée) dans l'horizon de 16 jours des prévisions ;
sans date, la météo du jour.
"""

import logging
import threading
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta

from sqlalchemy.orm import Session

from app.config import settings
from app.meteo import HORIZON_MAX_JOURS, MeteoIndisponible, obtenir_meteo
from app.models import MeteoCache
from app.recommandation.criteres import ResumeMeteo
from app.villes import trouver_ville

logger = logging.getLogger(__name__)
_en_cours: set[str] = set()
_verrou = threading.Lock()


def jours_du_sejour(date_debut: date | None, nb_jours: int, aujourd_hui: date) -> tuple[date, int] | None:
    """(premier jour, nombre de jours) dans l'horizon des prévisions, ou None (séjour trop lointain)."""
    debut = date_debut or aujourd_hui
    fin = debut + timedelta(days=max(nb_jours, 1) - 1) if date_debut else debut
    debut, fin = max(debut, aujourd_hui), min(fin, aujourd_hui + timedelta(days=HORIZON_MAX_JOURS - 1))
    if fin < debut:
        return None
    return debut, (fin - debut).days + 1


def _rafraichir(ville: str, debut: date, nb: int, fabrique_session: Callable[[], Session]) -> None:
    cle = f"{ville}:{debut}:{nb}"
    with _verrou:
        if cle in _en_cours:
            return
        _en_cours.add(cle)
    try:
        with fabrique_session() as db:
            obtenir_meteo(db, ville, debut, nb)
    except (MeteoIndisponible, ValueError) as exc:
        logger.warning("Rafraîchissement météo impossible (%s) : %s", cle, exc)
    except Exception:  # un thread d'arrière-plan ne doit jamais tuer le service
        logger.exception("Rafraîchissement météo en échec (%s)", cle)
    finally:
        with _verrou:
            _en_cours.discard(cle)


def resume_meteo(db: Session, ville: str | None, date_debut: date | None, nb_jours: int, pluie_mm: float,
                 pluie_code: int, aujourd_hui: date | None = None,
                 fabrique_session: Callable[[], Session] | None = None) -> tuple[ResumeMeteo | None, str | None]:
    """(résumé, avertissement). Le résumé est None si la météo n'est pas utilisable pour ce séjour."""
    if not ville:
        return None, None
    try:
        nom = trouver_ville(ville).nom
    except ValueError:
        return None, None
    aujourd_hui = aujourd_hui or datetime.now(UTC).date()
    plage = jours_du_sejour(date_debut, nb_jours, aujourd_hui)
    if plage is None:
        return None, "météo : séjour au-delà des 16 jours de prévision, critère ignoré"
    debut, nb = plage
    lignes = (db.query(MeteoCache).filter(MeteoCache.ville == nom, MeteoCache.date >= debut,
                                          MeteoCache.date < debut + timedelta(days=nb)).all())
    limite = datetime.now(UTC) - timedelta(hours=settings.METEO_CACHE_HEURES)
    perime = any(m.maj_le < limite for m in lignes)
    if (len(lignes) < nb or perime) and fabrique_session is not None:
        threading.Thread(target=_rafraichir, args=(nom, debut, nb, fabrique_session), daemon=True).start()
    if len(lignes) < nb:
        return None, f"météo de {nom} pas encore en cache : critère ignoré (chargement lancé)"
    pluie = sum(1 for m in lignes if (m.precipitations or 0) >= pluie_mm or (m.code_meteo or 0) >= pluie_code)
    maxima = [m.temp_max for m in lignes if m.temp_max is not None]
    resume = ResumeMeteo(nom, nb, pluie, round(sum(maxima) / len(maxima), 1) if maxima else None, perime)
    return resume, (f"météo de {nom} en cache depuis plus de {settings.METEO_CACHE_HEURES} h" if perime else None)
