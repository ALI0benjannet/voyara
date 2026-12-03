"""Construction d'un itinéraire de bout en bout (étape 7, lot O3).

Enchaîne les modules existants sans recopier leur logique :

1. candidats : activités classées (étape 6) et Top-3 de chaque transport demandé (étape 6), via une
   `SourceCandidats` (lot A2) ; Top-3 des hébergements de la recommandation (étape 6), via une
   `SourceHebergement`. Hébergement retenu : le mieux classé qui est compatible avec le groupe ET qui
   laisse dans le budget au moins une activité par jour ; si aucun ne convient, le moins cher
   (`choisir_hebergement`) ;
2. planning : `Planificateur.planifier` (solveur O2, ou `PlanificateurSimule` en attendant) ;
3. budget : si le plafond est dépassé, `relaxation.assouplir` (lot O1) choisit les leviers, puis le
   planificateur est rappelé avec ces choix (vol imposé, voiture retirée, activités retirées), pour
   que le planning et le budget viennent toujours du planificateur.

Aucune erreur pour un budget trop faible : un avertissement chiffré. Seule l'absence de candidats
d'activités lève `SourceIndisponible` (l'endpoint répond alors 503). Ce module n'a aucune dépendance
FastAPI : l'outil `construire_itineraire` de l'agent (lot A1) peut l'appeler tel quel.
"""

import asyncio
import logging
import statistics
import time
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass, field, replace
from typing import Any, Protocol

from app.agent.planification import (
    ContextePlanification,
    Planificateur,
    SourceCandidats,
    SourceCandidatsReelle,
    TypeTransport,
    id_offre,
    nom_offre,
    type_de_cle,
)
from app.agent.simulation import PlanificateurSimule
from app.config import Settings
from app.config import settings as settings_defaut
from app.itineraire.budget import (
    ChoixVoyage,
    calculer_budget,
    cout_activite,
    depassement,
    nb_nuits,
    nb_personnes,
    plafond_budget,
)
from app.itineraire.lieux_etapes import Aeroports, nommer_etapes
from app.itineraire.modeles import Itineraire
from app.itineraire.relaxation import OptionsAssouplissement, assouplir
from app.itineraire.schemas import EtatSource
from app.nlu.schemas import DemandeVoyage

logger = logging.getLogger(__name__)

PREFIXE_INSUFFISANT = "budget insuffisant même assoupli"
# Statuts d'une recherche de l'étape 5 qui empêchent de proposer ce transport (motif repris en avertissement).
STATUTS_TRANSPORT_EN_ECHEC = ("indisponible", "lieu_inconnu", "requete_invalide")
AVERT_TRANSPORT_INDISPONIBLE = "transport indisponible : itinéraire construit sans vols, voiture ni transferts"
AVERT_HEBERGEMENT_INDISPONIBLE = "hébergement indisponible : non inclus dans l'itinéraire ni dans le budget"
AVERT_HEBERGEMENT_AUCUN = ("aucun hébergement compatible avec la taille du groupe : non inclus dans "
                           "l'itinéraire ni dans le budget")
AVERT_HEBERGEMENT_MOINS_CHER = ("aucun des hébergements proposés ne laisse dans le budget au moins une "
                                "activité par jour : le moins cher est retenu")


class SourceIndisponible(Exception):
    """Les candidats d'activités n'ont pas pu être obtenus : aucun itinéraire utile possible."""


class SourceHebergement(Protocol):
    async def hebergements(self, demande: DemandeVoyage, k: int) -> list[dict[str, Any]]:
        """Hébergements classés (format `Recommandation` de l'étape 6), du mieux au moins bien classé."""
        ...


