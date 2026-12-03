"""Cas de référence de l'étape 7 (lot O3) et tests de l'endpoint `POST /api/ai/itineraire`.

Critère de « fini » du guide : Djerba / 3 jours / 300 DT / famille (sans transport) et Tunis → Djerba en
avion / 4 jours / 1200 DT / couple avec voiture : itinéraires valides en < 3 s, total ≤ budget, aucune
activité avant l'arrivée ni après le départ.

Décisions validées (01/12/2026) :
- les deux cas du guide sont joués SANS hébergement (`avec_hebergement=False`), critère appliqué tel quel ;
- Djerba 300 DT est infaisable avec le forfait repas d'O1 (6 repas × 4 personnes × 25 DT = 600 DT) : le test
  exige une solution assouplie avec un avertissement chiffré, jamais une erreur ;
- un cas en plus avec le Studio du Souk (95 DT la nuit) : solution assouplie qui respecte 1 200 DT.

Sources simulées (aucun réseau) : candidats et transport de `agent_donnees`, hébergements du seed de Djerba.
"""

import asyncio
import time

import pytest
from agent_donnees import SourceDemo, candidats, demande_avion_voiture, demande_famille
from app.agent.simulation import AVERTISSEMENT_SIMULATION
from app.config import settings
from app.itineraire.budget import calculer_budget
from app.itineraire.construction import (
    AVERT_HEBERGEMENT_AUCUN,
    AVERT_HEBERGEMENT_INDISPONIBLE,
    AVERT_HEBERGEMENT_MOINS_CHER,
    AVERT_TRANSPORT_INDISPONIBLE,
    PREFIXE_INSUFFISANT,
    OptionsConstruction,
    choix_depuis_itineraire,
    construire,
    etapes,
    reserve_activites,
)
from app.itineraire.modeles import Itineraire
from app.main import app
from fastapi.testclient import TestClient
from itineraire_donnees import (
    PLANIFICATEURS,
    SourceHebergementSimulee,
    sejour,
    source_complete,
)
from itineraire_proprietes import verifier_budget_strict, verifier_tout
from voyara_common.limiter import limiter
from voyara_common.security import create_refresh_token

SANS_HEBERGEMENT = OptionsConstruction(avec_hebergement=False)
DELAI_MAX_S = 3.0


@pytest.fixture(params=PLANIFICATEURS, ids=[nom for nom, _ in PLANIFICATEURS])
def fabrique_planificateur(request):
    return request.param[1]


def _construire(fabrique, demande, sejours=None, options=SANS_HEBERGEMENT):
    debut = time.perf_counter()
    resultat = asyncio.run(construire(demande, fabrique(), source_complete(demande),
                                      SourceHebergementSimulee(sejours), options))
    return resultat, time.perf_counter() - debut


def _respecte_budget(fabrique) -> bool:
    """Vrai pour un planificateur qui tient le budget lui-même (solveur O2), faux pour la simulation,
    dont construction.py retire les activités payantes après coup."""
    return bool(getattr(fabrique(), "respecte_budget", False))


def _activites(itineraire: Itineraire) -> list:
    return [e for e in etapes(itineraire) if e.type == "activite"]


# --------------------------------------------------------------------------- cas de référence du guide


def test_reference_djerba_famille_300_dt(fabrique_planificateur):
    demande = demande_famille()
    resultat, duree = _construire(fabrique_planificateur, demande)
    it = resultat.itineraire

    assert duree < DELAI_MAX_S
    verifier_tout(it, demande, resultat.contexte)
    assert [j.date.isoformat() for j in it.jours] == ["2026-12-10", "2026-12-11", "2026-12-12"]
    assert it.transport == {} and it.budget.transport == 0 and not it.budget.transport_inclus
    # Infaisable avec le forfait repas d'O1 : solution assouplie, avertissement chiffré, jamais d'erreur.
    assert it.budget.restaurants == 600.0
    assert any(a.startswith(PREFIXE_INSUFFISANT) and "300,00 DT" in a for a in it.avertissements)
    assert all(e.cout_estime_dt == 0 for e in _activites(it)), "activités payantes encore présentes"
    assert _activites(it), "les activités gratuites doivent rester au programme"
    if _respecte_budget(fabrique_planificateur):
        # Le solveur (lot O2) ne place d'emblée que les activités gratuites : rien à retirer après coup.
        assert not resultat.leviers
    else:
        assert resultat.assoupli and resultat.leviers == ["moins_activites_payantes"]
        assert any(a.startswith("Budget de 300,00 DT dépassé") for a in it.avertissements)


