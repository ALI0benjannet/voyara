"""Module 3 : recommandation Top N activités + Top N hébergements + Top 3 transport.

Déroulé de `Recommandeur.recommander` (aucun LLM) :
1. en parallèle : recherche hybride de l'étape 5 (activités puis hébergements, chacun avec son
   filtre `sources`, jamais un classement commun avec les POI) et météo lue dans le cache (thread),
   recherche du transport en direct dans catalog (étape 5) ;
2. notes des activités candidates : un seul appel groupé à review ;
3. classement du transport (Top 1 imposé par la priorité), coût des Top 1 → budget restant ;
4. `classer` (pur, sans entrée-sortie) : filtres durs, composantes, score pondéré, MMR, raisons.
Chaque source externe a son délai et se dégrade proprement (critère non applicable + avertissement).
"""

import asyncio
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from sqlalchemy.orm import Session

from app.clients.review import ClientReview, ReviewIndisponible
from app.collecte import distance_km
from app.nlu.schemas import DemandeVoyage
from app.recherche.demande import langue_affichage
from app.recherche.moteur import MoteurRecherche
from app.recherche.schemas import Filtres
from app.recommandation import criteres as cr
from app.recommandation.budget import EtatBudget, calculer_budget, nombre_personnes
from app.recommandation.diversite import mmr, similarite_activites, similarite_hebergements
from app.recommandation.meteo_cache import resume_meteo
from app.recommandation.parametres import Parametres
from app.recommandation.raisons import generer_raisons
from app.recommandation.requete import requete_activites, requete_hebergements, villes
from app.transport.classement import classer_transport, cout_top1
from app.transport.criteres import deriver_recherches
from app.transport.service import ServiceTransport
from app.villes import trouver_ville

logger = logging.getLogger(__name__)

AVERT_REVIEW = "notes des voyageurs indisponibles (service review) : critère « note » ignoré"
# Moins de candidats que ce seuil avec le filtre par ville → recherche dans un rayon autour de la destination.
SEUIL_REPLI_RAYON = 3
RAYON_REPLI_KM = 30.0
AVERT_SANS_DESTINATION ="destination inconnue : recherche dans toutes les villes, sans critère de distance"


@dataclass
class Contexte:
    """Tout ce que le classement utilise, déjà collecté (le classement lui-même est pur)."""

    demande: DemandeVoyage
    activites: list[dict[str, Any]]
    hebergements: list[dict[str, Any]]
    budget: EtatBudget
    meteo: cr.ResumeMeteo | None = None
    notes: dict[int, dict] | None = None   # None : review indisponible
    avertissements: list[str] = field(default_factory=list)


def _centre(ville: str | None) -> tuple[float, float, str] | None:
    if not ville:
        return None
    try:
        v = trouver_ville(ville)
    except ValueError:
        return None
    return v.latitude, v.longitude, f"centre:{v.nom}"


def _distance(doc: dict[str, Any], ref: tuple[float, float, str] | None) -> float | None:
    if ref is None or doc.get("latitude") is None or doc.get("longitude") is None:
        return None
    return distance_km(ref[0], ref[1], doc["latitude"], doc["longitude"])


def _rrf_max(docs: list[dict[str, Any]]) -> float | None:
    valeurs = [d["scores"]["rrf"] for d in docs if d.get("scores", {}).get("rrf") is not None]
    return max(valeurs) if valeurs else None


def _sortie(doc: dict[str, Any], score: float, detail: dict, raisons: dict, redondance: float, rang: int) -> dict:
    return {"rang": rang, "source": doc["source"], "source_id": doc["source_id"], "titre": doc["titre"],
            "ville": doc.get("ville"), "type": doc.get("type"), "prix": doc.get("prix"), "devise": "DT",
            "latitude": doc.get("latitude"), "longitude": doc.get("longitude"), "lien": doc.get("lien"),
            "score": score, "composantes": detail, "raisons": raisons, "rang_recherche": doc["rang"],
            "redondance_mmr": redondance,
            "attributs": {k: v for k, v in (doc.get("attributs") or {}).items() if k != "photo"}}


