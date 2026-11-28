"""Page « LLM test » (`/api/ai/llm/*`) : sans base, sans réseau, LLM et encodeur simulés.

Le client de test est ouvert avec `with` pour que la boucle asyncio survive entre deux requêtes
(les calculs LLM tournent en arrière-plan) ; le lifespan est neutralisé (pas de postgres-ai).
"""

import asyncio
import json
import time
from copy import deepcopy

import httpx
import pytest
from fastapi.testclient import TestClient

from app import main
from app.config import settings
from app.dl import recherche as rech
from app.llm.base import LLMIndisponible, ReponseLLM
from app.llm.ollama import OllamaProvider
from app.llm_test import comparaison as cmp
from app.llm_test import retours
from app.llm_test.activites import construire_requete, villes_demandees
from app.llm_test.resultats import resultats_nlu
from app.llm_test.taches import FilePleine, GestionnaireTaches
from app.main import app
from voyara_common.limiter import limiter

PHRASE = ("je besoin de vaccance a tunis;hammemet 4jrs avec ma femme et deux petites enfants avec 1200dt "
          "avec un grand taxi et jaime la plage")

CATALOGUE = rech.Catalogue(
    cles=["Plage de Yasmine Hammamet", "Bivouac dans le désert de Douz", "Plage de Sidi Mahrez Djerba",
          "Médina de Tunis", "Plage de Gammarth"],
    textes=["Journée plage et baignade, Hammamet", "Nuit sous la tente dans les dunes, Douz",
            "Plage de sable fin, Djerba", "Visite culturelle de la médina, Tunis", "Plage et transats, Tunis"],
    meta={"Plage de Yasmine Hammamet": {"ville": "Hammamet", "categorie": "Mer"},
          "Bivouac dans le désert de Douz": {"ville": "Douz", "categorie": "Désert"},
          "Plage de Sidi Mahrez Djerba": {"ville": "Djerba", "categorie": "Mer"},
          "Médina de Tunis": {"ville": "Tunis", "categorie": "Culture"},
          "Plage de Gammarth": {"ville": "Tunis", "categorie": "Mer"}},
)


class FauxEncodeur:
    MOTS = ("plage", "dune", "medina")

    def encode(self, textes, normalize_embeddings=True, batch_size=16):
        import numpy as np
        v = np.array([[1.0 if m in t.lower().replace("é", "e") else 0.0 for m in self.MOTS] + [0.1] for t in textes])
        return v / np.linalg.norm(v, axis=1, keepdims=True)


class FauxOllama:
    modele = "qwen2.5:3b"

    def __init__(self):
        self.joignable = True

    async def est_joignable(self):
        return self.joignable


class FauxLLM:
    """Répond au schéma hybride (réduit) ou complet ; `attente_s` simule un Ollama lent."""

    def __init__(self):
        self.ollama = FauxOllama()
        self.attente_s = 0.0
        self.appels: list[str] = []
        self.panne = False

    async def generer(self, messages, systeme=None, schema_sortie=None, max_tokens=0, temperature=None,
                      usage="inconnu", **_):
        complet = "destination" in (schema_sortie or {}).get("properties", {})
        self.appels.append("complet" if complet else "hybride")
        if self.attente_s:
            await asyncio.sleep(self.attente_s)
        if self.panne:
            raise LLMIndisponible("délai dépassé", "ollama")
        donnees = {"nb_voyageurs": 4, "nb_adultes": 2, "nb_enfants": 2, "type_voyage": "famille",
                   "preferences": ["plage"], "activites_souhaitees": [], "hors_sujet": False}
        if complet:
            donnees |= {"destination": "Tunis", "autres_villes": ["Hammamet"], "duree_jours": 4,
                        "budget_montant": 1200, "budget_devise": "TND", "budget_base": "total", "langue": "fr"}
        return ReponseLLM(texte=json.dumps(donnees), provider="ollama", modele="qwen2.5:3b", donnees=donnees)


