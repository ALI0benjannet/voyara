"""Modifications incrémentales et différences entre versions (lot A2).

Base `voyara_ai` réelle (transaction annulée), planificateur simulé et candidats simulés (le solveur
O2 n'est pas encore livré) : remplacer la doublure ne change pas ces tests.

Critères d'acceptation vérifiés ici :
- chaque modification crée une nouvelle version et l'ancienne reste consultable, inchangée ;
- la liste des changements correspond exactement à la différence entre les deux versions.
"""

import asyncio
import random
from collections import Counter
from datetime import time
from types import SimpleNamespace

import pytest

from app.agent import memoire as m
from app.agent import outils as o
from app.agent.differences import differences, etapes_positionnees
from app.agent.modifications import (
    AucunItineraire,
    ConsigneNonReconnue,
    ModificationImpossible,
    interpreter_consigne,
    modifier_itineraire,
)
from app.agent.planification import id_offre, type_de_cle
from app.itineraire.modeles import Creneau, Etape, Itineraire, Jour
from tests.agent_donnees import (
    DATE_DEBUT,
    candidats,
    contexte_initial,
    demande_avion_voiture,
    demande_famille,
    fabrique,
    planificateur,
    source_demo,
)


def lancer(coroutine):
    return asyncio.run(coroutine)


def conversation_avec_v1(db, demande, transport: bool):
    conv = m.creer_conversation(db)
    contexte = contexte_initial(demande, transport)
    itin = lancer(planificateur().planifier(demande, contexte))
    v1 = m.enregistrer_version(db, conv.id, itin, contexte, "construction")
    return conv, v1


def modifier(db, conv, texte, demande, **kw):
    return lancer(modifier_itineraire(lambda: fabrique(db), conv.id, texte, planificateur(),
                                      kw.pop("source", source_demo(demande)), **kw))


def niveau(contexte, source_id):
    return contexte.candidat(source_id)["attributs"]["niveau_marche"]


def activites(itin):
    return [e.source_id for j in itin.jours for c in j.creneaux for e in c.etapes if e.type == "activite"]


def verifier_difference_exacte(avant, apres, changements):
    """Multiensemble(B) = multiensemble(A) − retirées + ajoutées, et chaque déplacement/modification
    relie une position réelle de A à une position réelle de B."""
    etapes_a = etapes_positionnees(avant)
    etapes_b = etapes_positionnees(apres)
    a = Counter(k for k, _ in etapes_a)
    b = Counter(k for k, _ in etapes_b)
    retirees = Counter((c.type, c.source, c.source_id) for c in changements.par_nature("retiree"))
    ajoutees = Counter((c.type, c.source, c.source_id) for c in changements.par_nature("ajoutee"))
    assert a - retirees + ajoutees == b
    assert not (retirees & ajoutees)  # jamais la même étape retirée puis rajoutée
    positions_a = [(k, p) for k, p in etapes_a]
    positions_b = [(k, p) for k, p in etapes_b]
    for c in changements.par_nature("deplacee") + changements.par_nature("modifiee"):
        cle = (c.type, c.source, c.source_id)
        assert (cle, c.avant) in positions_a and (cle, c.apres) in positions_b
    # Rien d'autre n'a bougé : toute position de B absente de A est couverte par un changement.
    couvertes = {(c.type, c.source, c.source_id, c.apres.date, c.apres.moment, c.apres.heure_debut)
                 for c in changements.etapes if c.apres is not None}
    for cle, p in positions_b:
        if (cle, p) not in positions_a:
            assert (*cle, p.date, p.moment, p.heure_debut) in couvertes


# =========================================================================== consignes


@pytest.mark.parametrize("texte,type_,cle", [
    ("Je préfère moins marcher", "moins_marcher", None),
    ("on veut pas trop marcher avec les enfants", "moins_marcher", None),
    ("Less walking please", "moins_marcher", None),
    ("أفضل مشي أقل", "moins_marcher", None),
    ("ma nhebech nemchi barcha", "moins_marcher", None),
    ("Finalement pas de voiture", "sans_voiture", None),
    ("finalement des transferts", "sans_voiture", None),
    ("No car after all, transfers instead", "sans_voiture", None),
    ("بدون سيارة", "sans_voiture", None),
    ("bla karhba", "sans_voiture", None),
    ("Un vol plus tôt", "vol_plus_tot", "vol_aller"),
    ("Je voudrais partir plus tôt", "vol_plus_tot", "vol_aller"),
    ("un vol retour plus tôt", "vol_plus_tot", "vol_retour"),
    ("an earlier flight please", "vol_plus_tot", "vol_aller"),
    ("رحلة أبكر", "vol_plus_tot", "vol_aller"),
])
def test_consignes_reconnues(texte, type_, cle):
    consigne = interpreter_consigne(texte)
    assert consigne is not None and consigne.type == type_ and consigne.cle_vol == cle


