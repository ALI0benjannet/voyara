"""Module 3 : classement explicable du transport (Top 3 par type, Top 1 imposé par la priorité)."""

import re

from app.nlu.schemas import DemandeVoyage
from app.recommandation.parametres import parametres_par_defaut
from app.transport.classement import classer_offres, classer_transport, cout_top1, priorite_de

P = parametres_par_defaut().transport


def vol(ident, prix_pp, depart, arrivee, duree, escales=0, passagers=2):
    return {"id": ident, "escales": escales, "aeroports_escale": ["TUN"] if escales else [],
            "depart_le": f"2026-12-10T{depart}:00+01:00", "arrivee_le": f"2026-12-10T{arrivee}:00+01:00",
            "duree_totale_min": duree, "prix_par_passager": prix_pp, "prix_total": prix_pp * passagers,
            "places_restantes": 20, "classe": "economy"}


VOLS = [
    vol(1, 150, "05:30", "06:40", 70),                 # le moins cher, mais départ à 5 h 30
    vol(2, 190, "09:00", "10:05", 65),                 # direct, bons horaires
    vol(3, 170, "08:00", "12:30", 270, escales=1),     # une escale, long
    vol(4, 240, "13:00", "14:00", 60),                 # le plus rapide, cher
]


def demande(priorite=None, **champs):
    return DemandeVoyage(nb_adultes=2, preferences_transport={"priorite": priorite}, **champs)


def ids(options):
    return [o["offre"]["id"] for o in options]


def test_priorite_prix_impose_le_moins_cher_en_tete():
    options = classer_offres("vol", "vol_aller", VOLS, demande("prix"), P)
    assert ids(options)[0] == 1 and len(options) == 3
    assert [o["rang"] for o in options] == [1, 2, 3]


def test_priorite_confort_impose_la_meilleure_composante_confort():
    options = classer_offres("vol", "vol_aller", VOLS, demande("confort"), P)
    assert ids(options)[0] in (2, 4)
    assert options[0]["offre"]["escales"] == 0
    assert options[0]["composantes"]["horaires"]["valeur"] == 1.0


def test_equilibre_penalise_depart_trop_matinal_et_escale():
    options = classer_offres("vol", "vol_aller", VOLS, demande(), P)
    assert ids(options)[0] == 2
    v1 = next(o for o in classer_offres("vol", "vol_aller", VOLS, demande(), P) + options if o["offre"]["id"] == 1)
    assert "depart_tot" in v1["composantes"]["horaires"]["faits"]["alertes"]


def test_vol_retour_trop_tot_penalise():
    retour = [vol(5, 180, "07:00", "08:05", 65), vol(6, 185, "11:00", "12:05", 65)]
    options = classer_offres("vol", "vol_retour", retour, demande(), P)
    assert ids(options)[0] == 6
    assert options[1]["composantes"]["horaires"]["valeur"] < 1.0


def test_raisons_vol_trois_langues_avec_faits():
    options = classer_offres("vol", "vol_aller", VOLS, demande("prix"), P)
    r = options[0]["raisons"]
    assert set(r) == {"fr", "en", "ar"} and all(len(v) == 3 for v in r.values())
    assert "Le moins cher" in r["fr"][0] and "150" in r["fr"][0] and "300" in r["fr"][0]
    assert "05:30" in r["fr"][2] and "Attention" in r["fr"][2]
    assert all(re.search("[؀-ۿ]", p) for p in r["ar"])


VOITURES = [
    {"id": 11, "marque": "Kia", "modele": "Picanto", "categorie": "economique", "transmission": "manuelle",
     "nb_places": 4, "agence": "Agence aéroport", "aeroport": "DJE", "ville": "Djerba", "prix_jour": 95.0,
     "prix_total": 380.0, "nb_jours": 4},
    {"id": 12, "marque": "Hyundai", "modele": "Tucson", "categorie": "suv", "transmission": "automatique",
     "nb_places": 5, "agence": "Agence Houmt Souk", "aeroport": None, "ville": "Djerba", "prix_jour": 160.0,
     "prix_total": 640.0, "nb_jours": 4},
    {"id": 13, "marque": "Peugeot", "modele": "208", "categorie": "compacte", "transmission": "automatique",
     "nb_places": 5, "agence": "Agence aéroport", "aeroport": "DJE", "ville": "Djerba", "prix_jour": 120.0,
     "prix_total": 480.0, "nb_jours": 4},
]


def test_voiture_prix_et_confort_et_agence_aeroport_si_vol():
    avec_vol = dict(besoins_transport={"vol": "oui", "voiture": "oui"})
    assert ids(classer_offres("voiture", "voiture", VOITURES, demande("prix", **avec_vol), P))[0] == 11
    confort = classer_offres("voiture", "voiture", VOITURES, demande("confort", **avec_vol), P)
    assert confort[0]["offre"]["categorie"] in ("suv", "compacte") and confort[0]["offre"]["transmission"] == "automatique"
    r = confort[0]["raisons"]
    assert all(len(v) == 3 for v in r.values()) and "automatique" in r["fr"][0] and "automatic" in r["en"][0]


TRANSFERTS = [
    {"id": 21, "type_vehicule": "taxi", "capacite": 4, "bagages": 3, "duree_min": 35, "prix_total": 45.0,
     "prix_par_passager": 22.5},
    {"id": 22, "type_vehicule": "van", "capacite": 8, "bagages": 8, "duree_min": 30, "prix_total": 70.0,
     "prix_par_passager": 35.0},
]


def test_transfert_prix_ou_confort():
    assert ids(classer_offres("transfert", "transfert_arrivee", TRANSFERTS, demande("prix"), P))[0] == 21
    assert ids(classer_offres("transfert", "transfert_arrivee", TRANSFERTS, demande("confort"), P))[0] == 22


def test_classer_transport_resultats_etape_5_et_cout_top1():
    resultats = [{"cle": "vol_aller", "type": "vol", "statut": "ok", "offres": VOLS},
                 {"cle": "voiture", "type": "voiture", "statut": "ok", "offres": VOITURES},
                 {"cle": "transfert_depart", "type": "transfert", "statut": "vide", "offres": [],
                  "avertissement": "aucune offre"}]
    classement = classer_transport(resultats, demande("prix"), P)
    assert [c["cle"] for c in classement] == ["vol_aller", "voiture", "transfert_depart"]
    assert classement[2]["options"] == [] and classement[2]["avertissement"] == "aucune offre"
    assert cout_top1(classement) == 300 + 380


def test_priorite_par_defaut_equilibre():
    assert priorite_de(None) == "equilibre" and priorite_de(demande()) == "equilibre"
    assert priorite_de(demande("confort")) == "confort"


def test_offre_unique_et_aucune_offre():
    assert classer_offres("vol", "vol_aller", [], demande(), P) == []
    seul = classer_offres("vol", "vol_aller", VOLS[:1], demande("confort"), P)
    assert ids(seul) == [1]
