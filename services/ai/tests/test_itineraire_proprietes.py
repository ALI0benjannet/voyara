"""Tests de propriétés de l'itinéraire (étape 7, lot O3) : pytest + hypothesis.

Les demandes sont générées à partir des données de `agent_donnees` (Djerba, candidats avec les composantes
réelles de l'étape 6, vols Tunis ↔ Djerba, voitures, transferts) et des 6 hébergements du seed de Djerba.
Chaque test tourne pour chaque planificateur de `itineraire_donnees.PLANIFICATEURS` (la simulation
aujourd'hui, le solveur O2 dès que `app.itineraire.solveur` existe).

- `test_proprietes_construction` : chaîne complète (`construire` : candidats, hébergement, planification,
  relaxation) → les 5 propriétés ;
- `test_budget_faisable_respecte` : budgets toujours atteignables → total ≤ budget strict ;
- `test_proprietes_planificateur_seul` : le planificateur seul, avec exclusions et vols imposés tirés
  au hasard → propriétés 2 à 5, exclusions et choix imposés respectés.

Exemples reproductibles (`derandomize=True`) : la même série à chaque lancement.
"""

import asyncio
from dataclasses import replace
from datetime import time, timedelta

import pytest
from agent_donnees import ACTIVITES, DATE_DEBUT, candidats, demande_avion_voiture
from app.agent.planification import ContextePlanification, id_offre, type_de_cle
from app.itineraire.budget import calculer_budget
from app.itineraire.construction import (
    OptionsConstruction,
    choix_depuis_itineraire,
    construire,
    etapes,
    types_transport,
)
from app.nlu.schemas import BesoinsTransport, Contraintes, DemandeVoyage
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from itineraire_donnees import (
    PLANIFICATEURS,
    SEJOURS_DJERBA,
    SourceHebergementSimulee,
    options_transport_duree,
    source_complete,
)
from itineraire_proprietes import (
    verifier_budget,
    verifier_budget_strict,
    verifier_chevauchements,
    verifier_distances,
    verifier_fenetre,
    verifier_tout,
    verifier_unicite,
    verifier_vols,
)

REGLAGES = settings(max_examples=60, deadline=None, derandomize=True,
                    suppress_health_check=[HealthCheck.too_slow])
THEMES = ["plage", "culture", "histoire", "nature", "detente", "nautique", "shopping", "aventure"]
IDS_ACTIVITES = [a[0] for a in ACTIVITES]


@pytest.fixture(scope="module", params=PLANIFICATEURS, ids=[nom for nom, _ in PLANIFICATEURS])
def fabrique_planificateur(request):
    """Fabrique du planificateur testé (module : compatible avec hypothesis, un planificateur neuf par exemple)."""
    return request.param[1]


@st.composite
def demandes(draw, budget_min: float = 50.0, budget_max: float = 3000.0) -> DemandeVoyage:
    adultes = draw(st.integers(1, 4))
    enfants = draw(st.integers(0, 3))
    avec_vol = draw(st.booleans())
    champs = {
        "destination": "Djerba", "date_debut": DATE_DEBUT,
        "duree_jours": draw(st.integers(2, 6) if avec_vol else st.integers(1, 6)),
        "budget_montant": float(draw(st.integers(int(budget_min), int(budget_max)))), "budget_devise": "TND",
        "nb_adultes": adultes, "nb_enfants": enfants, "nb_voyageurs": adultes + enfants,
        "preferences": draw(st.lists(st.sampled_from(THEMES), max_size=3, unique=True)),
        "contraintes": Contraintes(niveau_marche_max=draw(st.sampled_from([None, 1, 2, 3]))),
    }
    if avec_vol:
        voiture = draw(st.sampled_from(["oui", "non", "indifferent"]))
        transfert = draw(st.sampled_from(["oui", "indifferent"]))
        champs |= {"ville_depart": "Tunis", "budget_inclut_transport": draw(st.booleans()),
                   "besoins_transport": BesoinsTransport(vol="oui", voiture=voiture, transfert=transfert)}
    return DemandeVoyage(**champs)


