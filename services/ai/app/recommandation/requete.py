"""Requêtes de recherche du module 3, construites en FRANÇAIS depuis la `DemandeVoyage` normalisée.

Leçon de l'étape 5 : la darija est faible en recherche (nDCG@10 ≈ 0,34-0,38) et le texte indexé
est surtout français. La requête prend donc les libellés français des thèmes et du type de voyage,
et les activités souhaitées passent par un petit lexique ar / darija / en → fr (les activités sont
recopiées dans la langue du message par le module 1). Une activité absente du lexique est gardée
telle quelle : e5 est multilingue.

Les activités et les hébergements sont cherchés SÉPARÉMENT (filtre `sources`), jamais dans un
classement commun avec les POI (effet « hub » mesuré à l'étape 5 : 0,820 → 0,575).
"""

import re

from app.nlu.schemas import DemandeVoyage
from app.recherche.demande import LIBELLES_THEMES, LIBELLES_TYPE_VOYAGE, villes_depuis_demande
from app.recherche.texte import normaliser_fts

# Clés normalisées par `normaliser_fts` (minuscules, arabe unifié) ; recherche par sous-chaîne.
LEXIQUE_ACTIVITES: dict[str, str] = {
    # anglais
    "scuba diving": "plongée sous-marine", "diving": "plongée", "snorkeling": "plongée avec masque et tuba",
    "snorkelling": "plongée avec masque et tuba", "camel ride": "balade en dromadaire",
    "horse riding": "équitation", "hot air balloon": "montgolfière", "boat trip": "excursion en bateau",
    "hiking": "randonnée", "water park": "parc aquatique", "waterpark": "parc aquatique",
    "cooking class": "cours de cuisine", "museum": "musée", "street food": "cuisine de rue",
    "parasailing": "parachute ascensionnel", "quad": "quad dans les dunes",
    # arabe (forme normalisée : ة → ه, أ/إ → ا)
    "غوص": "plongée", "كواد": "quad dans les dunes", "ركوب الخيل": "équitation",
    "ركوب الجمال": "balade en dromadaire", "جوله بحريه": "excursion en bateau", "حمام": "hammam",
    "تدليك": "massage", "متحف": "musée", "سوق": "souk", "رباط": "ribat", "المدينه العتيقه": "médina",
    "بارك اكواتيك": "parc aquatique", "كورس طبخ": "cours de cuisine", "مهرجان": "festival",
    "الشبيكه": "Chébika", "تمغزه": "Tamerza", "اونغ جمل": "Ong Jemel",
    # darija en lettres latines
    "ghats": "plongée", "ghous": "plongée", "jmel": "balade en dromadaire", "5ayl": "équitation",
    "babbour": "excursion en bateau", "flouka": "excursion en bateau", "7ammam": "hammam",
    "souk": "souk", "mat7af": "musée", "matha7af": "musée",
}

_ESPACES = re.compile(r"\s+")


def traduire_activite(activite: str) -> str:
    """Libellé français d'une activité souhaitée (lexique), sinon l'activité telle quelle."""
    cle = normaliser_fts(activite)
    for source, francais in sorted(LEXIQUE_ACTIVITES.items(), key=lambda p: -len(p[0])):
        if source in cle:
            return francais
    return _ESPACES.sub(" ", activite).strip()


def requete_activites(demande: DemandeVoyage) -> str:
    morceaux: list[str] = []
    for activite in demande.activites_souhaitees:
        francais = traduire_activite(activite)
        if francais not in morceaux:
            morceaux.append(francais)
    morceaux += [LIBELLES_THEMES[t][0] for t in demande.preferences if t in LIBELLES_THEMES]
    if demande.type_voyage:
        morceaux.append(LIBELLES_TYPE_VOYAGE[demande.type_voyage][0])
    return ", ".join(morceaux) or "activités et visites"


EQUIPEMENTS_PAR_TYPE = {
    "famille": "hôtel familial, chambres familiales, club enfants, piscine",
    "couple": "séjour romantique, terrasse vue mer, spa",
    "solo": "maison d'hôtes conviviale, bon rapport qualité-prix",
    "amis": "appartement, cuisine équipée, piscine",
    "groupe": "appartement spacieux, cuisine équipée",
}


def requete_hebergements(demande: DemandeVoyage) -> str:
    morceaux = ["hébergement"]
    if demande.type_voyage:
        morceaux.append(EQUIPEMENTS_PAR_TYPE[demande.type_voyage])
    if "plage" in demande.preferences or "nautique" in demande.preferences:
        morceaux.append("plage")
    if "detente" in demande.preferences:
        morceaux.append("spa, thalasso")
    if "culture" in demande.preferences or "histoire" in demande.preferences:
        morceaux.append("médina, patio")
    if "desert" in demande.preferences:
        morceaux.append("palmeraie, désert")
    return ", ".join(morceaux)


def villes(demande: DemandeVoyage) -> list[str]:
    return villes_depuis_demande(demande)
