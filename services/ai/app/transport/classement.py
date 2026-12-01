"""Classement explicable du transport (module 3, étape 6) : Top 3 par recherche (vol aller, vol
retour, voiture, transferts), à partir des offres de catalog renvoyées par l'étape 5.

Score = moyenne pondérée de composantes dans [0, 1] :
- vol : prix (le moins cher / prix), durée (la plus courte / durée), escales (direct 1 ; 1 escale
  0,4), horaires (départ trop matinal, arrivée tardive, retour trop tôt pénalisés) ;
- voiture : prix, confort (catégorie selon le groupe, places en plus, boîte automatique), lieu
  (agence à l'aéroport quand un vol est demandé) ;
- transfert : prix, durée, confort (type de véhicule, places et bagages en plus).
Poids par priorité du voyageur (`preferences_transport.priorite` : prix | confort ; sinon
équilibré), dans `parametres.toml`. **Le Top 1 respecte toujours la priorité** : priorité prix →
l'offre la moins chère ; priorité confort → la meilleure composante confort (tout sauf le prix).
`vol_direct` et `boite_auto` sont déjà des filtres durs de la recherche (étape 5).
Les offres sont renvoyées telles quelles (prix, horaires, places de catalog) : aucun fait inventé.
"""

from datetime import datetime
from typing import Any

from app.nlu.schemas import DemandeVoyage
from app.recommandation.budget import nombre_personnes
from app.recommandation.criteres import Composante, agreger
from app.recommandation.parametres import Transport as ParametresTransport
from app.recommandation.raisons import LANGUES, nombre

CATEGORIES_VOITURE = {"economique": 0.4, "compacte": 0.6, "suv": 0.9, "van": 0.8}
VEHICULES_TRANSFERT = {"taxi": 0.5, "berline": 0.8, "van": 0.9, "minibus": 0.7}
LIBELLES_VEHICULE = {"taxi": ("taxi", "taxi", "تاكسي"), "berline": ("berline", "sedan", "سيارة سيدان"),
                     "van": ("van", "van", "فان"), "minibus": ("minibus", "minibus", "حافلة صغيرة")}
LIBELLES_BOITE = {"manuelle": ("manuelle", "manual", "يدوية"), "automatique": ("automatique", "automatic", "أوتوماتيكية")}


def priorite_de(demande: DemandeVoyage | None) -> str:
    p = demande.preferences_transport.priorite if demande is not None else None
    return p if p in ("prix", "confort") else "equilibre"


