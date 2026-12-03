"""Modifications incrémentales de l'itinéraire (étape 8, lot A2).

Une modification part TOUJOURS de la dernière version enregistrée et crée la version suivante ;
l'ancienne reste consultable. Trois consignes du guide :

| Consigne (exemples)                         | Effet                                                     |
|---------------------------------------------|-----------------------------------------------------------|
| « je préfère moins marcher »                | `niveau_marche_max` baisse (AGENT_PAS_MARCHE), activités   |
|                                             | trop exigeantes écartées et remplacées, planning recalculé |
| « finalement pas de voiture », « des        | voiture → non, transferts → oui (Top-3 de l'étape 6),      |
| transferts »                                | taxi sur place, budget recalculé (lot O1)                  |
| « un vol plus tôt » (« … au retour »)       | option du Top-3 qui part le plus près avant le vol actuel  |

La consigne est reconnue par des règles (fr, en, ar, darija courante) : pas d'appel LLM, résultat
déterministe et testable. Le LLM de la boucle (A1) choisit l'outil et passe la phrase du voyageur.

Le recalcul (planning, distances, budget) est délégué au `Planificateur` (solveur O2, ou sa doublure)
et les nouveaux candidats à la `SourceCandidats` (étapes 5 et 6) : aucune de leurs logiques n'est
recopiée ici. Ce module ne fait que transformer la demande et le contexte, puis comparer les versions.
"""

import re
import unicodedata
import uuid
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

from app.agent.differences import Changements, differences, resume_offre
from app.agent.memoire import (
    VersionItineraire,
    VersionPerimee,
    derniere_version,
    enregistrer_version,
)
from app.agent.planification import (
    ContextePlanification,
    Planificateur,
    SourceCandidats,
    id_offre,
    type_de_cle,
)
from app.config import Settings
from app.config import settings as settings_defaut
from app.itineraire.lieux_etapes import Aeroports, nommer_etapes
from app.nlu.schemas import DemandeVoyage

TypeModification = Literal["moins_marcher", "sans_voiture", "vol_plus_tot"]
NIVEAU_MARCHE_MAX = 3  # échelle du catalogue (1 à 3)


class ModificationImpossible(Exception):
    """La consigne est comprise mais ne peut rien changer (déjà au minimum, aucun vol plus tôt…).
    Aucune version n'est créée ; le message est destiné au voyageur, via le LLM."""


class ConsigneNonReconnue(ModificationImpossible):
    """Aucune des modifications connues ne correspond à la consigne."""


class AucunItineraire(ModificationImpossible):
    """La conversation n'a encore aucune version d'itinéraire."""


# =========================================================================== consignes


@dataclass(frozen=True)
class Consigne:
    type: TypeModification
    texte: str
    cle_vol: str | None = None  # vol_aller | vol_retour pour « vol plus tôt »


def _normaliser(texte: str) -> str:
    """Minuscules, accents latins retirés (l'arabe est conservé), espaces réduits."""
    decompose = unicodedata.normalize("NFKD", texte.lower())
    sans_accents = "".join(c for c in decompose if not unicodedata.combining(c) or "؀" <= c <= "ۿ")
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", sans_accents)).strip()


_SANS_VOITURE = re.compile(
    r"(pas|plus|sans|aucune?|pas besoin)\s+(de\s+|d'une\s+|la\s+|une\s+)?(voiture|location)"
    r"|(annule[rz]?|retire[rz]?|enleve[rz]?)\s+(la\s+)?(voiture|location)"
    r"|\b(des|les|en|par)\s+transferts?\b|\btransferts? (a la place|plutot)"
    r"|no car|without (a |the )?car|(cancel|drop|remove) (the )?(car|rental)|transfers? instead"
    r"|بدون سيارة|بلا سيارة|لا (أريد|اريد) سيارة|ألغ\S* السيارة"
    r"|bla (karhba|kar?hba|voiture)|ma n?h(e|a)?b+e?ch (karhba|voiture)")
