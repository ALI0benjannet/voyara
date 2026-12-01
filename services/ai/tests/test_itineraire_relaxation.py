"""Solution assouplie (étape 7, lot O1) : chaque levier, leur ordre, et jamais d'exception."""

from app.config import settings
from app.itineraire.budget import ChoixVoyage
from app.itineraire.relaxation import OptionsAssouplissement, assouplir
from app.nlu.schemas import BesoinsTransport, DemandeVoyage

CONFIG = settings.model_copy(update={
    "ITINERAIRE_REPAS_FORFAIT_DT": 25.0, "ITINERAIRE_CARBURANT_PRIX_LITRE_DT": 2.5,
    "ITINERAIRE_VOITURE_CONSO_L_100KM": 8.0, "ITINERAIRE_TAXI_DT_PAR_KM": 1.0,
    "ITINERAIRE_TAXI_PLACES": 4,
})


def _vol(identifiant: int, prix: float, ecart: int = 0) -> dict:
    return {"id": identifiant, "prix_total": prix, "ecart_jours": ecart}


def _demande(budget: float, inclut_transport: bool = True, voiture: str = "indifferent") -> DemandeVoyage:
    return DemandeVoyage(destination="Djerba", ville_depart="Tunis", duree_jours=4, nb_adultes=2,
                         budget_montant=budget, budget_devise="TND",
                         budget_inclut_transport=inclut_transport,
                         besoins_transport=BesoinsTransport(vol="oui", voiture=voiture))


def _choix(**champs) -> ChoixVoyage:
    return ChoixVoyage(**({"vol_aller": _vol(1, 400.0), "vol_retour": _vol(2, 400.0)} | champs))


def test_budget_suffisant_aucun_levier():
    solution = assouplir(_demande(1000), _choix(), config=CONFIG)
    assert solution.respecte and solution.leviers == [] and solution.avertissements == []


def test_levier_1_vol_moins_cher_meme_date():
    options = OptionsAssouplissement(vols_aller=[_vol(1, 400.0), _vol(3, 300.0), _vol(4, 200.0, ecart=1)])
    solution = assouplir(_demande(720), _choix(), options, CONFIG)
    assert solution.respecte
    assert solution.leviers == ["vol_moins_cher"]
    # Même date d'abord : l'option à ± 1 jour, pourtant moins chère, n'est pas prise.
    assert solution.choix.vol_aller["id"] == 3
    assert "vol aller" in solution.avertissements[0] and "100,00 DT" in solution.avertissements[0]


def test_levier_2_vol_date_decalee():
    options = OptionsAssouplissement(vols_retour=[_vol(5, 250.0, ecart=-1)])
    solution = assouplir(_demande(700), _choix(), options, CONFIG)
    assert solution.respecte
    assert solution.leviers == ["vol_date_decalee"]
    assert solution.choix.vol_retour["id"] == 5
    assert "± 1 jour" in solution.avertissements[0]


def test_levier_3_transferts_au_lieu_voiture():
    choix = _choix(voiture={"prix_total": 360.0}, km_voiture=100)
    options = OptionsAssouplissement(transferts_sans_voiture=[{"prix_total": 40.0}, {"prix_total": 40.0}],
                                     km_taxi_sans_voiture=30)
    solution = assouplir(_demande(950), choix, options, CONFIG)
    assert solution.respecte
    assert solution.leviers == ["transferts_au_lieu_voiture"]
    assert solution.choix.voiture is None and len(solution.choix.transferts) == 2
    assert solution.budget.location_voiture == 0.0
    assert solution.budget.deplacements == 30.0


def test_levier_3_saute_si_voiture_demandee():
    choix = _choix(voiture={"prix_total": 360.0})
    solution = assouplir(_demande(950, voiture="oui"), choix,
                         OptionsAssouplissement(transferts_sans_voiture=[{"prix_total": 40.0}]), CONFIG)
    assert solution.choix.voiture is not None
    assert "transferts_au_lieu_voiture" not in solution.leviers
    assert not solution.respecte


