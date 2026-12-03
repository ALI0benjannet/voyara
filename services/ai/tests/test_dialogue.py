"""Dialogue guidé (étape 9) : au plus 4 questions, moins si la demande est complète, formats alternés,
alternance stricte question → réponse, valeurs par défaut annoncées. Règles seules (aucun LLM, aucun réseau)."""

from itertools import pairwise

import pytest
from fastapi.testclient import TestClient
from voyara_common.limiter import limiter

from app.config import settings
from app.dialogue import questions as q
from app.dialogue.moteur import mots_trouves
from app.main import app

REF = "2026-12-03"
URL = "/api/ai/planifier/tour"

# Réponse « par clic » à chaque champ.
CLICS = {
    "destination": {"ville": "Djerba"},
    "ville_depart": {"ville": "Tunis"},
    "date_debut": {"date_choisie": "2026-12-20"},
    "duree": {"nombre": 4},
    "voyageurs": {"adultes": 2, "enfants": 1},
    "activites": {"choix": ["plage", "culture"]},
    "budget": {"nombre": 1500},
    "deplacement": {"choix": ["voiture"]},
    "cuisine": {"choix": ["poisson", "tunisienne"]},
}


@pytest.fixture
def client():
    limiter.reset()
    return TestClient(app)  # sans lifespan : pas de base ni de LLM


def jouer(client, texte, reponses=None, **premier):
    """Joue un dialogue complet ; renvoie (dernière réponse, questions posées)."""
    reponses = {**CLICS, **(reponses or {})}
    r = client.post(URL, json={"texte": texte, "date_reference": REF, **premier})
    assert r.status_code == 200, r.text
    r = r.json()
    posees = []
    while not r["termine"]:
        qn = r["question"]
        posees.append(qn)
        corps = {"demande": r["demande"], "etat": r["etat"], "date_reference": REF,
                 "reponse": {"champ": qn["champ"], **reponses[qn["champ"]]}}
        reponse = client.post(URL, json=corps)
        assert reponse.status_code == 200, reponse.text
        r = reponse.json()
    return r, posees


def test_demande_vide_quatre_questions_au_plus_et_formats_alternes(client):
    fin, posees = jouer(client, "Je voudrais voyager")
    assert len(posees) == settings.DIALOGUE_QUESTIONS_MAX == 4
    assert [p["champ"] for p in posees] == ["destination", "duree", "activites", "deplacement"]
    formats = [p["format"] for p in posees]
    assert all(a != b for a, b in pairwise(formats))  # jamais deux fois la même forme de suite
    assert [p["numero"] for p in posees] == [1, 2, 3, 4]
    assert set(fin["par_defaut"]) == {"voyageurs", "budget"}  # annoncées, pas inventées en silence
    recap = {l["champ"]: l for l in fin["recapitulatif"]}
    assert recap["voyageurs"]["par_defaut"] and recap["budget"]["valeur"] == "sans_limite"
    d = fin["demande"]
    assert (d["destination"], d["duree_jours"], d["nb_nuits"]) == ("Djerba", 4, 3)
    assert d["besoins_transport"]["voiture"] == "oui" and {"plage", "culture"} <= set(d["preferences"])


def test_moins_de_questions_quand_la_demande_dit_deja_tout(client):
    fin, posees = jouer(client, "Djerba 3 jours pour 2 adultes avec 800 dinars, plage et culture, en voiture")
    assert [p["champ"] for p in posees] == ["cuisine"]  # seule la cuisine manquait
    assert fin["par_defaut"] == []


def test_destination_choisie_dans_le_selecteur(client):
    r = client.post(URL, json={"texte": "un week-end tranquille", "destination_choisie": "Tozeur",
                               "date_reference": REF}).json()
    assert r["demande"]["destination"] == "Tozeur" and r["question"]["champ"] != "destination"
    hors = client.post(URL, json={"destination_choisie": "Paris"})
    assert hors.status_code == 409