@pytest.mark.parametrize("texte", ["bonjour", "ajoute une activité", "quel temps à Djerba ?"])
def test_consignes_non_reconnues(texte):
    assert interpreter_consigne(texte) is None


# =========================================================================== différences (calcul pur)


def _etape(type_, sid, h, cout=10.0, source="catalog.activite"):
    return Etape(type=type_, source=source, source_id=sid, heure_debut=time(h), duree_min=60, cout_estime_dt=cout)


def _itin(jours):
    demande = demande_famille()
    base = lancer(planificateur().planifier(demande, contexte_initial(demande, False)))
    return Itineraire(demande=demande, jours=[Jour(date=d, creneaux=[Creneau(moment=mo, etapes=e) for mo, e in cr])
                                              for d, cr in jours], budget=base.budget)


def test_differences_types_de_changements():
    j1, j2 = DATE_DEBUT, DATE_DEBUT.replace(day=11)
    repas = lambda h: _etape("repas", None, h, 25.0, "forfait")
    avant = _itin([(j1, [("matin", [_etape("activite", 1, 9)]), ("midi", [repas(12)]),
                         ("apres_midi", [_etape("activite", 2, 14)])]),
                   (j2, [("matin", [_etape("activite", 3, 9)])])])
    apres = _itin([(j1, [("matin", [_etape("activite", 1, 9, cout=12.0)]), ("midi", [repas(12)]),
                         ("apres_midi", [_etape("activite", 4, 14)])]),
                   (j2, [("matin", [_etape("activite", 2, 9)]), ("midi", [repas(12)])])])
    ch = differences(avant, apres)
    resume = {(c.nature, c.source_id) for c in ch.etapes}
    assert resume == {("retiree", 3), ("ajoutee", 4), ("deplacee", 2), ("modifiee", 1), ("ajoutee", None)}
    assert ch.budget == [] and ch.transport == [] and ch.demande == []
    verifier_difference_exacte(avant, apres, ch)
    assert differences(avant, avant).vide


def test_differences_exactes_sur_des_variantes_aleatoires():
    demande = demande_avion_voiture()
    base = lancer(planificateur().planifier(demande, contexte_initial(demande, True)))
    toutes = [(j.date, c.moment, e) for j in base.jours for c in j.creneaux for e in c.etapes]
    hasard = random.Random(2026)
    for _ in range(40):
        variante = list(toutes)
        hasard.shuffle(variante)
        variante = variante[: hasard.randint(0, len(variante))]  # étapes retirées
        variante += [(hasard.choice(base.jours).date, hasard.choice(["matin", "soir"]),
                      _etape("activite", 900 + i, 8 + i)) for i in range(hasard.randint(0, 3))]  # ajoutées
        variante = [(d, mo, e.model_copy(update={"heure_debut": time(hasard.choice([8, 9, 10]))})
                     if hasard.random() < 0.3 else e) for d, mo, e in variante]  # déplacées
        jours = {}
        for d, mo, e in variante:
            jours.setdefault(d, {}).setdefault(mo, []).append(e)
        apres = base.model_copy(update={"jours": [Jour(date=d, creneaux=[Creneau(moment=mo, etapes=es)
                                                                         for mo, es in cr.items()])
                                                  for d, cr in sorted(jours.items())]})
        verifier_difference_exacte(base, apres, differences(base, apres))


# =========================================================================== moins marcher


