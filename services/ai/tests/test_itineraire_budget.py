"""Budget ventilé en 7 postes (étape 7, lot O1) : tests purs, sans base ni réseau.

Les offres reprennent le format des routes internes de catalog ; la configuration est fixée ici
pour que les tests ne dépendent pas du `.env`.
"""

import pytest

from app.config import settings
from app.itineraire.budget import (ChoixVoyage, calculer_budget, cout_activites, cout_deplacements,
                                   cout_hebergement, cout_location_voiture, cout_restaurants,
                                   cout_transferts, cout_vols, depassement, nb_nuits, nb_personnes,
                                   plafond_budget, respecte_budget)
from app.itineraire.modeles import POSTES_BUDGET
from app.nlu.schemas import DemandeVoyage

CONFIG = settings.model_copy(update={
    "ITINERAIRE_REPAS_FORFAIT_DT": 25.0, "ITINERAIRE_CARBURANT_PRIX_LITRE_DT": 2.5,
    "ITINERAIRE_VOITURE_CONSO_L_100KM": 8.0, "ITINERAIRE_TAXI_DT_PAR_KM": 1.0,
    "ITINERAIRE_TAXI_PLACES": 4,
})

VOL_ALLER = {"id": 1, "prix_par_passager": 180.0, "prix_total": 360.0, "nb_passagers": 2, "ecart_jours": 0}
VOL_RETOUR = {"id": 2, "prix_par_passager": 195.5, "prix_total": 391.0, "nb_passagers": 2, "ecart_jours": 0}
VOITURE = {"id": 7, "prix_jour": 90.0, "nb_jours": 4, "prix_total": 360.0}
TRANSFERT = {"id": 3, "prix_total": 45.0, "prix_par_passager": 22.5}
SEJOUR = {"id": 5, "prix_nuit": 120.0, "capacite": 2}


def _demande(**champs) -> DemandeVoyage:
    return DemandeVoyage(**({"destination": "Djerba", "duree_jours": 3} | champs))


# --- Voyageurs et durée -------------------------------------------------------------

def test_nb_personnes_adultes_enfants():
    assert nb_personnes(_demande(nb_adultes=2, nb_enfants=2)) == (2, 2, [])


def test_nb_personnes_depuis_nb_voyageurs():
    assert nb_personnes(_demande(nb_voyageurs=4, nb_enfants=1)) == (3, 1, [])


def test_nb_personnes_suppose_et_signale():
    adultes, enfants, avert = nb_personnes(_demande(type_voyage="couple"))
    assert (adultes, enfants) == (2, 0)
    assert "supposé" in avert[0]


def test_nb_nuits():
    assert nb_nuits(_demande(duree_jours=4)) == 3
    # Sortie du module 1 pour « 4 jours » (nuits = jours) : convention N jours = N − 1 nuits, duree_jours prioritaire.
    assert nb_nuits(_demande(duree_jours=4, nb_nuits=4)) == 3
    assert nb_nuits(_demande(duree_jours=1)) == 0
    assert nb_nuits(_demande(duree_jours=None, nb_nuits=5)) == 5
    assert nb_nuits(_demande(duree_jours=None)) == 0


# --- Un test par poste --------------------------------------------------------------

def test_poste_vols_aller_retour_tous_passagers():
    assert cout_vols(VOL_ALLER, VOL_RETOUR, 2) == 751.0
    # Repli sur le prix par passager si le total manque.
    assert cout_vols({"prix_par_passager": 100.0}, None, 3) == 300.0
    assert cout_vols(None, None, 2) == 0.0


def test_poste_transferts_par_vehicule():
    assert cout_transferts([TRANSFERT, {"prix_total": 50.5}]) == 95.5
    assert cout_transferts([]) == 0.0


def test_poste_location_voiture_avec_carburant():
    # 360 + 200 km × 8 L/100 × 2,5 DT = 360 + 40
    assert cout_location_voiture(VOITURE, 200, CONFIG) == 400.0
    assert cout_location_voiture(None, 200, CONFIG) == 0.0


def test_poste_hebergement_capacite_compatible():
    assert cout_hebergement(SEJOUR, 3, 2) == 360.0
    # 5 personnes pour une capacité de 2 : 3 unités.
    assert cout_hebergement(SEJOUR, 3, 5) == 1080.0
    assert cout_hebergement(SEJOUR, 0, 2) == 0.0


def test_poste_restaurants_prix_moyen_ou_forfait():
    repas = [{"prix_moyen": 30.0}, {"prix_moyen": None}, {}]
    # (30 + 25 + 25) × 2 personnes
    assert cout_restaurants(repas, 2, CONFIG) == 160.0


