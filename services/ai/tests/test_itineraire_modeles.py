"""Contrat de l'itinéraire (étape 7, lot O1) : tests purs, sans base ni réseau."""

from datetime import date, time

import pytest
from pydantic import ValidationError

from app.itineraire.modeles import (MOMENTS, POSTES_BUDGET, Budget, Creneau, Etape, Itineraire, Jour)
from app.nlu.schemas import DemandeVoyage


def _etape(**surcharges) -> Etape:
    valeurs = {"type": "activite", "source": "catalog.activite", "source_id": 12,
               "heure_debut": time(9, 30), "duree_min": 120, "cout_estime_dt": 45.0,
               "distance_depuis_precedent_km": 3.2, "raisons": ["thème culture", "à 3,2 km"]}
    return Etape(**(valeurs | surcharges))


def _budget(**postes) -> Budget:
    valeurs = {poste: 0.0 for poste in POSTES_BUDGET} | postes
    return Budget(**valeurs, total=round(sum(valeurs.values()), 2))


def _itineraire() -> Itineraire:
    demande = DemandeVoyage(destination="Djerba", duree_jours=3, budget_montant=300,
                            budget_devise="TND", type_voyage="famille")
    jour = Jour(date=date(2026, 12, 5), creneaux=[
        Creneau(moment="matin", etapes=[_etape()]),
        Creneau(moment="midi", etapes=[_etape(type="repas", source="forfait", source_id=None,
                                              heure_debut=time(12, 30), duree_min=60,
                                              cout_estime_dt=50.0, distance_depuis_precedent_km=None)]),
    ])
    return Itineraire(demande=demande, jours=[jour], transport={},
                      budget=_budget(activites=45.0, restaurants=50.0), score_global=0.82,
                      avertissements=[])


def test_contrat_champs_exacts():
    """Le JSON sérialisé contient exactement les champs du §5 du plan d'équipe."""
    donnees = _itineraire().model_dump(mode="json")
    assert set(donnees) == {"demande", "jours", "transport", "budget", "score_global", "avertissements"}
    assert set(donnees["jours"][0]) == {"date", "creneaux"}
    assert set(donnees["jours"][0]["creneaux"][0]) == {"moment", "etapes"}
    assert set(donnees["jours"][0]["creneaux"][0]["etapes"][0]) == {
        "type", "source", "source_id", "heure_debut", "duree_min", "cout_estime_dt",
        "distance_depuis_precedent_km", "raisons",
        "nom", "latitude", "longitude"}  # ajoutés à l'étape 9 (frise et carte), facultatifs
    assert set(donnees["budget"]) == set(POSTES_BUDGET) | {"total", "transport_inclus"}


def test_aller_retour_json():
    itineraire = _itineraire()
    relu = Itineraire.model_validate_json(itineraire.model_dump_json())
    assert relu == itineraire
    assert relu.jours[0].creneaux[0].etapes[0].heure_debut == time(9, 30)


def test_moments_ordonnes():
    assert MOMENTS == ("matin", "midi", "apres_midi", "soir")


@pytest.mark.parametrize("type_etape", ["activite", "repas", "detente", "trajet", "vol",
                                        "transfert", "location_voiture"])
def test_types_etape_acceptes(type_etape):
    assert _etape(type=type_etape).type == type_etape


@pytest.mark.parametrize("champ, valeur", [
    ("type", "hotel"), ("duree_min", -1), ("cout_estime_dt", -0.5),
    ("distance_depuis_precedent_km", -2.0), ("source", ""),
])
def test_etape_refusee(champ, valeur):
    with pytest.raises(ValidationError):
        _etape(**{champ: valeur})


def test_champ_inconnu_refuse():
    with pytest.raises(ValidationError):
        _etape(prix=10)


def test_moment_inconnu_refuse():
    with pytest.raises(ValidationError):
        Creneau(moment="nuit", etapes=[])


def test_moment_duplique_refuse():
    with pytest.raises(ValidationError, match="au plus une fois"):
        Jour(date=date(2026, 12, 5), creneaux=[Creneau(moment="matin"), Creneau(moment="matin")])


def test_budget_total_incoherent_refuse():
    with pytest.raises(ValidationError, match="somme des postes"):
        Budget(vols=100.0, activites=50.0, total=200.0)


def test_budget_poste_negatif_refuse():
    with pytest.raises(ValidationError):
        Budget(vols=-10.0, total=-10.0)


def test_budget_total_tolere_au_centime():
    assert Budget(activites=10.004, restaurants=20.004, total=30.0).total == 30.0


def test_budget_transport_inclus():
    budget = _budget(vols=400.0, transferts=60.0, location_voiture=150.0, hebergement=300.0,
                     restaurants=120.0, activites=80.0, deplacements=0.0).model_copy(
                         update={"transport_inclus": True})
    assert budget.transport == 610.0
    assert budget.montant_soumis_au_budget == 1110.0


def test_budget_transport_exclu():
    budget = _budget(vols=400.0, transferts=60.0, hebergement=300.0, restaurants=120.0,
                     activites=80.0, deplacements=25.5)
    assert budget.transport_inclus is False
    assert budget.transport == 460.0
    # Les déplacements sur place (taxi) restent soumis au budget.
    assert budget.montant_soumis_au_budget == 525.5
    # Les propriétés ne sont pas sérialisées : le contrat JSON reste exact.
    assert "transport" not in budget.model_dump()
