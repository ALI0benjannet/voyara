"""Indicateurs de qualité et de fraîcheur de la collecte, par source (lot 6).

Calculés à partir des tables du socle (`sources_donnees`, `collectes`, `offres_importees`) et des tables du
catalogue (provenance `source_id`, `collecte_le`, `valide_jusqu_au`), sans réseau ni écriture :

- **fraîcheur** : dernière collecte réussie et son âge ; âge moyen, médian et maximal des offres publiées
  encore actives (instant − `collecte_le`) ;
- **retard** : une source active est « en retard » si aucune collecte n'a réussi depuis plus de
  2 × `frequence_min` (depuis sa création si elle n'a jamais réussi). Une source inactive ne l'est jamais ;
- **taux de rejet** et **taux de doublons** sur la fenêtre : Σ rejetées / Σ lues, Σ doublons / Σ lues
  (`lues` compte aussi les éléments écartés par le connecteur) ; motifs des offres actuellement rejetées,
  regroupés par famille ;
- **offres expirées** : lignes du catalogue de la source dont `valide_jusqu_au` est passée (et non
  `collectes.expirees`, qui compte toutes les sources à la fois) ;
- **doublons entre canaux** : même empreinte (`offres_importees.empreinte`, offres non rejetées) chez des
  sources de canaux différents (partenaire, api, scraping).

Utilisé par la route admin `GET /api/v1/collecte/indicateurs` et par `scripts/indicateurs_collecte.py`.
"""

import re
import statistics
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.collecte.modeles import Collecte, OffreImportee, SourceDonneesModele
from app.models import Activity, CarRental, Flight, Stay, Transfer

MODELES = (Activity, Stay, Flight, CarRental, Transfer)
FACTEUR_RETARD = 2  # en retard au-delà de 2 × frequence_min sans collecte réussie
NB_MOTIFS = 5


def _actif(modele):
    """Même drapeau que l'expiration du pipeline (`pipeline.expirer`)."""
    return {Stay: Stay.actif.is_(True), Transfer: Transfer.actif.is_(True), CarRental: CarRental.disponible.is_(True),
            Flight: Flight.places_disponibles > 0, Activity: Activity.statut == "publiee"}[modele]


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _heures(delta: timedelta) -> float:
    return round(delta.total_seconds() / 3600, 1)


def famille_motif(motif: str) -> str:
    """Motif sans ses valeurs : « prix de 9999 DT hors des bornes pour un(e) séjour (20–3000 DT par nuit) » →
    « prix de N DT hors des bornes pour un(e) séjour » ; « champs manquants pour un(e) sejour : type » →
    « champs manquants pour un(e) sejour » ; « objet : prix promo (120.0 DT) supérieur ou égal au prix normal
    (100.0 DT) » → « prix promo supérieur ou égal au prix normal »."""
    tete, _, reste = motif.partition(" : ")
    texte = reste if tete == "objet" and reste else tete  # « objet : … » : erreur du contrat sur toute l'offre
    texte = re.sub(r"\([^)]*\d[^)]*\)", "", texte)  # valeurs entre parenthèses, pas « un(e) »
    texte = re.sub(r"\d+(?:[.,]\d+)?", "N", texte)
    return re.sub(r"\s+", " ", texte).strip()


@dataclass
class IndicateursSource:
    source_id: int
    nom: str
    canal: str
    actif: bool
    confiance: str
    frequence_min: int
    derniere_collecte: str | None = None
    dernier_statut: str | None = None
    derniere_reussie: str | None = None
    age_derniere_reussie_h: float | None = None
    en_retard: bool = False
    motif_retard: str | None = None
    collectes: int = 0
    collectes_en_erreur: int = 0
    lues: int = 0
    rejetees: int = 0
    doublons: int = 0
    taux_rejet: float | None = None
    taux_doublons: float | None = None
    motifs_rejet: list[dict[str, Any]] = field(default_factory=list)
    offres_publiees: int = 0
    age_moyen_offres_h: float | None = None
    age_median_offres_h: float | None = None
    age_max_offres_h: float | None = None
    offres_expirees: int = 0
    doublons_entre_canaux: int = 0


def ages_des_offres(db: Session, source_id: int, instant: datetime) -> list[float]:
    """Âge (heures) de chaque offre publiée encore active de la source."""
    ages = []
    for modele in MODELES:
        for collecte_le in db.scalars(select(modele.collecte_le).where(
                modele.source_id == source_id, modele.collecte_le.is_not(None), _actif(modele))):
            ages.append(_heures(instant - _aware(collecte_le)))
    return ages


def offres_expirees(db: Session, source_id: int, instant: datetime) -> int:
    total = 0
    for modele in MODELES:
        total += len(db.scalars(select(modele.id).where(
            modele.source_id == source_id, modele.valide_jusqu_au.is_not(None),
            modele.valide_jusqu_au <= instant)).all())
    return total


