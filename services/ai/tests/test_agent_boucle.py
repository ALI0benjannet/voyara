"""Boucle agentique (étape 8, lot A1, partie 2) avec un LLM simulé déterministe : aucun appel réseau.

Le faux LLM rejoue une liste de réponses (texte et/ou appels d'outils) et garde chaque requête reçue :
on vérifie l'ordre des événements, l'historique renvoyé au LLM, les garde-fous et le branchement sur
l'endpoint SSE du lot A3 (base `voyara_ai` réelle, transaction annulée).
"""

import asyncio
from contextlib import contextmanager
from datetime import date
from types import SimpleNamespace

import pytest

from app.agent.boucle import CONSIGNE_CONCLURE, BoucleLLM, resultat_pour_llm
from app.agent.flux import Fin, OutilDebut, OutilFin, Texte
from app.agent.outils import ContexteOutils, ResultatOutil
from app.config import Settings
from app.llm.base import AppelOutil, LLMRefus, Message, ReponseLLM


class FauxLLM:
    def __init__(self, reponses):
        self.reponses = list(reponses)
        self.requetes: list[dict] = []

    async def generer(self, messages, systeme=None, outils=None, max_tokens=0, usage="", **_):
        self.requetes.append({"messages": list(messages), "systeme": systeme,
                              "outils": [o.nom for o in outils] if outils else None})
        reponse = self.reponses.pop(0) if self.reponses else ReponseLLM(texte="(fin)", provider="faux", modele="faux")
        if isinstance(reponse, Exception):
            raise reponse
        return reponse


def texte(t: str, jetons: int = 10) -> ReponseLLM:
    return ReponseLLM(texte=t, provider="faux", modele="faux", tokens_entree=jetons, tokens_sortie=jetons)


def outil(nom: str, jetons: int = 10, texte_: str = "", **arguments) -> ReponseLLM:
    return ReponseLLM(texte=texte_, provider="faux", modele="faux", tokens_entree=jetons, tokens_sortie=jetons,
                      appels_outils=[AppelOutil(id=f"a-{nom}", nom=nom, arguments=arguments)])


@contextmanager
def session():
    yield None


def contexte(langue: str | None = "fr") -> ContexteOutils:
    return ContexteOutils(state=SimpleNamespace(llm=None), session=session, date_reference=date(2026, 12, 2),
                          langue=langue, methode_nlu="regles")


def jouer(boucle: BoucleLLM, messages=None, ctx=None) -> list:
    async def _tout():
        return [e async for e in boucle.executer(messages or [Message("user", "Bonjour")], ctx or contexte())]
    return asyncio.run(_tout())


# --------------------------------------------------------------------------- déroulement


def test_reponse_directe_sans_outil():
    llm = FauxLLM([texte("Bonjour ! Où souhaitez-vous partir ?")])
    evts = jouer(BoucleLLM(llm))
    assert evts == [Texte("Bonjour ! Où souhaitez-vous partir ?"), Fin("Bonjour ! Où souhaitez-vous partir ?", 1)]
    requete = llm.requetes[0]
    assert "proposer_reservation" in requete["outils"] and "recommander" not in requete["outils"]
    assert "N'invente jamais" in requete["systeme"] and "2026-12-02" in requete["systeme"]


def test_outil_puis_reponse_et_historique_renvoye_au_llm():
    llm = FauxLLM([outil("analyser_demande", texte_="Je regarde.", texte="Djerba 3 jours en couple, 600 DT"),
                   texte("Vous partez à Djerba 3 jours.")])
    ctx = contexte()
    evts = jouer(BoucleLLM(llm), [Message("user", "Djerba 3 jours en couple, 600 DT")], ctx)

    # Destination connue et aucun itinéraire : la boucle enchaîne elle-même construire_itineraire (03/12/2026).
    assert [type(e).__name__ for e in evts] == ["Texte", "OutilDebut", "OutilFin", "OutilDebut", "OutilFin",
                                                "Texte", "Fin"]
    assert evts[1] == OutilDebut("analyser_demande", {"texte": "Djerba 3 jours en couple, 600 DT"})
    assert isinstance(evts[2], OutilFin) and evts[2].statut == "ok"
    assert evts[3] == OutilDebut("construire_itineraire", {"utiliser_recommandations": True})
    assert evts[-1] == Fin("Je regarde.\n\nVous partez à Djerba 3 jours.", 2)
    assert ctx.demande is not None and ctx.demande.destination == "Djerba"  # l'outil a vraiment tourné

    historique = llm.requetes[1]["messages"]
    assert [m.role for m in historique] == ["user", "assistant", "user"]
    assert historique[1].contenu.startswith("Je regarde.\nJ'appelle : analyser_demande(")
    assert historique[2].contenu.startswith("Résultat de l'outil analyser_demande : ")
    assert '"destination": "Djerba"' in historique[2].contenu
    assert "Résultat de l'outil construire_itineraire : " in historique[2].contenu