def test_reference_tunis_djerba_avion_voiture_1200_dt(fabrique_planificateur):
    demande = demande_avion_voiture()
    resultat, duree = _construire(fabrique_planificateur, demande)
    it = resultat.itineraire

    assert duree < DELAI_MAX_S
    verifier_budget_strict(it, demande)
    verifier_tout(it, demande, resultat.contexte)
    assert not resultat.assoupli and resultat.leviers == []
    assert {"vol_aller", "vol_retour", "voiture"} <= set(it.transport)
    assert it.budget.transport_inclus and it.budget.vols > 0 and it.budget.location_voiture > 0
    types = {e.type for e in etapes(it)}
    assert {"vol", "location_voiture", "activite", "repas"} <= types
    assert resultat.sources == {"activites": "ok", "transport": "ok", "hebergement": "non_demande"}


def test_reference_chiffres_simulation():
    """Chiffres cités dans le rapport (planificateur simulé) : 1 077,71 DT sans hébergement."""
    resultat, _ = _construire(PLANIFICATEURS[0][1], demande_avion_voiture())
    b = resultat.itineraire.budget
    assert (b.vols, b.location_voiture, b.restaurants, b.activites, b.total) == (300.0, 327.71, 250.0, 200.0, 1077.71)
    assert AVERTISSEMENT_SIMULATION in resultat.itineraire.avertissements


def test_tunis_djerba_avec_studio_du_souk_assoupli_et_respecte(fabrique_planificateur):
    demande = demande_avion_voiture()
    resultat, duree = _construire(fabrique_planificateur, demande, [sejour("Studio du Souk")], OptionsConstruction())
    it = resultat.itineraire

    assert duree < DELAI_MAX_S
    assert it.budget.hebergement == 285.0  # 95 DT × 3 nuits, capacité 2 pour un couple
    verifier_budget_strict(it, demande)
    verifier_tout(it, demande, resultat.contexte)
    assert not any(a.startswith(PREFIXE_INSUFFISANT) for a in it.avertissements)
    if _respecte_budget(fabrique_planificateur):
        # Le solveur (lot O2) tient le budget en planifiant : aucune activité à retirer après coup.
        assert not resultat.assoupli and resultat.leviers == []
        assert _activites(it)
    else:
        assert resultat.assoupli and resultat.leviers == ["moins_activites_payantes"]
        retraits = [a for a in it.avertissements if a.startswith("Budget de 1 200,00 DT dépassé") and "retirée" in a]
        assert retraits, it.avertissements


# --------------------------------------------------------------------------- choix de l'hébergement


def test_hebergement_le_mieux_classe_qui_laisse_une_activite_par_jour():
    """Règle d'équipe : le mieux classé compatible qui laisse dans le budget au moins une activité par jour.

    Tunis → Djerba, 1 400 DT, 4 jours. Sans activité payante : vols 300 + voiture 327,71 + repas 250 = 877,71.
    Réserve : 4 jours × prix médian des candidates (20 DT) × 2 personnes = 160 DT.
    - Dar Fresques d'Erriadh (1er, 450) : 877,71 + 450 + 160 = 1 487,71 > 1 400 → écarté
      (l'ancienne règle « budget atteignable » le retenait : 1 327,71 ≤ 1 400) ;
    - Studio du Souk (2e, 285) : 877,71 + 285 + 160 = 1 322,71 ≤ 1 400 → retenu."""
    demande = demande_avion_voiture(budget_montant=1400)
    sejours = [sejour("Dar Fresques d'Erriadh"), sejour("Studio du Souk"), sejour("Hôtel Lagune d'Aghir")]
    resultat, _ = _construire(PLANIFICATEURS[0][1], demande, sejours, OptionsConstruction())
    it = resultat.itineraire
    assert reserve_activites(it, resultat.contexte, 2, 0) == 160.0
    assert resultat.contexte.hebergement["titre"] == "Studio du Souk"
    assert it.budget.hebergement == 285.0
    assert AVERT_HEBERGEMENT_MOINS_CHER not in it.avertissements
    jours_avec_activite = sum(any(e.type == "activite" for c in j.creneaux for e in c.etapes) for j in it.jours)
    assert jours_avec_activite == len(it.jours)
    verifier_budget_strict(it, demande)


