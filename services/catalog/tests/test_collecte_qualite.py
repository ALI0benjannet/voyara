"""Contrôles de qualité du lot 6 : chaque motif refusé et accepté, seuils réglables, branchement dans le pipeline,
script de calibrage en lecture seule.

Base `voyara_catalog` réelle (référentiel `aeroports`, villes du catalogue), transaction annulée à la fin de
chaque test ; aucun appel réseau.
"""

import copy
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select

from app.collecte.contrat import OffreNormalisee
from app.collecte.modeles import OffreImportee, SourceDonneesModele
from app.collecte.pipeline import traiter
from app.collecte.qualite import (
    CONTROLES,
    ContexteQualite,
    charger_seuils,
    controler_qualite,
    tous_les_motifs,
    villes_du_referentiel,
)

INSTANT = datetime(2026, 12, 10, 9, 0, tzinfo=UTC)


@pytest.fixture
def ctx(db) -> ContexteQualite:
    return ContexteQualite.charger(db)


def avec(ctx: ContexteQualite, **reglages) -> ContexteQualite:
    """Copie du contexte avec des seuils modifiés : avec(ctx, villes={"actif": True})."""
    seuils = copy.deepcopy(ctx.seuils)
    for section, valeurs in reglages.items():
        seuils[section] |= valeurs
    return ContexteQualite(seuils=seuils, fuseaux=ctx.fuseaux, villes=ctx.villes)


def sejour(**champs) -> OffreNormalisee:
    valeurs = {"type_offre": "sejour", "source_id": 1, "ref_externe": "S-1", "titre": "Dar Qualité", "ville": "Djerba",
               "prix_dt": 180.0, "collecte_le": INSTANT, "valide_jusqu_au": INSTANT + timedelta(days=30),
               "details": {"type": "maison_hotes", "description": "Au calme.", "localisation": "Djerba, Midoun",
                           "capacite": 4}}
    return OffreNormalisee(**(valeurs | champs))


def vol(depart="2026-12-20T08:00:00", arrivee="2026-12-20T09:05:00", dep="TUN", arr="DJE", **champs):
    valeurs = {"type_offre": "vol", "source_id": 1, "ref_externe": "V-1", "titre": "Vol ZZ1", "ville": "Djerba",
               "prix_dt": 210.0, "collecte_le": INSTANT,
               "details": {"compagnie": "Test Air", "numero_vol": "ZZ1", "aeroport_depart": dep,
                           "aeroport_arrivee": arr, "ville_depart": "Tunis", "ville_arrivee": "Djerba",
                           "depart_le": depart, "arrivee_le": arrivee}}
    return OffreNormalisee(**(valeurs | champs))


def voiture(**details) -> OffreNormalisee:
    d = {"marque": "Kia", "modele": "Picanto", "categorie": "citadine", "transmission": "manuelle",
         "carburant": "essence", "nb_places": 4, "agence": "Agence Test", "localisation": "Djerba"} | details
    return OffreNormalisee(type_offre="voiture", source_id=1, ref_externe="C-1", titre="Kia Picanto", ville="Djerba",
                           prix_dt=120.0, collecte_le=INSTANT, details=d)


# ------------------------------------------------------------------------------------- seuils et référentiels


def test_seuils_par_defaut():
    seuils = charger_seuils()
    assert seuils["promotion"]["remise_max"] == 0.80
    assert seuils["promotion"]["exiger_date_fin"] is False  # scraping : promotions sans date de fin
    assert seuils["villes"]["actif"] is False  # en attente du calibrage sur les données d'Ons
    assert set(seuils["prix"]) == {"sejour", "activite", "vol", "voiture", "transfert"}
    assert seuils["prix"]["activite"]["min"] == 0  # activités gratuites


def test_referentiel_des_villes_et_catalogue(ctx):
    referentiel = villes_du_referentiel()
    assert {"tunis", "djerba", "houmtsouk", "sidibousaid", "kebili"} <= referentiel
    assert {"tunis", "djerba", "paris"} <= ctx.villes  # villes des aéroports incluses
    assert {"TUN", "DJE", "CDG"} <= ctx.fuseaux.keys() and ctx.fuseaux["TUN"] == "Africa/Tunis"