def test_poste_activites_tarif_enfant():
    activites = [{"prix": 40.0, "prix_enfant": 20.0}, {"prix": 15.0}, {"prix": 0.0}]
    # (40 × 2 + 20 × 2) + (15 × 4) + 0
    assert cout_activites(activites, 2, 2) == 180.0


def test_poste_deplacements_taxi_sans_voiture():
    assert cout_deplacements(30, False, 2, CONFIG) == 30.0
    # 5 personnes : 2 taxis.
    assert cout_deplacements(30, False, 5, CONFIG) == 60.0
    assert cout_deplacements(30, True, 2, CONFIG) == 0.0


# --- Budget complet -----------------------------------------------------------------

def _choix_complet() -> ChoixVoyage:
    return ChoixVoyage(vol_aller=VOL_ALLER, vol_retour=VOL_RETOUR, voiture=VOITURE, sejour=SEJOUR,
                       transferts=[], activites=[{"prix": 35.0}, {"prix": 12.5}],
                       repas=[{}] * 8, km_voiture=150, km_taxi=40)


def test_budget_ventile_somme_egale_total():
    demande = _demande(duree_jours=4, nb_adultes=2, budget_montant=1200, budget_devise="TND",
                       budget_inclut_transport=True)
    budget, avert = calculer_budget(demande, _choix_complet(), CONFIG)
    assert budget.vols == 751.0
    assert budget.location_voiture == 390.0  # 360 + 150 × 0,08 × 2,5
    assert budget.hebergement == 360.0
    assert budget.restaurants == 400.0
    assert budget.activites == 95.0
    assert budget.deplacements == 0.0  # voiture : pas de taxi
    assert budget.total == sum(getattr(budget, p) for p in POSTES_BUDGET)
    assert avert == []


@pytest.mark.parametrize("prix", [[0.1, 0.2, 0.3], [19.99, 33.333, 0.005], [1e-3] * 7, [123.456] * 5])
def test_somme_des_postes_au_dinar_pres(prix):
    """Valeurs à décimales piégeuses : la somme des 7 postes reste égale au total."""
    demande = _demande(nb_adultes=3, nb_enfants=1)
    choix = ChoixVoyage(vol_aller={"prix_total": prix[0]}, transferts=[{"prix_total": p} for p in prix],
                        sejour={"prix_nuit": prix[-1], "capacite": 4},
                        activites=[{"prix": p, "prix_enfant": p / 3} for p in prix],
                        repas=[{"prix_moyen": p} for p in prix], km_taxi=sum(prix))
    budget, _ = calculer_budget(demande, choix, CONFIG)
    somme = sum(getattr(budget, p) for p in POSTES_BUDGET)
    assert abs(somme - budget.total) < 0.01
    assert round(somme) == round(budget.total)


def test_transport_inclus_dans_la_contrainte():
    demande = _demande(duree_jours=4, nb_adultes=2, budget_montant=1200, budget_devise="TND",
                       budget_inclut_transport=True)
    budget, _ = calculer_budget(demande, _choix_complet(), CONFIG)
    assert budget.transport_inclus is True
    assert budget.montant_soumis_au_budget == budget.total  # 1996 DT
    assert depassement(budget, demande) == round(budget.total - 1200, 2)
    assert not respecte_budget(budget, demande)


def test_transport_exclu_de_la_contrainte():
    demande = _demande(duree_jours=4, nb_adultes=2, budget_montant=1200, budget_devise="TND",
                       budget_inclut_transport=False)
    budget, _ = calculer_budget(demande, _choix_complet(), CONFIG)
    assert budget.transport_inclus is False
    # Transport affiché à part (vols 751 + voiture 390) mais hors contrainte.
    assert budget.vols == 751.0 and budget.location_voiture == 390.0
    assert budget.montant_soumis_au_budget == 855.0  # 360 + 400 + 95
    assert respecte_budget(budget, demande)


def test_avertissement_plusieurs_unites_hebergement():
    _, avert = calculer_budget(_demande(nb_adultes=5), ChoixVoyage(sejour=SEJOUR), CONFIG)
    assert any("3 unités" in a for a in avert)


def test_plafond_illimite_ou_absent():
    assert plafond_budget(_demande(budget_illimite=True)) == (None, [])
    assert plafond_budget(_demande()) == (None, [])
    assert plafond_budget(_demande(budget_montant=300, budget_devise="TND")) == (300.0, [])


def test_plafond_devise_etrangere_non_convertie():
    plafond, avert = plafond_budget(_demande(budget_montant=500, budget_devise="EUR"))
    assert plafond is None
    assert "EUR" in avert[0]
