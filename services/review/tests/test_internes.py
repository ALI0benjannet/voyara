"""Route interne `GET /internal/reviews/stats/batch` (moteur IA, module 3)."""

from voyara_common.config import get_common_settings
from voyara_common.internal import INTERNAL_HEADER

from app.models import Review

ROUTE = "/internal/reviews/stats/batch"


def entetes():
    return {INTERNAL_HEADER: get_common_settings().INTERNAL_API_KEY}


def test_cle_absente_ou_fausse(client):
    assert client.get(ROUTE, params={"ids": "1"}).status_code == 401
    assert client.get(ROUTE, params={"ids": "1"}, headers={INTERNAL_HEADER: "fausse"}).status_code == 403


def test_moyenne_et_nombre_par_activite(client, session_test):
    # Identifiants hors du catalogue réel : aucun avis existant ne fausse le calcul.
    session_test.add_all([Review(user_id=1, activity_id=900001, note=5), Review(user_id=2, activity_id=900001, note=4),
                          Review(user_id=1, activity_id=900002, note=2)])
    session_test.flush()
    reponse = client.get(ROUTE, params={"ids": "900001,900002,900003"}, headers=entetes())
    assert reponse.status_code == 200
    assert reponse.json() == {"900001": {"moyenne": 4.5, "nb_avis": 2}, "900002": {"moyenne": 2.0, "nb_avis": 1}}


def test_ids_invalides_ou_trop_nombreux(client):
    assert client.get(ROUTE, params={"ids": "a,b"}, headers=entetes()).status_code == 422
    trop = ",".join(str(i) for i in range(101))
    assert client.get(ROUTE, params={"ids": trop}, headers=entetes()).status_code == 422
    assert client.get(ROUTE, params={"ids": ""}, headers=entetes()).json() == {}