def test_offres_saines_acceptees(ctx):
    for offre in (sejour(), vol(), voiture(aeroport="DJE"),
                  sejour(type_offre="activite", prix_dt=0.0,
                         details={"description": "Visite libre", "duree": 60, "localisation": "Djerba",
                                  "categorie": "Culture"})):
        assert controler_qualite(avec(ctx, villes={"actif": True}, promotion={"exiger_date_fin": True}),
                                 offre, INSTANT) is None
        assert tous_les_motifs(ctx, offre, INSTANT) == []


# ------------------------------------------------------------------------------------- un motif par contrôle


@pytest.mark.parametrize("offre, motif", [
    (lambda: sejour(prix_promo_dt=30.0, promo_fin=date(2026, 12, 31)), "remise de 83 % au-delà du maximum (80 %)"),
    (lambda: sejour(prix_promo_dt=150.0, promo_fin=date(2027, 3, 1)),
     "promotion (fin le 01/03/2027) après la fin de validité de l'offre (09/01/2027)"),
    (lambda: sejour(prix_promo_dt=150.0, promo_debut=date(2027, 2, 1), promo_fin=date(2027, 2, 5)),
     "promotion (début le 01/02/2027) après la fin de validité"),
    (lambda: vol(dep="XXX"), "aéroport inconnu du référentiel : XXX"),
    (lambda: vol(dep="tun", arr="QQQ"), "aéroport inconnu du référentiel : QQQ"),
    (lambda: voiture(aeroport="ZZZ"), "aéroport inconnu du référentiel : ZZZ"),
    (lambda: sejour(collecte_le=INSTANT + timedelta(hours=3)), "date de collecte dans le futur"),
    (lambda: sejour(valide_jusqu_au=INSTANT + timedelta(days=401)), "validité au-delà de 400 jours"),
    (lambda: vol(depart="2027-12-20T08:00:00", arrivee="2027-12-20T09:05:00"), "départ au-delà de 330 jours"),
    (lambda: vol(arrivee="2026-12-20T08:10:00"), "durée de vol aberrante (0 h 10)"),
    (lambda: vol(arrivee="2026-12-21T08:00:00"), "durée de vol aberrante (24 h 00)"),
    (lambda: sejour(prix_dt=5000.0), "prix de 5000 DT hors des bornes pour un(e) séjour (20–3000 DT par nuit)"),
    (lambda: sejour(prix_dt=10.0), "prix de 10 DT hors des bornes pour un(e) séjour"),
    (lambda: vol(prix_dt=20.0), "hors des bornes pour un(e) vol (40–10000 DT par passager)"),
])
def test_controle_refuse_avec_motif(ctx, offre, motif):
    assert motif in (controler_qualite(ctx, offre(), INSTANT) or "")


def test_duree_de_vol_calculee_avec_les_fuseaux(ctx):
    """TUN 10:00 (UTC+1) → CDG 12:30 (UTC+1 en décembre) = 2 h 30 ; GVA → TUN : même fuseau en hiver."""
    assert controler_qualite(ctx, vol(dep="TUN", arr="CDG", depart="2026-12-20T10:00:00",
                                      arrivee="2026-12-20T12:30:00"), INSTANT) is None
    # 20 min à l'heure locale, mais Paris → Tunis en été (UTC+2 → UTC+1) : 1 h 20 réelle, acceptée
    assert controler_qualite(ctx, vol(dep="CDG", arr="TUN", depart="2027-07-01T10:00:00",
                                      arrivee="2027-07-01T10:20:00"), datetime(2027, 6, 1, tzinfo=UTC)) is None


def test_remise_juste_au_maximum_acceptee(ctx):
    assert controler_qualite(ctx, sejour(prix_promo_dt=36.0, promo_fin=date(2026, 12, 31)), INSTANT) is None  # 80 %


# ------------------------------------------------------------------------------------- contrôles réglables


def test_promo_sans_date_de_fin_desactivee_par_defaut_puis_activable(ctx):
    offre = sejour(prix_promo_dt=150.0)  # comme Traveltodo et Carthage Land
    assert controler_qualite(ctx, offre, INSTANT) is None
    assert controler_qualite(avec(ctx, promotion={"exiger_date_fin": True}), offre, INSTANT) == \
        "promotion sans date de fin"
    assert ("promo_sans_fin", "promotion sans date de fin") in tous_les_motifs(ctx, offre, INSTANT, forcer=True)
    assert tous_les_motifs(ctx, offre, INSTANT, forcer=False) == []