@pytest.fixture
def client(monkeypatch, tmp_path):
    faux = FauxLLM()
    monkeypatch.setattr(main, "initialiser_base", lambda: None)
    monkeypatch.setattr(main, "creer_client_llm", lambda *a, **k: faux)
    app.state.llm_test_taches = GestionnaireTaches()
    app.state.llm_test_retours = tmp_path / "retours_demo.jsonl"
    app.state.dl_recherche = rech.MoteurRecherche(CATALOGUE, chargeur_modele=lambda source: FauxEncodeur())
    limiter.reset()
    with TestClient(app) as c:
        c.faux = faux
        yield c
    for nom in ("llm_test_taches", "llm_test_retours", "dl_recherche", "llm_test_prechauffage", "llm", "catalog"):
        if hasattr(app.state, nom):
            delattr(app.state, nom)


def attendre(client, identifiant, delai_s=5.0):
    fin = time.monotonic() + delai_s
    while time.monotonic() < fin:
        vue = client.get(f"/api/ai/llm/comprendre/{identifiant}").json()
        if vue["etat"] in ("termine", "erreur"):
            return vue
        time.sleep(0.02)
    raise AssertionError("calcul non terminé")


def exemple_du_jeu(jeu):
    return cmp.exemples()[jeu][0]


# --- Comparaison avec l'attendu ----------------------------------------------------------

ATTENDU = {
    "destination": "Djerba", "autres_villes": [], "date_debut": None, "duree_jours": 3, "nb_nuits": 3,
    "budget_montant": 300, "budget_devise": "TND", "budget_base": "total", "budget_illimite": False,
    "budget_total_dt": 300, "nb_voyageurs": None, "nb_adultes": None, "nb_enfants": None,
    "type_voyage": "famille", "preferences": ["plage", "culture"],
    "activites_souhaitees": ["balade en bateau"],
    "contraintes": {"niveau_marche_max": None, "mobilite_reduite": None, "horaires": None},
    "langue": "fr", "ville_depart": None,
    "besoins_transport": {"vol": "indifferent", "voiture": "indifferent", "transfert": "indifferent"},
    "preferences_transport": {"vol_direct": None, "boite_auto": None, "priorite": None},
    "budget_inclut_transport": False, "hors_sujet": False, "champs_manquants": ["voyageurs"],
}


def test_comparaison_vert_rouge_selon_evaluer_nlu():
    predit = deepcopy(ATTENDU)
    predit["duree_jours"] = 3.2                       # écart < 0,5 : juste, comme egal()
    predit["nb_voyageurs"] = 4                        # inventé : faux
    predit["preferences"] = ["culture", "plage"]      # ordre indifférent : juste
    predit["activites_souhaitees"] = ["bateau"]       # même activité (appariement des mots) : juste
    predit["besoins_transport"]["voiture"] = "oui"    # faux
    lignes = {l["champ"]: l for l in cmp.comparer_champs(predit, ATTENDU)}
    assert lignes["duree_jours"]["juste"] is True
    assert lignes["preferences"]["juste"] is True
    assert lignes["activites_souhaitees"]["juste"] is True
    assert lignes["nb_voyageurs"] == {"champ": "nb_voyageurs", "predit": 4, "attendu": None, "juste": False}
    assert lignes["voiture"]["juste"] is False
    assert "vol" not in lignes and "ville_depart" not in lignes   # vides des deux côtés : non affichés
    assert lignes["champs_manquants"]["juste"] is True


def test_comparaison_champ_manque_est_rouge_et_sans_attendu_aucune_couleur():
    predit = deepcopy(ATTENDU)
    predit["destination"] = None
    assert {l["champ"]: l for l in cmp.comparer_champs(predit, ATTENDU)}["destination"]["juste"] is False
    sans = cmp.comparer_champs(predit, None)
    assert all(l["juste"] is None for l in sans)
    assert "destination" not in {l["champ"] for l in sans}


def test_exemples_dev_et_test_separes(client):
    corps = client.get("/api/ai/llm/exemples").json()
    assert len(corps["dev"]) == 77 and len(corps["test"]) == 115
    assert {e["jeu"] for e in corps["dev"]} == {"dev"} and {e["jeu"] for e in corps["test"]} == {"test"}
    assert {"id", "langue", "texte", "attendu", "date_reference"} <= set(corps["test"][0])


