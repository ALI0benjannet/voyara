"""Haversine (Python et SQL), boîte englobante et ville d'un document (étape 5)."""

import pytest
from sqlalchemy import text

from app.collecte import distance_km
from app.recherche.moteur import SQL_HAVERSINE, boite_englobante, centre_du_filtre
from app.recherche.schemas import Filtres
from app.recherche.texte import ville_canonique, ville_du_document

TUNIS = (36.7990, 10.1700)
DJERBA = (33.8100, 10.8800)


def test_haversine_valeurs_connues():
    assert distance_km(*TUNIS, *TUNIS) == 0
    # 1° de latitude ≈ 111,19 km sur la sphère de rayon 6 371 km
    assert distance_km(36.0, 10.0, 37.0, 10.0) == pytest.approx(111.19, abs=0.01)
    # Tunis → Djerba : ≈ 339 km à vol d'oiseau
    assert distance_km(*TUNIS, *DJERBA) == pytest.approx(339.2, abs=1.0)
    assert distance_km(*TUNIS, *DJERBA) == pytest.approx(distance_km(*DJERBA, *TUNIS))


@pytest.mark.parametrize("point", [DJERBA, (36.8687, 10.3416), (35.8256, 10.6411), (TUNIS[0] + 0.01, TUNIS[1])])
def test_expression_sql_identique_au_python(db, point):
    sql = f"SELECT {SQL_HAVERSINE} FROM (SELECT CAST(:lat AS float8) AS latitude, CAST(:lon AS float8) AS longitude) d"
    valeur = db.execute(text(sql), {"lat": point[0], "lon": point[1], "centre_lat": TUNIS[0],
                                    "centre_lon": TUNIS[1]}).scalar()
    assert valeur == pytest.approx(distance_km(*TUNIS, *point), rel=1e-9, abs=1e-9)


def test_boite_englobante_contient_le_cercle():
    lat_min, lat_max, lon_min, lon_max = boite_englobante(*TUNIS, 10)
    for cap in range(0, 360, 15):  # points à 9,99 km dans toutes les directions
        import math

        lat = TUNIS[0] + math.degrees(9.99 / 6371) * math.cos(math.radians(cap))
        lon = TUNIS[1] + math.degrees(9.99 / 6371) * math.sin(math.radians(cap)) / math.cos(math.radians(TUNIS[0]))
        assert distance_km(*TUNIS, lat, lon) < 10
        assert lat_min <= lat <= lat_max and lon_min <= lon <= lon_max


def test_centre_du_filtre():
    assert centre_du_filtre(Filtres(latitude=1, longitude=2, rayon_km=3)) == (1, 2)
    assert centre_du_filtre(Filtres(villes=["djerba"], rayon_km=5)) == (33.81, 10.88)
    assert centre_du_filtre(Filtres(villes=["Djerba"])) is None


def test_ville_du_document():
    assert ville_canonique("monastir") == "Monastir" and ville_canonique("Sidi-Bou-Said") == "Sidi Bou Saïd"
    assert ville_canonique("Paris") is None
    assert ville_du_document("Djerba, Midoun", 33.8, 10.99) == "Djerba"
    assert ville_du_document("Hôtel", None, None, ville="Tunis") == "Tunis"
    # Préfixe hors des 29 villes : la plus proche à moins de 15 km, sinon aucune (Korbous, Cap Bon)
    assert ville_du_document("Houmt Souk", 33.875, 10.857) == "Djerba"
    assert ville_du_document("Korbous", 36.8167, 10.5667) is None