class SourceHebergementReelle:
    """Top-k hébergements du `Recommandeur` (étape 6). La recommandation écarte déjà les capacités trop
    petites (filtre dur) ; `construire` le revérifie."""

    def __init__(self, recommandeur: Any, fabrique_session: Callable[[], AbstractContextManager]):
        self.recommandeur = recommandeur
        self.fabrique_session = fabrique_session

    async def hebergements(self, demande: DemandeVoyage, k: int) -> list[dict[str, Any]]:
        with self.fabrique_session() as db:
            resultat = await self.recommandeur.recommander(db, demande, {}, k_activites=0, k_hebergements=k,
                                                           avec_transport=False)
        return list(resultat["hebergements"])


class SourceCandidatsItineraire(SourceCandidatsReelle):
    """`SourceCandidatsReelle` (lot A2) + `transport_detaille`, qui garde le statut et le motif de chaque
    recherche de transport (`indisponible`, `vide`, `lieu_inconnu`…). `transport` reste celle d'A2 :
    l'agent n'est pas touché. Même logique que la classe parente (étape 5 puis classement de l'étape 6)."""

    async def transport_detaille(self, demande: DemandeVoyage, types: list[TypeTransport]
                                 ) -> tuple[dict[str, list[dict[str, Any]]], list[dict[str, Any]]]:
        from app.transport.classement import classer_transport
        from app.transport.criteres import RequeteTransport
        from app.transport.routes import executer_transport

        if self.recommandeur.transport is None:
            return {}, [{"cle": t, "type": t, "statut": "indisponible",
                         "avertissement": "service transport non configuré"} for t in types]
        with self.fabrique_session() as db:
            reponse = await executer_transport(self.recommandeur.transport, db,
                                               RequeteTransport(demande=demande, types=list(types)))
        classement = classer_transport(reponse.recherches, demande, self.recommandeur.parametres.transport)
        options = {c["cle"]: c["options"] for c in classement if c["options"]}
        etats = [{"cle": c["cle"], "type": c["type"], "statut": c["statut"], "avertissement": c["avertissement"]}
                 for c in classement]
        return options, etats


@dataclass
class OptionsConstruction:
    k_activites: int = 10
    avec_transport: bool = True
    avec_hebergement: bool = True
    k_hebergements: int = 3


@dataclass
class ResultatConstruction:
    itineraire: Itineraire
    contexte: ContextePlanification
    planificateur: str
    temps_calcul_ms: int
    assoupli: bool = False
    leviers: list[str] = field(default_factory=list)
    sources: dict[str, EtatSource] = field(default_factory=dict)


# --------------------------------------------------------------------------- utilitaires


def nom_planificateur(planificateur: Any) -> str:
    return getattr(planificateur, "nom", None) or type(planificateur).__name__


def types_transport(demande: DemandeVoyage) -> list[TypeTransport]:
    """Recherches de transport à lancer : les besoins « oui », comme à l'étape 6."""
    besoins = demande.besoins_transport
    return [t for t in ("vol", "voiture", "transfert") if getattr(besoins, t) == "oui"]


def hebergement_compatible(hebergement: dict[str, Any] | None, personnes: int) -> bool:
    if not hebergement or hebergement.get("prix") is None:
        return False
    capacite = (hebergement.get("attributs") or {}).get("capacite")
    return capacite is None or capacite >= personnes


def _montant(valeur: float) -> str:
    return f"{valeur:,.2f}".replace(",", " ").replace(".", ",") + " DT"


def etapes(itineraire: Itineraire) -> list[Any]:
    return [e for j in itineraire.jours for c in j.creneaux for e in c.etapes]


def sejour_de(hebergement: dict[str, Any] | None) -> dict[str, Any] | None:
    """Hébergement de la recommandation → offre au format de `budget.cout_hebergement`."""
    if not hebergement:
        return None
    return {"prix_nuit": hebergement.get("prix") or 0.0,
            "capacite": (hebergement.get("attributs") or {}).get("capacite")}