# --- Résultats mesurés -------------------------------------------------------------------

def test_resultats_lus_dans_les_fichiers_de_l_etape_4():
    lignes = {(l["methode"], l["jeu"]): l for l in resultats_nlu()["lignes"]}
    hybride = lignes[("hybride", "test")]
    assert (hybride["f1_macro"], hybride["ic_macro"]) == (0.841, [0.81, 0.867])
    assert (hybride["f1_transport"], hybride["ic_transport"]) == (0.831, [0.753, 0.89])
    assert hybride["n"] == 115 and hybride["latence_s"] == 20.8
    assert hybride["conditions_api"]["depassements"] == 20
    assert lignes[("ollama", "test_ech30")]["f1_macro"] == 0.715
    assert lignes[("ollama", "test")]["mesure"] is False      # jamais mesuré : rien d'inventé
    assert len(resultats_nlu()["par_champ_ech30"]["hybride"]) == 28


def test_resultats_fichiers_absents(tmp_path):
    assert all(not l["mesure"] for l in resultats_nlu(tmp_path)["lignes"])


# --- Compréhension en arrière-plan -------------------------------------------------------

def test_regles_repondent_tout_de_suite(client):
    vue = client.post("/api/ai/llm/comprendre", json={"texte": PHRASE, "methode": "regles"}).json()
    assert vue["etat"] == "termine"
    res = vue["resultat"]
    assert res["reponse"]["methode"] == "regles" and res["repli"] is False
    assert res["exemple"] is None and all(l["juste"] is None for l in res["comparaison"])
    assert res["predit"]["destination"] == "Tunis" and res["predit"]["nb_enfants"] == 2
    assert client.faux.appels == []


def test_hybride_en_arriere_plan_puis_termine(client):
    vue = client.post("/api/ai/llm/comprendre", json={"texte": PHRASE, "methode": "hybride"}).json()
    assert vue["etat"] in ("en_attente", "en_cours") and vue["delai_s"] == settings.LLM_TEST_DELAI_HYBRIDE_S
    fin = attendre(client, vue["id"])
    assert fin["resultat"]["reponse"]["methode"] == "hybride" and fin["resultat"]["repli"] is False
    assert client.faux.appels == ["hybride"]


def test_ollama_seul_utilise_le_schema_complet(client):
    vue = client.post("/api/ai/llm/comprendre", json={"texte": PHRASE, "methode": "ollama"}).json()
    fin = attendre(client, vue["id"])
    assert fin["resultat"]["reponse"]["methode"] == "llm"
    assert client.faux.appels == ["complet"]


def test_delai_depasse_repli_sur_les_regles(client, monkeypatch):
    monkeypatch.setattr(settings, "LLM_TEST_DELAI_HYBRIDE_S", 0.05)
    client.faux.attente_s = 0.5
    vue = client.post("/api/ai/llm/comprendre", json={"texte": PHRASE, "methode": "hybride"}).json()
    res = attendre(client, vue["id"])["resultat"]
    assert res["repli"] is True and res["reponse"]["methode"] == "regles"
    assert any("compréhension simplifiée" in a for a in res["reponse"]["avertissements"])


def test_panne_du_llm_repli_sans_erreur(client):
    client.faux.panne = True
    vue = client.post("/api/ai/llm/comprendre", json={"texte": PHRASE, "methode": "ollama"}).json()
    fin = attendre(client, vue["id"])
    assert fin["etat"] == "termine" and fin["resultat"]["repli"] is True


def test_exemple_du_test_compare_et_marque(client):
    ex = exemple_du_jeu("test")
    vue = client.post("/api/ai/llm/comprendre", json={"texte": ex["texte"], "methode": "regles"}).json()
    res = vue["resultat"]
    assert res["exemple"] == {"id": ex["id"], "jeu": "test"}
    assert res["comparaison"] and all(isinstance(l["juste"], bool) for l in res["comparaison"])


def test_calcul_inconnu_404_et_corps_invalide_422(client):
    assert client.get("/api/ai/llm/comprendre/inconnu").status_code == 404
    assert client.post("/api/ai/llm/comprendre", json={"texte": "  ", "methode": "hybride"}).status_code == 422
    assert client.post("/api/ai/llm/comprendre", json={"texte": "x", "methode": "claude"}).status_code == 422


