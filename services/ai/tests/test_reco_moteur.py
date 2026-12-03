"""Module 3 : moteur de recommandation (recherche, review et transport simulés) et routes."""

from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.clients.review import ReviewIndisponible
from app.database import get_db
from app.main import app
from app.models import MeteoCache
from app.nlu.schemas import DemandeVoyage
from app.recommandation.budget import calculer_budget
from app.recommandation.moteur import AVERT_REVIEW, Contexte, Recommandeur, classer
from app.recommandation.parametres import parametres_par_defaut
from app.recommandation.requete import requete_activites, requete_hebergements, traduire_activite
from app.transport.criteres import ResultatRechercheTransport

P = parametres_par_defaut()
DJERBA = (33.8076, 10.8451)


def doc(source, ident, titre, rang, prix, lat=DJERBA[0], lon=DJERBA[1], **attributs):
    return {"rang": rang, "source": source, "source_id": ident, "type": attributs.pop("type", None), "titre": titre,
            "ville": "Djerba", "latitude": lat, "longitude": lon, "prix": prix,
            "lien": f"/activities/{ident}" if source == "activite" else "/stays",
            "scores": {"bm25": 1.0, "rang_bm25": rang, "cosinus": 0.8, "rang_vecteur": rang, "rrf": 2 / (60 + rang)},
            "attributs": attributs}


ACTIVITES = [
    doc("activite", 1, "Randonnée difficile", 1, 30, themes=["nature", "aventure"], public=["groupe"], niveau_marche=3,
        interieur=False, moment_ideal="matin", categorie="Aventure"),
    doc("activite", 2, "Musée de Guellala", 2, 20, themes=["culture", "histoire"], public=["famille", "enfants"],
        niveau_marche=1, interieur=True, moment_ideal="indifferent", categorie="Culture"),
    doc("activite", 3, "Plage de la Seguia", 3, 15, themes=["plage", "nautique"], public=["famille"], niveau_marche=1,
        interieur=False, moment_ideal="indifferent", categorie="Mer"),
    doc("activite", 4, "Croisière de luxe", 4, 400, themes=["plage", "detente"], public=["couple"], niveau_marche=1,
        interieur=False, moment_ideal="soir", categorie="Mer"),
]
HEBERGEMENTS = [
    doc("hebergement", 51, "Studio 2 personnes", 1, 95, type="appartement", capacite=2, equipements=["wifi"]),
    doc("hebergement", 52, "Hôtel familial", 2, 320, type="hotel", capacite=4, etoiles=4,
        equipements=["piscine", "club enfants", "chambres familiales"]),
    doc("hebergement", 53, "Hôtel adultes", 3, 520, type="hotel", capacite=4, etoiles=5,
        equipements=["spa", "adultes uniquement"]),
]


def famille(**champs) -> DemandeVoyage:
    base = dict(destination="Djerba", duree_jours=3, nb_nuits=3, budget_montant=1500, budget_devise="TND",
                nb_adultes=2, nb_enfants=2, type_voyage="famille", preferences=["culture", "plage"])
    return DemandeVoyage(**(base | champs))


def contexte(demande, notes=None, meteo=None):
    return Contexte(demande, ACTIVITES, HEBERGEMENTS, calculer_budget(demande, P.budget), meteo, notes or {})


# --- Classement pur ---------------------------------------------------------------------------------

def test_classer_filtres_durs_hebergements_et_ordre_activites():
    r = classer(contexte(famille()), P)
    assert [h["source_id"] for h in r["hebergements"]] == [52]
    assert r["exclus"] == {"capacite": 1, "adultes_uniquement": 1, "mobilite_reduite": 0}
    ordre = [a["source_id"] for a in r["activites"]]
    assert ordre.index(2) < ordre.index(1) and ordre.index(3) < ordre.index(4)
    top = r["activites"][0]
    assert set(top["composantes"]) == set(P.poids_activites) and top["lien"].startswith("/activities/")
    assert top["composantes"]["note"]["valeur"] is None  # aucun avis : critère inactif
    assert top["composantes"]["distance"]["faits"]["reference"] == "hebergement:Hôtel familial"


def test_marche_penalisee_mais_pas_exclue_sauf_mobilite_reduite():
    d = famille(contraintes={"niveau_marche_max": 1})
    r = classer(contexte(d), P)
    rando = next(a for a in r["activites"] if a["source_id"] == 1)
    assert rando["composantes"]["marche"]["valeur"] == P.criteres.marche_penalite
    assert any("Attention" in p for p in rando["raisons"]["fr"])
    reduite = classer(contexte(famille(contraintes={"niveau_marche_max": 1, "mobilite_reduite": True})), P)
    assert 1 not in [a["source_id"] for a in reduite["activites"]] and reduite["exclus"]["mobilite_reduite"] == 1


