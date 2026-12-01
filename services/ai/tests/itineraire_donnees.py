"""Données et doublures des tests de l'itinéraire (étape 7, lot O3).

Réutilise `agent_donnees` (candidats de Djerba avec les composantes réelles de l'étape 6, vols, voitures
et transferts classés par `classer_offres`). Ajoute :

- `PLANIFICATEURS` : les planificateurs à tester. Aujourd'hui `PlanificateurSimule` ; plus tard, toute
  classe `Planificateur*` (avec une méthode `planifier`, constructible sans argument ou avec
  `date_reference=`) définie dans `app.itineraire.solveur` (lot O2), si ce module est importable ;
- `SEJOURS_DJERBA` : les 6 hébergements de Djerba du seed de démonstration de catalog
  (`services/catalog/scripts/seed_offres_voyage_demo.py`), au format `Recommandation` ;
- des vols retour décalés à la date de fin du séjour, pour générer des durées variées.
"""

import importlib
import inspect
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

from agent_donnees import (
    DATE_DEBUT,
    PARAMETRES,
    VOLS_RETOUR,
    SourceDemo,
    candidats,
    options_transport,
)
from app.agent.simulation import PlanificateurSimule
from app.nlu.schemas import DemandeVoyage
from app.transport.classement import classer_offres


def _fabriques() -> list[tuple[str, Callable[[], Any]]]:
    fabriques: list[tuple[str, Callable[[], Any]]] = [
        ("PlanificateurSimule", lambda: PlanificateurSimule(date_reference=DATE_DEBUT))]
    try:
        module = importlib.import_module("app.itineraire.solveur")
    except ImportError:
        return fabriques  # solveur O2 pas encore livré : les tests tournent sur la simulation seule
    for nom, classe in vars(module).items():
        if (inspect.isclass(classe) and nom.startswith("Planificateur") and classe.__module__ == module.__name__
                and hasattr(classe, "planifier")):
            parametres = inspect.signature(classe).parameters
            if "date_reference" in parametres:
                fabriques.append((nom, lambda c=classe: c(date_reference=DATE_DEBUT)))
            else:
                fabriques.append((nom, lambda c=classe: c()))
    return fabriques


PLANIFICATEURS = _fabriques()

# (nom, prix_nuit DT, capacité) — seed de démonstration de catalog, zone Djerba.
SEJOURS = [("Studio du Souk", 95.0, 2), ("Dar Fresques d'Erriadh", 150.0, 2), ("Houch Yasmina", 180.0, 2),
           ("Dar El Menzel", 240.0, 5), ("Hôtel Les Dunes de Midoun", 320.0, 4), ("Hôtel Lagune d'Aghir", 520.0, 2)]


def sejour(nom: str) -> dict[str, Any]:
    i, (titre, prix, capacite) = next((i, s) for i, s in enumerate(SEJOURS) if s[0] == nom)
    return {"source": "hebergement", "source_id": 900 + i, "titre": titre, "ville": "Djerba", "prix": prix,
            "devise": "DT", "attributs": {"capacite": capacite}, "lien": f"/stays/{900 + i}"}


SEJOURS_DJERBA = [sejour(s[0]) for s in SEJOURS]


class SourceHebergementSimulee:
    def __init__(self, hebergements: list[dict[str, Any]] | None = None, erreur: Exception | None = None):
        self._hebergements = list(hebergements or [])
        self.erreur = erreur
        self.appels: list[int] = []

    async def hebergements(self, demande: DemandeVoyage, k: int) -> list[dict[str, Any]]:
        self.appels.append(k)
        if self.erreur:
            raise self.erreur
        return [dict(h) for h in self._hebergements[:k]]


def _decaler(offre: dict[str, Any], jours: int) -> dict[str, Any]:
    def d(valeur: str) -> str:
        jour = date.fromisoformat(valeur[:10]) + timedelta(days=jours)
        return jour.isoformat() + valeur[10:]

    copie = dict(offre, depart_le=d(offre["depart_le"]), arrivee_le=d(offre["arrivee_le"]))
    copie["segments"] = [dict(s, depart_le=d(s["depart_le"]), arrivee_le=d(s["arrivee_le"])) for s in offre["segments"]]
    return copie


def options_transport_duree(demande: DemandeVoyage, decalage_retour: int = 0) -> dict[str, list[dict[str, Any]]]:
    """Comme `agent_donnees.options_transport`, mais vols retour le dernier jour du séjour demandé
    (convention « N jours = N − 1 nuits »), décalés de `decalage_retour` jours (option à ± 1 jour, séjour
    plus court ou plus long : les vols ne tombent pas toujours le dernier jour)."""
    options = options_transport(demande, avec_transferts=True)
    fin = DATE_DEBUT + timedelta(days=(demande.duree_jours or 4) - 1 + decalage_retour)
    ecart = (fin - date.fromisoformat(VOLS_RETOUR[0]["depart_le"][:10])).days
    if ecart:
        retours = [_decaler(v, ecart) for v in VOLS_RETOUR]
        options["vol_retour"] = classer_offres("vol", "vol_retour", retours, demande, PARAMETRES.transport)
    return options


def source_complete(demande: DemandeVoyage, decalage_retour: int = 0) -> SourceDemo:
    """Activités reclassées pour la demande + vols, voitures et transferts (filtrés par type demandé)."""
    return SourceDemo(candidats(demande), options_transport_duree(demande, decalage_retour))


class SourceParDemande(SourceDemo):
    """Source simulée qui, comme les étapes 5 et 6 réelles, recalcule tout pour la demande reçue : activités
    reclassées et Top-3 de chaque transport demandé, vols retour le dernier jour du séjour demandé.
    Utilisée par les scénarios de l'agent (lot A4), où la demande change d'un tour à l'autre."""

    def __init__(self):
        super().__init__([], {})

    async def transport(self, demande: DemandeVoyage, types: list) -> dict[str, list[dict[str, Any]]]:
        from app.agent.planification import type_de_cle

        self.appels.append(("transport", list(types)))
        return {c: o for c, o in options_transport_duree(demande).items() if type_de_cle(c) in types}