def test_file_pleine_429(client):
    client.faux.attente_s = 2.0
    codes = [client.post("/api/ai/llm/comprendre", json={"texte": PHRASE, "methode": "hybride"}).status_code
             for _ in range(5)]
    assert codes == [200, 200, 200, 200, 429]


def test_un_seul_appel_llm_a_la_fois():
    async def scenario():
        g = GestionnaireTaches()
        en_cours, maxi = 0, 0

        async def travail():
            nonlocal en_cours, maxi
            en_cours += 1
            maxi = max(maxi, en_cours)
            await asyncio.sleep(0.02)
            en_cours -= 1
            return "ok"

        taches = [g.lancer("hybride", travail) for _ in range(3)]
        while any(t.etat not in ("termine", "erreur") for t in taches):
            await asyncio.sleep(0.01)
        return maxi, [t.etat for t in taches]

    maxi, etats = asyncio.run(scenario())
    assert maxi == 1 and etats == ["termine"] * 3


def test_gestionnaire_file_pleine_et_expiration():
    async def scenario():
        horloge = [0.0]
        g = GestionnaireTaches(max_en_attente=1, duree_vie_s=10, horloge=lambda: horloge[0])
        t = await g.executer_maintenant("regles", lambda: asyncio.sleep(0, "ok"))
        g.lancer("hybride", lambda: asyncio.sleep(0.05))
        with pytest.raises(FilePleine):
            g.lancer("ollama", lambda: asyncio.sleep(0))
        horloge[0] = 100.0
        return g.obtenir(t.id)

    assert asyncio.run(scenario()) is None


# --- Préchauffage et keep_alive -----------------------------------------------------------

def test_prechauffage_lance_puis_pret(client):
    assert client.post("/api/ai/llm/prechauffer").json()["ollama"] == "chargement"
    fin = time.monotonic() + 5
    while client.post("/api/ai/llm/prechauffer").json()["ollama"] != "pret":
        assert time.monotonic() < fin
        time.sleep(0.02)
    assert client.faux.appels == ["hybride"]   # un seul appel, prompt de l'hybride


def test_prechauffage_ollama_injoignable(client):
    client.faux.ollama.joignable = False
    assert client.post("/api/ai/llm/prechauffer").json()["ollama"] == "injoignable"
    assert client.faux.appels == []


def test_keep_alive_envoye_a_chaque_appel_ollama():
    corps = []

    def repondre(requete):
        corps.append(json.loads(requete.content))
        return httpx.Response(200, json={"message": {"content": "ok"}, "done_reason": "stop"})

    from app.llm.base import Message
    fournisseur = OllamaProvider("http://ollama", "qwen2.5:3b", transport=httpx.MockTransport(repondre),
                                 keep_alive="30m")
    asyncio.run(fournisseur.generer([Message("user", "bonjour")]))
    assert corps[0]["keep_alive"] == "30m"
    sans = OllamaProvider("http://ollama", "qwen2.5:3b").construire_requete([], None, None, None, 10, None)
    assert "keep_alive" not in sans


# --- Activités (aperçu) -----------------------------------------------------------------

def test_requete_et_villes_construites_depuis_la_demande():
    demande = {"destination": "Sidi Bou Saïd", "autres_villes": ["Hammamet", "Tunis"],
               "preferences": ["plage", "nautique"], "activites_souhaitees": ["jet ski"]}
    assert construire_requete(demande) == "jet ski plage activités nautiques Sidi Bou Saïd"
    assert villes_demandees(demande) == ["Tunis", "Hammamet"]


