"""Justification d'un choix (étape 8, lot A2) : « pourquoi Guellala ? », « pourquoi ce vol ? ».

La réponse est construite UNIQUEMENT à partir de valeurs enregistrées avec la version :
- les composantes réelles du score (étape 6 : `recommandation/criteres.py` pour les activités et
  hébergements, `transport/classement.py` pour les vols, voitures et transferts) : valeur, poids,
  contribution et faits (prix, distance, niveau de marche, escales, horaires…) ;
- les raisons déjà rédigées par l'étape 6 à partir de ces composantes (fr, en, ar) ;
- la place de l'élément dans le planning (jour, heure, coût, distance à l'étape précédente) et le
  budget de l'itinéraire (lot O1).

Aucun nombre n'est calculé ni inventé ici : chaque nombre d'une phrase figure dans `faits()`.
Le LLM de la boucle reformule éventuellement ces phrases ; il ne les invente pas.
"""

from dataclasses import dataclass, field
from typing import Any, Literal

from app.agent.memoire import VersionItineraire
from app.agent.planification import id_offre, nom_offre, type_de_cle
from app.itineraire.budget import depassement, plafond_budget
from app.itineraire.modeles import Etape
from app.recommandation.raisons import nombre

TypeElement = Literal["activite", "hebergement", "vol", "voiture", "transfert"]
LANGUES = ("fr", "en", "ar")
_TYPE_ETAPE = {"activite": "activite", "vol": "vol", "voiture": "location_voiture", "transfert": "transfert"}

# Nom des critères du score (étape 6) dans chaque langue.
CRITERES: dict[str, tuple[str, str, str]] = {
    "pertinence": ("pertinence", "relevance", "الملاءمة"),
    "themes": ("thèmes", "themes", "المواضيع"),
    "prix": ("prix", "price", "السعر"),
    "public": ("public", "audience", "الفئة"),
    "marche": ("marche", "walking", "المشي"),
    "distance": ("distance", "distance", "المسافة"),
    "moment": ("moment", "time of day", "التوقيت"),
    "meteo": ("météo", "weather", "الطقس"),
    "note": ("avis", "reviews", "التقييمات"),
    "profil": ("équipements", "amenities", "المرافق"),
    "etoiles": ("étoiles", "stars", "النجوم"),
    "duree": ("durée", "duration", "المدة"),
    "escales": ("escales", "stops", "التوقفات"),
    "horaires": ("horaires", "schedule", "المواعيد"),
    "confort": ("confort", "comfort", "الراحة"),
    "lieu": ("lieu", "location", "المكان"),
}


class JustificationImpossible(LookupError):
    """L'élément demandé n'est ni dans l'itinéraire ni parmi les candidats de la version."""


@dataclass
class Justification:
    type: TypeElement
    identifiant: int
    titre: str | None
    retenu: bool  # présent dans l'itinéraire de la version
    score: float | None
    rang: int | None
    composantes: list[dict[str, Any]]  # critères applicables, contribution décroissante
    planning: dict[str, Any] | None
    budget: dict[str, Any]
    raisons: dict[str, list[str]]  # phrases de l'étape 6, inchangées
    phrases: dict[str, list[str]] = field(default_factory=dict)
    version: int = 0
    nb_options: int | None = None  # transport : options classées dans le Top-3 de la recherche

    def faits(self) -> dict[str, Any]:
        """Toutes les valeurs dont proviennent les phrases (vérifiable par un test)."""
        return {"score": self.score, "rang": self.rang, "nb_options": self.nb_options,
                "composantes": self.composantes, "planning": self.planning, "budget": self.budget,
                "raisons": self.raisons}

    def vers_dict(self, langue: str | None = None) -> dict[str, Any]:
        phrases = self.phrases if langue is None else {langue: self.phrases.get(langue, self.phrases["fr"])}
        return {"type": self.type, "identifiant": self.identifiant, "titre": self.titre, "retenu": self.retenu,
                "version": self.version, "score": self.score, "rang": self.rang, "nb_options": self.nb_options,
                "composantes": self.composantes,
                "planning": self.planning, "budget": self.budget, "phrases": phrases}


# --------------------------------------------------------------------------- recherche de l'élément


