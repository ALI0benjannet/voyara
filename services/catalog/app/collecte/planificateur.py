"""Exécution des collectes (lot 1) : une source à la demande, ou toutes celles dont l'heure est venue.

Chaque exécution laisse une ligne `collectes` (début, fin, statut, compteurs, erreur) : l'admin voit ce
qui s'est passé sans lire les journaux. Une panne d'un connecteur (site injoignable, page modifiée, clé
absente) termine la collecte en `erreur` avec son message ; elle ne publie rien et ne bloque pas les
autres sources.

Les connecteurs s'enregistrent par canal (`enregistrer_connecteur`) : scraping autorisé (lot 4), API
officielles (lot 2), flux des partenaires (lot 3). Un canal sans connecteur donne une erreur claire.

Collecte automatique : `COLLECTE_AUTO=true` lance une tâche de fond qui, toutes les
`COLLECTE_INTERVALLE_S` secondes, exécute les sources arrivées à `prochain_passage`, puis l'expiration.
Désactivée par défaut (développement) : l'admin peut toujours lancer une source à la main.
"""

import asyncio
import logging
from datetime import datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.collecte.contrat import Connecteur
from app.collecte.modeles import Collecte, SourceDonneesModele
from app.collecte.pipeline import expirer, maintenant, traiter

logger = logging.getLogger(__name__)

_CONNECTEURS: dict[str, Connecteur] = {}


def enregistrer_connecteur(connecteur: Connecteur) -> None:
    _CONNECTEURS[connecteur.canal] = connecteur


def connecteur_pour(canal: str) -> Connecteur | None:
    return _CONNECTEURS.get(canal)


def executer_source(db: Session, source: SourceDonneesModele, instant: datetime | None = None,
                    connecteur: Connecteur | None = None) -> Collecte:
    """Collecte une source, fait passer ses offres dans le pipeline, et journalise le tout."""
    instant = instant or maintenant()
    collecte = Collecte(source_id=source.id, debut=instant, statut="en_cours")
    db.add(collecte)
    db.flush()
    connecteur = connecteur or connecteur_pour(source.canal)
    try:
        if connecteur is None:
            raise RuntimeError(f"aucun connecteur pour le canal « {source.canal} »")
        # Lot 6 : les connecteurs du lot 2 donnent aussi les éléments qu'ils ont écartés (motifs dans les journaux)
        if hasattr(connecteur, "collecter_detaille"):
            resultat = connecteur.collecter_detaille(source)
            offres, rejets = resultat.offres, resultat.rejets
        else:
            offres, rejets = connecteur.collecter(source), []
        with db.begin_nested():  # tout ou rien pour les offres d'une collecte
            bilan = traiter(db, source, offres, collecte.id, instant)
        for champ in ("lues", "creees", "mises_a_jour", "en_attente", "rejetees", "doublons"):
            setattr(collecte, champ, getattr(bilan, champ))
        collecte.lues += len(rejets)  # lues = offres transmises au pipeline + éléments écartés par le connecteur
        collecte.rejetees += len(rejets)
        for rejet in rejets:
            logger.info("Rejet du connecteur (source %s, élément %s, réf. %s) : %s", source.id, rejet.indice,
                        rejet.ref_externe, rejet.motif)
        collecte.statut = "ok"
    except Exception as exc:  # noqa: BLE001 — une source en panne ne doit pas arrêter les autres
        logger.warning("Collecte de la source %s (%s) en échec : %s", source.id, source.nom, exc)
        collecte.statut, collecte.erreur = "erreur", f"{type(exc).__name__} : {exc}"[:1000]
    collecte.expirees = expirer(db, instant)
    collecte.fin = maintenant()
    source.dernier_passage = instant
    source.prochain_passage = instant + timedelta(minutes=source.frequence_min)
    db.flush()
    return collecte


def sources_a_lancer(db: Session, instant: datetime) -> list[SourceDonneesModele]:
    # Canal « partenaire » (lot 3) : le prestataire envoie ses offres (import, API) ; rien à aller chercher.
    return list(db.scalars(select(SourceDonneesModele).where(
        SourceDonneesModele.actif.is_(True), SourceDonneesModele.canal != "partenaire",
        or_(SourceDonneesModele.prochain_passage.is_(None), SourceDonneesModele.prochain_passage <= instant),
    ).order_by(SourceDonneesModele.id)))


def passe_planifiee(fabrique_session) -> int:
    """Une passe de la tâche de fond : sources dues, puis expiration. Renvoie le nombre de sources lancées."""
    instant = maintenant()
    lancees = 0
    with fabrique_session() as db:
        for source in sources_a_lancer(db, instant):
            executer_source(db, source, instant)
            db.commit()
            lancees += 1
        expirer(db, instant)
        db.commit()
    return lancees


async def boucle_planifiee(fabrique_session, intervalle_s: float) -> None:
    """Tâche de fond (COLLECTE_AUTO) : jamais d'exception qui l'arrêterait."""
    while True:
        try:
            lancees = await asyncio.to_thread(passe_planifiee, fabrique_session)
            if lancees:
                logger.info("Collecte planifiée : %d source(s) exécutée(s)", lancees)
        except Exception:
            logger.exception("Passe de collecte planifiée en échec")
        await asyncio.sleep(intervalle_s)