def test_hebergement_classement_respecte_si_budget_large():
    # 2 200 DT : Dar Fresques (1er) laisse largement une activité par jour → retenu malgré un Studio moins cher.
    demande = demande_avion_voiture(budget_montant=2200)
    sejours = [sejour("Dar Fresques d'Erriadh"), sejour("Studio du Souk")]
    resultat, _ = _construire(PLANIFICATEURS[0][1], demande, sejours, OptionsConstruction())
    assert resultat.contexte.hebergement["titre"] == "Dar Fresques d'Erriadh"


def test_hebergement_aucun_atteignable_le_moins_cher_et_avertissement():
    sejours = [sejour("Houch Yasmina"), sejour("Hôtel Lagune d'Aghir"), sejour("Dar Fresques d'Erriadh")]
    resultat, _ = _construire(PLANIFICATEURS[0][1], demande_avion_voiture(), sejours, OptionsConstruction())
    it = resultat.itineraire
    assert resultat.contexte.hebergement["titre"] == "Dar Fresques d'Erriadh"  # 150 DT, le moins cher
    assert AVERT_HEBERGEMENT_MOINS_CHER in it.avertissements
    assert any(a.startswith(PREFIXE_INSUFFISANT) and "120,00 DT" in a for a in it.avertissements)


def test_hebergement_sans_plafond_le_mieux_classe():
    demande = demande_avion_voiture(budget_illimite=True)
    sejours = [sejour("Hôtel Lagune d'Aghir"), sejour("Studio du Souk")]
    resultat, _ = _construire(PLANIFICATEURS[0][1], demande, sejours, OptionsConstruction())
    assert resultat.contexte.hebergement["titre"] == "Hôtel Lagune d'Aghir"


def test_hebergement_capacite_trop_petite_ignore():
    resultat, _ = _construire(PLANIFICATEURS[0][1], demande_famille(), [sejour("Studio du Souk")], OptionsConstruction())
    assert resultat.contexte.hebergement is None and resultat.itineraire.budget.hebergement == 0
    assert AVERT_HEBERGEMENT_AUCUN in resultat.itineraire.avertissements
    assert resultat.sources["hebergement"] == "aucun_resultat"


def test_choix_depuis_itineraire_redonne_le_budget_de_la_simulation():
    """L'adaptateur Itineraire → ChoixVoyage (utilisé par la relaxation) est fidèle au budget du planificateur."""
    for demande, sejours in ((demande_famille(), []), (demande_avion_voiture(), [sejour("Dar El Menzel")])):
        demande = demande.model_copy(update={"budget_illimite": True})
        resultat, _ = _construire(PLANIFICATEURS[0][1], demande, sejours, OptionsConstruction())
        choix = choix_depuis_itineraire(resultat.itineraire, resultat.contexte, demande)
        recalcule, _ = calculer_budget(demande, choix)
        assert recalcule == resultat.itineraire.budget


# --------------------------------------------------------------------------- endpoint


class SourceEnPanne(SourceDemo):
    def __init__(self, activites_ko=False, transport_ko=False, **kw):
        super().__init__(**kw)
        self.activites_ko, self.transport_ko = activites_ko, transport_ko

    async def activites(self, demande, k):
        if self.activites_ko:
            raise ConnectionError("catalog injoignable")
        return await super().activites(demande, k)

    async def transport(self, demande, types):
        if self.transport_ko:
            raise TimeoutError("transport trop lent")
        return await super().transport(demande, types)


