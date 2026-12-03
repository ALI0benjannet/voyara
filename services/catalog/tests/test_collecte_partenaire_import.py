"""Connecteur partenaire (collecte, lot 3) : lecture et contrôle ligne par ligne.

Tests purs : aucune base de données, aucun réseau."""

import csv
import io
import json
from datetime import date

import pytest

from app.collecte.connecteurs.partenaire_import import (
    COLONNES,
    ConnecteurPartenaireImport,
    ErreurFichier,
    lire_fichier,
    modele_csv,
    modele_json,
    valider_lignes,
    vers_offre_normalisee,
)
from app.promotions import PromoIn, prix_actuel, promo_active, verifier_promo


def ligne_sejour(ref: str, **surcharges) -> dict:
    return {
        "type_offre": "sejour",
        "ref_externe": ref,
        "titre": f"Hôtel de test {ref}",
        "description": "Hôtel de test au bord de la mer, petit-déjeuner compris.",
        "localisation": "Djerba, Midoun",
        "prix": "120",
        "type_hebergement": "hotel",
        "capacite": "2",
        **surcharges,
    }


def vers_csv(lignes: list[dict], separateur: str = ",") -> bytes:
    tampon = io.StringIO()
    ecrivain = csv.DictWriter(tampon, fieldnames=COLONNES, delimiter=separateur, lineterminator="\n")
    ecrivain.writeheader()
    ecrivain.writerows(lignes)
    return tampon.getvalue().encode("utf-8")


# ---------------------------------------------------------------------------
# Critère d'acceptation : 20 offres dont 2 erronées -> 18 acceptées, 2 expliquées
# ---------------------------------------------------------------------------

def test_vingt_lignes_dont_deux_erronees():
    lignes = [ligne_sejour(f"H{i:02d}") for i in range(1, 21)]
    # Ligne 12 du fichier (en-tête = ligne 1) : promo qui finit avant de commencer.
    lignes[10] |= {"prix_promo": "100", "promo_debut": "2026-12-20", "promo_fin": "2026-12-01"}
    # Ligne 18 : prix négatif.
    lignes[16]["prix"] = "-5"

    valides, erreurs = valider_lignes(lire_fichier(vers_csv(lignes), "offres.csv"))

    assert len(valides) == 18
    assert [(e.ligne, e.ref_externe) for e in erreurs] == [(12, "H11"), (18, "H17")]
    assert erreurs[0].messages == ["date de fin de promo avant la date de début"]
    assert erreurs[1].messages == ["« prix » doit être supérieur à 0"]


def test_messages_lisibles_par_champ():
    lignes = [
        ligne_sejour("A", prix="cent"),
        ligne_sejour("B", promo_debut="20/12/2026", promo_fin="2026-12-30", prix_promo="90"),
        ligne_sejour("C", type_hebergement="", capacite=""),
        {"type_offre": "croisiere", "ref_externe": "D", "titre": "Croisière", "prix": "10"},
        ligne_sejour("E", prix_promo="150"),  # promo sans dates
        ligne_sejour("F", prix_promo="130", promo_debut="2026-12-01", promo_fin="2026-12-10"),
    ]
    _, erreurs = valider_lignes(lire_fichier(vers_csv(lignes), "offres.csv"))
    par_ref = {e.ref_externe: e.messages for e in erreurs}

    assert par_ref["A"] == ["« prix » doit être un nombre"]
    assert par_ref["B"] == ["« promo_debut » doit être une date au format AAAA-MM-JJ"]
    assert "« capacite » obligatoire pour un séjour" in par_ref["C"]
    assert any(m.startswith("« type_hebergement » obligatoire") for m in par_ref["C"])
    assert par_ref["D"][0].startswith("« type_offre » doit valoir")
    assert par_ref["E"] == [
        "une promotion demande un prix promo, une date de début et une date de fin"
    ]
    assert par_ref["F"] == ["le prix promo doit être inférieur au prix normal"]


def test_activite_exige_duree_et_categorie():
    ligne = {
        "type_offre": "activite",
        "ref_externe": "ACT-1",
        "titre": "Plongée",
        "description": "Baptême de plongée encadré par un moniteur diplômé.",
        "localisation": "Tabarka",
        "prix": 90,
    }
    _, erreurs = valider_lignes([(1, ligne)])
    assert erreurs[0].messages == [
        "« duree » (en minutes) obligatoire pour une activité",
        "« categorie » obligatoire pour une activité",
    ]


def test_meme_reference_pour_deux_types_refusee():
    """Une référence = une offre du prestataire (clé de la file du lot 1), quel que soit son type."""
    lignes = [(2, ligne_sejour("X")), (3, {**ligne_sejour("X"), "type_offre": "activite", "duree": "60",
                                            "categorie": "Aventure"})]
    valides, erreurs = valider_lignes(lignes)
    assert [n for n, _ in valides] == [2]
    assert erreurs[0].messages == ["référence « X » déjà utilisée ligne 2"]


def test_reference_en_double_dans_le_fichier():
    lignes = [ligne_sejour("X"), ligne_sejour("X", prix="99")]
    valides, erreurs = valider_lignes(lire_fichier(vers_csv(lignes), "offres.csv"))
    assert len(valides) == 1
    assert erreurs[0].ligne == 3
    assert erreurs[0].messages == ["référence « X » déjà utilisée ligne 2"]


