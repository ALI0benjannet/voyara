"""Indexation incrémentale de `documents_index` (étape 5).

Sources : activités publiées (`/internal/activities/export`), hébergements actifs
(`/internal/stays/export`), POI de la table `pois`. Le transport n'est JAMAIS indexé.

Chaque passage lit les exports **complets** (2 appels pour ~150 offres) puis compare les empreintes :
- empreinte inchangée et métadonnées identiques → rien ;
- empreinte inchangée, métadonnées changées (prix, coordonnées...) → mise à jour sans réencodage ;
- empreinte changée (texte ou modèle) → réencodage e5 ;
- document absent de l'export (activité supprimée, dépubliée, hébergement désactivé) → supprimé.
`modifie_depuis` seul ne voit pas les suppressions (rapport de l'étape 2, §6) : d'où l'export complet.
"""

import logging
import time
import unicodedata
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.clients.catalog import ClientCatalog
from app.collecte import distance_km
from app.models import DocumentIndex, Poi
from app.recherche.encodeur import Encodeur
from app.recherche.texte import (embedding_activite, embedding_hebergement, empreinte, normaliser_fts,
                                 texte_activite, texte_hebergement, texte_poi, ville_canonique, ville_du_document)

logger = logging.getLogger(__name__)

TAILLE_PAGE_EXPORT = 500
# Un nœud OSM et le contour du même lieu (centre du polygone) : jusqu'à ~150 m pour une plage ou un
# parc. Au-delà, des homonymes sont des lieux distincts (chaînes, tronçons d'une même plage à 4 km).
DISTANCE_DOUBLON_POI_M = 200
# Colonnes mises à jour sans réencodage (le texte BM25 en fait partie : seul `texte_embedding` est encodé).
METADONNEES = ("type", "ville", "latitude", "longitude", "prix", "titre", "titre_en", "titre_ar", "texte_indexe",
               "attributs")


@dataclass
class DocumentPrepare:
    source: str
    source_id: int
    type: str | None
    ville: str | None
    latitude: float | None
    longitude: float | None
    prix: float | None
    titre: str
    titre_en: str | None
    titre_ar: str | None
    texte_indexe: str
    texte_embedding: str
    attributs: dict[str, Any] = field(default_factory=dict)


@dataclass
class RapportIndexation:
    documents: int = 0
    encodes: int = 0
    metadonnees_maj: int = 0
    inchanges: int = 0
    supprimes: int = 0
    doublons_poi_ignores: int = 0
    par_source: dict[str, int] = field(default_factory=dict)
    duree_collecte_s: float = 0.0
    duree_encodage_s: float = 0.0
    duree_totale_s: float = 0.0
    modele: str = ""
    complet: bool = False

    def vers_dict(self) -> dict[str, Any]:
        return asdict(self)


# --- Préparation des documents -----------------------------------------------------

def document_activite(a: dict[str, Any]) -> DocumentPrepare:
    cat = a.get("category") or {}
    return DocumentPrepare(
        source="activite", source_id=a["id"], type=cat.get("nom"),
        ville=ville_du_document(a.get("localisation"), a.get("latitude"), a.get("longitude")),
        latitude=a.get("latitude"), longitude=a.get("longitude"), prix=a.get("prix"),
        titre=a["titre"], titre_en=a.get("titre_en"), titre_ar=a.get("titre_ar"),
        texte_indexe=texte_activite(a), texte_embedding=embedding_activite(a),
        attributs={"categorie": cat.get("nom"), "themes": a.get("themes") or [], "public": a.get("public") or [],
                   "niveau_marche": a.get("niveau_marche"), "interieur": a.get("interieur"),
                   "moment_ideal": a.get("moment_ideal"), "duree_min": a.get("duree"),
                   "localisation": a.get("localisation"), "tags_valides": a.get("tags_valides"),
                   "photo": a.get("photos")},
    )