def classer(ctx: Contexte, p: Parametres, k_activites: int = 5, k_hebergements: int = 5,
            avec_mmr: bool = True) -> dict[str, Any]:
    """Classement pur : mêmes entrées → même sortie (testé seul, et rejoué par l'ablation)."""
    d, b, c = ctx.demande, ctx.budget, p.criteres
    nb = nombre_personnes(d)
    exclus = {"capacite": 0, "adultes_uniquement": 0, "mobilite_reduite": 0}

    # --- Hébergements ---------------------------------------------------------------------------
    rrf_h = _rrf_max(ctx.hebergements)
    notes_h = []
    for doc in ctx.hebergements:
        a = doc.get("attributs") or {}
        motif = cr.exclusion_hebergement(a, d, nb)
        if motif:
            exclus[motif] += 1
            continue
        ref = _centre(doc.get("ville") if doc.get("ville") in villes(d) else d.destination)
        comp = {"pertinence": cr.pertinence(doc["scores"].get("rrf"), doc["rang"], rrf_h),
                "prix": cr.prix(doc.get("prix"), b.cible_nuit_dt),
                "profil": cr.profil(a.get("equipements") or [], d),
                "distance": cr.distance(_distance(doc, ref), c.distance_echelle_km, ref[2] if ref else None),
                "etoiles": cr.etoiles(a.get("etoiles"))}
        score, detail = cr.agreger(comp, p.poids_hebergements)
        notes_h.append((doc, score, detail))
    notes_h.sort(key=lambda t: (-t[1], t[0]["rang"]))
    if avec_mmr:
        choisis_h = mmr(notes_h, lambda t: t[1], lambda x, y: similarite_hebergements(x[0], y[0], p.mmr),
                        k_hebergements, p.mmr.lambda_)
    else:
        choisis_h = [(t, 0.0) for t in notes_h[:k_hebergements]]
    hebergements = [_sortie(doc, s, det, generer_raisons(det, "hebergement", c.mise_en_garde_seuil), red, r)
                    for r, ((doc, s, det), red) in enumerate(choisis_h, 1)]

    # Référence des distances d'activités : l'hébergement proposé en tête, sinon le centre-ville.
    if hebergements and hebergements[0]["latitude"] is not None:
        h = hebergements[0]
        reference = (h["latitude"], h["longitude"], f"hebergement:{h['titre']}")
    else:
        reference = _centre(d.destination)

    # --- Activités -----------------------------------------------------------------------------
    rrf_a = _rrf_max(ctx.activites)
    notes_actives = bool(ctx.notes) and any(s.get("nb_avis") for s in ctx.notes.values())
    if notes_actives:
        total = sum(s["nb_avis"] for s in ctx.notes.values())
        moyenne_globale = sum(s["moyenne"] * s["nb_avis"] for s in ctx.notes.values()) / total
    notes_a = []
    for doc in ctx.activites:
        a = doc.get("attributs") or {}
        comp_marche, exclure = cr.marche(a.get("niveau_marche"), d, c.marche_penalite)
        if exclure:
            exclus["mobilite_reduite"] += 1
            continue
        comp = {"pertinence": cr.pertinence(doc["scores"].get("rrf"), doc["rang"], rrf_a),
                "themes": cr.themes(a.get("themes") or [], d.preferences),
                "prix": cr.prix(doc.get("prix"), b.cible_activite_dt),
                "public": cr.public(a.get("public") or [], d),
                "marche": comp_marche,
                "distance": cr.distance(_distance(doc, reference), c.distance_echelle_km,
                                        reference[2] if reference else None),
                "moment": cr.moment(a.get("moment_ideal"), d),
                "meteo": cr.meteo(a.get("interieur"), a.get("themes") or [], ctx.meteo, c.plage_temp_min),
                "note": (cr.note(ctx.notes.get(doc["source_id"]), c.note_lissage_m, moyenne_globale)
                         if notes_actives else cr.NA)}
        score, detail = cr.agreger(comp, p.poids_activites)
        notes_a.append((doc, score, detail))
    notes_a.sort(key=lambda t: (-t[1], t[0]["rang"]))
    if avec_mmr:
        choisis_a = mmr(notes_a, lambda t: t[1], lambda x, y: similarite_activites(x[0], y[0], p.mmr),
                        k_activites, p.mmr.lambda_)
    else:
        choisis_a = [(t, 0.0) for t in notes_a[:k_activites]]
    activites = [_sortie(doc, s, det, generer_raisons(det, "activite", c.mise_en_garde_seuil), red, r)
                 for r, ((doc, s, det), red) in enumerate(choisis_a, 1)]

    avertissements = []
    if ctx.hebergements and not notes_h and exclus["capacite"]:
        avertissements.append(f"aucun hébergement du catalogue n'accueille {nb} personnes : "
                              "prévoir plusieurs logements")
    return {"activites": activites, "hebergements": hebergements, "exclus": exclus,
            "avertissements": avertissements, "notes_actives": notes_actives}


