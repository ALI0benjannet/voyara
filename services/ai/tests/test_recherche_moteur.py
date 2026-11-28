"""Moteur de recherche hybride sur la vraie base `voyara_ai` (transaction annulée), faux encodeur.

Les documents de test ont un type propre (`TYPE_TEST`) : le filtre `types` les isole des ~1 150
documents réels éventuellement indexés, ce qui exerce aussi le parcours HNSW filtré.
"""

from datetime import UTC, datetime

import numpy as np
import pytest

from app.models import DIMENSION_EMBEDDING, DocumentIndex
from app.recherche.moteur import AVERT_CHARGEMENT, MoteurRecherche
from app.recherche.schemas import Filtres
from app.recherche.texte import normaliser_fts

TYPE_TEST = "type_test_etape5"


def vecteur(*axes: int) -> list[float]:
    v = np.zeros(DIMENSION_EMBEDDING, dtype=np.float32)
    for a in axes:
        v[a] = 1.0
    return (v / np.linalg.norm(v)).tolist()


class FauxEncodeur:
    """Requête → vecteur choisi par le test ; aucun modèle chargé."""

    nom = "faux-encodeur"

    def __init__(self, vecteurs: dict[str, list[float]] | None = None, pret: bool = True):
        self.vecteurs = vecteurs or {}
        self.est_pret = pret
        self.prechauffages = 0
        self.passages_encodes: list[str] = []

    @property
    def etat(self) -> str:
        return "pret" if self.est_pret else "chargement"

    def prechauffer(self) -> str:
        self.prechauffages += 1
        return self.etat

    def encoder_requete(self, texte: str) -> np.ndarray:
        return np.asarray(self.vecteurs.get(texte, vecteur(0)), dtype=np.float32)

    def encoder_passages(self, textes):
        self.passages_encodes += list(textes)
        return np.asarray([vecteur(hash(t) % DIMENSION_EMBEDDING) for t in textes], dtype=np.float32)


def ajouter(db, source_id: int, texte: str, axe: int, ville="Djerba", lat=33.81, lon=10.88, prix=50.0,
            source="activite", titre=None, **autres):
    doc = DocumentIndex(source=source, source_id=source_id, type=TYPE_TEST, ville=ville, latitude=lat,
                        longitude=lon, prix=prix, titre=titre or f"Doc {source_id}", texte_indexe=texte,
                        texte_fts=normaliser_fts(texte), texte_embedding=texte, embedding=vecteur(axe),
                        modele_embedding="faux-encodeur", empreinte="x" * 64, attributs={},
                        maj_le=datetime.now(UTC), **autres)
    db.add(doc)
    db.flush()
    return doc


@pytest.fixture
def corpus(db):
    ajouter(db, 900001, "Plongée sous-marine aux récifs coralliens zzplongee", 1, prix=120.0, titre="Plongée",
            titre_en="Diving", titre_ar="غوص")
    ajouter(db, 900002, "Visite de la médina et des souks zzmedina", 2, ville="Tunis", lat=36.7990, lon=10.1700,
            prix=None)
    ajouter(db, 900003, "Musée مُتْحَف des mosaïques zzmusee", 3, ville="Tunis", lat=36.8090, lon=10.1700,
            prix=30.0)  # ≈ 1,1 km du centre de Tunis
    ajouter(db, 900004, "Balade en dromadaire dans le désert zzdesert", 4, ville="Tozeur", lat=33.92, lon=8.13,
            prix=80.0, source="poi")
    return db


def test_filtres_ville_type_prix_et_sources(corpus):
    m = MoteurRecherche(FauxEncodeur())
    base = {"types": [TYPE_TEST]}
    r = m.rechercher(corpus, "médina souks musée plongée désert", Filtres(**base, villes=["tunis"]), k=10)
    assert {x["source_id"] for x in r["resultats"]} == {900002, 900003}
    # prix_max : un document sans prix connu n'est pas exclu
    r = m.rechercher(corpus, "médina souks musée plongée désert", Filtres(**base, prix_max=60), k=10)
    assert {x["source_id"] for x in r["resultats"]} == {900002, 900003}
    r = m.rechercher(corpus, "médina souks musée plongée désert", Filtres(**base, sources=["poi"]), k=10)
    assert [x["source_id"] for x in r["resultats"]] == [900004]