class PlanificateurEnPanne:
    nom = "SolveurEnPanne"

    async def planifier(self, demande, contexte):
        raise RuntimeError("modèle CP-SAT invalide")


class PlanificateurLent:
    nom = "SolveurLent"

    async def planifier(self, demande, contexte):
        await asyncio.sleep(1)


URL = f"{settings.API_AI_PREFIX}/itineraire"
client = TestClient(app)


@pytest.fixture
def etat():
    """Sources et planificateur simulés dans `app.state` (sans lancer le lifespan : aucun modèle, aucun réseau)."""
    limiter.reset()
    demande = demande_avion_voiture()
    sauvegarde = {k: getattr(app.state, k, None) for k in ("source_candidats", "source_hebergement", "planificateur")}
    app.state.source_candidats = SourceEnPanne(activites=candidats(demande), transport=source_complete(demande)._transport)
    app.state.source_hebergement = SourceHebergementSimulee([sejour("Studio du Souk")])
    app.state.planificateur = PLANIFICATEURS[0][1]()
    yield app.state
    for cle, valeur in sauvegarde.items():
        setattr(app.state, cle, valeur)
    limiter.reset()


def _corps(**options):
    return {"demande": demande_avion_voiture().model_dump(mode="json"), **options}


def test_endpoint_itineraire_nominal(etat):
    debut = time.perf_counter()
    r = client.post(URL, json=_corps(avec_hebergement=False))
    assert time.perf_counter() - debut < DELAI_MAX_S
    assert r.status_code == 200, r.text
    corps = r.json()
    it = Itineraire.model_validate(corps["itineraire"])
    assert corps["planificateur"] == "PlanificateurSimule" and corps["temps_calcul_ms"] >= 0
    assert corps["assoupli"] is False and corps["leviers"] == []
    assert corps["sources"] == {"activites": "ok", "transport": "ok", "hebergement": "non_demande"}
    assert it.budget.total == 1077.71 and len(it.jours) == 4
    assert AVERTISSEMENT_SIMULATION in it.avertissements


def test_endpoint_avec_hebergement_assoupli(etat):
    r = client.post(URL, json=_corps())
    assert r.status_code == 200, r.text
    corps = r.json()
    assert corps["assoupli"] is True and corps["leviers"] == ["moins_activites_payantes"]
    assert corps["itineraire"]["budget"]["hebergement"] == 285.0
    assert corps["itineraire"]["budget"]["total"] <= 1200
    assert etat.source_hebergement.appels == [3]  # Top-3 demandé à la recommandation


def test_endpoint_activites_indisponibles_503(etat):
    etat.source_candidats.activites_ko = True
    r = client.post(URL, json=_corps())
    assert r.status_code == 503
    assert "activités indisponible" in r.json()["detail"]


def test_endpoint_sans_source_configuree_503(etat):
    etat.source_candidats = None
    assert client.post(URL, json=_corps()).status_code == 503


def test_endpoint_transport_indisponible_degrade(etat):
    etat.source_candidats.transport_ko = True
    r = client.post(URL, json=_corps(avec_hebergement=False))
    assert r.status_code == 200
    corps = r.json()
    assert corps["sources"]["transport"] == "indisponible"
    assert AVERT_TRANSPORT_INDISPONIBLE in corps["itineraire"]["avertissements"]
    assert corps["itineraire"]["transport"] == {}


def test_endpoint_hebergement_indisponible_degrade(etat):
    etat.source_hebergement = SourceHebergementSimulee(erreur=ConnectionError("index absent"))
    r = client.post(URL, json=_corps())
    assert r.status_code == 200
    corps = r.json()
    assert corps["sources"]["hebergement"] == "indisponible"
    assert AVERT_HEBERGEMENT_INDISPONIBLE in corps["itineraire"]["avertissements"]
    assert corps["itineraire"]["budget"]["hebergement"] == 0