def choisir_hebergement(itineraire: Itineraire, contexte: ContextePlanification, demande: DemandeVoyage,
                        hebergements: list[dict[str, Any]], config: Settings = settings_defaut
                        ) -> tuple[dict[str, Any] | None, bool]:
    """(hébergement retenu, vrai s'il a fallu prendre le moins cher).

    Règle d'équipe (01/12/2026) : parmi les hébergements compatibles, dans l'ordre de la recommandation,
    le premier qui laisse dans le budget **au moins une activité par jour**. Test : l'itinéraire déjà
    planifié, sans aucune activité payante, avec cet hébergement, + une réserve de `jours × coût d'une
    activité au prix médian des candidates` (pour tout le groupe) ne dépasse pas le plafond. Sans
    plafond, le mieux classé. Si aucun ne convient, le moins cher (la relaxation avertira).

    Raison : la règle précédente (« laisse le budget atteignable ») retenait l'hôtel le mieux classé
    même quand il ne laissait de place à aucune activité : à 1 500 DT, famille de 4, l'appel réel
    gardait 2 activités en 3 jours."""
    if not hebergements:
        return None, False
    plafond, _ = plafond_budget(demande)
    if plafond is None:
        return hebergements[0], False
    adultes, enfants, _ = nb_personnes(demande)
    base = choix_depuis_itineraire(itineraire, contexte, demande)
    gratuites = [a for a in base.activites if cout_activite(a, adultes, enfants) <= 0]
    reserve = reserve_activites(itineraire, contexte, adultes, enfants)
    for h in hebergements:
        minimal, _ = calculer_budget(demande, replace(base, sejour=sejour_de(h), activites=gratuites), config)
        if minimal.montant_soumis_au_budget + reserve <= plafond:
            return h, False
    return min(hebergements, key=lambda h: float(h.get("prix") or 0.0)), True


def reserve_activites(itineraire: Itineraire, contexte: ContextePlanification, adultes: int, enfants: int) -> float:
    """Budget d'une activité par jour au prix médian des activités candidates, pour tout le groupe."""
    prix = [float(c.get("prix") or 0.0) for c in contexte.candidats_activites]
    if not prix:
        return 0.0
    return round(len(itineraire.jours) * cout_activite({"prix": statistics.median(prix)}, adultes, enfants), 2)


def resume_hebergement(hebergement: dict[str, Any] | None) -> dict[str, Any] | None:
    """Hébergement retenu, tel qu'affiché au voyageur (nom, id, prix par nuit, lien de la page)."""
    if not hebergement:
        return None
    return {"source_id": hebergement.get("source_id"), "titre": hebergement.get("titre"),
            "prix_nuit": hebergement.get("prix"), "capacite": (hebergement.get("attributs") or {}).get("capacite"),
            "lien": hebergement.get("lien"), "latitude": hebergement.get("latitude"),
            "longitude": hebergement.get("longitude")}


