"""Justifications (lot A2) : « pourquoi Guellala ? », « pourquoi ce vol ? ».

Critère du guide : chaque justification reprend des valeurs réelles du score. Vérifié ici de deux
façons : les composantes renvoyées sont exactement celles enregistrées avec la version (calculées par
l'étape 6), et chaque nombre de chaque phrase (fr, en, ar) figure parmi ces valeurs.
"""

import asyncio
import re
from types import SimpleNamespace

import pytest

from app.agent import memoire as m
from app.agent import outils as o
from app.agent.justification import JustificationImpossible, justifier
from app.agent.modifications import modifier_itineraire
from tests.agent_donnees import (
    DATE_DEBUT,
    contexte_initial,
    demande_avion_voiture,
    demande_famille,
    fabrique,
    planificateur,
    source_demo,
)

_NOMBRE = re.compile(r"\d+(?:[.,]\d+)?")


def _nombres_texte(texte: str) -> list[float]:
    return [float(n.replace(",", ".")) for n in _NOMBRE.findall(texte)]


def _nombres_faits(valeur) -> set[float]:
    """Tous les nombres présents dans les faits (y compris dans les textes : dates, heures, raisons)."""
    sortie: set[float] = set()
    if isinstance(valeur, bool) or valeur is None:
        return sortie
    if isinstance(valeur, (int, float)):
        return {float(valeur)}
    if isinstance(valeur, str):
        return set(_nombres_texte(valeur))
    elements = valeur.values() if isinstance(valeur, dict) else valeur
    for v in elements:
        sortie |= _nombres_faits(v)
    return sortie


def _vient_des_faits(n: float, faits: set[float]) -> bool:
    # Les phrases arrondissent comme l'étape 6 (`raisons.nombre` : entier, ou 1 décimale).
    return any(abs(n - f) < 1e-9 or abs(n - round(f, 1)) < 1e-9 or abs(n - round(f)) < 1e-9 for f in faits)


def verifier_aucun_nombre_invente(j):
    faits = _nombres_faits(j.faits())
    for langue, phrases in j.phrases.items():
        for phrase in phrases:
            for n in _nombres_texte(phrase):
                assert _vient_des_faits(n, faits), f"{langue} : « {phrase} » cite {n}, absent des faits"


def version_v1(db, demande, transport):
    conv = m.creer_conversation(db)
    contexte = contexte_initial(demande, transport)
    itin = asyncio.run(planificateur().planifier(demande, contexte))
    return conv, m.enregistrer_version(db, conv.id, itin, contexte, "construction")


def test_pourquoi_guellala_valeurs_reelles_du_score(db):
    _, v1 = version_v1(db, demande_famille(), transport=False)
    j = justifier(v1, "activite", 12)  # Atelier de poterie à Guellala

    candidat = v1.contexte.candidat(12)
    assert j.titre == "Atelier de poterie à Guellala" and j.retenu and j.score == candidat["score"]
    # Exactement les composantes applicables enregistrées, de la plus forte à la plus faible.
    attendues = {nom: d for nom, d in candidat["composantes"].items() if d["valeur"] is not None}
    assert {c["critere"]: {k: v for k, v in c.items() if k != "critere"} for c in j.composantes} == attendues
    contributions = [c["contribution"] for c in j.composantes]
    assert contributions == sorted(contributions, reverse=True)
    # Les raisons de l'étape 6 sont reprises telles quelles, en tête, dans les 3 langues.
    for lg in ("fr", "en", "ar"):
        assert j.phrases[lg][: len(candidat["raisons"][lg])] == candidat["raisons"][lg]
    # Place réelle dans le planning et budget de la version.
    etape = next(e for jr in v1.itineraire.jours for c in jr.creneaux for e in c.etapes if e.source_id == 12)
    assert j.planning["heure"] == etape.heure_debut.strftime("%H:%M")
    assert j.planning["cout_estime_dt"] == etape.cout_estime_dt
    assert j.planning["distance_depuis_precedent_km"] == etape.distance_depuis_precedent_km
    assert j.budget["plafond_dt"] == 300.0
    assert j.budget["montant_soumis_au_budget_dt"] == v1.itineraire.budget.montant_soumis_au_budget
    assert any("Score de recommandation" in p for p in j.phrases["fr"])
    verifier_aucun_nombre_invente(j)