def test_activites_filtrees_sur_les_villes(client):
    corps = client.post("/api/ai/llm/activites", json={
        "destination": "Tunis", "autres_villes": ["Hammamet"], "preferences": ["plage"]}).json()
    tfidf = corps["methodes"]["tfidf"]
    villes = {r["ville"] for r in tfidf["resultats"]}
    assert villes <= {"Tunis", "Hammamet"} and len(tfidf["resultats"]) == 3
    assert [r["rang"] for r in tfidf["resultats"]] == [1, 2, 3]
    # e5 se charge en arrière-plan : réponse immédiate, puis classement une fois prêt
    fin = time.monotonic() + 5
    while not corps["methodes"]["e5_gele"]["resultats"]:
        assert time.monotonic() < fin
        time.sleep(0.02)
        corps = client.post("/api/ai/llm/activites", json={
            "destination": "Tunis", "autres_villes": ["Hammamet"], "preferences": ["plage"]}).json()
    assert corps["methodes"]["e5_gele"]["resultats"][0]["titre"] in {"Plage de Yasmine Hammamet", "Plage de Gammarth"}


def test_activites_demande_vide(client):
    assert client.post("/api/ai/llm/activites", json={}).json() == {"requete": "", "villes": [], "methodes": {}}


# --- Signalement ---------------------------------------------------------------------------

SORTIE = {"destination": "Tunis", "autres_villes": ["Hammamet"], "duree_jours": 4, "budget_montant": 1200,
          "nb_voyageurs": None, "type_voyage": "couple", "preferences": ["plage"]}


def test_signalement_ajoute_une_ligne_horodatee_et_masquee(client):
    fichier = app.state.llm_test_retours
    corps = {"texte": PHRASE + " appelez-moi au 98 123 456 ou ali@exemple.tn", "methode": "hybride",
             "sortie": SORTIE, "correction": SORTIE | {"nb_voyageurs": 4, "type_voyage": "famille"},
             "commentaire": "type faux"}
    r = client.post("/api/ai/llm/signaler", json=corps, headers={"User-Agent": "navigateur-secret"})
    assert r.status_code == 201 and r.json()["champs_corriges"] == ["nb_voyageurs", "type_voyage"]
    client.post("/api/ai/llm/signaler", json=corps | {"commentaire": "deuxième"})
    lignes = [json.loads(l) for l in fichier.read_text(encoding="utf-8").splitlines()]
    assert len(lignes) == 2                                   # ajout, jamais d'écrasement
    ligne = lignes[0]
    assert ligne["horodatage"].endswith("+00:00") and ligne["source"] == "llm-test"
    assert "[téléphone]" in ligne["texte"] and "[email]" in ligne["texte"]
    assert "98 123 456" not in fichier.read_text(encoding="utf-8")
    assert set(ligne) == {"horodatage", "source", "texte", "methode", "exemple_dev", "sortie", "correction",
                          "champs_corriges", "commentaire"}   # ni IP, ni compte, ni navigateur
    assert ligne["correction"]["type_voyage"] == "famille" and ligne["exemple_dev"] is None


def test_signalement_refuse_pour_le_jeu_test_409(client):
    ex = exemple_du_jeu("test")
    r = client.post("/api/ai/llm/signaler", json={"texte": ex["texte"], "methode": "regles", "sortie": SORTIE,
                                                  "correction": SORTIE | {"duree_jours": 5}})
    assert r.status_code == 409
    assert not app.state.llm_test_retours.exists()


def test_signalement_autorise_pour_le_dev(client):
    ex = exemple_du_jeu("dev")
    r = client.post("/api/ai/llm/signaler", json={"texte": ex["texte"], "methode": "regles", "sortie": SORTIE,
                                                  "correction": SORTIE | {"duree_jours": 5}})
    assert r.status_code == 201
    assert json.loads(app.state.llm_test_retours.read_text(encoding="utf-8"))["exemple_dev"] == ex["id"]


def test_signalement_sans_correction_422(client):
    r = client.post("/api/ai/llm/signaler", json={"texte": PHRASE, "methode": "hybride", "sortie": SORTIE,
                                                  "correction": SORTIE})
    assert r.status_code == 422


def test_masquage_garde_dates_et_montants():
    assert retours.masquer("le 2026-11-28 ou 28/11/2026, 1200dt, 4 jours") == "le 2026-11-28 ou 28/11/2026, 1200dt, 4 jours"
    assert retours.masquer({"a": ["+216 22-333-444"]}) == {"a": ["[téléphone]"]}