def _heure(iso: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(iso) if iso else None
    except ValueError:
        return None


def _hhmm(d: datetime | None) -> str:
    return d.strftime("%H:%M") if d else "?"


def _duree(minutes: int | None, langue: str) -> str:
    if minutes is None:
        return "?"
    h, m = divmod(int(minutes), 60)
    unite = {"fr": "h", "en": "h", "ar": "س"}[langue]
    return f"{h} {unite} {m:02d}" if h else f"{m} min" if langue != "ar" else f"{m} د"


# --- Composantes ----------------------------------------------------------------------------------

def _relatif(valeur: float | None, minimum: float | None) -> float | None:
    if valeur is None or minimum is None:
        return None
    return 1.0 if valeur <= 0 else max(0.0, min(1.0, minimum / valeur))


def composantes_vol(offre: dict, retour: bool, prix_min: float, duree_min: float | None,
                    p: ParametresTransport) -> dict[str, Composante]:
    depart, arrivee = _heure(offre.get("depart_le")), _heure(offre.get("arrivee_le"))
    horaires = 1.0
    alertes = []
    if depart and depart.hour < p.heure_depart_min:
        horaires, alertes = min(horaires, 0.3), alertes + ["depart_tot"]
    elif retour and depart and depart.hour < p.heure_retour_min:
        horaires, alertes = min(horaires, 0.6), alertes + ["retour_tot"]
    if arrivee and (arrivee.hour >= p.heure_arrivee_max or arrivee.date() > (depart.date() if depart else arrivee.date())):
        horaires, alertes = min(horaires, 0.3), alertes + ["arrivee_tard"]
    escales = offre.get("escales") or 0
    return {
        "prix": Composante(_relatif(offre.get("prix_total"), prix_min),
                           {"prix_total": offre.get("prix_total"), "prix_par_passager": offre.get("prix_par_passager"),
                            "le_moins_cher": offre.get("prix_total") == prix_min}),
        "duree": Composante(_relatif(offre.get("duree_totale_min"), duree_min), {"duree_min": offre.get("duree_totale_min")}),
        "escales": Composante(1.0 if escales == 0 else 0.4,
                              {"escales": escales, "aeroports_escale": offre.get("aeroports_escale") or []}),
        "horaires": Composante(horaires, {"depart": _hhmm(depart), "arrivee": _hhmm(arrivee), "alertes": alertes,
                                          "retour": retour}),
    }


def composantes_voiture(offre: dict, demande: DemandeVoyage | None, prix_min: float) -> dict[str, Composante]:
    personnes = nombre_personnes(demande) if demande else 1
    categorie = CATEGORIES_VOITURE.get(offre.get("categorie") or "", 0.5)
    if demande is not None and (demande.nb_enfants or personnes >= 5):
        categorie = {"van": 1.0, "suv": 0.9}.get(offre.get("categorie") or "", categorie * 0.8)
    places_en_plus = (offre.get("nb_places") or 0) > personnes
    auto = offre.get("transmission") == "automatique"
    confort = 0.6 * categorie + 0.2 * (1.0 if places_en_plus else 0.5) + 0.2 * (1.0 if auto else 0.5)
    vol_demande = demande is not None and demande.besoins_transport.vol == "oui"
    if vol_demande:
        lieu = 1.0 if offre.get("aeroport") else 0.5
    else:
        lieu = 1.0 if not demande or not demande.destination or offre.get("ville") == demande.destination else 0.7
    return {
        "prix": Composante(_relatif(offre.get("prix_total"), prix_min),
                           {"prix_total": offre.get("prix_total"), "prix_jour": offre.get("prix_jour"),
                            "nb_jours": offre.get("nb_jours"), "le_moins_cher": offre.get("prix_total") == prix_min}),
        "confort": Composante(round(confort, 3), {"categorie": offre.get("categorie"), "nb_places": offre.get("nb_places"),
                                                  "transmission": offre.get("transmission")}),
        "lieu": Composante(lieu, {"aeroport": offre.get("aeroport"), "agence": offre.get("agence"),
                                  "vol_demande": vol_demande}),
    }


def composantes_transfert(offre: dict, prix_min: float, duree_min: float | None, passagers: int) -> dict[str, Composante]:
    vehicule = VEHICULES_TRANSFERT.get(offre.get("type_vehicule") or "", 0.6)
    marge = (offre.get("capacite") or 0) > passagers and (offre.get("bagages") or 0) > passagers
    return {
        "prix": Composante(_relatif(offre.get("prix_total"), prix_min),
                           {"prix_total": offre.get("prix_total"), "prix_par_passager": offre.get("prix_par_passager"),
                            "le_moins_cher": offre.get("prix_total") == prix_min}),
        "duree": Composante(_relatif(offre.get("duree_min"), duree_min), {"duree_min": offre.get("duree_min")}),
        "confort": Composante(round(0.7 * vehicule + 0.3 * (1.0 if marge else 0.5), 3),
                              {"type_vehicule": offre.get("type_vehicule"), "capacite": offre.get("capacite"),
                               "bagages": offre.get("bagages")}),
    }


# --- Raisons --------------------------------------------------------------------------------------

def _p(fr: str, en: str, ar: str) -> dict[str, str]:
    return {"fr": fr, "en": en, "ar": ar}


def raisons_vol(offre: dict, comp: dict[str, Composante]) -> dict[str, list[str]]:
    f_prix, f_h = comp["prix"].faits, comp["horaires"].faits
    pp = {lg: nombre(f_prix["prix_par_passager"] or 0, lg) for lg in LANGUES}
    tot = {lg: nombre(f_prix["prix_total"] or 0, lg) for lg in LANGUES}
    if f_prix["le_moins_cher"]:
        prix = _p(f"Le moins cher : {pp['fr']} DT par personne ({tot['fr']} DT au total).",
                  f"Cheapest: {pp['en']} DT per person ({tot['en']} DT in total).",
                  f"الأرخص: {pp['ar']} دينار للشخص ({tot['ar']} دينار في المجموع).")
    else:
        prix = _p(f"{pp['fr']} DT par personne ({tot['fr']} DT au total).",
                  f"{pp['en']} DT per person ({tot['en']} DT in total).",
                  f"{pp['ar']} دينار للشخص ({tot['ar']} دينار في المجموع).")
    d = {lg: _duree(offre.get("duree_totale_min"), lg) for lg in LANGUES}
    if (offre.get("escales") or 0) == 0:
        trajet = _p(f"Vol direct, {d['fr']}.", f"Direct flight, {d['en']}.", f"رحلة مباشرة، {d['ar']}.")
    else:
        via = ", ".join(offre.get("aeroports_escale") or []) or "?"
        trajet = _p(f"Une escale ({via}), {d['fr']} au total.", f"One stop ({via}), {d['en']} in total.",
                    f"توقف واحد ({via})، {d['ar']} في المجموع.")
    dep, arr, alertes = f_h["depart"], f_h["arrivee"], f_h["alertes"]
    if "depart_tot" in alertes or "retour_tot" in alertes:
        horaires = _p(f"Attention : départ tôt ({dep}).", f"Note: early departure ({dep}).", f"تنبيه: إقلاع مبكر ({dep}).")
    elif "arrivee_tard" in alertes:
        horaires = _p(f"Attention : arrivée tardive ({arr}).", f"Note: late arrival ({arr}).", f"تنبيه: وصول متأخر ({arr}).")
    else:
        horaires = _p(f"Départ {dep}, arrivée {arr}.", f"Departs {dep}, arrives {arr}.", f"الإقلاع {dep}، الوصول {arr}.")
    return {lg: [prix[lg], trajet[lg], horaires[lg]] for lg in LANGUES}


def raisons_voiture(offre: dict, comp: dict[str, Composante]) -> dict[str, list[str]]:
    i = {lg: LANGUES.index(lg) for lg in LANGUES}
    boite = LIBELLES_BOITE.get(offre.get("transmission") or "", ("?", "?", "?"))
    nom = f"{offre.get('marque') or ''} {offre.get('modele') or ''}".strip()
    n = offre.get("nb_places")
    vehicule = _p(f"{nom}, boîte {boite[i['fr']]}, {n} places.", f"{nom}, {boite[i['en']]} gearbox, {n} seats.",
                  f"{nom}، ناقل حركة {boite[i['ar']]}، عدد المقاعد: {n}.")
    f = comp["prix"].faits
    pj = {lg: nombre(f["prix_jour"] or 0, lg) for lg in LANGUES}
    tot = {lg: nombre(f["prix_total"] or 0, lg) for lg in LANGUES}
    j = f.get("nb_jours")
    moins = {"fr": " (le moins cher)", "en": " (cheapest)", "ar": " (الأرخص)"} if f["le_moins_cher"] else {lg: "" for lg in LANGUES}
    prix = _p(f"{pj['fr']} DT par jour, {tot['fr']} DT pour {j} jours{moins['fr']}.",
              f"{pj['en']} DT per day, {tot['en']} DT for {j} days{moins['en']}.",
              f"{pj['ar']} دينار في اليوم، {tot['ar']} دينار (عدد الأيام: {j}){moins['ar']}.")
    agence = offre.get("agence") or "?"
    if offre.get("aeroport"):
        lieu = _p(f"Prise à l'aéroport ({agence}).", f"Pick-up at the airport ({agence}).", f"الاستلام في المطار ({agence}).")
    else:
        lieu = _p(f"Agence en ville : {agence}.", f"Town agency: {agence}.", f"وكالة في المدينة: {agence}.")
    return {lg: [vehicule[lg], prix[lg], lieu[lg]] for lg in LANGUES}


def raisons_transfert(offre: dict, comp: dict[str, Composante]) -> dict[str, list[str]]:
    i = {lg: LANGUES.index(lg) for lg in LANGUES}
    v = LIBELLES_VEHICULE.get(offre.get("type_vehicule") or "", (offre.get("type_vehicule") or "?",) * 3)
    c, b = offre.get("capacite"), offre.get("bagages")
    vehicule = _p(f"{v[i['fr']].capitalize()} pour {c} personnes et {b} bagages.",
                  f"{v[i['en']].capitalize()} for {c} people and {b} bags.",
                  f"{v[i['ar']]} (عدد الركاب: {c}، عدد الحقائب: {b}).")
    f = comp["prix"].faits
    tot = {lg: nombre(f["prix_total"] or 0, lg) for lg in LANGUES}
    pp = {lg: nombre(f["prix_par_passager"] or 0, lg) for lg in LANGUES}
    moins = {"fr": "Le moins cher : ", "en": "Cheapest: ", "ar": "الأرخص: "} if f["le_moins_cher"] else {lg: "" for lg in LANGUES}
    prix = _p(f"{moins['fr']}{tot['fr']} DT le véhicule ({pp['fr']} DT par personne).",
              f"{moins['en']}{tot['en']} DT per vehicle ({pp['en']} DT per person).",
              f"{moins['ar']}{tot['ar']} دينار للسيارة ({pp['ar']} دينار للشخص).")
    d = {lg: _duree(offre.get("duree_min"), lg) for lg in LANGUES}
    duree = _p(f"Trajet d'environ {d['fr']}.", f"About {d['en']} on the road.", f"مدة الرحلة حوالي {d['ar']}.")
    return {lg: [vehicule[lg], prix[lg], duree[lg]] for lg in LANGUES}


# --- Classement -----------------------------------------------------------------------------------

def _score_confort(detail: dict[str, dict]) -> float:
    """Score sans le prix (composantes de confort renormalisées) : sert au Top 1 « confort »."""
    autres = {k: d for k, d in detail.items() if k != "prix" and d["valeur"] is not None}
    somme = sum(d["poids"] for d in autres.values())
    return sum(d["poids"] * d["valeur"] for d in autres.values()) / somme if somme else 0.0


def classer_offres(type_: str, cle: str, offres: list[dict[str, Any]], demande: DemandeVoyage | None,
                   p: ParametresTransport, priorite: str | None = None) -> list[dict[str, Any]]:
    """Top N d'une recherche : `[{rang, score, score_confort, composantes, raisons, offre}]`."""
    if not offres:
        return []
    priorite = priorite or priorite_de(demande)
    poids = p.poids(type_, priorite)
    prix_min = min((o.get("prix_total") for o in offres if o.get("prix_total") is not None), default=None)
    passagers = nombre_personnes(demande) if demande else 1
    notes = []
    for offre in offres:
        if type_ == "vol":
            duree_min = min((o["duree_totale_min"] for o in offres if o.get("duree_totale_min")), default=None)
            comp = composantes_vol(offre, cle == "vol_retour", prix_min, duree_min, p)
            raisons = raisons_vol(offre, comp)
        elif type_ == "voiture":
            comp = composantes_voiture(offre, demande, prix_min)
            raisons = raisons_voiture(offre, comp)
        else:
            duree_min = min((o["duree_min"] for o in offres if o.get("duree_min")), default=None)
            comp = composantes_transfert(offre, prix_min, duree_min, passagers)
            raisons = raisons_transfert(offre, comp)
        score, detail = agreger(comp, poids)
        notes.append({"score": score, "score_confort": round(_score_confort(detail), 4), "composantes": detail,
                      "raisons": raisons, "offre": offre})
    # Ordre pondéré (égalité : moins cher, puis ordre de catalog), puis Top 1 imposé par la priorité.
    ordre = sorted(range(len(notes)), key=lambda i: (-notes[i]["score"], notes[i]["offre"].get("prix_total") or 0, i))
    classes = [notes[i] for i in ordre]
    if priorite == "prix":
        premier = min(range(len(classes)), key=lambda i: (classes[i]["offre"].get("prix_total") or float("inf"), i))
    elif priorite == "confort":
        premier = min(range(len(classes)), key=lambda i: (-classes[i]["score_confort"],
                                                          classes[i]["offre"].get("prix_total") or 0, i))
    else:
        premier = 0
    classes.insert(0, classes.pop(premier))
    return [{"rang": r} | n for r, n in enumerate(classes[: p.nb_options], 1)]


def classer_transport(resultats: list[Any], demande: DemandeVoyage | None, p: ParametresTransport) -> list[dict[str, Any]]:
    """Classe chaque recherche de l'étape 5 (`ResultatRechercheTransport` ou dict)."""
    priorite = priorite_de(demande)
    sortie = []
    for r in resultats:
        r = r.model_dump() if hasattr(r, "model_dump") else dict(r)
        options = classer_offres(r["type"], r["cle"], r.get("offres") or [], demande, p, priorite)
        sortie.append({"cle": r["cle"], "type": r["type"], "statut": r["statut"], "priorite": priorite,
                       "avertissement": r.get("avertissement"), "source": r.get("source"),
                       "nb_offres": len(r.get("offres") or []), "options": options})
    return sortie


def cout_top1(classement: list[dict[str, Any]]) -> float:
    """Somme des prix totaux des Top 1 (vols aller + retour, voiture, transferts), en DT."""
    return round(sum(c["options"][0]["offre"].get("prix_total") or 0 for c in classement if c["options"]), 2)