def test_pourquoi_ce_vol_composantes_du_classement_transport(db):
    _, v1 = version_v1(db, demande_avion_voiture(), transport=True)
    vol = v1.itineraire.transport["vol_aller"]
    identifiant = vol["segments"][0]["id"]
    j = justifier(v1, "vol", identifiant)

    option = next(x for x in v1.contexte.options_transport["vol_aller"]
                  if x["offre"]["segments"][0]["id"] == identifiant)
    assert j.retenu and j.rang == option["rang"] and j.score == option["score"]
    assert {c["critere"] for c in j.composantes} == {"prix", "duree", "escales", "horaires"}
    prix = next(c for c in j.composantes if c["critere"] == "prix")
    assert prix["faits"]["prix_total"] == vol["prix_total"]
    assert j.planning is not None and j.planning["heure"] == "11:15"
    assert any("sur 3 comparées" in p for p in j.phrases["fr"])
    verifier_aucun_nombre_invente(j)


def test_option_non_retenue_et_voiture(db):
    _, v1 = version_v1(db, demande_avion_voiture(), transport=True)
    non_retenu = justifier(v1, "vol", 103)  # vol de 17 h 30, classé mais pas choisi
    assert not non_retenu.retenu and non_retenu.planning is None
    verifier_aucun_nombre_invente(non_retenu)
    voiture = justifier(v1, "voiture", 201)
    assert voiture.retenu and {c["critere"] for c in voiture.composantes} >= {"prix", "confort", "lieu"}
    verifier_aucun_nombre_invente(voiture)


def test_element_inconnu(db):
    _, v1 = version_v1(db, demande_famille(), transport=False)
    with pytest.raises(JustificationImpossible):
        justifier(v1, "activite", 999)
    with pytest.raises(JustificationImpossible):
        justifier(v1, "vol", 101)  # aucune option de transport dans cette version


def test_justification_suit_la_derniere_version(db):
    demande = demande_avion_voiture()
    conv, _ = version_v1(db, demande, transport=True)
    asyncio.run(modifier_itineraire(lambda: fabrique(db), conv.id, "un vol plus tôt", planificateur(),
                                    source_demo(demande)))
    state = SimpleNamespace(llm=None)
    ctx = o.ContexteOutils(state=state, session=lambda: fabrique(db), date_reference=DATE_DEBUT, langue="en",
                           etat={"conversation_id": conv.id})
    r = asyncio.run(o.executer_outil("justifier_choix", {"type": "vol", "identifiant": 101}, ctx))
    assert r.statut == "ok" and r.donnees["version"] == 2 and r.donnees["retenu"]
    assert list(r.donnees["phrases"]) == ["en"] and r.donnees["planning"]["heure"] == "06:40"
    r = asyncio.run(o.executer_outil("justifier_choix", {"type": "vol", "identifiant": 102}, ctx))
    assert r.statut == "ok" and not r.donnees["retenu"]  # l'ancien vol n'est plus retenu en v2
    r = asyncio.run(o.executer_outil("justifier_choix", {"type": "activite", "identifiant": 999}, ctx))
    assert r.statut == "arguments_invalides" and "999" in r.message
    sans = o.ContexteOutils(state=state, session=lambda: fabrique(db), date_reference=DATE_DEBUT)
    r = asyncio.run(o.executer_outil("justifier_choix", {"type": "vol", "identifiant": 101}, sans))
    assert r.statut == "arguments_invalides"