def test_filtre_rayon_haversine(corpus):
    m = MoteurRecherche(FauxEncodeur())
    f = Filtres(types=[TYPE_TEST], villes=["Tunis"], rayon_km=1.0)  # centre de Tunis, 1 km
    r = m.rechercher(corpus, "médina musée", f, k=10)
    assert [x["source_id"] for x in r["resultats"]] == [900002]
    assert r["resultats"][0]["distance_km"] == 0.0
    r = m.rechercher(corpus, "médina musée", Filtres(types=[TYPE_TEST], latitude=36.7990, longitude=10.17,
                                                       rayon_km=1.2), k=10)
    assert {x["source_id"] for x in r["resultats"]} == {900002, 900003}
    assert {x["distance_km"] for x in r["resultats"]} == {0.0, 1.11}


def test_scores_partiels_et_fusion(corpus):
    q = "plongée récifs"
    m = MoteurRecherche(FauxEncodeur({q: vecteur(3)}))  # le vecteur préfère le musée, BM25 la plongée
    r = m.rechercher(corpus, q, Filtres(types=[TYPE_TEST]), k=4, mode="hybride")
    par_id = {x["source_id"]: x for x in r["resultats"]}
    plongee, musee = par_id[900001]["scores"], par_id[900003]["scores"]
    assert plongee["rang_bm25"] == 1 and plongee["bm25"] > 0
    assert musee["rang_vecteur"] == 1 and musee["cosinus"] == pytest.approx(1.0)
    assert musee["bm25"] == 0.0 and musee["rang_bm25"] is None  # trouvé par le vecteur seul
    assert plongee["cosinus"] == pytest.approx(0.0, abs=1e-6)  # cosinus complété pour l'explication
    assert plongee["rrf"] == pytest.approx(1 / 61 + 1 / (60 + plongee["rang_vecteur"]), abs=1e-6)  # arrondi à 6
    assert r["mode_effectif"] == "hybride" and r["candidats"]["bm25"] == 1
    assert {par_id[900001]["lien"], par_id[900003]["lien"]} == {"/activities/900001", "/activities/900003"}


def test_bm25_seul_et_vecteur_seul(corpus):
    q = "désert dromadaire"
    m = MoteurRecherche(FauxEncodeur({q: vecteur(1)}))
    bm25 = m.rechercher(corpus, q, Filtres(types=[TYPE_TEST]), k=1, mode="bm25")
    vec = m.rechercher(corpus, q, Filtres(types=[TYPE_TEST]), k=1, mode="vecteur")
    assert bm25["resultats"][0]["source_id"] == 900004 and bm25["resultats"][0]["scores"]["rrf"] is None
    assert vec["resultats"][0]["source_id"] == 900001 and vec["resultats"][0]["scores"]["rang_vecteur"] == 1
    assert bm25["resultats"][0]["lien"] is None  # un POI ne se réserve pas


def test_repli_bm25_si_modele_pas_pret(corpus):
    encodeur = FauxEncodeur(pret=False)
    r = MoteurRecherche(encodeur).rechercher(corpus, "plongée", Filtres(types=[TYPE_TEST]), k=3, mode="hybride")
    assert r["mode_effectif"] == "bm25" and r["avertissements"] == [AVERT_CHARGEMENT]
    assert encodeur.prechauffages == 1  # chargement lancé en arrière-plan
    assert [x["source_id"] for x in r["resultats"]] == [900001]
    assert r["resultats"][0]["scores"]["cosinus"] is None


def test_accents_arabe_et_titre_traduit(corpus):
    m = MoteurRecherche(FauxEncodeur())
    f = Filtres(types=[TYPE_TEST])
    assert m.rechercher(corpus, "MEDINA", f, mode="bm25")["resultats"][0]["source_id"] == 900002
    assert m.rechercher(corpus, "متحف", f, mode="bm25")["resultats"][0]["source_id"] == 900003
    r = m.rechercher(corpus, "plongee", f, mode="bm25", langue="ar")
    assert r["resultats"][0]["titre"] == "غوص"
    r = m.rechercher(corpus, "medina", f, mode="bm25", langue="en")
    assert r["resultats"][0]["titre"] == "Doc 900002"  # pas de traduction : repli sur le français


def test_requete_sans_mot_connu(corpus):
    r = MoteurRecherche(FauxEncodeur()).rechercher(corpus, "xqzwv", Filtres(types=[TYPE_TEST]), mode="bm25")
    assert r["resultats"] == [] and r["candidats"]["bm25"] == 0