def test_ville_inconnue_desactivee_par_defaut_puis_activable(ctx):
    offre = sejour(ville="Atlantide")
    assert controler_qualite(ctx, offre, INSTANT) is None
    actif = avec(ctx, villes={"actif": True})
    assert controler_qualite(actif, offre, INSTANT) == "ville inconnue : Atlantide"
    for connue in ("Houmt Souk", "SIDI BOU SAÏD", "sidi-bou-said", "Paris", "Djerba"):
        assert controler_qualite(actif, sejour(ville=connue), INSTANT) is None, connue


def test_seuils_de_prix_modifiables(ctx):
    plus_large = copy.deepcopy(ctx.seuils)
    plus_large["prix"]["sejour"]["max"] = 6000
    assert controler_qualite(ContexteQualite(plus_large, ctx.fuseaux, ctx.villes), sejour(prix_dt=5000.0),
                             INSTANT) is None


def test_ordre_et_noms_des_controles():
    assert [nom for nom, _, _ in CONTROLES] == ["dates", "aeroports", "vol", "prix", "remise", "promo_validite",
                                               "promo_sans_fin", "ville"]


# ------------------------------------------------------------------------------------- dans le pipeline


def source(db, confiance="auto") -> SourceDonneesModele:
    s = SourceDonneesModele(nom="Source qualité", canal="partenaire", confiance=confiance, frequence_min=60)
    db.add(s)
    db.flush()
    return s


def test_pipeline_rejette_avec_le_motif_du_lot_6(db):
    src = source(db)
    offres = [sejour(source_id=src.id, ref_externe="OK"),
              sejour(source_id=src.id, ref_externe="CHER", prix_dt=9999.0, titre="Palais hors de prix")]
    bilan = traiter(db, src, offres, instant=INSTANT)
    assert (bilan.lues, bilan.creees, bilan.rejetees) == (2, 1, 1)
    ligne = db.scalar(select(OffreImportee).where(OffreImportee.source_id == src.id,
                                                  OffreImportee.ref_externe == "CHER"))
    assert ligne.etat == "rejetee" and ligne.motif_rejet.startswith("prix de 9999 DT hors des bornes")


def test_controles_de_base_du_pipeline_passent_en_premier(db):
    """Champs manquants : motif du lot 1, pas du lot 6 (même si le prix est aussi aberrant)."""
    src = source(db)
    traiter(db, src, [sejour(source_id=src.id, prix_dt=9999.0, details={"type": "hotel"})], instant=INSTANT)
    ligne = db.scalar(select(OffreImportee).where(OffreImportee.source_id == src.id))
    assert ligne.motif_rejet.startswith("champs manquants")


# ------------------------------------------------------------------------------------- script de calibrage


def test_rejouer_compte_chaque_controle_sans_rien_modifier(db):
    import scripts.controles_qualite as script

    src = source(db, confiance="manuelle")
    traiter(db, src, [sejour(source_id=src.id, ref_externe="A", prix_promo_dt=150.0),       # promo sans fin
                      sejour(source_id=src.id, ref_externe="B", ville="Atlantide"),          # ville inconnue
                      sejour(source_id=src.id, ref_externe="C")], instant=INSTANT)
    etats_avant = dict(db.execute(select(OffreImportee.ref_externe, OffreImportee.etat)
                                  .where(OffreImportee.source_id == src.id)).all())
    r = script.rejouer(db)
    assert r["par_source"][("Source qualité", "promo_sans_fin")] == 1
    assert r["par_source"][("Source qualité", "ville")] == 1
    assert r["actifs"]["ville"] is False and r["actifs"]["prix"] is True
    assert dict(db.execute(select(OffreImportee.ref_externe, OffreImportee.etat)
                           .where(OffreImportee.source_id == src.id)).all()) == etats_avant
    assert etats_avant == {"A": "en_attente", "B": "en_attente", "C": "en_attente"}  # désactivés : acceptées


def test_script_sans_option_ne_fait_rien(monkeypatch, capsys):
    import scripts.controles_qualite as script

    monkeypatch.setattr("sys.argv", ["controles_qualite.py"])
    assert script.main() == 2 and "--rejouer" in capsys.readouterr().out
