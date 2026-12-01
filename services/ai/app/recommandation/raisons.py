"""Raisons lisibles en fr / en / ar, générées par des modèles de phrases à partir des composantes du
score (jamais par le LLM : les faits — prix, distances, niveaux, notes — viennent du détail du
score, donc des bases).

Règle : 2 à 3 phrases par résultat — les critères qui contribuent le plus (valeur ≥ 0,7), plus une
mise en garde quand un critère pèse et reste faible (sous `mise_en_garde_seuil`) ; un niveau de
marche au-dessus du souhait est TOUJOURS signalé (tags non validés, décision du 30/11/2026).
Les nombres restent en chiffres occidentaux dans les trois langues (usage tunisien) ; l'arabe
évite les pluriels dépendant d'un nombre (« عدد ... : 3 »).
"""

from typing import Any

LANGUES = ("fr", "en", "ar")
Phrases = dict[str, str]

THEMES = {
    "plage": ("plage", "beach", "الشاطئ"), "culture": ("culture", "culture", "الثقافة"),
    "histoire": ("histoire", "history", "التاريخ"), "nature": ("nature", "nature", "الطبيعة"),
    "gastronomie": ("gastronomie", "food", "المأكولات"), "aventure": ("aventure", "adventure", "المغامرة"),
    "detente": ("détente", "relaxation", "الاسترخاء"), "shopping": ("shopping", "shopping", "التسوق"),
    "nautique": ("activités nautiques", "water sports", "الرياضات المائية"),
    "desert": ("désert", "desert", "الصحراء"),
}
PUBLICS = {
    "famille": ("familles", "families", "العائلات"), "couple": ("couples", "couples", "الأزواج"),
    "solo": ("voyageurs en solo", "solo travellers", "المسافرين بمفردهم"),
    "amis": ("groupes d'amis", "groups of friends", "مجموعات الأصدقاء"),
    "groupe": ("groupes", "groups", "المجموعات"),
}
MOMENTS = {"matin": ("le matin", "in the morning", "في الصباح"),
           "apres_midi": ("l'après-midi", "in the afternoon", "بعد الظهر"),
           "soir": ("le soir", "in the evening", "في المساء"),
           "indifferent": ("à toute heure", "at any time", "في أي وقت")}
EQUIPEMENTS = {
    "club enfants": ("club enfants", "kids club", "نادي الأطفال"),
    "chambres familiales": ("chambres familiales", "family rooms", "غرف عائلية"),
    "chambre familiale": ("chambre familiale", "family room", "غرفة عائلية"),
    "piscine": ("piscine", "swimming pool", "مسبح"), "plage privée": ("plage privée", "private beach", "شاطئ خاص"),
    "plage": ("plage", "beach", "شاطئ"), "spa": ("spa", "spa", "سبا"), "thalasso": ("thalasso", "thalasso", "علاج بمياه البحر"),
    "vue mer": ("vue mer", "sea view", "إطلالة على البحر"), "terrasse vue mer": ("terrasse vue mer", "sea-view terrace", "شرفة مطلة على البحر"),
    "terrasse": ("terrasse", "terrace", "شرفة"), "adultes uniquement": ("adultes uniquement", "adults only", "للبالغين فقط"),
    "cuisine équipée": ("cuisine équipée", "equipped kitchen", "مطبخ مجهز"), "petit-déjeuner": ("petit-déjeuner", "breakfast", "فطور الصباح"),
    "wifi": ("wifi", "wifi", "واي فاي"), "balcon": ("balcon", "balcony", "شرفة"), "parking": ("parking", "parking", "موقف سيارات"),
    "vélos": ("vélos", "bikes", "دراجات"), "terrasse commune": ("terrasse commune", "shared terrace", "شرفة مشتركة"),
    "restaurant gastronomique": ("restaurant gastronomique", "gourmet restaurant", "مطعم فاخر"),
}


def nombre(x: float, langue: str) -> str:
    """20 → « 20 » ; 3.45 → « 3,5 » en français, « 3.5 » ailleurs."""
    if abs(x - round(x)) < 0.05:
        return str(int(round(x)))
    texte = f"{x:.1f}"
    return texte.replace(".", ",") if langue == "fr" else texte


def _liste(cles: list[str], table: dict[str, tuple[str, str, str]], langue: str, maxi: int = 3) -> str:
    i = LANGUES.index(langue)
    mots = [table[c][i] if c in table else c for c in cles[:maxi]]
    return ("، " if langue == "ar" else ", ").join(mots)