def test_moins_marcher_cree_v2_et_v1_reste_intacte(db):
    demande = demande_famille()
    conv, v1 = conversation_avec_v1(db, demande, transport=False)
    trop_dur_v1 = [s for s in activites(v1.itineraire) if niveau(v1.contexte, s) == 3]
    assert trop_dur_v1, "la v1 de test doit contenir une activité de niveau 3"

    r = modifier(db, conv, "Je préfère moins marcher", demande)

    assert (r.precedente.numero, r.nouvelle.numero) == (1, 2)
    v2 = m.version(db, conv.id, 2)
    assert v2.itineraire.demande.contraintes.niveau_marche_max == 2
    assert all(niveau(v2.contexte, s) <= 2 for s in activites(v2.itineraire))
    assert set(trop_dur_v1) <= set(v2.contexte.exclus)
    # Activités remplacées : autant de demi-journées occupées qu'avant.
    assert len(activites(v2.itineraire)) == len(activites(v1.itineraire))
    # Les composantes des candidats ont été recalculées pour la nouvelle demande (étape 6 simulée).
    assert v2.contexte.candidat(12)["composantes"]["marche"]["faits"]["max"] == 2
    # v1 consultable et identique à ce qui avait été enregistré.
    assert m.version(db, conv.id, 1).itineraire == v1.itineraire
    # Les changements enregistrés sont exactement la différence entre v1 et v2.
    attendu = differences(v1.itineraire, v2.itineraire)
    assert v2.changements == attendu.model_dump(mode="json") and r.changements == attendu
    verifier_difference_exacte(v1.itineraire, v2.itineraire, r.changements)
    assert {c.source_id for c in r.changements.par_nature("retiree")} >= set(trop_dur_v1)
    assert [(c.champ, c.avant, c.apres) for c in r.changements.demande] == [
        ("contraintes.niveau_marche_max", None, 2)]
    assert r.notes[0] == "niveau de marche maximal : 3/3 → 2/3"


def test_version_modifiee_garde_noms_et_positions_pour_la_frise(db):
    """Étape 9 : la frise et la carte lisent la dernière version ; une modification nomme ses étapes."""
    demande = demande_famille()
    conv, _ = conversation_avec_v1(db, demande, transport=False)
    modifier(db, conv, "Je préfère moins marcher", demande)
    v2 = m.version(db, conv.id, 2)
    etapes_v2 = [e for j in v2.itineraire.jours for c in j.creneaux for e in c.etapes if e.type == "activite"]
    assert etapes_v2
    for e in etapes_v2:
        candidat = v2.contexte.candidat(e.source_id)
        assert (e.nom, e.latitude, e.longitude) == (candidat["titre"], candidat["latitude"], candidat["longitude"])


def test_moins_marcher_deux_fois_puis_minimum_atteint(db):
    demande = demande_famille()
    conv, _ = conversation_avec_v1(db, demande, transport=False)
    modifier(db, conv, "moins marcher", demande)
    r = modifier(db, conv, "encore moins marcher", demande)
    assert r.nouvelle.numero == 3 and r.nouvelle.itineraire.demande.contraintes.niveau_marche_max == 1
    assert all(niveau(r.nouvelle.contexte, s) == 1 for s in activites(r.nouvelle.itineraire))
    with pytest.raises(ModificationImpossible, match="déjà au minimum"):
        modifier(db, conv, "moins marcher", demande)
    assert m.derniere_version(db, conv.id).numero == 3  # aucune version créée


# =========================================================================== pas de voiture


def test_pas_de_voiture_passe_aux_transferts_et_recalcule_le_budget(db):
    demande = demande_avion_voiture()
    conv, v1 = conversation_avec_v1(db, demande, transport=True)
    assert "voiture" in v1.itineraire.transport and v1.itineraire.budget.location_voiture > 0

    source = source_demo(demande)
    r = modifier(db, conv, "Finalement pas de voiture", demande, source=source)
    v2 = r.nouvelle.itineraire

    assert ("transport", ["transfert"]) in source.appels  # transferts cherchés (étapes 5 et 6)
    assert "voiture" not in v2.transport
    assert {type_de_cle(c) for c in v2.transport} == {"vol", "transfert"}
    assert v2.demande.besoins_transport.voiture == "non" and v2.demande.besoins_transport.transfert == "oui"
    assert v2.budget.location_voiture == 0 and v2.budget.transferts == 70.0 and v2.budget.deplacements > 0
    postes = {c.poste: c for c in r.changements.budget}
    assert postes["location_voiture"].avant == v1.itineraire.budget.location_voiture
    assert postes["location_voiture"].apres == 0 and postes["transferts"].apres == 70.0
    assert postes["deplacements"].avant == 0 and postes["deplacements"].apres == v2.budget.deplacements
    assert sum(c.ecart for p, c in postes.items() if p != "total") == pytest.approx(postes["total"].ecart, abs=0.011)
    transport = {c.cle: c for c in r.changements.transport}
    assert transport["voiture"].avant["id"] == 201 and transport["voiture"].apres is None
    assert transport["transfert_arrivee"].apres["id"] == 301
    assert {c.type for c in r.changements.par_nature("retiree")} >= {"location_voiture"}
    assert {c.type for c in r.changements.par_nature("ajoutee")} >= {"transfert"}
    verifier_difference_exacte(v1.itineraire, v2, r.changements)
    with pytest.raises(ModificationImpossible, match="aucune voiture"):
        modifier(db, conv, "sans voiture", demande)


