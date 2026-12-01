"""Outil `construire_itineraire` branché par le lot A4 (étape 7 + mémoire du lot A2).

Base `voyara_ai` réelle (transaction annulée), sources et planificateur simulés : aucun réseau.
"""

import asyncio
from types import SimpleNamespace

from agent_donnees import (
    DATE_DEBUT,
    demande_avion_voiture,
    demande_famille,
    fabrique,
    planificateur,
)
from app.agent import memoire as m
from app.agent import outils as o
from itineraire_donnees import SourceHebergementSimulee, sejour, source_complete


def _ctx(db, demande=None, source=None, **etat):
    state = SimpleNamespace(llm=None, planificateur=planificateur(),
                            source_candidats=source or source_complete(demande or demande_famille()),
                            source_hebergement=SourceHebergementSimulee([sejour("Dar El Menzel")]))
    ctx = o.ContexteOutils(state=state, session=lambda: fabrique(db), date_reference=DATE_DEBUT,
                           methode_nlu="regles", etat=dict(etat))
    if demande is not None:
        ctx.etat["demande"] = demande
    return ctx


def lancer(nom, args, ctx):
    return asyncio.run(o.executer_outil(nom, args, ctx))


def test_construit_la_version_1_a_partir_de_la_demande_analysee(db):
    conv = m.creer_conversation(db)
    ctx = _ctx(db, demande_famille(), conversation_id=conv.id)
    r = lancer("construire_itineraire", {}, ctx)
    assert r.statut == "ok", r.message
    d = r.donnees
    assert d["version"] == 1 and d["version_precedente"] is None and "changements" not in d
    assert d["planificateur"] == "PlanificateurSimule"
    assert d["hebergement"]["titre"] == "Dar El Menzel" and len(d["jours"]) == 3
    assert d["budget"]["total"] == m.derniere_version(db, conv.id).itineraire.budget.total
    assert ctx.etat["version"] == 1
    assert r.message.startswith("Itinéraire version 1 : 3 jour(s)")


def test_reconstruit_avec_une_nouvelle_demande_et_liste_les_changements(db):
    conv = m.creer_conversation(db)
    lancer("construire_itineraire", {}, _ctx(db, demande_famille(), conversation_id=conv.id))
    avion = demande_avion_voiture(duree_jours=3, nb_adultes=2, nb_enfants=2, nb_voyageurs=4, type_voyage="famille",
                                  budget_montant=300, budget_inclut_transport=False)
    r = lancer("construire_itineraire", {}, _ctx(db, avion, conversation_id=conv.id))
    assert r.statut == "ok", r.message
    assert r.donnees["version"] == 2 and r.donnees["version_precedente"] == 1
    cles = {c["cle"] for c in r.donnees["changements"]["transport"]}
    assert {"vol_aller", "vol_retour", "voiture"} <= cles
    v1, v2 = m.version(db, conv.id, 1), m.version(db, conv.id, 2)
    assert v1.itineraire.transport == {} and "voiture" in v2.itineraire.transport  # la version 1 reste intacte


def test_sans_demande_dans_le_tour_reprend_celle_de_la_derniere_version(db):
    conv = m.creer_conversation(db)
    lancer("construire_itineraire", {}, _ctx(db, demande_famille(), conversation_id=conv.id))
    r = lancer("construire_itineraire", {}, _ctx(db, conversation_id=conv.id))  # tour suivant : etat recréé
    assert r.statut == "ok" and r.donnees["version"] == 2
    assert m.version(db, conv.id, 2).itineraire.demande == m.version(db, conv.id, 1).itineraire.demande


def test_erreurs_lisibles_sans_exception(db):
    sans_conv = lancer("construire_itineraire", {}, _ctx(db, demande_famille()))
    assert sans_conv.statut == "arguments_invalides" and "conversation" in sans_conv.message
    conv = m.creer_conversation(db)
    sans_demande = lancer("construire_itineraire", {}, _ctx(db, conversation_id=conv.id))
    assert sans_demande.statut == "arguments_invalides" and "analyser_demande" in sans_demande.message
    sans_destination = lancer("construire_itineraire", {},
                              _ctx(db, demande_famille(destination=None), conversation_id=conv.id))
    assert sans_destination.statut == "arguments_invalides" and "Destination" in sans_destination.message

    class SourceEnPanne:
        async def activites(self, demande, k):
            raise ConnectionError("catalog injoignable")

        async def transport(self, demande, types):
            return {}

    panne = lancer("construire_itineraire", {},
                   _ctx(db, demande_famille(), source=SourceEnPanne(), conversation_id=conv.id))
    assert panne.statut == "indisponible" and "activités" in panne.message
    assert m.derniere_version(db, conv.id) is None  # aucune version créée en cas d'échec
