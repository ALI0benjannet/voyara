"""Routes de l'agent (lot A3) : `POST /api/ai/agent/messages` (SSE) et `GET /api/ai/agent/conversations/{id}`.

Boucle simulée déterministe (la boucle du lot A1 n'est pas livrée) qui appelle les VRAIS outils de
mémoire et de modification (lot A2) ; base `voyara_ai` réelle, transaction annulée à la fin du test.

Le `TestClient` de Starlette attend la fin de la réponse avant de la rendre : il ne peut pas prouver
que le texte arrive par morceaux. Ce critère est donc vérifié avec un vrai serveur uvicorn (thread) et
une lecture HTTP en flux.
"""

import asyncio
import json
import threading
import time
from contextlib import contextmanager

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient
from voyara_common.limiter import limiter
from voyara_common.security import create_access_token, create_refresh_token

from app.agent import memoire as m
from app.agent.routes import fabrique_sessions
from app.agent.simulation import BoucleSimulee
from app.config import settings
from app.main import app
from tests.agent_donnees import (
    contexte_initial,
    demande_famille,
    fabrique,
    planificateur,
    source_demo,
)

URL = "/api/ai/agent/messages"
client = TestClient(app)  # sans `with` : pas de lifespan (ni e5, ni Ollama)


def evenements(texte: str) -> list[tuple[str, dict]]:
    """Événements SSE `(nom, données)` d'un flux, sans les commentaires `: ping`."""
    sortie = []
    for bloc in texte.replace("\r\n", "\n").split("\n\n"):
        lignes = [x for x in bloc.split("\n") if x and not x.startswith(":")]
        if not lignes:
            continue
        nom = next(x[len("event: "):] for x in lignes if x.startswith("event: "))
        donnees = json.loads(next(x[len("data: "):] for x in lignes if x.startswith("data: ")))
        sortie.append((nom, donnees))
    return sortie


def noms(evts):
    return [n if n != "outil" else f"outil:{d['etat']}:{d['nom']}" for n, d in evts]


@pytest.fixture(autouse=True)
def etat_application(db):
    """Boucle, planificateur et candidats simulés ; sessions = session de test ; limiteur remis à zéro."""
    limiter.reset()
    app.dependency_overrides[fabrique_sessions] = lambda: (lambda: fabrique(db))
    app.state.planificateur = planificateur()
    app.state.source_candidats = source_demo(demande_famille())
    app.state.llm = None
    yield
    app.dependency_overrides.clear()
    for nom in ("boucle", "planificateur", "source_candidats", "llm"):
        if hasattr(app.state, nom):
            delattr(app.state, nom)
    limiter.reset()


def conversation_avec_v1(db, utilisateur_id=None):
    demande = demande_famille()
    conv = m.creer_conversation(db, utilisateur_id=utilisateur_id)
    contexte = contexte_initial(demande, transport=False)
    itin = asyncio.run(planificateur().planifier(demande, contexte))
    m.enregistrer_version(db, conv.id, itin, contexte, "construction")
    return conv


def jeton(utilisateur_id: int) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(utilisateur_id, 2)}"}


# =========================================================================== flux réel (uvicorn)


@contextmanager
def serveur(application):
    config = uvicorn.Config(application, host="127.0.0.1", port=0, log_level="warning", lifespan="off")
    srv = uvicorn.Server(config)
    fil = threading.Thread(target=srv.run, daemon=True)
    fil.start()
    limite = time.monotonic() + 10
    while not srv.started:
        assert time.monotonic() < limite, "uvicorn n'a pas démarré"
        time.sleep(0.02)
    port = srv.servers[0].sockets[0].getsockname()[1]
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        srv.should_exit = True
        fil.join(timeout=10)


def test_texte_arrive_par_morceaux_avant_la_fin_du_calcul():
    porte = threading.Event()  # la boucle ne finit son calcul que lorsque le test a reçu le 1er morceau

    async def attendre_le_test():
        assert await asyncio.to_thread(porte.wait, 10), "le premier morceau n'est jamais arrivé au client"

    app.state.boucle = BoucleSimulee(["Je regarde vos options… ", attendre_le_test, "Voici ma proposition."])
    recu: list[str] = []
    porte_ouverte_avant_1er_morceau = None
    with (serveur(app) as base, httpx.Client(base_url=base, timeout=20) as http,
          http.stream("POST", URL, json={"texte": "3 jours à Djerba"}) as r):
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
        for morceau in r.iter_text():
            recu.append(morceau)
            if porte_ouverte_avant_1er_morceau is None and "Je regarde vos options" in "".join(recu):
                porte_ouverte_avant_1er_morceau = porte.is_set()
                porte.set()  # le calcul peut maintenant se terminer
    assert porte_ouverte_avant_1er_morceau is False  # reçu PENDANT le calcul, pas après
    evts = evenements("".join(recu))
    assert noms(evts) == ["conversation", "texte", "texte", "fin"]
    assert evts[-1][1]["texte"] == "Je regarde vos options… Voici ma proposition."