# Vol retour décalé par rapport au dernier jour du séjour (option à ± 1 jour) : les vols ne tombent pas toujours
# le dernier jour. − 1 seulement pour 3 jours ou plus (sinon le retour précéderait l'aller).
decalages = st.sampled_from([0, 1, -1])


def _decalage(demande: DemandeVoyage, decalage: int) -> int:
    return 0 if decalage < 0 and (demande.duree_jours or 0) < 3 else decalage


hebergements = st.lists(st.sampled_from(SEJOURS_DJERBA), max_size=3, unique_by=lambda h: h["source_id"])


def _construire(fabrique, demande, sejours, avec_hebergement=True, decalage=0):
    source = source_complete(demande, _decalage(demande, decalage))
    return asyncio.run(construire(demande, fabrique(), source, SourceHebergementSimulee(sejours),
                                  OptionsConstruction(avec_hebergement=avec_hebergement)))


@REGLAGES
@given(demande=demandes(), sejours=hebergements, decalage=decalages)
def test_proprietes_construction(fabrique_planificateur, demande, sejours, decalage):
    resultat = _construire(fabrique_planificateur, demande, sejours, decalage=decalage)
    verifier_tout(resultat.itineraire, demande, resultat.contexte)


@REGLAGES
@given(demande=demandes(budget_min=100), sejours=hebergements, marge=st.integers(0, 300), decalage=decalages)
def test_budget_faisable_respecte(fabrique_planificateur, demande, sejours, marge, decalage):
    """Budget = coût du même voyage sans aucune activité payante (ce que la relaxation peut atteindre) +
    une marge : la chaîne complète doit alors respecter le budget strictement."""
    illimite = demande.model_copy(update={"budget_illimite": True})
    reference = _construire(fabrique_planificateur, illimite, sejours, decalage=decalage)
    it, ctx = reference.itineraire, reference.contexte
    gratuites = [{"prix": 0.0} for e in etapes(it) if e.type == "activite" and e.cout_estime_dt <= 0]
    choix = choix_depuis_itineraire(it, ctx, illimite)
    minimal, _ = calculer_budget(demande, replace(choix, activites=gratuites))
    # Les distances changent quand des activités sont retirées : 30 DT couvrent le carburant ou le taxi.
    budget = round(minimal.montant_soumis_au_budget + 30 + marge, 2)
    faisable = demande.model_copy(update={"budget_montant": budget})
    resultat = _construire(fabrique_planificateur, faisable, sejours, decalage=decalage)
    verifier_budget_strict(resultat.itineraire, faisable)
    verifier_tout(resultat.itineraire, faisable, resultat.contexte)


@REGLAGES
@given(demande=demandes(), exclus=st.lists(st.sampled_from(IDS_ACTIVITES), max_size=5, unique=True),
       aller=st.sampled_from([None, 0, 1, 2]), retour=st.sampled_from([None, 0, 1, 2]), decalage=decalages)
def test_proprietes_planificateur_seul(fabrique_planificateur, demande, exclus, aller, retour, decalage):
    # Comme `construire` : seulement les types de transport demandés (« oui »).
    types = types_transport(demande)
    options = {c: o for c, o in options_transport_duree(demande, _decalage(demande, decalage)).items()
               if type_de_cle(c) in types}
    imposes = {}
    for cle, rang in (("vol_aller", aller), ("vol_retour", retour)):
        if rang is not None and options.get(cle):
            imposes[cle] = id_offre(options[cle][min(rang, len(options[cle]) - 1)]["offre"])
    contexte = ContextePlanification(candidats_activites=candidats(demande), options_transport=options,
                                     choix_imposes=imposes, exclus=exclus)
    itineraire = asyncio.run(fabrique_planificateur().planifier(demande, contexte))
    verifier_chevauchements(itineraire)
    verifier_unicite(itineraire, contexte)
    verifier_distances(itineraire, contexte)
    verifier_fenetre(itineraire)
    verifier_vols(itineraire)
    for cle, identifiant in imposes.items():
        assert id_offre(itineraire.transport.get(cle)) == identifiant, f"{cle} imposé non respecté"
    maximum = demande.contraintes.niveau_marche_max
    if maximum is not None:
        for e in etapes(itineraire):
            if e.type == "activite":
                niveau = contexte.candidat(e.source_id)["attributs"]["niveau_marche"]
                assert niveau <= maximum, f"activité {e.source_id} de niveau {niveau} > {maximum}"
    jours = [j.date for j in itineraire.jours]
    assert jours == [jours[0] + timedelta(days=i) for i in range(len(jours))], "jours non consécutifs"