def test_notes_actives_seulement_s_il_existe_des_avis():
    r = classer(contexte(famille(), notes={3: {"moyenne": 4.8, "nb_avis": 40}}), P)
    plage = next(a for a in r["activites"] if a["source_id"] == 3)
    assert plage["composantes"]["note"]["valeur"] > 0.9
    # Poids 0,04 : la note n'entre pas forcément dans les 2-3 raisons, mais ses faits sont exposés.
    # Moyenne globale = 4,8 (seule activité notée) : le lissage la laisse à 4,8.
    assert plage["composantes"]["note"]["faits"] == {"moyenne": 4.8, "nb_avis": 40, "note_lissee": 4.8}


def test_capacite_insuffisante_pour_tous_avertit():
    r = classer(contexte(famille(nb_adultes=6, nb_enfants=2)), P)
    assert r["hebergements"] == [] and any("8 personnes" in a for a in r["avertissements"])


def test_ablation_sans_mmr_et_sans_critere():
    d = famille()
    assert len(classer(contexte(d), P, avec_mmr=False)["activites"]) == 4
    sans_prix = classer(contexte(d), P.sans("prix"))
    assert all(a["composantes"]["prix"]["poids"] == 0 for a in sans_prix["activites"])


# --- Requêtes en français -----------------------------------------------------------------------------

def test_requetes_en_francais_depuis_la_demande_normalisee():
    d = DemandeVoyage(destination="Djerba", langue="darija", activites_souhaitees=["ghats", "quad"],
                      preferences=["plage"], type_voyage="couple")
    assert requete_activites(d) == "plongée, quad dans les dunes, plage, en couple"
    assert traduire_activite("ركوب الجمال") == "balade en dromadaire"
    assert traduire_activite("parapente") == "parapente"
    assert "club enfants" in requete_hebergements(famille())


# --- Recommandeur (sources externes simulées) -----------------------------------------------------

class FausseRecherche:
    def __init__(self):
        self.requetes = []

    def rechercher(self, db, requete, filtres, k=10, mode="hybride", langue="fr", scores_complets=True):
        self.requetes.append((requete, list(filtres.sources), list(filtres.villes)))
        resultats = ACTIVITES if filtres.sources == ["activite"] else HEBERGEMENTS
        return {"resultats": resultats, "mode_effectif": "hybride", "avertissements": []}


class FauxReview:
    def __init__(self, erreur=False):
        self.erreur, self.appels = erreur, []

    async def notes(self, ids):
        self.appels.append(ids)
        if self.erreur:
            raise ReviewIndisponible("panne")
        return {}


class FauxTransport:
    async def executer(self, recherches, taille=5):
        sortie = []
        for r in recherches:
            offres = [{"id": 1, "escales": 0, "depart_le": "2026-12-10T09:00:00+01:00",
                       "arrivee_le": "2026-12-10T10:00:00+01:00", "duree_totale_min": 60, "prix_par_passager": 190.0,
                       "prix_total": 760.0}] if r.type == "vol" else []
            sortie.append(ResultatRechercheTransport(cle=r.cle, type=r.type, criteres={}, statut="ok" if offres else "vide",
                                                     offres=offres, avertissement=None if offres else "aucune offre"))
        return sortie


@pytest.mark.anyio
async def test_recommandeur_sources_separees_un_seul_appel_review_et_transport(db):
    recherche, review = FausseRecherche(), FauxReview()
    reco = Recommandeur(recherche, P, FauxTransport(), review)
    d = famille(ville_depart="Tunis", date_debut=date(2026, 12, 10), besoins_transport={"vol": "oui"},
                budget_inclut_transport=True)
    r = await reco.recommander(db, d, {"Djerba": "DJE", "Tunis": "TUN"}, aujourd_hui=date(2026, 11, 30))
    assert [s for _, s, _ in recherche.requetes] == [["activite"], ["hebergement"]]
    assert all(v == ["Djerba"] for _, _, v in recherche.requetes)
    assert len(review.appels) == 1 and sorted(review.appels[0]) == [1, 2, 3, 4]
    assert [t["cle"] for t in r["transport"]] == ["vol_aller", "vol_retour"]
    # 2 vols Top 1 à 760 DT = 1 520 DT > 1 500 DT : plus rien pour le séjour, avec un avertissement.
    assert r["budget"]["transport_dt"] == 1520 and r["budget"]["restant_dt"] == 0
    assert r["budget"]["transport_deduit"] is True and any("dépasse le budget" in a for a in r["avertissements"])
    assert len(r["activites"]) == 4 and r["latence_ms"] >= 0