def test_arguments_invalides_renvoyes_au_llm_qui_corrige():
    llm = FauxLLM([outil("proposer_reservation", type="avion", identifiant=3),
                   outil("proposer_reservation", type="vol", identifiant=3),
                   texte("Voici le lien : /flights")])
    evts = jouer(BoucleLLM(llm))
    fins = [e for e in evts if isinstance(e, OutilFin)]
    assert [f.statut for f in fins] == ["arguments_invalides", "ok"]
    assert "arguments_invalides" in llm.requetes[1]["messages"][-1].contenu
    assert evts[-1] == Fin("Voici le lien : /flights", 3)


# --------------------------------------------------------------------------- garde-fous


def test_au_plus_8_iterations_puis_conclusion_sans_outil():
    llm = FauxLLM([outil("proposer_reservation", type="vol", identifiant=i) for i in range(1, 20)])
    evts = jouer(BoucleLLM(llm))
    assert len(llm.requetes) == 8
    assert all(r["outils"] for r in llm.requetes[:7]) and llm.requetes[7]["outils"] is None
    assert llm.requetes[7]["messages"][-1].contenu == CONSIGNE_CONCLURE
    assert sum(isinstance(e, OutilDebut) for e in evts) == 7
    assert isinstance(evts[-1], Fin) and evts[-1].nb_iterations == 8


def test_budget_de_jetons_force_la_conclusion():
    config = Settings(AGENT_BUDGET_TOKENS_TOUR=100)
    llm = FauxLLM([outil("proposer_reservation", jetons=80, type="vol", identifiant=1), texte("Conclusion.")])
    evts = jouer(BoucleLLM(llm, config))
    assert len(llm.requetes) == 2 and llm.requetes[1]["outils"] is None
    assert evts[-1] == Fin("Conclusion.", 2)


def test_trop_d_outils_dans_une_reponse():
    config = Settings(AGENT_MAX_OUTILS_PAR_REPONSE=2)
    appels = [AppelOutil(id=str(i), nom="proposer_reservation", arguments={"type": "vol", "identifiant": i})
              for i in range(1, 6)]
    llm = FauxLLM([ReponseLLM(texte="", provider="faux", modele="faux", appels_outils=appels), texte("OK")])
    evts = jouer(BoucleLLM(llm, config))
    assert sum(isinstance(e, OutilDebut) for e in evts) == 2


def test_refus_de_securite_reponse_polie_sans_bascule():
    llm = FauxLLM([LLMRefus("refus", "claude")])
    evts = jouer(BoucleLLM(llm), ctx=contexte("en"))
    assert evts == [Texte("I can't help with that request, but I can help you plan a trip to Tunisia."),
                    Fin("I can't help with that request, but I can help you plan a trip to Tunisia.", 1)]
    assert len(llm.requetes) == 1


def test_resultat_tronque():
    r = ResultatOutil(outil="rechercher", statut="ok", donnees={"x": "a" * 500})
    texte_ = resultat_pour_llm(r, max_car=100)
    assert texte_.startswith("Résultat de l'outil rechercher : ") and texte_.endswith(" …[résultat tronqué]")


def test_sans_couche_llm_l_endpoint_recoit_une_exception():
    with pytest.raises(RuntimeError, match="couche LLM absente"):
        jouer(BoucleLLM())


# --------------------------------------------------------------------------- endpoint SSE (lot A3)