def avec_li(mot: str) -> str:
    """Préposition arabe ل collée au mot : « ل + العائلات » → « للعائلات », sinon « لـ » + mot."""
    return "ل" + mot[1:] if mot.startswith("ال") else "لـ" + mot


def _phrases(**par_langue: str) -> Phrases:
    return {lg: par_langue[lg] for lg in LANGUES}


def _reference(faits: dict[str, Any], langue: str) -> str:
    ref = faits.get("reference") or ""
    if ref.startswith("hebergement:"):
        nom = ref.split(":", 1)[1]
        return {"fr": f"l'hébergement proposé ({nom})", "en": f"the suggested stay ({nom})",
                "ar": f"الإقامة المقترحة ({nom})"}[langue]
    ville = ref.split(":", 1)[-1]
    return {"fr": f"centre de {ville}", "en": f"{ville} centre", "ar": f"وسط {ville}"}[langue]


# --- Phrases par critère : (positive, mise en garde) ; None = pas de phrase ---------------------

def _pertinence(c: dict, _ctx: dict) -> tuple[Phrases | None, Phrases | None]:
    return (_phrases(fr="Très proche de ce que vous recherchez.", en="A close match for what you are looking for.",
                     ar="قريب جدا مما تبحث عنه."), None)


def _themes(c: dict, _ctx: dict) -> tuple[Phrases | None, Phrases | None]:
    communs = c["faits"].get("themes_communs") or []
    if not communs:
        return None, None
    return _phrases(**{lg: {"fr": "Correspond à vos envies : {t}.", "en": "Matches your interests: {t}.",
                            "ar": "يتوافق مع اهتماماتك: {t}."}[lg].format(t=_liste(communs, THEMES, lg))
                       for lg in LANGUES}), None


def _public(c: dict, _ctx: dict) -> tuple[Phrases | None, Phrases | None]:
    f = c["faits"]
    cle = f.get("type_voyage")
    if cle is None:
        return None, None
    i = {lg: PUBLICS[cle][LANGUES.index(lg)] for lg in LANGUES}
    if f.get("adapte"):
        return _phrases(fr=f"Adapté aux {i['fr']}.", en=f"Suitable for {i['en']}.", ar=f"مناسب {avec_li(i['ar'])}."), None
    return None, _phrases(fr=f"Pas spécialement prévu pour les {i['fr']}.", en=f"Not specifically aimed at {i['en']}.",
                          ar=f"غير مخصص خصيصا {avec_li(i['ar'])}.")


def _prix(c: dict, ctx: dict) -> tuple[Phrases | None, Phrases | None]:
    f = c["faits"]
    if "prix" not in f:
        return None, None
    nuit = ctx.get("source") == "hebergement"
    p = {lg: nombre(f["prix"], lg) for lg in LANGUES}
    cible = {lg: nombre(f["cible"], lg) for lg in LANGUES}
    if f["ecart"] <= 0:
        if nuit:
            return _phrases(fr=f"{p['fr']} DT la nuit, dans votre budget hébergement (environ {cible['fr']} DT par nuit).",
                            en=f"{p['en']} DT per night, within your accommodation budget (about {cible['en']} DT per night).",
                            ar=f"{p['ar']} دينار لليلة، ضمن ميزانية الإقامة (حوالي {cible['ar']} دينار لليلة)."), None
        return _phrases(fr=f"{p['fr']} DT par personne, dans votre budget (environ {cible['fr']} DT par activité).",
                        en=f"{p['en']} DT per person, within your budget (about {cible['en']} DT per activity).",
                        ar=f"{p['ar']} دينار للشخص، ضمن ميزانيتك (حوالي {cible['ar']} دينار للنشاط)."), None
    e = {lg: nombre(f["ecart"], lg) for lg in LANGUES}
    if nuit:
        return None, _phrases(fr=f"{p['fr']} DT la nuit : {e['fr']} DT au-dessus de votre budget par nuit.",
                              en=f"{p['en']} DT per night: {e['en']} DT above your nightly budget.",
                              ar=f"{p['ar']} دينار لليلة: أكثر من ميزانيتك الليلية بـ{e['ar']} دينار.")
    return None, _phrases(fr=f"{p['fr']} DT par personne : {e['fr']} DT au-dessus de la cible de votre budget.",
                          en=f"{p['en']} DT per person: {e['en']} DT above your budget target.",
                          ar=f"{p['ar']} دينار للشخص: أكثر من الميزانية المستهدفة بـ{e['ar']} دينار.")