_VOL = r"(vol|avion|depart|partir|decoller|flight|plane|leave|depart|رحلة|طيارة|الطائرة|tiyara|tayara)"
_PLUS_TOT = r"(plus tot|plus matinal|avance[rz]?|earlier|sooner|أبكر|ابكر|بكري|bekri|bakri|9bal)"
_VOL_PLUS_TOT = re.compile(rf"{_VOL}.{{0,30}}{_PLUS_TOT}|{_PLUS_TOT}.{{0,30}}{_VOL}")
_RETOUR = re.compile(r"retour|rentrer|return|back home|العودة|الرجوع|rjou3|rjoo3|ro?ju3")
_MOINS_MARCHER = re.compile(
    r"moins (de )?march|marcher moins|(pas|eviter de|sans) (trop |beaucoup )?march|moins (de )?(randonnee|effort)"
    r"|fatigant|less walk|walk(ing)? less|(not|no) (too much |much )?walk|less (hiking|effort)"
    r"|مشي أقل|أقل مشي|اقل مشي|مشي اقل|بدون مشي كثير|ما (نحبش|نحب ش) نمشي"
    r"|(nemchi|nimchi|mchi) (chwaya|chwiya|9lil)|ma n?h(e|a)?b+e?ch nem?chi|bla mchi")


def interpreter_consigne(texte: str) -> Consigne | None:
    """Type de modification demandé, ou None si la consigne n'est pas reconnue."""
    t = _normaliser(texte)
    if _SANS_VOITURE.search(t):
        return Consigne("sans_voiture", texte)
    if _VOL_PLUS_TOT.search(t):
        return Consigne("vol_plus_tot", texte, "vol_retour" if _RETOUR.search(t) else "vol_aller")
    if _MOINS_MARCHER.search(t):
        return Consigne("moins_marcher", texte)
    return None


# =========================================================================== transformations


@dataclass
class Preparation:
    demande: DemandeVoyage
    contexte: ContextePlanification
    notes: list[str] = field(default_factory=list)


def _niveau(candidat: dict[str, Any] | None) -> int | None:
    niveau = ((candidat or {}).get("attributs") or {}).get("niveau_marche")
    return int(niveau) if niveau is not None else None


async def _moins_marcher(base: VersionItineraire, source: SourceCandidats | None, config: Settings) -> Preparation:
    demande = base.itineraire.demande.model_copy(deep=True)
    contexte = base.contexte.model_copy(deep=True)
    actuel = demande.contraintes.niveau_marche_max
    if actuel is None:
        # Pas de maximum demandé : on part du niveau le plus élevé des activités planifiées.
        niveaux = [_niveau(contexte.candidat(e.source_id)) for j in base.itineraire.jours for c in j.creneaux
                   for e in c.etapes if e.type == "activite" and e.source_id is not None]
        connus = [n for n in niveaux if n is not None]
        actuel = max(connus) if connus else NIVEAU_MARCHE_MAX
    nouveau = max(actuel - config.AGENT_PAS_MARCHE, 1)
    if nouveau >= actuel and demande.contraintes.niveau_marche_max is not None:
        raise ModificationImpossible(f"le niveau de marche est déjà au minimum ({actuel}/{NIVEAU_MARCHE_MAX})")
    demande.contraintes.niveau_marche_max = nouveau
    notes = [f"niveau de marche maximal : {actuel}/{NIVEAU_MARCHE_MAX} → {nouveau}/{NIVEAU_MARCHE_MAX}"]

    # Nouveaux candidats classés pour la demande modifiée (leurs composantes reflètent le nouveau maximum).
    if source is not None:
        try:
            frais = await source.activites(demande, config.AGENT_CANDIDATS_REMPLACEMENT)
        except Exception as exc:  # noqa: BLE001 — on garde les anciens candidats, avec une note
            frais = []
            notes.append(f"recommandation indisponible ({type(exc).__name__}) : anciens candidats conservés")
        ids_frais = {c.get("source_id") for c in frais}
        contexte.candidats_activites = frais + [c for c in contexte.candidats_activites
                                                if c.get("source_id") not in ids_frais]

    trop_durs = [c["source_id"] for c in contexte.candidats_activites
                 if (_niveau(c) or 0) > nouveau and c.get("source_id") is not None]
    contexte.exclus = sorted(set(contexte.exclus) | set(trop_durs))
    inconnus = sum(1 for c in contexte.candidats_placables() if _niveau(c) is None)
    if trop_durs:
        notes.append(f"{len(trop_durs)} activité(s) au-dessus du niveau {nouveau} écartée(s)")
    if inconnus:
        notes.append(f"{inconnus} activité(s) sans niveau de marche renseigné : conservée(s), à vérifier")
    return Preparation(demande, contexte, notes)


