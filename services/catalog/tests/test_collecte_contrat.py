"""Contrat commun de la collecte (lot 1) : `OffreNormalisee`, `Connecteur`, `SourceDonnees`.

Tests purs : aucune base, aucun réseau.
"""

from datetime import date, datetime, timedelta, timezone

import pytest
from app.collecte import Connecteur, OffreNormalisee, SourceDonnees, SourceDonneesSimple
from pydantic import ValidationError

COLLECTE = datetime(2026, 12, 1, 10, 0, tzinfo=timezone(timedelta(hours=1)))


def offre(**champs) -> OffreNormalisee:
    valeurs = {"type_offre": "vol", "source_id": 3, "ref_externe": "off_123", "titre": "Tunis → Djerba",
               "prix_dt": 150.0, "collecte_le": COLLECTE}
    return OffreNormalisee(**(valeurs | champs))


# --------------------------------------------------------------------------- constructions valides


@pytest.mark.parametrize("type_offre", ["sejour", "vol", "voiture", "transfert", "activite"])
def test_construction_minimale_pour_chaque_type(type_offre):
    o = offre(type_offre=type_offre)
    assert o.type_offre == type_offre
    assert (o.source_url, o.ville, o.prix_promo_dt, o.promo_debut, o.promo_fin, o.valide_jusqu_au) == (None,) * 6
    assert o.details == {}


def test_construction_complete_et_aller_retour_json():
    o = offre(source_url="https://exemple.tn/offre/123", ville="Djerba", prix_promo_dt=120.0,
              promo_debut=date(2026, 12, 1), promo_fin=date(2026, 12, 1),  # promo d'un seul jour permise
              valide_jusqu_au=datetime(2026, 12, 10, 7, 0), details={"compagnie": "Tunisair", "places": 9})
    recharge = OffreNormalisee.model_validate(o.model_dump(mode="json"))
    assert recharge == o
    assert isinstance(recharge.promo_debut, date) and isinstance(recharge.collecte_le, datetime)


def test_prix_nul_et_promo_sans_dates_permis():
    assert offre(type_offre="activite", prix_dt=0.0).prix_dt == 0.0  # activités gratuites du catalogue
    assert offre(prix_promo_dt=99.0).promo_debut is None  # « promo datée » : contrôle du lot 6


def test_conversion_depuis_json_texte():
    o = OffreNormalisee.model_validate({"type_offre": "sejour", "source_id": "4", "ref_externe": "s-1",
                                        "titre": "Studio", "prix_dt": "95.5",
                                        "collecte_le": "2026-12-01T10:00:00+01:00"})
    assert (o.source_id, o.prix_dt, o.collecte_le) == (4, 95.5, COLLECTE)


# --------------------------------------------------------------------------- refus


@pytest.mark.parametrize("champs, attendu", [
    ({"type_offre": "hotel"}, "type_offre"),
    ({"prix_dt": "cher"}, "prix_dt"),
    ({"details": ["pas", "un", "objet"]}, "details"),
    ({"collecte_le": "hier"}, "collecte_le"),
    ({"promo_debut": "2026-13-45", "prix_promo_dt": 100.0}, "promo_debut"),
    ({"prix_DT": 10.0}, "prix_DT"),  # champ mal orthographié : refusé (extra="forbid")
    ({"ref_externe": ""}, "ref_externe"),
    ({"titre": ""}, "titre"),
    ({"source_id": 0}, "source_id"),
    ({"prix_dt": -1.0}, "prix_dt"),
    ({"prix_promo_dt": -5.0}, "prix_promo_dt"),
])
def test_valeurs_refusees(champs, attendu):
    with pytest.raises(ValidationError) as erreur:
        offre(**champs)
    assert attendu in str(erreur.value)


def test_champs_obligatoires():
    with pytest.raises(ValidationError) as erreur:
        OffreNormalisee()
    manquants = {e["loc"][0] for e in erreur.value.errors()}
    assert manquants == {"type_offre", "source_id", "ref_externe", "titre", "prix_dt", "collecte_le"}


@pytest.mark.parametrize("champs, message", [
    ({"prix_promo_dt": 150.0}, "supérieur ou égal"),
    ({"prix_promo_dt": 180.0}, "supérieur ou égal"),
    ({"prix_promo_dt": 120.0, "promo_debut": date(2026, 12, 5), "promo_fin": date(2026, 12, 4)}, "avant son début"),
    ({"promo_debut": date(2026, 12, 1)}, "sans prix promo"),
    ({"promo_fin": date(2026, 12, 1)}, "sans prix promo"),
])
def test_promotion_incoherente_refusee(champs, message):
    with pytest.raises(ValidationError, match=message):
        offre(**champs)


# --------------------------------------------------------------------------- interfaces


class FauxConnecteur:
    canal = "api"

    def collecter(self, source: SourceDonnees) -> list[OffreNormalisee]:
        return [offre(source_id=source.id, ref_externe=f"{source.nom}-{i}") for i in range(2)]


def test_faux_connecteur_et_source_simple():
    source = SourceDonneesSimple(id=7, nom="duffel", canal="api", configuration={"cle_env": "DUFFEL_TOKEN"})
    assert isinstance(source, SourceDonnees)  # interface satisfaite structurellement (comme le futur modèle ORM)
    connecteur: Connecteur = FauxConnecteur()
    offres = connecteur.collecter(source)
    assert [o.ref_externe for o in offres] == ["duffel-0", "duffel-1"]
    assert all(isinstance(o, OffreNormalisee) and o.source_id == 7 for o in offres)


def test_source_simple_est_immuable_et_sans_secret_par_defaut():
    source = SourceDonneesSimple(id=1, nom="partenaire", canal="partenaire")
    assert source.configuration == {}
    with pytest.raises(AttributeError):
        source.nom = "autre"  # type: ignore[misc]
