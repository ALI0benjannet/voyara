"""Aperçu des activités proposées à partir de la demande comprise.

Réutilise le `MoteurRecherche` de la validation DL (TF-IDF et e5 gelé, catalogue de
`data/dl/activites.json`) : la requête est construite avec les activités souhaitées, les
préférences et la destination, puis les résultats sont filtrés sur la destination et les autres
villes. Ce n'est PAS la recommandation (budget, créneaux, score explicable : étapes 5 et 6).
"""

from typing import Any

from app.dl.recherche import MoteurRecherche

METHODES = ("tfidf", "e5_gele")
TOP = 5

# Codes de thèmes du module 1 → mots français, langue des textes indexés.
LIBELLES_THEMES = {
    "plage": "plage", "culture": "culture", "histoire": "histoire", "nature": "nature",
    "gastronomie": "gastronomie", "aventure": "aventure", "detente": "détente", "shopping": "shopping",
    "nautique": "activités nautiques", "desert": "désert",
}
# Villes du module 1 rattachées à une autre ville dans le catalogue de démonstration.
VILLE_DU_CATALOGUE = {"Sidi Bou Saïd": "Tunis", "Carthage": "Tunis"}


def construire_requete(demande: dict[str, Any]) -> str:
    morceaux = [a for a in demande.get("activites_souhaitees") or [] if isinstance(a, str)]
    morceaux += [LIBELLES_THEMES.get(p, p) for p in demande.get("preferences") or [] if isinstance(p, str)]
    if demande.get("destination"):
        morceaux.append(str(demande["destination"]))
    return " ".join(m.strip() for m in morceaux if m and m.strip())


def villes_demandees(demande: dict[str, Any]) -> list[str]:
    villes = [demande.get("destination")] + list(demande.get("autres_villes") or [])
    sortie: list[str] = []
    for v in villes:
        if isinstance(v, str) and v:
            v = VILLE_DU_CATALOGUE.get(v, v)
            if v not in sortie:
                sortie.append(v)
    return sortie


def proposer(moteur: MoteurRecherche, demande: dict[str, Any]) -> dict[str, Any]:
    requete = construire_requete(demande)
    villes = villes_demandees(demande)
    if not requete:
        return {"requete": "", "villes": villes, "methodes": {}}
    brut = moteur.rechercher(requete, list(METHODES), k=len(moteur.catalogue.cles))
    methodes = {}
    for methode, sortie in brut["methodes"].items():
        resultats = sortie.get("resultats") or []
        if villes:
            resultats = [r for r in resultats if r.get("ville") in villes]
        top = [{"rang": i, "titre": r["titre"], "ville": r.get("ville"), "categorie": r.get("categorie"),
                "score": r["score"]} for i, r in enumerate(resultats[:TOP], start=1)]
        methodes[methode] = {k: v for k, v in sortie.items()
                             if k in ("disponible", "en_chargement", "erreur", "latence_ms")} | {"resultats": top}
    return {"requete": requete, "villes": villes, "methodes": methodes}