# ---------------------------------------------------------------------------
# Formats de fichier
# ---------------------------------------------------------------------------

def test_csv_excel_francais_point_virgule_virgule_decimale_et_bom():
    contenu = "﻿".encode() + vers_csv([ligne_sejour("FR", prix="89,5")], ";")
    valides, erreurs = valider_lignes(lire_fichier(contenu, "OFFRES.CSV"))
    assert erreurs == []
    assert valides[0][1].prix == 89.5


def test_json_liste_ou_objet_offres():
    offres = [ligne_sejour("J1"), "pas un objet"]
    for contenu in (offres, {"offres": offres}):
        valides, erreurs = valider_lignes(lire_fichier(json.dumps(contenu).encode(), "o.json"))
        assert [l.ref_externe for _, l in valides] == ["J1"]
        assert erreurs[0].ligne == 2
        assert erreurs[0].messages == ["une offre doit être un objet JSON"]


@pytest.mark.parametrize(
    ("contenu", "nom", "attendu"),
    [
        (b"x", "offres.xlsx", "format non pris en charge"),
        (b"\xff\xfe\x00", "offres.csv", "encodage non pris en charge"),
        (b"titre,prix\nA,1\n", "offres.csv", "colonnes manquantes"),
        (b"{pas du json", "offres.json", "JSON invalide"),
        (b"[]", "offres.json", "aucune offre"),
        (b"x" * 1_000_001, "offres.csv", "trop volumineux"),
    ],
    ids=["extension", "encodage", "colonnes", "json", "vide", "taille"],
)
def test_fichier_refuse_avec_motif(contenu, nom, attendu):
    with pytest.raises(ErreurFichier, match=attendu):
        lire_fichier(contenu, nom)


def test_modeles_telechargeables_sont_valides():
    for contenu, nom in ((modele_csv(), "m.csv"), (modele_json(), "m.json")):
        valides, erreurs = valider_lignes(lire_fichier(contenu.encode("utf-8"), nom))
        assert erreurs == []
        assert {l.type_offre for _, l in valides} == {"sejour", "activite"}


# ---------------------------------------------------------------------------
# Contrat commun
# ---------------------------------------------------------------------------

def test_conversion_en_offre_normalisee():
    class Source:
        id = 7

    connecteur = ConnecteurPartenaireImport(
        [(2, ligne_sejour("N1", prix_promo="99", promo_debut="2026-12-01", promo_fin="2026-12-31"))]
    )
    [offre] = connecteur.collecter(Source())
    assert offre.type_offre == "sejour"
    assert offre.source_id == 7
    assert offre.ref_externe == "N1"
    assert offre.ville == "Djerba"
    assert (offre.prix_dt, offre.prix_promo_dt) == (120, 99)
    assert offre.promo_fin == date(2026, 12, 31)
    assert offre.details["type"] == "hotel"  # nom attendu par le pipeline du lot 1
    assert offre.details["capacite"] == 2
    assert offre.source_url is None and offre.valide_jusqu_au is None


def test_conversion_activite():
    ligne = {
        "type_offre": "activite", "ref_externe": "A1", "titre": "Quad",
        "description": "Deux heures de quad dans les dunes.", "localisation": "Douz",
        "prix": 95, "duree": 120, "categorie": "Aventure",
    }
    [(_, valide)], _ = valider_lignes([(1, ligne)])
    offre = vers_offre_normalisee(valide, source_id=1)
    assert offre.details == {
        "description": "Deux heures de quad dans les dunes.",
        "localisation": "Douz",
        "duree": 120,
        "categorie": "Aventure",
    }


# ---------------------------------------------------------------------------
# Promotions datées : actives entre leurs bornes, le prix normal revient seul
# ---------------------------------------------------------------------------

class Offre:
    def __init__(self, prix_promo=None, promo_debut=None, promo_fin=None):
        self.prix_promo, self.promo_debut, self.promo_fin = prix_promo, promo_debut, promo_fin


def test_promo_active_entre_ses_bornes_seulement():
    offre = Offre(80, date(2026, 12, 1), date(2026, 12, 10))
    assert not promo_active(offre, date(2026, 11, 30))
    assert promo_active(offre, date(2026, 12, 1))
    assert promo_active(offre, date(2026, 12, 10))
    assert not promo_active(offre, date(2026, 12, 11))
    assert prix_actuel(offre, 100, date(2026, 12, 5)) == 80
    assert prix_actuel(offre, 100, date(2026, 12, 11)) == 100


def test_promo_incomplete_jamais_active():
    assert not promo_active(Offre(80, date(2026, 12, 1), None), date(2026, 12, 2))


def test_regles_de_promo():
    assert verifier_promo(100, None, None, None) == []
    assert verifier_promo(100, 0, date(2026, 1, 1), date(2026, 1, 2)) == [
        "le prix promo doit être supérieur à 0"
    ]
    with pytest.raises(ValueError, match="date de fin de promo avant"):
        PromoIn(prix_promo=50, promo_debut=date(2026, 2, 1), promo_fin=date(2026, 1, 1))
    assert PromoIn().prix_promo is None  # tout à null = retirer la promo