async def _sans_voiture(base: VersionItineraire, source: SourceCandidats | None, config: Settings) -> Preparation:
    demande = base.itineraire.demande.model_copy(deep=True)
    contexte = base.contexte.model_copy(deep=True)
    voiture_actuelle = any(type_de_cle(c) == "voiture" for c in base.itineraire.transport)
    if not voiture_actuelle and demande.besoins_transport.voiture == "non":
        raise ModificationImpossible("l'itinéraire ne comporte déjà aucune voiture de location")
    demande.besoins_transport.voiture = "non"
    demande.besoins_transport.transfert = "oui"
    contexte.choix_imposes = {c: i for c, i in contexte.choix_imposes.items() if type_de_cle(c) != "voiture"}
    notes = ["voiture de location retirée : transferts aéroport ↔ hébergement et taxi sur place"]

    if not any(type_de_cle(c) == "transfert" for c in contexte.options_transport) and source is not None:
        try:
            contexte.options_transport.update(await source.transport(demande, ["transfert"]))
        except Exception as exc:  # noqa: BLE001
            notes.append(f"recherche de transferts indisponible ({type(exc).__name__})")
    if not any(type_de_cle(c) == "transfert" and o for c, o in contexte.options_transport.items()):
        notes.append("aucun transfert trouvé dans le catalogue : déplacements en taxi seulement")
    return Preparation(demande, contexte, notes)


def _depart(offre: dict[str, Any] | None) -> datetime | None:
    valeur = (offre or {}).get("depart_le")
    return datetime.fromisoformat(valeur) if valeur else None


async def _vol_plus_tot(base: VersionItineraire, cle: str) -> Preparation:
    courant = base.itineraire.transport.get(cle)
    libelle = "vol retour" if cle == "vol_retour" else "vol aller"
    if courant is None or _depart(courant) is None:
        raise ModificationImpossible(f"l'itinéraire ne comporte aucun {libelle}")
    options = base.contexte.options_transport.get(cle, [])
    plus_tot = [o for o in options if _depart(o.get("offre")) and _depart(o["offre"]) < _depart(courant)]
    if not plus_tot:
        raise ModificationImpossible(f"aucune option de {libelle} plus tôt parmi les {len(options)} proposée(s)")
    choisi = max(plus_tot, key=lambda o: _depart(o["offre"]))  # le plus proche avant le vol actuel
    contexte = base.contexte.model_copy(deep=True)
    contexte.choix_imposes[cle] = id_offre(choisi["offre"])
    notes = [f"{libelle} : départ {_depart(courant).strftime('%H:%M')} → {_depart(choisi['offre']).strftime('%H:%M')}"]
    return Preparation(base.itineraire.demande.model_copy(deep=True), contexte, notes)


async def preparer(consigne: Consigne, base: VersionItineraire, source: SourceCandidats | None,
                   config: Settings = settings_defaut) -> Preparation:
    if consigne.type == "moins_marcher":
        return await _moins_marcher(base, source, config)
    if consigne.type == "sans_voiture":
        return await _sans_voiture(base, source, config)
    return await _vol_plus_tot(base, consigne.cle_vol or "vol_aller")


# =========================================================================== modification complète