def _composantes(detail: dict[str, dict[str, Any]] | None) -> list[dict[str, Any]]:
    lignes = [{"critere": nom} | d for nom, d in (detail or {}).items() if d.get("valeur") is not None]
    return sorted(lignes, key=lambda d: -(d.get("contribution") or 0.0))


def _element(version: VersionItineraire, type_: TypeElement, identifiant: int) -> dict[str, Any]:
    """{titre, score, rang, composantes, raisons, retenu} pour l'élément, ou JustificationImpossible."""
    ctx, itin = version.contexte, version.itineraire
    if type_ == "activite":
        c = ctx.candidat(identifiant)
        if c is not None:
            planifiee = any(e.type == "activite" and e.source_id == identifiant
                            for j in itin.jours for cr in j.creneaux for e in cr.etapes)
            return {"titre": c.get("titre"), "score": c.get("score"), "rang": c.get("rang"),
                    "composantes": c.get("composantes"), "raisons": c.get("raisons") or {}, "retenu": planifiee}
    elif type_ == "hebergement":
        h = ctx.hebergement
        if h is not None and h.get("source_id") == identifiant:
            return {"titre": h.get("titre"), "score": h.get("score"), "rang": h.get("rang"),
                    "composantes": h.get("composantes"), "raisons": h.get("raisons") or {}, "retenu": True}
    else:
        for cle, options in ctx.options_transport.items():
            if type_de_cle(cle) != type_:
                continue
            for o in options:
                if id_offre(o.get("offre")) == identifiant:
                    offre = o["offre"]
                    titre = " ".join(str(x) for x in (nom_offre(offre), cle) if x)
                    return {"titre": titre, "score": o.get("score"), "rang": o.get("rang"),
                            "composantes": o.get("composantes"), "raisons": o.get("raisons") or {},
                            "retenu": id_offre(itin.transport.get(cle)) == identifiant, "nb_options": len(options)}
    raise JustificationImpossible(f"{type_} n° {identifiant} absent de l'itinéraire et des candidats "
                                  f"de la version {version.numero}")


def _etape(version: VersionItineraire, type_: TypeElement, identifiant: int) -> tuple[Etape, str, str] | None:
    """(étape, date ISO, moment) de l'élément dans le planning."""
    attendu = _TYPE_ETAPE.get(type_)
    for jour in version.itineraire.jours:
        for creneau in jour.creneaux:
            for e in creneau.etapes:
                if e.type == attendu and e.source_id == identifiant:
                    return e, jour.date.isoformat(), creneau.moment
    return None


# --------------------------------------------------------------------------- phrases


def _p(fr: str, en: str, ar: str) -> dict[str, str]:
    return {"fr": fr, "en": en, "ar": ar}


def _phrases_planning(planning: dict[str, Any]) -> list[dict[str, str]]:
    _, m, j = planning["date"].split("-")
    jj = f"{j}/{m}"
    h, cout, duree = planning["heure"], planning["cout_estime_dt"], planning["duree_min"]
    sortie = [_p(
        fr=f"Prévu le {jj} à {h}, pendant {duree} min, pour un coût estimé de {nombre(cout, 'fr')} DT.",
        en=f"Planned on {jj} at {h}, for {duree} min, estimated cost {nombre(cout, 'en')} DT.",
        ar=f"مبرمج يوم {jj} على الساعة {h} لمدة {duree} دقيقة، بتكلفة تقديرية {nombre(cout, 'ar')} دينار.")]
    d = planning.get("distance_depuis_precedent_km")
    if d is not None:
        sortie.append(_p(fr=f"À {nombre(d, 'fr')} km de l'étape précédente.",
                         en=f"{nombre(d, 'en')} km from the previous stop.",
                         ar=f"على بعد {nombre(d, 'ar')} كم من المحطة السابقة."))
    return sortie