def _distance(c: dict, _ctx: dict) -> tuple[Phrases | None, Phrases | None]:
    f = c["faits"]
    if "distance_km" not in f:
        return None, None
    d = {lg: nombre(f["distance_km"], lg) for lg in LANGUES}
    r = {lg: _reference(f, lg) for lg in LANGUES}
    if c["valeur"] >= 0.5:
        return _phrases(fr=f"À {d['fr']} km de {r['fr']}.", en=f"{d['en']} km from {r['en']}.",
                        ar=f"على بعد {d['ar']} كم من {r['ar']}."), None
    return None, _phrases(fr=f"À {d['fr']} km de {r['fr']} : prévoir le trajet.",
                          en=f"{d['en']} km from {r['en']}: plan the journey.",
                          ar=f"على بعد {d['ar']} كم من {r['ar']}: خطط للتنقل.")


def _marche(c: dict, _ctx: dict) -> tuple[Phrases | None, Phrases | None]:
    f = c["faits"]
    if "niveau" not in f:
        return None, None
    n = f["niveau"]
    if f.get("depasse"):
        if f.get("max") is None:
            return None, _phrases(fr=f"Attention : activité physique (marche {n}/3), à vérifier avec des enfants.",
                                  en=f"Note: physically demanding (walking {n}/3), check it suits children.",
                                  ar=f"تنبيه: نشاط بدني (مستوى المشي {n}/3)، تحقق من ملاءمته للأطفال.")
        m = f["max"]
        return None, _phrases(fr=f"Attention : marche de niveau {n}/3, au-delà de votre souhait ({m}/3) ; niveau à confirmer.",
                              en=f"Note: walking level {n}/3, above your wish ({m}/3); level to be confirmed.",
                              ar=f"تنبيه: مستوى المشي {n}/3، أعلى من رغبتك ({m}/3)؛ المستوى يحتاج إلى تأكيد.")
    if f.get("max") is None:
        return None, None
    return _phrases(fr=f"Peu de marche (niveau {n}/3), conforme à votre demande.",
                    en=f"Little walking (level {n}/3), as you asked.",
                    ar=f"مشي قليل (المستوى {n}/3)، كما طلبت."), None


def _moment(c: dict, _ctx: dict) -> tuple[Phrases | None, Phrases | None]:
    f = c["faits"]
    if "moment" not in f or f["moment"] not in MOMENTS:
        return None, None
    m = {lg: MOMENTS[f["moment"]][LANGUES.index(lg)] for lg in LANGUES}
    if f.get("accord") and f.get("voulu"):
        return _phrases(fr=f"Idéale {m['fr']}, comme vous le souhaitez.", en=f"Best enjoyed {m['en']}, as you wish.",
                        ar=f"مثالي {m['ar']}، كما ترغب."), None
    if not f.get("accord"):
        return None, _phrases(fr=f"Se fait plutôt {m['fr']}.", en=f"Usually takes place {m['en']}.",
                              ar=f"يتم عادة {m['ar']}.")
    return None, None


def _meteo(c: dict, _ctx: dict) -> tuple[Phrases | None, Phrases | None]:
    f = c["faits"]
    if "interieur" not in f:
        return None, None
    n, t = f["jours_pluie"], f.get("temp_max")
    if f.get("froid_pour_la_plage") and t is not None:
        tt = {lg: nombre(t, lg) for lg in LANGUES}
        return None, _phrases(fr=f"Mer et plage avec {tt['fr']} °C au maximum prévus : eau fraîche.",
                              en=f"Sea and beach with a forecast high of {tt['en']} °C: cool water.",
                              ar=f"بحر وشاطئ مع حرارة قصوى متوقعة {tt['ar']} °C: الماء بارد.")
    if f["interieur"] and n > 0:
        return _phrases(fr=f"En intérieur, utile si la pluie arrive (jours de pluie prévus : {n}).",
                        en=f"Indoors, handy if it rains (rainy days forecast: {n}).",
                        ar=f"في الداخل، مفيد إذا أمطرت (عدد أيام المطر المتوقعة: {n})."), None
    if not f["interieur"] and n == 0:
        return _phrases(fr="En plein air, et aucune pluie n'est prévue.", en="Outdoors, and no rain is forecast.",
                        ar="في الهواء الطلق، ولا أمطار متوقعة."), None
    if not f["interieur"] and n > 0:
        return None, _phrases(fr=f"En plein air alors que de la pluie est prévue (jours de pluie : {n}).",
                              en=f"Outdoors while rain is forecast (rainy days: {n}).",
                              ar=f"في الهواء الطلق مع توقع أمطار (عدد أيام المطر: {n}).")
    return None, None