def test_conversation_de_bout_en_bout_par_l_endpoint(db):
    """POST /agent/messages avec la vraie boucle et un faux LLM : flux SSE et message final enregistré."""
    from fastapi.testclient import TestClient
    from voyara_common.limiter import limiter

    from app.agent import memoire as m
    from app.agent.routes import fabrique_sessions
    from app.main import app
    from tests.agent_donnees import fabrique
    from tests.test_agent_routes import evenements, noms

    limiter.reset()
    app.dependency_overrides[fabrique_sessions] = lambda: (lambda: fabrique(db))
    llm = FauxLLM([outil("proposer_reservation", type="activite", identifiant=12),
                   texte("Réservez ici : /activities/12")])
    app.state.boucle = BoucleLLM(llm)
    try:
        r = TestClient(app).post("/api/ai/agent/messages", json={"texte": "Je veux l'atelier de poterie"})
        assert r.status_code == 200
        evts = evenements(r.text)
        assert noms(evts)[1:] == ["outil:debut:proposer_reservation", "outil:fin:proposer_reservation", "texte", "fin"]
        assert evts[0][0] == "conversation" and evts[-1][1]["nb_iterations"] == 2
        conversation_id = evts[0][1]["id"]
        derniers = [x.contenu for x in m.historique(db, conversation_id)]
        assert derniers[-1] == "Réservez ici : /activities/12"
    finally:
        app.dependency_overrides.clear()
        del app.state.boucle
        limiter.reset()


# --------------------------------------------------------------------------- correctifs du 03/12/2026
# (premier essai avec un vrai LLM, qwen2.5:3b chez Ali : appels écrits en texte, construction jamais lancée)

from app.agent.boucle import appels_ecrits


def test_appel_ecrit_en_texte_execute_pour_de_vrai():
    llm = FauxLLM([texte('Je cherche le lien.\nJ\'appelle : proposer_reservation({"type": "vol", "identifiant": 3})'),
                   texte("Voici le lien : /flights")])
    evts = jouer(BoucleLLM(llm))
    assert OutilDebut("proposer_reservation", {"type": "vol", "identifiant": 3}) in evts
    textes = [e.morceau for e in evts if isinstance(e, Texte)]
    assert textes[0] == "Je cherche le lien." and not any("J'appelle" in t for t in textes)
    assert "Résultat de l'outil proposer_reservation" in llm.requetes[1]["messages"][-1].contenu


@pytest.mark.parametrize(("texte_llm", "noms", "reste"), [
    ('J\'appelle : rechercher({"texte": "plage", "villes": ["Djerba"]})', ["rechercher"], ""),
    ('Voici. rechercher_transport({"type": "vol"}) puis fin', ["rechercher_transport"], "Voici.  puis fin"),
    ("Je vais rechercher des offres pour vous.", [], "Je vais rechercher des offres pour vous."),  # pas de JSON
    ('J\'appelle : rechercher({"texte": "plage"', [], 'J\'appelle : rechercher({"texte": "plage"'),  # incomplet
    ('outil_inconnu({"a": 1})', [], 'outil_inconnu({"a": 1})'),
])
def test_lecture_des_appels_ecrits(texte_llm, noms, reste):
    appels, nettoye = appels_ecrits(texte_llm)
    assert [a.nom for a in appels] == noms
    assert nettoye == reste.strip()


def test_pas_de_chainage_sans_destination():
    llm = FauxLLM([outil("analyser_demande", texte="Je veux partir 3 jours"), texte("Où voulez-vous aller ?")])
    evts = jouer(BoucleLLM(llm))
    assert [e.nom for e in evts if isinstance(e, OutilDebut)] == ["analyser_demande"]


def test_pas_de_chainage_si_un_itineraire_existe():
    ctx = contexte()
    ctx.etat["itineraire"] = object()  # déjà construit dans ce tour ou la conversation
    llm = FauxLLM([outil("analyser_demande", texte="Djerba 3 jours"), texte("D'accord.")])
    evts = jouer(BoucleLLM(llm), ctx=ctx)
    assert [e.nom for e in evts if isinstance(e, OutilDebut)] == ["analyser_demande"]


def test_chainage_valeurs_par_defaut_annoncees(monkeypatch):
    import app.agent.boucle as b

    vrai = b.executer_outil

    async def executer(nom, arguments, ctx):
        if nom == "construire_itineraire":  # construction réussie, sans base ni solveur
            return ResultatOutil(outil=nom, statut="ok", message="Itinéraire version 1", donnees={"version": 1})
        return await vrai(nom, arguments, ctx)

    monkeypatch.setattr(b, "executer_outil", executer)
    ctx = contexte()
    llm = FauxLLM([outil("analyser_demande", texte="Djerba"), texte("Voici votre itinéraire.")])
    jouer(BoucleLLM(llm), ctx=ctx)
    relu = llm.requetes[1]["messages"][-1].contenu
    assert "Valeurs supposées" in relu and "3 jours" in relu and "2 adultes" in relu and "budget libre" in relu
    d = ctx.demande
    assert (d.duree_jours, d.nb_adultes, d.budget_illimite) == (3, 2, True)