# =========================================================================== versions dans l'ordre


def test_itineraire_mis_a_jour_a_chaque_nouvelle_version_dans_l_ordre(db):
    conv = conversation_avec_v1(db)
    app.state.boucle = BoucleSimulee([
        "Je réduis la marche. ",
        ("outil", "modifier_itineraire", {"consigne": "je préfère moins marcher"}),
        ("outil", "justifier_choix", {"type": "activite", "identifiant": 12}),  # aucune version créée
        ("outil", "modifier_itineraire", {"consigne": "encore moins marcher"}),
        ("outil", "modifier_itineraire", {"consigne": "moins marcher"}),  # déjà au minimum : rien
        "C'est fait.",
    ])
    r = client.post(URL, json={"texte": "moins marcher svp", "conversation_id": str(conv.id)})
    assert r.status_code == 200
    evts = evenements(r.text)
    assert noms(evts) == [
        "conversation", "texte",
        "outil:debut:modifier_itineraire", "outil:fin:modifier_itineraire", "itineraire_mis_a_jour",
        "outil:debut:justifier_choix", "outil:fin:justifier_choix",
        "outil:debut:modifier_itineraire", "outil:fin:modifier_itineraire", "itineraire_mis_a_jour",
        "outil:debut:modifier_itineraire", "outil:fin:modifier_itineraire",
        "texte", "fin"]
    assert evts[0][1] == {"id": str(conv.id), "langue": "fr", "version": 1}
    majs = [d for n, d in evts if n == "itineraire_mis_a_jour"]
    assert [(d["version_precedente"], d["version"]) for d in majs] == [(1, 2), (2, 3)]
    for d in majs:
        enregistree = m.version(db, conv.id, d["version"])
        assert d["changements"] == enregistree.changements and d["origine"] == "modification"
        assert d["itineraire"] == enregistree.itineraire.model_dump(mode="json")
    assert majs[1]["itineraire"]["demande"]["contraintes"]["niveau_marche_max"] == 1
    assert evts[-1][1]["version"] == 3 and evts[-1][1]["nb_iterations"] == 5


# =========================================================================== reprise et lecture


def test_conversation_reprise_par_son_id_et_relue(db):
    boucle = BoucleSimulee(["Bien noté."])
    app.state.boucle = boucle
    premiere = evenements(client.post(URL, json={"texte": "Bonjour", "langue": "ar"}).text)
    cid = premiere[0][1]["id"]
    assert premiere[0][1]["langue"] == "ar" and premiere[0][1]["version"] == 0

    deuxieme = evenements(client.post(URL, json={"texte": "Et à Tozeur ?", "conversation_id": cid}).text)
    assert deuxieme[0][1]["id"] == cid and deuxieme[0][1]["langue"] == "ar"
    # La boucle reçoit tout l'historique, la question en cours en dernier.
    assert [(x.role, x.contenu) for x in boucle.messages_recus] == [
        ("user", "Bonjour"), ("assistant", "Bien noté."), ("user", "Et à Tozeur ?")]

    r = client.get(f"/api/ai/agent/conversations/{cid}")
    assert r.status_code == 200
    corps = r.json()
    assert [(x["role"], x["contenu"]) for x in corps["messages"]] == [
        ("utilisateur", "Bonjour"), ("assistant", "Bien noté."), ("utilisateur", "Et à Tozeur ?"),
        ("assistant", "Bien noté.")]
    assert corps["itineraire"] is None and corps["version"] is None and corps["versions"] == []


def test_lecture_avec_itineraire_et_messages_d_outil(db):
    conv = conversation_avec_v1(db)
    app.state.boucle = BoucleSimulee([("outil", "modifier_itineraire", {"consigne": "moins marcher"}), "Fait."])
    client.post(URL, json={"texte": "moins marcher", "conversation_id": str(conv.id)})
    corps = client.get(f"/api/ai/agent/conversations/{conv.id}").json()
    assert corps["version"] == 2 and [v["numero"] for v in corps["versions"]] == [1, 2]
    assert corps["itineraire"] == m.derniere_version(db, conv.id).itineraire.model_dump(mode="json")
    assert [(x["role"], x["outil_nom"]) for x in corps["messages"]] == [
        ("utilisateur", None), ("outil", "modifier_itineraire"), ("assistant", None)]