def _phrase_budget(budget: dict[str, Any]) -> dict[str, str] | None:
    plafond, montant = budget.get("plafond_dt"), budget["montant_soumis_au_budget_dt"]
    if plafond is None:
        return None
    if budget["respecte"]:
        return _p(fr=f"Budget respecté : {nombre(montant, 'fr')} DT prévus pour un budget de {nombre(plafond, 'fr')} DT.",
                  en=f"Within budget: {nombre(montant, 'en')} DT planned for a budget of {nombre(plafond, 'en')} DT.",
                  ar=f"الميزانية محترمة: {nombre(montant, 'ar')} دينار مبرمجة من أصل {nombre(plafond, 'ar')} دينار.")
    exces = budget["depassement_dt"]
    return _p(fr=f"Attention : l'itinéraire dépasse le budget de {nombre(exces, 'fr')} DT.",
              en=f"Warning: the itinerary exceeds the budget by {nombre(exces, 'en')} DT.",
              ar=f"تنبيه: البرنامج يتجاوز الميزانية بـ {nombre(exces, 'ar')} دينار.")


def _phrase_score(score: float | None, composantes: list[dict[str, Any]]) -> dict[str, str] | None:
    if score is None or not composantes:
        return None
    principaux = composantes[:3]
    textes = {}
    for i, lg in enumerate(LANGUES):
        criteres = ", ".join(f"{CRITERES.get(c['critere'], (c['critere'],) * 3)[i]} {nombre(c['valeur'], lg)}"
                             for c in principaux)
        textes[lg] = criteres
    return _p(fr=f"Score de recommandation {nombre(score, 'fr')} ; critères les plus forts : {textes['fr']}.",
              en=f"Recommendation score {nombre(score, 'en')}; strongest criteria: {textes['en']}.",
              ar=f"نتيجة التوصية {nombre(score, 'ar')}؛ أقوى المعايير: {textes['ar']}.")


def _phrase_retenu(element: dict[str, Any], type_: str) -> dict[str, str] | None:
    if type_ in ("vol", "voiture", "transfert") and element.get("rang") and element.get("nb_options"):
        r, n = element["rang"], element["nb_options"]
        return _p(fr=f"Option classée n° {r} sur {n} comparées.", en=f"Ranked {r} of {n} options compared.",
                  ar=f"الخيار رقم {r} من أصل {n} خيارات تمت مقارنتها.")
    if not element["retenu"]:
        return _p(fr="Cet élément a été évalué mais n'est pas dans l'itinéraire actuel.",
                  en="This item was evaluated but is not in the current itinerary.",
                  ar="تم تقييم هذا العنصر لكنه ليس في البرنامج الحالي.")
    return None


# --------------------------------------------------------------------------- justification


def justifier(version: VersionItineraire, type_: TypeElement, identifiant: int) -> Justification:
    element = _element(version, type_, identifiant)
    composantes = _composantes(element.get("composantes"))

    planning = None
    trouve = _etape(version, type_, identifiant)
    if trouve is not None:
        e, jour, moment = trouve
        planning = {"date": jour, "moment": moment, "heure": e.heure_debut.strftime("%H:%M"),
                    "duree_min": e.duree_min, "cout_estime_dt": e.cout_estime_dt,
                    "distance_depuis_precedent_km": e.distance_depuis_precedent_km}

    itin = version.itineraire
    plafond, _ = plafond_budget(itin.demande)
    budget = {"plafond_dt": plafond, "montant_soumis_au_budget_dt": itin.budget.montant_soumis_au_budget,
              "total_dt": itin.budget.total, "transport_inclus": itin.budget.transport_inclus,
              "respecte": depassement(itin.budget, itin.demande) <= 0,
              "depassement_dt": depassement(itin.budget, itin.demande)}

    raisons = {lg: list(element["raisons"].get(lg, [])) for lg in LANGUES}
    blocs = [b for b in (_phrase_score(element.get("score"), composantes), _phrase_retenu(element, type_)) if b]
    if planning is not None:
        blocs += _phrases_planning(planning)
    phrase_budget = _phrase_budget(budget)
    if phrase_budget is not None:
        blocs.append(phrase_budget)
    phrases = {lg: raisons[lg] + [b[lg] for b in blocs] for lg in LANGUES}

    return Justification(type=type_, identifiant=identifiant, titre=element.get("titre"), retenu=element["retenu"],
                         score=element.get("score"), rang=element.get("rang"), composantes=composantes,
                         planning=planning, budget=budget, raisons=raisons, phrases=phrases, version=version.numero,
                         nb_options=element.get("nb_options"))