@dataclass
class ResultatModification:
    consigne: Consigne
    precedente: VersionItineraire
    nouvelle: VersionItineraire
    changements: Changements
    notes: list[str]


async def modifier_itineraire(fabrique_session: Callable[[], AbstractContextManager],
                              conversation_id: uuid.UUID | str, texte: str, planificateur: Planificateur,
                              source: SourceCandidats | None = None, config: Settings = settings_defaut,
                              tentatives: int = 2, aeroports: Aeroports | None = None) -> ResultatModification:
    """Applique la consigne à la DERNIÈRE version et enregistre la suivante.

    Si une autre version est enregistrée pendant le calcul, le calcul est refait depuis la nouvelle
    dernière version (`tentatives` fois au plus). Lève `ModificationImpossible` (ou ses sous-classes)
    sans rien enregistrer quand la consigne ne peut pas s'appliquer."""
    consigne = interpreter_consigne(texte)
    if consigne is None:
        raise ConsigneNonReconnue("consigne non reconnue : modifications possibles « moins marcher », "
                                  "« pas de voiture » (transferts), « un vol plus tôt »")
    for _ in range(max(tentatives, 1)):
        with fabrique_session() as db:
            base = derniere_version(db, conversation_id)
        if base is None:
            raise AucunItineraire("aucun itinéraire à modifier dans cette conversation : le construire d'abord")
        preparation = await preparer(consigne, base, source, config)
        itineraire = await planificateur.planifier(preparation.demande, preparation.contexte)
        itineraire = nommer_etapes(itineraire, preparation.contexte, aeroports)  # frise et carte (étape 9)
        changements = differences(base.itineraire, itineraire)
        if changements.vide:
            raise ModificationImpossible("la modification ne change pas l'itinéraire")
        try:
            with fabrique_session() as db:
                nouvelle = enregistrer_version(db, conversation_id, itineraire, preparation.contexte,
                                               "modification", consigne=texte,
                                               changements=changements.model_dump(mode="json"),
                                               base_numero=base.numero)
        except VersionPerimee:
            continue
        return ResultatModification(consigne, base, nouvelle, changements, preparation.notes)
    raise ModificationImpossible("l'itinéraire a été modifié en même temps : réessayer")


# =========================================================================== résumé pour le LLM


def _libelle_etape(type_: str, source_id: int | None, contexte: ContextePlanification) -> str | None:
    if type_ == "activite" and source_id is not None:
        return (contexte.candidat(source_id) or {}).get("titre")
    return None


def resumer_changements(changements: Changements, avant: ContextePlanification,
                        apres: ContextePlanification) -> dict[str, Any]:
    """Changements lisibles par le LLM : chaque valeur vient des versions comparées."""
    etapes = []
    for c in changements.etapes:
        contexte = apres if c.nature == "ajoutee" else avant
        ligne: dict[str, Any] = {"nature": c.nature, "type": c.type, "source_id": c.source_id,
                                 "titre": _libelle_etape(c.type, c.source_id, contexte)
                                 or _libelle_etape(c.type, c.source_id, apres)}
        for nom, pos in (("avant", c.avant), ("apres", c.apres)):
            if pos is not None:
                ligne[nom] = {"date": pos.date.isoformat(), "moment": pos.moment,
                              "heure": pos.heure_debut.strftime("%H:%M"), "cout_dt": pos.cout_estime_dt}
        etapes.append(ligne)
    return {
        "etapes": etapes,
        "transport": [c.model_dump(mode="json") for c in changements.transport],
        "budget": [c.model_dump(mode="json") for c in changements.budget],
        "demande": [c.model_dump(mode="json") for c in changements.demande],
    }


__all__ = [
    "AucunItineraire",
    "Consigne",
    "ConsigneNonReconnue",
    "ModificationImpossible",
    "Preparation",
    "ResultatModification",
    "interpreter_consigne",
    "modifier_itineraire",
    "preparer",
    "resume_offre",
    "resumer_changements",
]
