"""`DemandeVoyage` (module 1) → requête de recherche du module 2, sans LLM.

Texte = activités souhaitées + libellés des thèmes préférés + type de voyage, dans la langue de la
demande (la darija, écrite surtout en lettres latines, prend les libellés français).
Filtres = destination et autres villes. Aucun prix maximal n'est déduit du budget : la ventilation
du budget (hébergement, transport, repas, activités) revient aux modules 3 et 5.
"""

from app.nlu.schemas import DemandeVoyage

LIBELLES_THEMES = {
    "plage": ("plage", "beach", "شاطئ"),
    "culture": ("culture et patrimoine", "culture and heritage", "ثقافة وتراث"),
    "histoire": ("histoire, sites historiques", "history, historic sites", "تاريخ ومواقع أثرية"),
    "nature": ("nature", "nature", "طبيعة"),
    "gastronomie": ("gastronomie, cuisine locale", "food, local cuisine", "مأكولات محلية"),
    "aventure": ("aventure", "adventure", "مغامرة"),
    "detente": ("détente, bien-être", "relaxation, wellness", "استرخاء"),
    "shopping": ("shopping, souks", "shopping, souks", "تسوق وأسواق"),
    "nautique": ("activités nautiques", "water sports", "رياضات مائية"),
    "desert": ("désert, Sahara", "desert, Sahara", "صحراء"),
}
LIBELLES_TYPE_VOYAGE = {
    "famille": ("en famille avec enfants", "family with kids", "مع العائلة والأطفال"),
    "couple": ("en couple", "for a couple", "لزوجين"),
    "solo": ("en solo", "solo traveller", "مسافر بمفرده"),
    "amis": ("entre amis", "with friends", "مع الأصدقاء"),
    "groupe": ("en groupe", "for a group", "لمجموعة"),
}
TEXTE_PAR_DEFAUT = ("activités et visites", "activities and sightseeing", "أنشطة وزيارات")
INDICE_LANGUE = {"fr": 0, "darija": 0, "en": 1, "ar": 2}


def langue_affichage(demande: DemandeVoyage) -> str:
    return {"en": "en", "ar": "ar"}.get(demande.langue, "fr")


def texte_depuis_demande(demande: DemandeVoyage) -> str:
    i = INDICE_LANGUE.get(demande.langue, 0)
    morceaux = list(demande.activites_souhaitees)
    morceaux += [LIBELLES_THEMES[t][i] for t in demande.preferences if t in LIBELLES_THEMES]
    if demande.type_voyage:
        morceaux.append(LIBELLES_TYPE_VOYAGE[demande.type_voyage][i])
    if not morceaux:
        morceaux.append(TEXTE_PAR_DEFAUT[i])
    return ", ".join(morceaux)


def villes_depuis_demande(demande: DemandeVoyage) -> list[str]:
    villes = [demande.destination] if demande.destination else []
    return villes + [v for v in demande.autres_villes if v not in villes]