def document_hebergement(h: dict[str, Any]) -> DocumentPrepare:
    return DocumentPrepare(
        source="hebergement", source_id=h["id"], type=h.get("type"),
        ville=ville_du_document(h.get("localisation"), h.get("latitude"), h.get("longitude"), h.get("ville")),
        latitude=h.get("latitude"), longitude=h.get("longitude"), prix=h.get("prix_nuit"),
        titre=h["nom"], titre_en=h.get("nom_en"), titre_ar=h.get("nom_ar"),
        texte_indexe=texte_hebergement(h), texte_embedding=embedding_hebergement(h),
        attributs={"etoiles": h.get("etoiles"), "capacite": h.get("capacite"),
                   "equipements": h.get("equipements") or [], "localisation": h.get("localisation"),
                   "prix_par": "nuit", "photo": h.get("photos")},
    )


def document_poi(p: Poi) -> DocumentPrepare:
    donnees = {"nom": p.nom, "nom_en": p.nom_en, "nom_ar": p.nom_ar, "type": p.type, "ville": p.ville,
               "tags": p.tags or {}}
    texte = texte_poi(donnees)  # déjà court (≈ 26 tokens) : le même texte sert aux deux moteurs
    return DocumentPrepare(
        source="poi", source_id=p.id, type=p.type, ville=ville_canonique(p.ville) or p.ville,
        latitude=p.latitude, longitude=p.longitude, prix=p.prix_moyen,
        titre=p.nom, titre_en=p.nom_en, titre_ar=p.nom_ar, texte_indexe=texte, texte_embedding=texte,
        attributs={"osm": p.source_id, "horaires": p.horaires_normalises,
                   "iata": (p.tags or {}).get("iata")},
    )


def _richesse(p: Poi) -> tuple:
    """Le POI le plus renseigné l'emporte parmi des doublons ; à égalité, le plus petit id."""
    renseignes = sum(x is not None for x in (p.nom_en, p.nom_ar, p.horaires_ouverture, p.prix_moyen))
    return (-renseignes, -len(p.tags or {}), p.id)


def _cle_nom(nom: str) -> str:
    sans_accents = unicodedata.normalize("NFKD", nom).encode("ascii", "ignore").decode() or nom
    return " ".join(normaliser_fts(sans_accents).split())


def dedoublonner_pois(pois: list[Poi]) -> tuple[list[Poi], int]:
    """Fusionne les doublons OSM (même nom normalisé, même ville : un nœud et le
    contour du même lieu, rapport de l'étape 1 §6), à moins de DISTANCE_DOUBLON_POI_M.
    Renvoie (POI gardés, nombre écartés)."""
    groupes: dict[tuple[str, str], list[Poi]] = {}
    for p in pois:
        groupes.setdefault((_cle_nom(p.nom), p.ville), []).append(p)
    gardes: list[Poi] = []
    for groupe in groupes.values():
        retenus: list[Poi] = []
        for p in sorted(groupe, key=_richesse):
            if all(distance_km(p.latitude, p.longitude, r.latitude, r.longitude) * 1000 > DISTANCE_DOUBLON_POI_M
                   for r in retenus):
                retenus.append(p)
        gardes.extend(retenus)
    return sorted(gardes, key=lambda p: p.id), len(pois) - len(gardes)


async def _exporter_tout(appel, **params) -> list[dict[str, Any]]:
    items, page = [], 1
    while True:
        reponse = await appel(page=page, size=TAILLE_PAGE_EXPORT, **params)
        items.extend(reponse["items"])
        if page >= (reponse.get("pages") or 1):
            return items
        page += 1


async def collecter_documents(catalog: ClientCatalog, db: Session,
                              sources: tuple[str, ...] = ("activite", "hebergement", "poi"),
                              ) -> tuple[list[DocumentPrepare], int]:
    """Documents à indexer et nombre de doublons de POI écartés. Une erreur catalog remonte
    (l'indexation s'arrête sans rien supprimer, plutôt que de vider l'index)."""
    documents: list[DocumentPrepare] = []
    doublons = 0
    if "activite" in sources:
        documents += [document_activite(a)
                      for a in await _exporter_tout(catalog.exporter_activites, statut="publiee")]
    if "hebergement" in sources:
        documents += [document_hebergement(h)
                      for h in await _exporter_tout(catalog.exporter_sejours, actif=True)]
    if "poi" in sources:
        pois, doublons = dedoublonner_pois(list(db.scalars(select(Poi))))
        documents += [document_poi(p) for p in pois]
    return documents, doublons


