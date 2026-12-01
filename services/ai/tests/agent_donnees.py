"""Données simulées des tests de l'agent (lot A2) : Djerba, avec ou sans transport.

Les candidats sont des activités de démo au score fictif, mais leurs composantes et leurs raisons
sont calculées par les vraies fonctions de l'étape 6 (`criteres`, `agreger`, `generer_raisons`) et les
options de transport par `classer_offres` : même format que la production.
"""

from contextlib import contextmanager
from datetime import date
from typing import Any

from app.agent.planification import ContextePlanification
from app.agent.simulation import PlanificateurSimule, SourceCandidatsSimulee
from app.nlu.schemas import BesoinsTransport, DemandeVoyage
from app.recommandation import criteres as cr
from app.recommandation.parametres import lire_parametres
from app.recommandation.raisons import generer_raisons
from app.transport.classement import classer_offres

PARAMETRES = lire_parametres()
DATE_DEBUT = date(2026, 12, 10)

# (source_id, titre, prix DT, niveau de marche, latitude, longitude, thèmes, durée min)
ACTIVITES = [
    (12, "Atelier de poterie à Guellala", 40.0, 1, 33.7290, 10.8580, ["culture"], 120),
    (15, "Randonnée dans les palmeraies", 25.0, 3, 33.8070, 10.9900, ["nature", "aventure"], 180),
    (18, "Musée du patrimoine de Djerba", 10.0, 1, 33.7310, 10.8620, ["culture", "histoire"], 90),
    (21, "Plongée en apnée à Sidi Mahrez", 70.0, 2, 33.8550, 10.9990, ["plage", "nautique"], 150),
    (24, "Synagogue de la Ghriba", 5.0, 1, 33.8140, 10.8590, ["culture", "histoire"], 60),
    (27, "Excursion à pied dans la médina d'Houmt Souk", 15.0, 3, 33.8760, 10.8570, ["culture", "shopping"], 150),
    (30, "Après-midi plage à Sidi Mahrez", 0.0, 1, 33.8530, 10.9950, ["plage", "detente"], 180),
    (33, "Balade en calèche à Midoun", 30.0, 2, 33.8080, 10.9920, ["culture", "detente"], 60),
]
CENTRE_DJERBA = {"latitude": 33.8076, "longitude": 10.8451}


def demande_famille(**champs: Any) -> DemandeVoyage:
    """Scénario 1 : Djerba, 3 jours, 300 DT, famille (2 adultes, 2 enfants), culture + plage."""
    valeurs = {"destination": "Djerba", "date_debut": DATE_DEBUT, "duree_jours": 3, "budget_montant": 300,
               "budget_devise": "TND", "nb_adultes": 2, "nb_enfants": 2, "nb_voyageurs": 4,
               "type_voyage": "famille", "preferences": ["culture", "plage"]}
    return DemandeVoyage(**(valeurs | champs))


def demande_avion_voiture(**champs: Any) -> DemandeVoyage:
    """Scénario 4 : Tunis → Djerba en avion, 4 jours, 1200 DT à deux, avec une voiture."""
    valeurs = {"destination": "Djerba", "ville_depart": "Tunis", "date_debut": DATE_DEBUT, "duree_jours": 4,
               "budget_montant": 1200, "budget_devise": "TND", "nb_adultes": 2, "nb_voyageurs": 2,
               "type_voyage": "couple", "preferences": ["culture", "plage"], "budget_inclut_transport": True,
               "besoins_transport": BesoinsTransport(vol="oui", voiture="oui", transfert="indifferent")}
    return DemandeVoyage(**(valeurs | champs))


def candidats(demande: DemandeVoyage) -> list[dict[str, Any]]:
    """Activités au format `Recommandation` (étape 6), classées par score décroissant."""
    from app.agent.simulation import distance_km

    poids = PARAMETRES.poids_activites
    poids = poids.model_dump() if hasattr(poids, "model_dump") else dict(poids)
    sortie = []
    for sid, titre, prix, niveau, lat, lon, themes, duree in ACTIVITES:
        d = distance_km(CENTRE_DJERBA, {"latitude": lat, "longitude": lon})
        comp = {
            "themes": cr.themes(themes, list(demande.preferences)),
            "marche": cr.marche(niveau, demande, PARAMETRES.criteres.marche_penalite)[0],
            "prix": cr.prix(prix, 40.0),
            "distance": cr.distance(d, PARAMETRES.criteres.distance_echelle_km, "Djerba"),
        }
        score, detail = cr.agreger(comp, poids)
        sortie.append({
            "source": "activite", "source_id": sid, "titre": titre, "ville": "Djerba", "type": "Culture",
            "prix": prix, "devise": "DT", "latitude": lat, "longitude": lon, "lien": f"/activities/{sid}",
            "score": score, "composantes": detail,
            "raisons": generer_raisons(detail, "activite", PARAMETRES.criteres.mise_en_garde_seuil),
            "attributs": {"niveau_marche": niveau, "themes": themes, "duree_min": duree},
        })
    sortie.sort(key=lambda c: -c["score"])
    for rang, c in enumerate(sortie, 1):
        c["rang"] = rang
    return sortie