def test_levier_4_retire_activites_au_plus_faible_score_par_cout():
    activites = [{"titre": "Plongée", "prix": 100.0, "score": 0.9},
                 {"titre": "Quad", "prix": 50.0, "score": 0.1},
                 {"titre": "Plage publique", "prix": 0.0, "score": 0.2}]
    solution = assouplir(_demande(900), _choix(activites=activites), config=CONFIG)
    # 800 (vols) + 300 (activités, 2 adultes) = 1100 ; score/coût : Quad 0,001 < Plongée 0,0045.
    # Retirer Quad → 1000 (> 900), puis Plongée → 800.
    titres = [a["titre"] for a in solution.choix.activites]
    assert titres == ["Plage publique"]  # la gratuite reste
    assert solution.leviers == ["moins_activites_payantes"]
    assert "« Quad »" in solution.avertissements[0] and "« Plongée »" in solution.avertissements[1]


def test_levier_4_sans_score_retire_les_plus_cheres_d_abord():
    """Sans score (étape 6 et solveur pas encore là) : les activités payantes les plus chères partent d'abord."""
    activites = [{"titre": "Musée", "prix": 10.0}, {"titre": "Jet-ski", "prix": 80.0},
                 {"titre": "Balade en calèche", "prix": 30.0}, {"titre": "Souk", "prix": 0.0}]
    # 800 (vols) + 240 (activités) = 1040 ; plafond 900 : retirer Jet-ski (160) suffit.
    solution = assouplir(_demande(900), _choix(activites=activites), config=CONFIG)
    assert solution.respecte
    assert [a["titre"] for a in solution.choix.activites] == ["Musée", "Balade en calèche", "Souk"]
    assert "« Jet-ski »" in solution.avertissements[0]


def test_levier_4_sans_score_avant_avec_score():
    activites = [{"titre": "Noté", "prix": 200.0, "score": 0.01}, {"titre": "Non noté", "prix": 20.0}]
    solution = assouplir(_demande(1180), _choix(activites=activites), config=CONFIG)
    # 800 + 440 = 1240 : on retire d'abord l'activité sans score (−40 → 1200), puis la notée.
    assert solution.choix.activites == []
    assert "« Non noté »" in solution.avertissements[0]


def test_ordre_des_leviers():
    choix = _choix(voiture={"prix_total": 300.0}, activites=[{"titre": "Quad", "prix": 50.0}])
    options = OptionsAssouplissement(vols_aller=[_vol(3, 350.0)], vols_retour=[_vol(6, 330.0, ecart=1)],
                                     transferts_sans_voiture=[{"prix_total": 60.0}])
    solution = assouplir(_demande(700), choix, options, CONFIG)
    assert solution.leviers == ["vol_moins_cher", "vol_date_decalee", "transferts_au_lieu_voiture",
                                "moins_activites_payantes"]


def test_budget_impossible_solution_et_avertissement_sans_exception():
    solution = assouplir(_demande(100), _choix(activites=[{"titre": "Quad", "prix": 50.0}]), config=CONFIG)
    assert not solution.respecte
    assert solution.choix.activites == []
    assert solution.budget.total == 800.0
    assert solution.avertissements[-1] == \
        "budget insuffisant même assoupli : 700,00 DT au-dessus du budget de 100,00 DT"


def test_transport_exclu_leviers_transport_non_appliques():
    options = OptionsAssouplissement(vols_aller=[_vol(3, 10.0)])
    choix = _choix(activites=[{"titre": "Quad", "prix": 100.0}])
    solution = assouplir(_demande(150, inclut_transport=False), choix, options, CONFIG)
    # Seules les activités (200) comptent : on retire le Quad, les vols ne bougent pas.
    assert solution.respecte
    assert solution.choix.vol_aller["id"] == 1
    assert solution.leviers == ["moins_activites_payantes"]


def test_sans_plafond_aucun_levier():
    demande = DemandeVoyage(destination="Djerba", duree_jours=3, budget_illimite=True)
    solution = assouplir(demande, _choix(), config=CONFIG)
    assert solution.respecte and solution.leviers == []