# --- Écriture dans l'index ---------------------------------------------------------

def indexer(db: Session, encodeur: Encodeur, documents: list[DocumentPrepare],
            sources: tuple[str, ...] = ("activite", "hebergement", "poi"), complet: bool = False,
            doublons_poi: int = 0) -> RapportIndexation:
    """Synchronise l'index des `sources` avec `documents` ; `complet` réencode tout."""
    debut = time.perf_counter()
    rapport = RapportIndexation(documents=len(documents), modele=encodeur.nom, complet=complet,
                                doublons_poi_ignores=doublons_poi,
                                par_source=dict(Counter(d.source for d in documents)))
    existants = {(r.source, r.source_id): r for r in db.scalars(
        select(DocumentIndex).where(DocumentIndex.source.in_(sources)))}

    a_encoder: list[tuple[DocumentPrepare, str]] = []
    a_mettre_a_jour: list[DocumentPrepare] = []
    for doc in documents:
        signature = empreinte(encodeur.nom, doc.texte_embedding)
        actuel = existants.get((doc.source, doc.source_id))
        if complet or actuel is None or actuel.empreinte != signature:
            a_encoder.append((doc, signature))
        elif any(getattr(actuel, c) != getattr(doc, c) for c in METADONNEES):
            a_mettre_a_jour.append(doc)
        else:
            rapport.inchanges += 1

    maintenant = datetime.now(UTC)
    if a_encoder:
        debut_encodage = time.perf_counter()
        vecteurs = encodeur.encoder_passages([d.texte_embedding for d, _ in a_encoder])
        rapport.duree_encodage_s = round(time.perf_counter() - debut_encodage, 2)
        lignes = [_ligne(doc, maintenant) | {"texte_embedding": doc.texte_embedding, "embedding": vecteur.tolist(),
                                            "modele_embedding": encodeur.nom, "empreinte": signature}
                  for (doc, signature), vecteur in zip(a_encoder, vecteurs, strict=True)]
        for i in range(0, len(lignes), 200):
            instruction = insert(DocumentIndex).values(lignes[i:i + 200])
            colonnes = {c: instruction.excluded[c] for c in lignes[0] if c not in ("source", "source_id")}
            db.execute(instruction.on_conflict_do_update(constraint="uq_documents_index_source", set_=colonnes))
        rapport.encodes = len(a_encoder)

    for doc in a_mettre_a_jour:
        ligne = existants[(doc.source, doc.source_id)]
        for colonne, valeur in _ligne(doc, maintenant).items():
            setattr(ligne, colonne, valeur)
    rapport.metadonnees_maj = len(a_mettre_a_jour)

    presents = {(d.source, d.source_id) for d in documents}
    obsoletes = [r.id for cle, r in existants.items() if cle not in presents]
    if obsoletes:
        db.execute(delete(DocumentIndex).where(DocumentIndex.id.in_(obsoletes)))
    rapport.supprimes = len(obsoletes)
    db.commit()
    rapport.duree_totale_s = round(time.perf_counter() - debut, 2)
    return rapport


def _ligne(doc: DocumentPrepare, maintenant: datetime) -> dict[str, Any]:
    return {"source": doc.source, "source_id": doc.source_id, **{c: getattr(doc, c) for c in METADONNEES},
            "texte_fts": normaliser_fts(doc.texte_indexe), "maj_le": maintenant}


async def reindexer(catalog: ClientCatalog, db: Session, encodeur: Encodeur,
                    sources: tuple[str, ...] = ("activite", "hebergement", "poi"),
                    complet: bool = False) -> RapportIndexation:
    """Collecte puis indexation (script `indexer.py` et route `/internal/reindexer`)."""
    debut = time.perf_counter()
    documents, doublons = await collecter_documents(catalog, db, sources)
    duree_collecte = time.perf_counter() - debut
    rapport = indexer(db, encodeur, documents, sources, complet, doublons)
    rapport.duree_collecte_s = round(duree_collecte, 2)
    rapport.duree_totale_s = round(time.perf_counter() - debut, 2)
    logger.info("Indexation : %s", rapport.vers_dict())
    return rapport