def _vol(id_: int, numero: str, compagnie: str, depart: str, arrivee: str, prix_total: float, origine: str,
         destination: str) -> dict[str, Any]:
    return {
        "escales": 0, "aeroports_escale": [],
        "segments": [{"id": id_, "compagnie": compagnie, "numero_vol": numero, "aeroport_depart": origine,
                      "aeroport_arrivee": destination, "depart_le": depart, "arrivee_le": arrivee,
                      "duree_min": 60, "classe": "economique", "prix": prix_total / 2, "places_disponibles": 9}],
        "aeroport_depart": origine, "aeroport_arrivee": destination, "depart_le": depart, "arrivee_le": arrivee,
        "duree_totale_min": 60, "attente_min": 0, "classe": "economique", "places_restantes": 9, "nb_passagers": 2,
        "prix_par_passager": prix_total / 2, "prix_total": prix_total, "devise": "DT", "ecart_jours": 0,
    }


VOLS_ALLER = [
    _vol(101, "TU660", "Tunisair", "2026-12-10T06:40:00+01:00", "2026-12-10T07:40:00+01:00", 180.0, "TUN", "DJE"),
    _vol(102, "BJ214", "Nouvelair", "2026-12-10T11:15:00+01:00", "2026-12-10T12:15:00+01:00", 150.0, "TUN", "DJE"),
    _vol(103, "TU664", "Tunisair", "2026-12-10T17:30:00+01:00", "2026-12-10T18:30:00+01:00", 210.0, "TUN", "DJE"),
]
VOLS_RETOUR = [
    _vol(111, "TU661", "Tunisair", "2026-12-13T08:00:00+01:00", "2026-12-13T09:00:00+01:00", 170.0, "DJE", "TUN"),
    _vol(112, "BJ215", "Nouvelair", "2026-12-13T14:00:00+01:00", "2026-12-13T15:00:00+01:00", 150.0, "DJE", "TUN"),
    _vol(113, "TU665", "Tunisair", "2026-12-13T20:00:00+01:00", "2026-12-13T21:00:00+01:00", 190.0, "DJE", "TUN"),
]
VOITURES = [
    {"id": 201, "agence": "Djerba Cars", "categorie": "economique", "nb_places": 5, "transmission": "manuelle",
     "prix_jour": 80.0, "nb_jours": 4, "prix_total": 320.0, "aeroport": "DJE", "ville": "Djerba"},
    {"id": 202, "agence": "Île Location", "categorie": "suv", "nb_places": 5, "transmission": "automatique",
     "prix_jour": 120.0, "nb_jours": 4, "prix_total": 480.0, "aeroport": "DJE", "ville": "Djerba"},
]
TRANSFERT_ARRIVEE = [{"id": 301, "type_vehicule": "berline", "capacite": 4, "bagages": 4, "prix_total": 35.0,
                      "prix_par_passager": 17.5, "duree_min": 30}]
TRANSFERT_DEPART = [{"id": 302, "type_vehicule": "berline", "capacite": 4, "bagages": 4, "prix_total": 35.0,
                     "prix_par_passager": 17.5, "duree_min": 30}]


def options_transport(demande: DemandeVoyage, avec_transferts: bool = False) -> dict[str, list[dict[str, Any]]]:
    """Top-3 classé de chaque recherche, par `classer_offres` (étape 6)."""
    p = PARAMETRES.transport
    options = {
        "vol_aller": classer_offres("vol", "vol_aller", VOLS_ALLER, demande, p),
        "vol_retour": classer_offres("vol", "vol_retour", VOLS_RETOUR, demande, p),
        "voiture": classer_offres("voiture", "voiture", VOITURES, demande, p),
    }
    if avec_transferts:
        options["transfert_arrivee"] = classer_offres("transfert", "transfert_arrivee", TRANSFERT_ARRIVEE, demande, p)
        options["transfert_depart"] = classer_offres("transfert", "transfert_depart", TRANSFERT_DEPART, demande, p)
    return options


class SourceDemo(SourceCandidatsSimulee):
    """Source simulée qui reclasse les candidats pour la demande reçue (comme le ferait l'étape 6)."""

    async def activites(self, demande: DemandeVoyage, k: int) -> list[dict[str, Any]]:
        self.appels.append(("activites", k))
        return candidats(demande)[:k]


def source_demo(demande: DemandeVoyage) -> SourceDemo:
    transferts = options_transport(demande, avec_transferts=True)
    return SourceDemo(candidats(demande), {k: v for k, v in transferts.items() if k.startswith("transfert")})


def contexte_initial(demande: DemandeVoyage, transport: bool) -> ContextePlanification:
    return ContextePlanification(candidats_activites=candidats(demande),
                                 options_transport=options_transport(demande) if transport else {})


def planificateur() -> PlanificateurSimule:
    return PlanificateurSimule(date_reference=DATE_DEBUT)


@contextmanager
def fabrique(db):
    """Fabrique de sessions pour le code testé : toujours la session de test (transaction annulée)."""
    yield db