def test_vol_demande_ville_de_depart_et_date_en_premier(client):
    fin, posees = jouer(client, "Je veux prendre l'avion pour Djerba")
    champs = [p["champ"] for p in posees]
    assert champs[:2] == ["ville_depart", "date_debut"] and len(champs) <= 4
    assert fin["demande"]["ville_depart"] == "Tunis" and fin["demande"]["date_debut"] == "2026-12-20"


def test_alternance_stricte(client):
    r = client.post(URL, json={"texte": "Djerba", "date_reference": REF}).json()
    attendu = r["question"]["champ"]
    mauvais = client.post(URL, json={"demande": r["demande"], "etat": r["etat"],
                                     "reponse": {"champ": "budget", "nombre": 500}})
    assert mauvais.status_code == 409 and attendu in mauvais.json()["detail"]
    sans_reponse = client.post(URL, json={"demande": r["demande"], "etat": r["etat"]})
    assert sans_reponse.status_code == 409
    premier_avec_reponse = client.post(URL, json={"texte": "Djerba", "reponse": {"champ": "duree", "nombre": 3}})
    assert premier_avec_reponse.status_code == 409
    fin, _ = jouer(client, "Djerba")
    apres_fin = client.post(URL, json={"demande": fin["demande"], "etat": fin["etat"],
                                       "reponse": {"champ": "cuisine", "choix": ["aucune"]}})
    assert apres_fin.status_code == 409


def test_reponse_incomprise_reposee_sous_une_autre_forme_dans_la_limite(client):
    r = client.post(URL, json={"texte": "Djerba 3 jours, 2 adultes, 900 dinars", "date_reference": REF}).json()
    assert r["question"]["champ"] == "activites"
    premiere_forme = r["question"]["format"]
    r = client.post(URL, json={"demande": r["demande"], "etat": r["etat"], "date_reference": REF,
                               "reponse": {"champ": "activites", "texte": "euh je ne sais pas trop"}}).json()
    assert r["question"]["champ"] == "activites" and r["question"]["reposee"]
    assert r["question"]["format"] != premiere_forme
    # quoi qu'il arrive, jamais plus de 4 questions
    _, posees = jouer(client, "Djerba 3 jours, 2 adultes, 900 dinars", reponses={"activites": {"texte": "bof"}})
    assert len(posees) <= settings.DIALOGUE_QUESTIONS_MAX


def test_cuisine_et_deplacement_en_texte_libre(client):
    fin, _ = jouer(client, "Sousse 2 jours, 2 adultes, 600 dinars, culture",
                   reponses={"deplacement": {"texte": "plutôt en taxi"},
                             "cuisine": {"texte": "du poisson grillé et un bon couscous"}})
    d = fin["demande"]
    assert d["besoins_transport"]["transfert"] == "oui" and d["besoins_transport"]["voiture"] == "non"
    assert {"poisson et fruits de mer", "cuisine tunisienne"} <= set(d["activites_souhaitees"])
    assert "gastronomie" in d["preferences"]


def test_cuisine_sans_preference_ne_redemande_pas(client):
    fin, posees = jouer(client, "Djerba 3 jours pour 2 adultes avec 800 dinars, plage, en voiture",
                        reponses={"cuisine": {"choix": ["aucune"]}})
    assert [p["champ"] for p in posees] == ["cuisine"] and fin["termine"]


@pytest.mark.parametrize(("texte", "attendu"), [
    ("je préfère marcher", ["a_pied"]),
    ("le moins marcher possible", ["peu_marcher"]),
    ("je veux visiter Carthage", []),  # « car » n'est pas reconnu dans « Carthage »
    ("بالتاكسي من فضلك تاكسي", ["taxi"]),
    ("louer une voiture", ["voiture"]),
])
def test_mots_cles_du_deplacement(texte, attendu):
    assert mots_trouves(texte, q.MOTS_DEPLACEMENT)[:1] == attendu


def test_mots_cles_cuisine_en_arabe():
    assert "poisson" in mots_trouves("نحب الحوت و السمك", q.MOTS_CUISINE)