# =========================================================================== accès


def test_conversation_d_un_compte(db):
    conv = conversation_avec_v1(db, utilisateur_id=7)
    app.state.boucle = BoucleSimulee(["ok"])
    corps = {"texte": "suite", "conversation_id": str(conv.id)}
    for entetes in ({}, jeton(8)):  # anonyme ou autre compte : la conversation n'existe pas pour eux
        assert client.post(URL, json=corps, headers=entetes).status_code == 404
        assert client.get(f"/api/ai/agent/conversations/{conv.id}", headers=entetes).status_code == 404
    assert client.post(URL, json=corps, headers=jeton(7)).status_code == 200
    assert client.get(f"/api/ai/agent/conversations/{conv.id}", headers=jeton(7)).status_code == 200
    # Une nouvelle conversation ouverte avec un token est rattachée au compte.
    cid = evenements(client.post(URL, json={"texte": "Bonjour"}, headers=jeton(9)).text)[0][1]["id"]
    assert m.obtenir_conversation(db, cid, utilisateur_id=9).utilisateur_id == 9


def test_identifiant_inconnu_ou_invalide(db):
    app.state.boucle = BoucleSimulee(["ok"])
    inconnu = "00000000-0000-0000-0000-000000000000"
    assert client.post(URL, json={"texte": "x", "conversation_id": inconnu}).status_code == 404
    assert client.get(f"/api/ai/agent/conversations/{inconnu}").status_code == 404
    assert client.get("/api/ai/agent/conversations/pas-un-uuid").status_code == 404
    assert client.post(URL, json={"texte": "x", "conversation_id": "pas-un-uuid"}).status_code == 422
    assert client.post(URL, json={"texte": ""}).status_code == 422


def test_token_invalide_401():
    app.state.boucle = BoucleSimulee(["ok"])
    for jeton_ in ("pas-un-jwt", create_refresh_token(42, 2)):
        entetes = {"Authorization": f"Bearer {jeton_}"}
        assert client.post(URL, json={"texte": "Bonjour"}, headers=entetes).status_code == 401
        assert client.get("/api/ai/agent/conversations/00000000-0000-0000-0000-000000000000",
                          headers=entetes).status_code == 401


def test_limite_d_appels_plus_stricte_que_comprendre():
    app.state.boucle = BoucleSimulee(["ok"])
    maximum = int(settings.AGENT_LIMITE_MESSAGES.split("/")[0])
    assert maximum < 20  # /comprendre : 20/minute
    statuts = [client.post(URL, json={"texte": f"message {i}"}).status_code for i in range(maximum + 1)]
    assert statuts == [200] * maximum + [429]


# =========================================================================== erreurs et délais


def test_boucle_absente_evenement_erreur(db):
    r = client.post(URL, json={"texte": "Bonjour"})
    evts = evenements(r.text)
    assert noms(evts) == ["conversation", "erreur"] and evts[1][1]["code"] == "agent_indisponible"
    # Le message du voyageur est gardé : il pourra être rejoué quand l'agent sera branché.
    assert [x.contenu for x in m.historique(db, evts[0][1]["id"])] == ["Bonjour"]


def test_boucle_en_echec_et_delai_depasse(monkeypatch):
    class BoucleCassee:
        async def executer(self, messages, ctx):
            yield __import__("app.agent.flux", fromlist=["Texte"]).Texte("Un instant… ")
            raise RuntimeError("panne")

    app.state.boucle = BoucleCassee()
    evts = evenements(client.post(URL, json={"texte": "Bonjour"}).text)
    assert noms(evts) == ["conversation", "texte", "erreur"] and evts[-1][1]["code"] == "erreur_agent"

    monkeypatch.setattr(settings, "AGENT_DELAI_TOUR_S", 0.3)
    monkeypatch.setattr(settings, "AGENT_SSE_PING_S", 0.05)
    app.state.boucle = BoucleSimulee(["Je cherche… ", lambda: asyncio.sleep(2), "trop tard"])
    r = client.post(URL, json={"texte": "Bonjour"})
    assert ": ping" in r.text  # la connexion reste vivante pendant l'attente
    evts = evenements(r.text)
    assert noms(evts) == ["conversation", "texte", "erreur"] and evts[-1][1]["code"] == "delai"