def test_verificateurs_detectent_les_violations():
    """Les vérificateurs ne sont pas complaisants : une violation fabriquée est bien signalée."""
    pauvre = DemandeVoyage(destination="Djerba", date_debut=DATE_DEBUT, duree_jours=2, budget_montant=50,
                           budget_devise="TND", nb_adultes=2, nb_voyageurs=2)
    sans_avert = asyncio.run(construire(pauvre, PLANIFICATEURS[0][1](), source_complete(pauvre))).itineraire
    sans_avert = sans_avert.model_copy(update={"avertissements": []})
    with pytest.raises(AssertionError, match="sans avertissement"):
        verifier_budget(sans_avert, pauvre)

    demande = pauvre.model_copy(update={"budget_illimite": True})
    resultat = asyncio.run(construire(demande, PLANIFICATEURS[0][1](), source_complete(demande)))
    it = resultat.itineraire
    activites = [e for e in etapes(it) if e.type == "activite"]
    assert len(activites) >= 2
    double = it.model_copy(deep=True)
    double.jours[0].creneaux[0].etapes.append(activites[0].model_copy())
    with pytest.raises(AssertionError, match="plusieurs fois"):
        verifier_unicite(double)
    long = it.model_copy(deep=True)
    long.jours[0].creneaux[0].etapes[0].duree_min = 900
    with pytest.raises(AssertionError, match="chevauche"):
        verifier_chevauchements(long)
    loin = it.model_copy(deep=True)
    cible = next(e for e in etapes(loin) if e.type == "activite" and e.distance_depuis_precedent_km)
    cible.distance_depuis_precedent_km = 0.0
    with pytest.raises(AssertionError, match="vol d'oiseau"):
        verifier_distances(loin, resultat.contexte)
    avion = it.model_copy(update={"transport": {"vol_aller": {"arrivee_le": f"{DATE_DEBUT}T20:00:00+01:00"}}})
    with pytest.raises(AssertionError, match="atterrissage"):
        verifier_fenetre(avion)

    # Vols : un vol retour recalé la veille de son offre (défaut constaté le 01/12/2026), puis une étape
    # placée après le décollage.
    avec_vols = demande_avion_voiture()
    vols = asyncio.run(construire(avec_vols, PLANIFICATEURS[0][1](), source_complete(avec_vols))).itineraire
    recale = vols.model_copy(deep=True)
    retour_id = recale.transport["vol_retour"]["segments"][0]["id"]
    jour_vol = next(j for j in recale.jours if any(e.source_id == retour_id for c in j.creneaux for e in c.etapes))
    jour_vol.date = jour_vol.date - timedelta(days=1)
    with pytest.raises(AssertionError, match="placé le"):
        verifier_vols(recale)
    apres = vols.model_copy(deep=True)
    repas = next(e for e in etapes(apres) if e.type == "repas").model_copy(update={"heure_debut": time(23, 30)})
    apres.jours[-1].creneaux[-1].etapes.append(repas)
    with pytest.raises(AssertionError, match="après le vol retour"):
        verifier_vols(apres)


def test_voiture_et_transfert_demandes_sans_chevauchement(fabrique_planificateur):
    """Contre-exemple trouvé par hypothesis le 01/12/2026 (voiture « oui » et transfert « oui » : transfert et
    prise de voiture à la même heure), corrigé dans `PlanificateurSimule` : les deux s'enchaînent."""
    demande = demande_avion_voiture(besoins_transport=BesoinsTransport(vol="oui", voiture="oui", transfert="oui"))
    resultat = asyncio.run(construire(demande, fabrique_planificateur(), source_complete(demande)))
    types = {e.type for e in etapes(resultat.itineraire)}
    assert {"transfert", "location_voiture"} <= types
    verifier_tout(resultat.itineraire, demande, resultat.contexte)