def test_endpoint_planificateur_en_panne_repli_simulation(etat):
    etat.planificateur = PlanificateurEnPanne()
    r = client.post(URL, json=_corps(avec_hebergement=False))
    assert r.status_code == 200
    corps = r.json()
    assert corps["planificateur"] == "PlanificateurSimule"
    assert any("SolveurEnPanne indisponible (erreur)" in a for a in corps["itineraire"]["avertissements"])


def test_endpoint_planificateur_trop_lent_repli_simulation(etat, monkeypatch):
    monkeypatch.setattr(settings, "ITINERAIRE_DELAI_PLANIFICATION_S", 0.05)
    etat.planificateur = PlanificateurLent()
    r = client.post(URL, json=_corps(avec_hebergement=False))
    assert r.status_code == 200
    assert any("SolveurLent indisponible (délai dépassé)" in a for a in r.json()["itineraire"]["avertissements"])


def test_endpoint_budget_trop_faible_jamais_500(etat):
    corps = _corps()
    corps["demande"]["budget_montant"] = 50
    r = client.post(URL, json=corps)
    assert r.status_code == 200
    assert any(a.startswith(PREFIXE_INSUFFISANT) for a in r.json()["itineraire"]["avertissements"])


def test_endpoint_token_invalide_401(etat):
    for jeton in ("pas-un-jwt", create_refresh_token(42, 2)):
        r = client.post(URL, json=_corps(), headers={"Authorization": f"Bearer {jeton}"})
        assert r.status_code == 401


def test_endpoint_corps_invalide_422(etat):
    assert client.post(URL, json=_corps(k_activites=0)).status_code == 422
    assert client.post(URL, json={"demande": {"destination": "Paris"}}).status_code == 422


def test_endpoint_limite_d_appels_429(etat):
    codes = [client.post(URL, json=_corps(avec_hebergement=False)).status_code for _ in range(11)]
    assert codes[:10] == [200] * 10 and codes[10] == 429


# --------------------------------------------------------------------------- corrections après l'appel réel

MOTIF_VOLS = "catalog indisponible : vols non vérifiés"


class SourceTransportDetaille(SourceDemo):
    """Source dont le service transport a marqué les vols « indisponible » (catalog en erreur 500) ; la voiture
    est trouvée. Reproduit l'appel réel du 01/12/2026 (tzdata absent du .venv)."""

    async def transport_detaille(self, demande, types):
        options = {c: o for c, o in self._transport.items() if c == "voiture"}
        etats = [{"cle": "vol_aller", "type": "vol", "statut": "indisponible", "avertissement": MOTIF_VOLS},
                 {"cle": "vol_retour", "type": "vol", "statut": "indisponible", "avertissement": MOTIF_VOLS},
                 {"cle": "voiture", "type": "voiture", "statut": "ok", "avertissement": None}]
        return options, etats


def test_transport_indisponible_etat_et_vrai_motif():
    demande = demande_avion_voiture()
    source = SourceTransportDetaille(candidats(demande), source_complete(demande)._transport)
    resultat = asyncio.run(construire(demande, PLANIFICATEURS[0][1](), source, None, SANS_HEBERGEMENT))
    avert = resultat.itineraire.avertissements
    assert resultat.sources["transport"] == "indisponible"
    assert f"transport indisponible (vol_aller) : {MOTIF_VOLS}" in avert
    assert f"transport indisponible (vol_retour) : {MOTIF_VOLS}" in avert
    assert not any(a.startswith("aucune offre de vol") for a in avert), "motif réel remplacé par « aucune offre »"
    assert set(resultat.itineraire.transport) == {"voiture"}  # la voiture trouvée reste utilisée