# =========================================================================== vol plus tôt


def test_vol_plus_tot_prend_l_option_du_top3_juste_avant(db):
    demande = demande_avion_voiture()
    conv, v1 = conversation_avec_v1(db, demande, transport=True)
    assert v1.itineraire.transport["vol_aller"]["depart_le"].startswith("2026-12-10T11:15")

    r = modifier(db, conv, "Un vol plus tôt", demande)
    v2 = r.nouvelle.itineraire
    nouveau = v2.transport["vol_aller"]
    assert nouveau["depart_le"].startswith("2026-12-10T06:40")
    assert id_offre(nouveau) in {id_offre(x["offre"]) for x in v1.contexte.options_transport["vol_aller"]}
    assert r.nouvelle.contexte.choix_imposes == {"vol_aller": 101}
    assert [c.cle for c in r.changements.transport] == ["vol_aller"]
    assert r.changements.transport[0].avant["numeros_vol"] == ["BJ214"]
    assert r.changements.transport[0].apres["numeros_vol"] == ["TU660"]
    # Arrivée plus tôt : une activité de plus le premier jour, jamais avant l'atterrissage + marge.
    premier_jour = v2.jours[0]
    debut_activites = [e.heure_debut for c in premier_jour.creneaux for e in c.etapes if e.type == "activite"]
    assert debut_activites and min(debut_activites) >= time(9, 10)
    verifier_difference_exacte(v1.itineraire, v2, r.changements)

    with pytest.raises(ModificationImpossible, match="aucune option de vol aller plus tôt"):
        modifier(db, conv, "encore un vol plus tôt", demande)
    assert m.derniere_version(db, conv.id).numero == 2


def test_vol_retour_plus_tot(db):
    demande = demande_avion_voiture()
    conv, v1 = conversation_avec_v1(db, demande, transport=True)
    r = modifier(db, conv, "un vol retour plus tôt", demande)
    assert r.nouvelle.itineraire.transport["vol_retour"]["depart_le"].startswith("2026-12-13T08:00")
    assert r.nouvelle.itineraire.transport["vol_aller"] == v1.itineraire.transport["vol_aller"]


# =========================================================================== enchaînement et garde-fous


def test_chaque_modification_part_de_la_derniere_version(db):
    demande = demande_avion_voiture()
    conv, _ = conversation_avec_v1(db, demande, transport=True)
    modifier(db, conv, "moins marcher", demande)
    modifier(db, conv, "un vol plus tôt", demande)
    v4 = modifier(db, conv, "finalement des transferts", demande).nouvelle
    # La v4 garde le niveau de marche (v2) et le vol plus tôt (v3).
    assert v4.numero == 4
    assert v4.itineraire.demande.contraintes.niveau_marche_max == 2
    assert v4.itineraire.transport["vol_aller"]["depart_le"].startswith("2026-12-10T06:40")
    assert "voiture" not in v4.itineraire.transport
    assert [v["numero"] for v in m.lister_versions(db, conv.id)] == [1, 2, 3, 4]


def test_version_enregistree_pendant_le_calcul_le_calcul_repart_de_la_nouvelle(db):
    demande = demande_famille()
    conv, v1 = conversation_avec_v1(db, demande, transport=False)

    class PlanificateurConcurrent:
        """Au premier appel, une autre modification enregistre la v2 pendant le calcul."""

        def __init__(self):
            self.appels = 0
            self.interne = planificateur()

        async def planifier(self, d, contexte):
            self.appels += 1
            if self.appels == 1:
                autre = demande.model_copy(update={"duree_jours": 2})
                m.enregistrer_version(db, conv.id, await self.interne.planifier(autre, v1.contexte), v1.contexte,
                                      "modification", consigne="autre onglet")
            return await self.interne.planifier(d, contexte)

    p = PlanificateurConcurrent()
    r = lancer(modifier_itineraire(lambda: fabrique(db), conv.id, "moins marcher", p, source_demo(demande)))
    assert p.appels == 2 and r.precedente.numero == 2 and r.nouvelle.numero == 3
    assert r.nouvelle.itineraire.demande.duree_jours == 2  # basée sur la v2 concurrente