def doublons_entre_canaux(db: Session, source_ids: set[int] | None = None) -> tuple[list[dict[str, Any]], Counter]:
    """Paires de canaux qui partagent des empreintes, et nombre d'offres de chaque source concernées."""
    par_empreinte: dict[str, set[tuple[int, str]]] = defaultdict(set)
    requete = (select(OffreImportee.empreinte, OffreImportee.source_id, SourceDonneesModele.canal)
               .join(SourceDonneesModele, SourceDonneesModele.id == OffreImportee.source_id)
               .where(OffreImportee.etat != "rejetee"))
    if source_ids is not None:
        requete = requete.where(OffreImportee.source_id.in_(source_ids))
    for emp, source_id, canal in db.execute(requete):
        par_empreinte[emp].add((source_id, canal))
    paires: Counter = Counter()
    par_source: Counter = Counter()
    for presences in par_empreinte.values():
        canaux = sorted({c for _, c in presences})
        if len(canaux) < 2:
            continue
        for i, a in enumerate(canaux):
            for b in canaux[i + 1:]:
                paires[(a, b)] += 1
        for source_id, _ in presences:
            par_source[source_id] += 1
    lignes = [{"canal_a": a, "canal_b": b, "offres_communes": n} for (a, b), n in sorted(paires.items())]
    return lignes, par_source


def calculer(db: Session, instant: datetime | None = None, fenetre_jours: int = 7,
             source_ids: set[int] | None = None) -> dict[str, Any]:
    """Indicateurs des sources (toutes, ou `source_ids`) à `instant` (maintenant par défaut), collectes de la
    fenêtre. Seules les collectes commencées avant `instant` sont vues (indicateurs « à un instant donné »)."""
    instant = _aware(instant) or datetime.now(UTC)
    debut_fenetre = instant - timedelta(days=fenetre_jours)
    paires, entre_canaux = doublons_entre_canaux(db, source_ids)
    sources = []
    requete = select(SourceDonneesModele).order_by(SourceDonneesModele.id)
    if source_ids is not None:
        requete = requete.where(SourceDonneesModele.id.in_(source_ids))
    for s in db.scalars(requete):
        ind = IndicateursSource(source_id=s.id, nom=s.nom, canal=s.canal, actif=s.actif, confiance=s.confiance,
                                frequence_min=s.frequence_min, doublons_entre_canaux=entre_canaux[s.id])
        derniere = db.scalar(select(Collecte).where(Collecte.source_id == s.id, Collecte.debut <= instant)
                             .order_by(Collecte.debut.desc()).limit(1))
        reussie = db.scalar(select(Collecte).where(Collecte.source_id == s.id, Collecte.statut == "ok",
                                                   Collecte.debut <= instant)
                            .order_by(Collecte.debut.desc()).limit(1))
        if derniere is not None:
            ind.derniere_collecte, ind.dernier_statut = _aware(derniere.debut).isoformat(), derniere.statut
        reference = _aware(reussie.debut) if reussie is not None else _aware(s.cree_le)
        if reussie is not None:
            ind.derniere_reussie = reference.isoformat()
            ind.age_derniere_reussie_h = _heures(instant - reference)
        if s.actif and reference is not None and instant - reference > timedelta(
                minutes=FACTEUR_RETARD * s.frequence_min):
            ind.en_retard = True
            depuis = "aucune collecte réussie depuis" if reussie is not None else "jamais réussie, créée il y a"
            ind.motif_retard = (f"{depuis} {_heures(instant - reference):g} h (attendu : toutes les "
                                f"{s.frequence_min / 60:g} h)")

        for c in db.scalars(select(Collecte).where(Collecte.source_id == s.id, Collecte.debut > debut_fenetre,
                                                   Collecte.debut <= instant)):
            ind.collectes += 1
            ind.collectes_en_erreur += c.statut == "erreur"
            ind.lues, ind.rejetees, ind.doublons = ind.lues + c.lues, ind.rejetees + c.rejetees, ind.doublons + c.doublons
        if ind.lues:
            ind.taux_rejet, ind.taux_doublons = round(ind.rejetees / ind.lues, 3), round(ind.doublons / ind.lues, 3)
        motifs = Counter(famille_motif(m) for m in db.scalars(select(OffreImportee.motif_rejet).where(
            OffreImportee.source_id == s.id, OffreImportee.etat == "rejetee", OffreImportee.motif_rejet.is_not(None))))
        ind.motifs_rejet = [{"famille": f, "offres": n} for f, n in motifs.most_common(NB_MOTIFS)]

        ages = ages_des_offres(db, s.id, instant)
        ind.offres_publiees = len(ages)
        if ages:
            ind.age_moyen_offres_h = round(statistics.fmean(ages), 1)
            ind.age_median_offres_h = round(statistics.median(ages), 1)
            ind.age_max_offres_h = max(ages)
        ind.offres_expirees = offres_expirees(db, s.id, instant)
        sources.append(ind)

    lues, rejetees = sum(i.lues for i in sources), sum(i.rejetees for i in sources)
    return {
        "instant": instant.isoformat(),
        "fenetre_jours": fenetre_jours,
        "sources": [asdict(i) for i in sources],
        "doublons_entre_canaux": paires,
        "resume": {
            "sources": len(sources),
            "sources_actives": sum(i.actif for i in sources),
            "sources_en_retard": [i.nom for i in sources if i.en_retard],
            "collectes": sum(i.collectes for i in sources),
            "collectes_en_erreur": sum(i.collectes_en_erreur for i in sources),
            "taux_rejet": round(rejetees / lues, 3) if lues else None,
            "offres_publiees": sum(i.offres_publiees for i in sources),
            "offres_expirees": sum(i.offres_expirees for i in sources),
            "offres_communes_entre_canaux": sum(p["offres_communes"] for p in paires),
        },
    }