@pytest.mark.anyio
async def test_recommandeur_review_en_panne_degrade_proprement(db):
    reco = Recommandeur(FausseRecherche(), P, None, FauxReview(erreur=True))
    r = await reco.recommander(db, famille(), {}, avec_transport=True)
    assert AVERT_REVIEW in r["avertissements"] and r["transport"] == []
    assert r["activites"][0]["composantes"]["note"]["valeur"] is None


@pytest.mark.anyio
async def test_recommandeur_meteo_lue_dans_le_cache(db):
    # Date fictive passée (et `aujourd_hui` injecté en conséquence) : le vrai `meteo_cache` ne contient que des
    # prévisions autour de la date réelle, donc ces lignes ne heurtent jamais la contrainte (ville, date) même
    # quand le service ai a déjà mis Djerba en cache aujourd'hui. Aucune donnée réelle n'est lue ni effacée.
    debut = date(2001, 6, 1)
    for i in range(3):
        db.add(MeteoCache(ville="Djerba", date=debut + timedelta(days=i), temp_min=12, temp_max=22,
                          precipitations=5.0 if i == 0 else 0.0, code_meteo=61 if i == 0 else 1,
                          maj_le=datetime.now(UTC)))
    db.flush()
    reco = Recommandeur(FausseRecherche(), P)
    r = await reco.recommander(db, famille(date_debut=debut), {}, aujourd_hui=debut - timedelta(days=2))
    assert r["meteo"]["jours_pluie"] == 1 and r["meteo"]["nb_jours"] == 3
    musee = next(a for a in r["activites"] if a["source_id"] == 2)
    assert musee["composantes"]["meteo"]["valeur"] == pytest.approx(0.6 + 0.4 / 3, abs=1e-3)


@pytest.mark.anyio
async def test_recommandeur_meteo_absente_ou_trop_lointaine(db):
    reco = Recommandeur(FausseRecherche(), P)
    loin = await reco.recommander(db, famille(date_debut=date(2027, 3, 1)), {}, aujourd_hui=date(2026, 11, 30))
    assert loin["meteo"] is None and any("16 jours" in a for a in loin["avertissements"])


# --- Routes -----------------------------------------------------------------------------------------

@pytest.fixture
def client(db):
    app.dependency_overrides[get_db] = lambda: db
    app.state.recommandation = Recommandeur(FausseRecherche(), P, None, FauxReview())
    yield TestClient(app)
    app.dependency_overrides.pop(get_db, None)
    del app.state.recommandation


def test_route_recommander(client):
    r = client.post("/api/ai/recommander", json={"demande": famille().model_dump(mode="json"), "transport": False})
    assert r.status_code == 200
    corps = r.json()
    assert len(corps["activites"]) == 4 and len(corps["hebergements"]) == 1
    assert set(corps["activites"][0]["raisons"]) == {"fr", "en", "ar"}
    assert corps["parametres_version"] == P.version


@pytest.mark.parametrize("corps", [{}, {"demande": {"destination": "Paris"}}, {"demande": {}, "k_activites": 0},
                                   {"demande": {}, "inconnu": 1}])
def test_route_recommander_422(client, corps):
    assert client.post("/api/ai/recommander", json=corps).status_code == 422


def test_route_reformuler_sans_llm_rend_les_phrases_d_origine(client):
    app.state.llm = None
    try:
        r = client.post("/api/ai/recommander/reformuler", json={"langue": "fr", "phrases": ["À 2 km du centre."]})
    finally:
        del app.state.llm
    assert r.status_code == 200 and r.json()["repli"] is True and r.json()["phrases"] == ["À 2 km du centre."]


class RechercheParVille(FausseRecherche):
    """Aucune offre rattachée à la ville filtrée ; des offres dans le rayon (Sidi Bou Saïd → Tunis)."""

    def rechercher(self, db, requete, filtres, k=10, mode="hybride", langue="fr", scores_complets=True):
        self.requetes.append((requete, list(filtres.sources), list(filtres.villes), filtres.rayon_km))
        if filtres.villes:
            return {"resultats": [], "mode_effectif": "hybride", "avertissements": []}
        return {"resultats": ACTIVITES if filtres.sources == ["activite"] else HEBERGEMENTS,
                "mode_effectif": "hybride", "avertissements": []}


@pytest.mark.anyio
async def test_repli_sur_un_rayon_quand_la_ville_n_a_aucune_offre(db):
    recherche = RechercheParVille()
    d = DemandeVoyage(destination="Sidi Bou Saïd", duree_jours=2, type_voyage="couple", preferences=["culture"])
    r = await Recommandeur(recherche, P).recommander(db, d, {}, avec_transport=False)
    assert [q[3] for q in recherche.requetes] == [None, 30.0, None, 30.0]
    assert r["activites"] and any("élargie à 30 km" in a for a in r["avertissements"])