def test_consigne_inconnue_ou_sans_itineraire_ne_cree_rien(db):
    demande = demande_famille()
    conv = m.creer_conversation(db)
    with pytest.raises(AucunItineraire):
        modifier(db, conv, "moins marcher", demande)
    conv, _ = conversation_avec_v1(db, demande, transport=False)
    with pytest.raises(ConsigneNonReconnue):
        modifier(db, conv, "ajoute un musée", demande)
    assert m.derniere_version(db, conv.id).numero == 1


# =========================================================================== outil modifier_itineraire


def _ctx(db, **etat):
    state = SimpleNamespace(llm=None, planificateur=planificateur(), source_candidats=source_demo(demande_famille()))
    return o.ContexteOutils(state=state, session=lambda: fabrique(db), date_reference=DATE_DEBUT,
                            methode_nlu="regles", etat=dict(etat))


def test_outil_modifier_itineraire(db):
    conv, _ = conversation_avec_v1(db, demande_famille(), transport=False)
    ctx = _ctx(db, conversation_id=conv.id)
    r = lancer(o.executer_outil("modifier_itineraire", {"consigne": "je préfère moins marcher"}, ctx))
    assert r.statut == "ok" and r.donnees["modifie"] and r.donnees["version"] == 2
    assert r.donnees["version_precedente"] == 1 and r.donnees["modification"] == "moins_marcher"
    retirees = [e for e in r.donnees["changements"]["etapes"] if e["nature"] == "retiree"]
    titres = {c["source_id"]: c["titre"] for c in candidats(demande_famille())}
    assert retirees and all(e["titre"] == titres[e["source_id"]] for e in retirees if e["type"] == "activite")
    assert ctx.etat["version"] == 2

    # Consigne comprise mais impossible : réponse normale, sans nouvelle version.
    lancer(o.executer_outil("modifier_itineraire", {"consigne": "moins marcher"}, ctx))
    r = lancer(o.executer_outil("modifier_itineraire", {"consigne": "moins marcher"}, ctx))
    assert r.statut == "ok" and r.donnees == {"modifie": False, "motif": r.message} and "minimum" in r.message
    r = lancer(o.executer_outil("modifier_itineraire", {"consigne": "bonjour"}, ctx))
    assert r.statut == "arguments_invalides" and "non reconnue" in r.message
    r = lancer(o.executer_outil("modifier_itineraire", {"consigne": "moins marcher"}, _ctx(db)))
    assert r.statut == "arguments_invalides" and "conversation" in r.message


# =========================================================================== source réelle (étapes 5 et 6)


def test_source_candidats_reelle_appelle_recommandation_et_classement_transport(db):
    from app.agent.planification import SourceCandidatsReelle
    from app.transport.criteres import ResultatRechercheTransport
    from tests.agent_donnees import PARAMETRES, TRANSFERT_ARRIVEE

    class FauxRecommandeur:
        parametres = PARAMETRES

        def __init__(self):
            self.appels = []
            self.transport = self

        async def recommander(self, db_, demande, aeroports, k_activites, k_hebergements, avec_transport):
            self.appels.append((k_activites, k_hebergements, avec_transport))
            return {"activites": candidats(demande)[:k_activites]}

        async def executer(self, recherches, nb_offres):  # rôle de ServiceTransport
            return [ResultatRechercheTransport(cle="transfert_arrivee", type="transfert", criteres={}, statut="ok",
                                               source="catalog", total=1, offres=TRANSFERT_ARRIVEE)]

    reco = FauxRecommandeur()
    source = SourceCandidatsReelle(reco, lambda: fabrique(db))
    demande = demande_avion_voiture()
    activites_ = lancer(source.activites(demande, 4))
    assert len(activites_) == 4 and reco.appels == [(4, 0, False)]
    options = lancer(source.transport(demande, ["transfert"]))
    assert list(options) == ["transfert_arrivee"]
    assert options["transfert_arrivee"][0]["offre"]["id"] == 301 and options["transfert_arrivee"][0]["composantes"]