def resume_transport(transport: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Offres de transport retenues (clé, type, id, nom, numéro de vol, horaires, prix total)."""
    sortie = []
    for cle in sorted(transport):
        offre = transport[cle]
        segments = offre.get("segments") or []
        numeros = [s.get("numero_vol") for s in segments if s.get("numero_vol")]
        sortie.append({"cle": cle, "type": type_de_cle(cle), "id": id_offre(offre), "nom": nom_offre(offre),
                       "numero_vol": " + ".join(numeros) or None, "categorie": offre.get("categorie"),
                       "depart_le": offre.get("depart_le"), "arrivee_le": offre.get("arrivee_le"),
                       "prix_total": offre.get("prix_total")})
    return sortie


def choix_depuis_itineraire(itineraire: Itineraire, contexte: ContextePlanification,
                            demande: DemandeVoyage) -> ChoixVoyage:
    """Ce que l'itinéraire a retenu, au format attendu par `budget` et `relaxation` (lot O1).

    Les prix viennent des offres et des candidats (faits du catalogue), pas d'un recalcul : pour
    `PlanificateurSimule`, `calculer_budget` de ce choix redonne exactement `itineraire.budget` (testé)."""
    transport = itineraire.transport
    voiture = next((o for c, o in transport.items() if type_de_cle(c) == "voiture"), None)
    adultes, enfants, _ = nb_personnes(demande)
    personnes = max(adultes + enfants, 1)
    activites, repas, km = [], [], 0.0
    for etape in etapes(itineraire):
        if etape.type == "activite":
            candidat = contexte.candidat(etape.source_id) or {}
            activites.append({"id": etape.source_id, "titre": candidat.get("titre"),
                              "prix": candidat.get("prix", etape.cout_estime_dt),
                              "prix_enfant": candidat.get("prix_enfant"), "score": candidat.get("score")})
            km += etape.distance_depuis_precedent_km or 0.0
        elif etape.type == "repas":
            repas.append({"prix_moyen": etape.cout_estime_dt / personnes})
    return ChoixVoyage(vol_aller=transport.get("vol_aller"), vol_retour=transport.get("vol_retour"),
                       voiture=voiture, transferts=[o for c, o in transport.items() if type_de_cle(c) == "transfert"],
                       sejour=sejour_de(contexte.hebergement), activites=activites, repas=repas,
                       km_voiture=km if voiture else 0.0, km_taxi=0.0 if voiture else km)


def options_assouplissement(contexte: ContextePlanification, km: float) -> OptionsAssouplissement:
    """Alternatives de `relaxation` tirées du Top-3 du contexte."""
    options = contexte.options_transport

    def offres(cle: str) -> list[dict[str, Any]]:
        return [o["offre"] for o in options.get(cle, []) if o.get("offre")]

    transferts = [offres(c)[0] for c in sorted(options) if type_de_cle(c) == "transfert" and offres(c)]
    return OptionsAssouplissement(vols_aller=offres("vol_aller"), vols_retour=offres("vol_retour"),
                                  transferts_sans_voiture=transferts, km_taxi_sans_voiture=km,
                                  mode_sans_voiture_possible=bool(transferts))


def contexte_assoupli(contexte: ContextePlanification, avant: ChoixVoyage, apres: ChoixVoyage) -> ContextePlanification:
    """Traduit la solution assouplie en consignes pour le planificateur : vol imposé, voiture retirée,
    seules les activités conservées restent plaçables."""
    nouveau = contexte.model_copy(deep=True)
    for cle in ("vol_aller", "vol_retour"):
        offre = getattr(apres, cle)
        if offre is not None and id_offre(offre) != id_offre(getattr(avant, cle)):
            nouveau.choix_imposes[cle] = id_offre(offre)
    if avant.voiture is not None and apres.voiture is None:
        nouveau.options_transport = {c: o for c, o in nouveau.options_transport.items() if type_de_cle(c) != "voiture"}
        nouveau.choix_imposes = {c: i for c, i in nouveau.choix_imposes.items() if type_de_cle(c) != "voiture"}
    if len(apres.activites) < len(avant.activites):
        gardees = {a["id"] for a in apres.activites}
        retirees = [c["source_id"] for c in nouveau.candidats_activites
                    if c.get("source_id") is not None and c["source_id"] not in gardees]
        nouveau.exclus = sorted(set(nouveau.exclus) | set(retirees))
    return nouveau


# --------------------------------------------------------------------------- construction


async def _avec_delai(appel, delai_s: float):
    return await asyncio.wait_for(appel, timeout=delai_s)


async def _sans_etats(appel) -> tuple[dict[str, list[dict[str, Any]]], list[dict[str, Any]]]:
    """Source sans `transport_detaille` (doublures, A2) : options seules, aucun état de recherche."""
    return await appel, []


async def _collecter(demande: DemandeVoyage, options: OptionsConstruction, source: SourceCandidats | None,
                     source_hebergement: SourceHebergement | None, config: Settings
                     ) -> tuple[ContextePlanification, list[dict[str, Any]], dict[str, EtatSource], list[str]]:
    sources: dict[str, EtatSource] = {}
    avertissements: list[str] = []
    if source is None:
        raise SourceIndisponible("recommandation des activités non configurée")

    types = types_transport(demande) if options.avec_transport else []
    taches = {"activites": source.activites(demande, options.k_activites)}
    if types:
        detaille = getattr(source, "transport_detaille", None)
        taches["transport"] = detaille(demande, types) if detaille else _sans_etats(source.transport(demande, types))
    if options.avec_hebergement and source_hebergement is not None and nb_nuits(demande) > 0:
        taches["hebergement"] = source_hebergement.hebergements(demande, options.k_hebergements)
    resultats = await asyncio.gather(*(_avec_delai(t, config.ITINERAIRE_DELAI_SOURCES_S) for t in taches.values()),
                                     return_exceptions=True)
    obtenu = dict(zip(taches, resultats))

    activites = obtenu["activites"]
    if isinstance(activites, BaseException):
        logger.warning("Itinéraire : activités indisponibles (%r)", activites)
        raise SourceIndisponible("recommandation des activités indisponible, réessayez dans un instant")
    sources["activites"] = "ok" if activites else "aucun_resultat"
    if not activites:
        avertissements.append("aucune activité trouvée pour cette demande : planning limité aux repas et au transport")

    transport: dict[str, list[dict[str, Any]]] = {}
    if "transport" not in obtenu:
        sources["transport"] = "non_demande"
    elif isinstance(obtenu["transport"], BaseException):
        logger.warning("Itinéraire : transport indisponible (%r)", obtenu["transport"])
        sources["transport"] = "indisponible"
        avertissements.append(AVERT_TRANSPORT_INDISPONIBLE)
    else:
        transport, etats = obtenu["transport"]
        transport = transport or {}
        # Une recherche marquée « indisponible » par le service transport n'est pas une absence d'offre :
        # l'état de la source le dit et l'avertissement reprend le vrai motif (ex. « catalog indisponible »).
        indisponibles = [e for e in etats if e.get("statut") == "indisponible"]
        sources["transport"] = "indisponible" if indisponibles else ("ok" if transport else "aucun_resultat")
        signales: set[str] = set()
        for e in etats:
            if e.get("statut") in STATUTS_TRANSPORT_EN_ECHEC:
                motif = e.get("avertissement") or f"recherche {e['statut']}"
                prefixe = "transport indisponible" if e["statut"] == "indisponible" else "transport"
                avertissements.append(f"{prefixe} ({e['cle']}) : {motif}")
                signales.add(e.get("type") or type_de_cle(e["cle"]))
        for t in types:
            if t not in signales and not any(type_de_cle(c) == t for c in transport):
                avertissements.append(f"aucune offre de {t} trouvée : non incluse dans l'itinéraire")

    compatibles: list[dict[str, Any]] = []
    if "hebergement" not in obtenu:
        sources["hebergement"] = "non_demande"
    elif isinstance(obtenu["hebergement"], BaseException):
        logger.warning("Itinéraire : hébergement indisponible (%r)", obtenu["hebergement"])
        sources["hebergement"] = "indisponible"
        avertissements.append(AVERT_HEBERGEMENT_INDISPONIBLE)
    else:
        adultes, enfants, _ = nb_personnes(demande)
        compatibles = [h for h in (obtenu["hebergement"] or []) if hebergement_compatible(h, adultes + enfants)]
        if compatibles:
            sources["hebergement"] = "ok"
        else:
            sources["hebergement"] = "aucun_resultat"
            avertissements.append(AVERT_HEBERGEMENT_AUCUN)

    contexte = ContextePlanification(candidats_activites=list(activites),
                                     hebergement=compatibles[0] if compatibles else None,
                                     options_transport=transport)
    return contexte, compatibles, sources, avertissements


async def _planifier(planificateur: Planificateur, demande: DemandeVoyage, contexte: ContextePlanification,
                     config: Settings) -> tuple[Itineraire, str, list[str]]:
    """Planificateur principal ; s'il échoue ou dépasse son délai, repli sur la simulation."""
    try:
        itineraire = await asyncio.wait_for(planificateur.planifier(demande, contexte),
                                            timeout=config.ITINERAIRE_DELAI_PLANIFICATION_S)
        return itineraire, nom_planificateur(planificateur), []
    except Exception as exc:
        if isinstance(planificateur, PlanificateurSimule):
            raise
        logger.warning("Itinéraire : %s en échec (%r), repli sur la simulation", nom_planificateur(planificateur), exc)
        secours = PlanificateurSimule(getattr(planificateur, "date_reference", None), config)
        itineraire = await secours.planifier(demande, contexte)
        message = (f"planificateur {nom_planificateur(planificateur)} indisponible "
                   f"({'délai dépassé' if isinstance(exc, TimeoutError) else 'erreur'}) : repli sur la simulation")
        return itineraire, nom_planificateur(secours), [message]


async def construire(demande: DemandeVoyage, planificateur: Planificateur, source: SourceCandidats | None,
                     source_hebergement: SourceHebergement | None = None,
                     options: OptionsConstruction | None = None,
                     config: Settings = settings_defaut,
                     aeroports: Aeroports | None = None) -> ResultatConstruction:
    debut = time.perf_counter()
    options = options or OptionsConstruction()
    demande = demande.model_copy(deep=True)
    contexte, hebergements, sources, avertissements = await _collecter(demande, options, source,
                                                                       source_hebergement, config)

    itineraire, nom, avert_plan = await _planifier(planificateur, demande, contexte, config)
    avertissements += avert_plan
    if hebergements:
        retenu, moins_cher = choisir_hebergement(itineraire, contexte, demande, hebergements, config)
        if moins_cher:
            avertissements.append(AVERT_HEBERGEMENT_MOINS_CHER)
        if retenu is not contexte.hebergement:
            contexte = contexte.model_copy(update={"hebergement": retenu})
            itineraire, nom, avert_plan = await _planifier(planificateur, demande, contexte, config)
            avertissements += [a for a in avert_plan if a not in avertissements]
    leviers: list[str] = []
    messages_leviers: list[str] = []
    plafond, _ = plafond_budget(demande)

    for _ in range(config.ITINERAIRE_TOURS_ASSOUPLISSEMENT):
        if depassement(itineraire.budget, demande) <= 0:
            break
        choix = choix_depuis_itineraire(itineraire, contexte, demande)
        km = choix.km_voiture + choix.km_taxi
        solution = assouplir(demande, choix, options_assouplissement(contexte, km), config)
        if not solution.leviers:
            break  # plus aucun levier : on garde l'itinéraire, avec l'avertissement final
        leviers += [lv for lv in solution.leviers if lv not in leviers]
        messages_leviers += [m for m in solution.avertissements
                             if m.startswith("Budget de") and m not in messages_leviers]
        contexte = contexte_assoupli(contexte, choix, solution.choix)
        itineraire, nom, avert_plan = await _planifier(planificateur, demande, contexte, config)
        avertissements += [a for a in avert_plan if a not in avertissements]

    reste = depassement(itineraire.budget, demande)
    final = [a for a in itineraire.avertissements if not a.startswith(PREFIXE_INSUFFISANT)]
    final += [a for a in avertissements + messages_leviers if a not in final]
    if reste > 0:
        final.append(f"{PREFIXE_INSUFFISANT} : {_montant(reste)} au-dessus du budget de {_montant(plafond or 0.0)}")
    itineraire = itineraire.model_copy(update={"avertissements": final})
    # Étape 9 : nom et position de chaque étape, pour la frise et la carte du site (faits déjà chargés).
    itineraire = nommer_etapes(itineraire, contexte, aeroports)
    temps_ms = round((time.perf_counter() - debut) * 1000)
    return ResultatConstruction(itineraire=itineraire, contexte=contexte, planificateur=nom, temps_calcul_ms=temps_ms,
                                assoupli=bool(leviers), leviers=leviers, sources=sources)