def _note(c: dict, _ctx: dict) -> tuple[Phrases | None, Phrases | None]:
    f = c["faits"]
    if not f.get("nb_avis"):
        return None, None
    moy = {lg: nombre(f["moyenne"], lg) for lg in LANGUES}
    n = f["nb_avis"]
    phrase = _phrases(fr=f"Note des voyageurs : {moy['fr']}/5 (avis : {n}).", en=f"Traveller rating: {moy['en']}/5 (reviews: {n}).",
                      ar=f"تقييم المسافرين: {moy['ar']}/5 (عدد التقييمات: {n}).")
    return (phrase, None) if c["valeur"] >= 0.7 else (None, phrase)


def _profil(c: dict, _ctx: dict) -> tuple[Phrases | None, Phrases | None]:
    f = c["faits"]
    equip = [e.strip() for e in f.get("equipements_adaptes") or []]
    if not equip:
        return None, None
    cles = [e.lower() for e in equip]
    return _phrases(**{lg: {"fr": "Équipements adaptés : {e}.", "en": "Suitable facilities: {e}.",
                            "ar": "مرافق مناسبة: {e}."}[lg].format(e=_liste(cles, EQUIPEMENTS, lg))
                       for lg in LANGUES}), None


def _etoiles(c: dict, _ctx: dict) -> tuple[Phrases | None, Phrases | None]:
    n = c["faits"].get("etoiles")
    if not n:
        return None, None
    return _phrases(fr=f"Établissement {n} étoiles.", en=f"{n}-star property.", ar=f"مؤسسة {n} نجوم."), None


GENERATEURS = {"pertinence": _pertinence, "themes": _themes, "public": _public, "prix": _prix,
               "distance": _distance, "marche": _marche, "moment": _moment, "meteo": _meteo, "note": _note,
               "profil": _profil, "etoiles": _etoiles}
SECOURS = _phrases(fr="Proposé dans la ville de votre séjour.", en="Suggested in the city of your stay.",
                   ar="مقترح في مدينة إقامتك.")


def generer_raisons(detail: dict[str, dict], source: str, seuil_mise_en_garde: float,
                    maxi: int = 3) -> dict[str, list[str]]:
    """Raisons d'un résultat à partir du détail de `criteres.agreger`. 2 à 3 phrases par langue."""
    ctx = {"source": source}
    actifs = sorted(((nom, c) for nom, c in detail.items() if c["valeur"] is not None and c["poids"] > 0),
                    key=lambda p: -p[1]["contribution"])
    positives: list[Phrases] = []
    gardes: list[tuple[float, Phrases]] = []  # (perte de score, phrase) : la plus coûteuse d'abord
    for nom, c in actifs:
        positive, garde = GENERATEURS[nom](c, ctx)
        marche_depasse = nom == "marche" and c["faits"].get("depasse")
        if garde is not None and marche_depasse:
            gardes.append((float("inf"), garde))  # toujours signalée en premier (tags non validés)
        elif garde is not None and c["valeur"] < seuil_mise_en_garde:
            gardes.append((c["poids"] * (1 - c["valeur"]), garde))
        elif positive is not None and c["valeur"] >= 0.7 and nom != "pertinence":
            positives.append(positive)
    # La pertinence ne sert que si rien de plus parlant n'est disponible.
    if len(positives) < 2 and "pertinence" in dict(actifs) and dict(actifs)["pertinence"]["valeur"] >= 0.7:
        positives.append(_pertinence({}, ctx)[0])
    gardes.sort(key=lambda g: -g[0])
    garde = [g for _, g in gardes[:1]]
    for secours in (_pertinence({}, ctx)[0], SECOURS):  # au moins 2 phrases, la mise en garde en dernier
        if len(positives) + len(garde) >= 2:
            break
        if secours not in positives:
            positives.append(secours)
    choisies = positives[: maxi - len(garde)] + garde
    return {lg: [p[lg] for p in choisies] for lg in LANGUES}