class Recommandeur:
    def __init__(self, recherche: MoteurRecherche, parametres: Parametres, transport: ServiceTransport | None = None,
                 review: ClientReview | None = None, fabrique_session: Callable[[], Session] | None = None):
        self.recherche = recherche
        self.parametres = parametres
        self.transport = transport
        self.review = review
        self.fabrique_session = fabrique_session

    def _collecter(self, db: Session, demande: DemandeVoyage, langue: str, aujourd_hui: date | None):
        """Partie synchrone (base `voyara_ai`), exécutée dans un thread."""
        p = self.parametres
        avertissements: list[str] = []
        liste_villes = villes(demande)
        try:
            base = Filtres(villes=liste_villes)
        except ValueError:
            base, liste_villes = Filtres(), []
        if not liste_villes:
            avertissements.append(AVERT_SANS_DESTINATION)
        req_a, req_h = requete_activites(demande), requete_hebergements(demande)
        resultats = {}
        for source, requete in (("activite", req_a), ("hebergement", req_h)):
            res = self.recherche.rechercher(db, requete, base.model_copy(update={"sources": [source]}),
                                            k=p.recherche.candidats, langue=langue)
            centre = _centre(demande.destination)
            # Une destination sans offre rattachée à son nom (Sidi Bou Saïd, Carthage : offres classées à
            # Tunis) : repli sur un rayon autour de la destination, signalé.
            if len(res["resultats"]) < SEUIL_REPLI_RAYON and centre is not None:
                autour = Filtres(latitude=centre[0], longitude=centre[1], rayon_km=RAYON_REPLI_KM, sources=[source])
                res = self.recherche.rechercher(db, requete, autour, k=p.recherche.candidats, langue=langue)
                avertissements.append(f"peu d'offres ({source}) rattachées à {demande.destination} : "
                                      f"recherche élargie à {RAYON_REPLI_KM:.0f} km")
            resultats[source] = res
        res_a, res_h = resultats["activite"], resultats["hebergement"]
        jours = demande.duree_jours or (demande.nb_nuits + 1 if demande.nb_nuits else 1)
        meteo, avert_meteo = resume_meteo(db, demande.destination, demande.date_debut, jours, p.criteres.pluie_mm,
                                          p.criteres.pluie_code_wmo, aujourd_hui, self.fabrique_session)
        if avert_meteo:
            avertissements.append(avert_meteo)
        for a in res_a["avertissements"] + res_h["avertissements"]:
            if a not in avertissements:
                avertissements.append(a)
        return req_a, req_h, res_a, res_h, meteo, avertissements

    async def _transport(self, db_aeroports: dict[str, str], demande: DemandeVoyage):
        recherches, manquants, avert = deriver_recherches(demande, db_aeroports)
        if not recherches:
            return [], manquants, avert
        resultats = await self.transport.executer(recherches, taille=10)
        return resultats, manquants, avert

    async def recommander(self, db: Session, demande: DemandeVoyage, aeroports: dict[str, str] | None = None,
                          k_activites: int = 5, k_hebergements: int = 5, avec_transport: bool = True,
                          langue: str | None = None, aujourd_hui: date | None = None) -> dict[str, Any]:
        debut = time.perf_counter()
        p = self.parametres
        langue = langue or langue_affichage(demande)
        besoin = any(getattr(demande.besoins_transport, t) == "oui" for t in ("vol", "voiture", "transfert"))
        tache_transport = None
        if avec_transport and besoin and self.transport is not None:
            tache_transport = asyncio.create_task(self._transport(aeroports or {}, demande))

        req_a, req_h, res_a, res_h, meteo, avertissements = await asyncio.to_thread(
            self._collecter, db, demande, langue, aujourd_hui)

        notes: dict[int, dict] | None = {}
        if self.review is not None and res_a["resultats"]:
            try:
                notes = await self.review.notes([r["source_id"] for r in res_a["resultats"]])
            except ReviewIndisponible as exc:
                logger.warning("%s", exc)
                notes = None
                avertissements.append(AVERT_REVIEW)

        transport: list[dict[str, Any]] = []
        if tache_transport is not None:
            resultats, manquants, avert = await tache_transport
            transport = classer_transport(resultats, demande, p.transport)
            avertissements += [a for a in avert if a not in avertissements]
            if manquants:
                avertissements.append("transport : informations manquantes (" + ", ".join(manquants) + ")")
            avertissements += [t["avertissement"] for t in transport if t["avertissement"]]

        budget = calculer_budget(demande, p.budget, cout_top1(transport))
        avertissements += budget.avertissements
        ctx = Contexte(demande, res_a["resultats"], res_h["resultats"], budget, meteo, notes, avertissements)
        resultat = classer(ctx, p, k_activites, k_hebergements)
        return {
            "requetes": {"activites": req_a, "hebergements": req_h},
            "activites": resultat["activites"], "hebergements": resultat["hebergements"],
            "transport": transport, "budget": budget.vers_dict(),
            "meteo": (vars(meteo) | {"part_pluie": round(meteo.part_pluie, 2)}) if meteo else None,
            "exclus": resultat["exclus"],
            "nb_candidats": {"activites": len(res_a["resultats"]), "hebergements": len(res_h["resultats"])},
            "mode_recherche": res_a["mode_effectif"],
            "avertissements": avertissements + resultat["avertissements"],
            "parametres_version": p.version,
            "latence_ms": round((time.perf_counter() - debut) * 1000),
        }
