"""Indexation incrémentale par empreinte (catalog simulé par httpx.MockTransport, faux encodeur).

Les tests travaillent dans une transaction annulée : les documents réels éventuellement présents
peuvent y être supprimés comme « absents de l'export », la base n'en garde aucune trace.
"""

import copy

import httpx
import pytest
from sqlalchemy import select

from app.clients.catalog import ClientCatalog
from app.models import DocumentIndex, Poi
from app.recherche.indexation import collecter_documents, dedoublonner_pois, document_activite, indexer
from tests.test_recherche_moteur import FauxEncodeur

pytestmark = pytest.mark.anyio

ACTIVITE = {
    "id": 910001, "titre": "Plongée à Tabarka", "titre_en": "Diving in Tabarka", "titre_ar": "غوص في طبرقة",
    "description": "Récifs de corail.", "description_en": "Coral reefs.", "description_ar": "شعاب مرجانية.",
    "prix": 120.0, "duree": 180, "localisation": "Tabarka, port", "latitude": 36.955, "longitude": 8.758,
    "photos": None, "statut": "publiee", "category": {"id": 1, "nom": "Mer", "nom_en": "Sea", "nom_ar": "بحر"},
    "themes": ["nautique"], "public": ["couple"], "niveau_marche": 1, "interieur": False, "moment_ideal": "matin",
    "tags_valides": False, "modifie_le": "2026-11-01T10:00:00+00:00",
}
SEJOUR = {
    "id": 910002, "nom": "Dar Test", "nom_en": "Test House", "nom_ar": None, "type": "maison_hotes",
    "description": "Patio.", "description_en": None, "description_ar": None, "localisation": "Djerba, Erriadh",
    "ville": "Djerba", "latitude": 33.82, "longitude": 10.85, "etoiles": None, "prix_nuit": 150.0, "devise": "DT",
    "capacite": 2, "equipements": ["patio"], "photos": None, "actif": True, "modifie_le": "2026-11-01T10:00:00+00:00",
}
SOURCES = ("activite", "hebergement")


def page(items, page_no=1, pages=1):
    return {"items": items, "total": len(items), "page": page_no, "size": 500, "pages": pages}


def catalog(activites, sejours, appels=None):
    def gerer(requete: httpx.Request) -> httpx.Response:
        if appels is not None:
            appels.append(requete)
        if requete.url.path == "/internal/activities/export":
            return httpx.Response(200, json=page(activites))
        return httpx.Response(200, json=page(sejours))
    return ClientCatalog("http://catalog.test", transport=httpx.MockTransport(gerer))


async def test_collecte_parametres_et_pagination(db):
    appels = []

    def gerer(requete: httpx.Request) -> httpx.Response:
        appels.append(requete)
        no = int(requete.url.params["page"])
        if requete.url.path == "/internal/activities/export":
            item = ACTIVITE | {"id": 910000 + no}
            return httpx.Response(200, json=page([item], no, pages=2))
        return httpx.Response(200, json=page([SEJOUR]))

    client = ClientCatalog("http://catalog.test", transport=httpx.MockTransport(gerer))
    documents, _ = await collecter_documents(client, db, SOURCES)
    assert [(d.source, d.source_id) for d in documents] == [("activite", 910001), ("activite", 910002),
                                                            ("hebergement", 910002)]
    activites = [r for r in appels if r.url.path == "/internal/activities/export"]
    assert [r.url.params["page"] for r in activites] == ["1", "2"]
    assert activites[0].url.params["statut"] == "publiee"
    sejours = [r for r in appels if r.url.path == "/internal/stays/export"]
    assert sejours[0].url.params["actif"] == "true"