def test_transport_vide_reste_aucun_resultat():
    class SourceVide(SourceDemo):
        async def transport_detaille(self, demande, types):
            return {}, [{"cle": "vol_aller", "type": "vol", "statut": "vide", "avertissement": None}]

    demande = demande_avion_voiture()
    resultat = asyncio.run(construire(demande, PLANIFICATEURS[0][1](), SourceVide(candidats(demande)), None,
                                      SANS_HEBERGEMENT))
    assert resultat.sources["transport"] == "aucun_resultat"
    assert "aucune offre de vol trouvée : non incluse dans l'itinéraire" in resultat.itineraire.avertissements


def test_source_reelle_transport_detaille_garde_les_statuts(monkeypatch):
    """`SourceCandidatsItineraire.transport_detaille` : statut et motif de l'étape 5 conservés, options classées."""
    from contextlib import contextmanager
    from types import SimpleNamespace

    import app.transport.routes as routes_transport
    from agent_donnees import PARAMETRES, VOITURES
    from app.itineraire.construction import SourceCandidatsItineraire
    from app.transport.criteres import ReponseTransport, ResultatRechercheTransport

    async def faux_executer(service, db, corps):
        return ReponseTransport(latence_ms=1, recherches=[
            ResultatRechercheTransport(cle="vol_aller", type="vol", criteres={}, statut="indisponible",
                                       avertissement=MOTIF_VOLS),
            ResultatRechercheTransport(cle="voiture", type="voiture", criteres={}, statut="ok", source="catalog",
                                       total=2, offres=VOITURES)])

    monkeypatch.setattr(routes_transport, "executer_transport", faux_executer)

    @contextmanager
    def fabrique():
        yield None

    recommandeur = SimpleNamespace(transport=object(), parametres=SimpleNamespace(transport=PARAMETRES.transport))
    source = SourceCandidatsItineraire(recommandeur, fabrique)
    options, etats = asyncio.run(source.transport_detaille(demande_avion_voiture(), ["vol", "voiture"]))
    assert list(options) == ["voiture"] and len(options["voiture"]) == 2
    assert etats == [{"cle": "vol_aller", "type": "vol", "statut": "indisponible", "avertissement": MOTIF_VOLS},
                     {"cle": "voiture", "type": "voiture", "statut": "ok", "avertissement": None}]
    # Sans service transport : chaque type demandé est signalé indisponible, sans exception.
    sans = SourceCandidatsItineraire(SimpleNamespace(transport=None), fabrique)
    _, etats = asyncio.run(sans.transport_detaille(demande_avion_voiture(), ["vol"]))
    assert etats[0]["statut"] == "indisponible"


def test_endpoint_nom_de_l_hebergement_et_des_offres(etat):
    r = client.post(URL, json=_corps())
    assert r.status_code == 200, r.text
    corps = r.json()
    studio = sejour("Studio du Souk")
    assert corps["hebergement"] == {"source_id": studio["source_id"], "titre": "Studio du Souk", "prix_nuit": 95.0,
                                    "capacite": 2, "lien": studio["lien"], "latitude": None, "longitude": None}
    offres = {o["cle"]: o for o in corps["offres_transport"]}
    assert set(offres) == set(corps["itineraire"]["transport"]) == {"vol_aller", "vol_retour", "voiture"}
    for cle in ("vol_aller", "vol_retour"):
        offre = corps["itineraire"]["transport"][cle]
        segment = offre["segments"][0]
        assert offres[cle]["type"] == "vol" and offres[cle]["nom"] == segment["compagnie"]
        assert offres[cle]["id"] == segment["id"] and offres[cle]["numero_vol"] == segment["numero_vol"]
        assert offres[cle]["prix_total"] == offre["prix_total"] and offres[cle]["depart_le"] == offre["depart_le"]
    voiture = corps["itineraire"]["transport"]["voiture"]
    assert offres["voiture"]["nom"] == voiture["agence"] and offres["voiture"]["id"] == voiture["id"]
    assert offres["voiture"]["categorie"] == voiture["categorie"]


def test_endpoint_sans_hebergement_ni_transport(etat):
    corps = _corps(avec_hebergement=False, avec_transport=False)
    r = client.post(URL, json=corps)
    assert r.status_code == 200
    assert r.json()["hebergement"] is None and r.json()["offres_transport"] == []