def test_document_activite_textes_et_ville():
    d = document_activite(ACTIVITE)
    assert d.ville == "Tabarka" and d.prix == 120.0 and d.type == "Mer"
    assert "Coral reefs." in d.texte_indexe and "شعاب مرجانية." in d.texte_indexe  # BM25 : trilingue
    assert "Coral reefs." not in d.texte_embedding  # e5 : bloc français + titres traduits
    assert "Diving in Tabarka." in d.texte_embedding and "غوص في طبرقة." in d.texte_embedding
    assert d.texte_embedding.startswith("Plongée à Tabarka. Récifs de corail. Catégorie : Mer. Thèmes : nautique.")


async def test_incremental_par_empreinte(db):
    encodeur = FauxEncodeur()
    documents, _ = await collecter_documents(catalog([ACTIVITE], [SEJOUR]), db, SOURCES)
    premier = indexer(db, encodeur, documents, SOURCES)
    assert premier.encodes == 2 and len(encodeur.passages_encodes) == 2

    # Second passage, rien n'a changé : aucun réencodage
    second = indexer(db, encodeur, documents, SOURCES)
    assert (second.encodes, second.metadonnees_maj, second.inchanges, second.supprimes) == (0, 0, 2, 0)

    # Description française modifiée → seul ce document est réencodé
    modifiee = copy.deepcopy(ACTIVITE) | {"description": "Récifs de corail et mérous."}
    documents, _ = await collecter_documents(catalog([modifiee], [SEJOUR]), db, SOURCES)
    troisieme = indexer(db, encodeur, documents, SOURCES)
    assert (troisieme.encodes, troisieme.inchanges) == (1, 1)

    # Prix ou description anglaise (texte BM25 seulement) : mise à jour sans réencodage
    modifiee |= {"prix": 99.0, "description_en": "Coral reefs and groupers."}
    documents, _ = await collecter_documents(catalog([modifiee], [SEJOUR]), db, SOURCES)
    quatrieme = indexer(db, encodeur, documents, SOURCES)
    assert (quatrieme.encodes, quatrieme.metadonnees_maj) == (0, 1)
    ligne = db.scalar(select(DocumentIndex).where(DocumentIndex.source == "activite",
                                                   DocumentIndex.source_id == 910001))
    assert ligne.prix == 99.0 and "groupers" in ligne.texte_fts and ligne.tsv is not None

    # Hébergement désactivé (absent de l'export actif=true) → supprimé de l'index
    documents, _ = await collecter_documents(catalog([modifiee], []), db, SOURCES)
    cinquieme = indexer(db, encodeur, documents, SOURCES)
    assert cinquieme.supprimes == 1
    assert db.scalar(select(DocumentIndex).where(DocumentIndex.source == "hebergement",
                                                  DocumentIndex.source_id == 910002)) is None


async def test_complet_reencode_tout(db):
    encodeur = FauxEncodeur()
    documents, _ = await collecter_documents(catalog([ACTIVITE], [SEJOUR]), db, SOURCES)
    indexer(db, encodeur, documents, SOURCES)
    assert indexer(db, encodeur, documents, SOURCES, complet=True).encodes == 2


def test_dedoublonnage_des_poi():
    def poi(ident, nom, lat, lon, ville="Djerba", **autres):
        return Poi(id=ident, type="plage", nom=nom, ville=ville, latitude=lat, longitude=lon, tags=autres.pop("tags", {}),
                   source_id=f"node/{ident}", **autres)

    pois = [
        poi(1, "Plage de Sidi Mahrez", 33.8450, 10.9950),
        poi(2, "plage de sidi mahrez", 33.8455, 10.9955, nom_ar="شاطئ"),  # ≈ 70 m, plus renseigné → gardé
        poi(3, "Plage de Sidi Mahrez", 33.8800, 11.0300),  # ≈ 5 km : autre tronçon, gardé
        poi(4, "Plage de Sidi Mahrez", 33.8450, 10.9950, ville="Tunis"),  # autre ville
        poi(5, "Café", 33.8, 10.9),
    ]
    gardes, ecartes = dedoublonner_pois(pois)
    assert ecartes == 1 and [p.id for p in gardes] == [2, 3, 4, 5]
