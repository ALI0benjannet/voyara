"""Recherche hybride du module 2 : filtres durs, BM25 (plein texte PostgreSQL), cosinus e5, RRF.

- **Filtres durs** dans SQL : villes (parmi les 29), rayon en km (haversine, après une boîte
  englobante), prix maximal, sources, types.
- **BM25** (k1 = 1,2 ; b = 0,75), calculé dans PostgreSQL sur la colonne `tsv` : tf = nombre de
  positions du lexème, longueur = nombre total de positions, df et longueur moyenne lus par
  `ts_stat` et mis en cache jusqu'à la prochaine indexation. idf de Lucene, toujours positif.
- **Vecteur** : cosinus e5 via l'index HNSW (`<=>`), filtres dans la même requête
  (`hnsw.iterative_scan` : un filtre sélectif ne vide pas la liste).
- **RRF** : score = Σ 1 / (k + rang), k = 60, fixé avant toute mesure (jamais réglé sur le test).
Aucun LLM ici : les faits (prix, coordonnées) viennent de l'index, copie de catalog et des POI.
"""

import math
import threading
import time
from dataclasses import dataclass
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.collecte import distance_km
from app.recherche.encodeur import Encodeur
from app.recherche.schemas import Filtres
from app.recherche.sql import CONFIG_FTS
from app.recherche.texte import normaliser_fts
from app.recherche.vecteur import litteral
from app.villes import trouver_ville

K1, B = 1.2, 0.75
RAYON_TERRE_KM = 6371.0

AVERT_CHARGEMENT = "modèle sémantique en cours de chargement : classement lexical (BM25) seul"
AVERT_ERREUR_MODELE = "modèle sémantique indisponible : classement lexical (BM25) seul"
AVERT_INDEX_VIDE = "index de recherche vide : lancer scripts/indexer.py"


# --- Fonctions pures (testées seules) ------------------------------------------------

def fusion_rrf(classements: dict[str, list[int]], k: int = 60) -> list[tuple[int, float]]:
    """Reciprocal Rank Fusion : (id, score) triés par score décroissant.

    Un document absent d'une liste n'y gagne rien. Égalité : meilleur rang obtenu, puis id."""
    scores: dict[int, float] = {}
    meilleur_rang: dict[int, int] = {}
    for liste in classements.values():
        for rang, ident in enumerate(liste, 1):
            scores[ident] = scores.get(ident, 0.0) + 1.0 / (k + rang)
            meilleur_rang[ident] = min(meilleur_rang.get(ident, rang), rang)
    return sorted(scores.items(), key=lambda p: (-p[1], meilleur_rang[p[0]], p[0]))


def idf_bm25(nb_documents: int, df: int) -> float:
    """idf de Lucene : ln(1 + (N − df + 0,5) / (df + 0,5)), toujours > 0."""
    return math.log(1 + (nb_documents - df + 0.5) / (df + 0.5))


def boite_englobante(latitude: float, longitude: float, rayon_km: float) -> tuple[float, float, float, float]:
    """(lat_min, lat_max, lon_min, lon_max) contenant le cercle (pré-filtre avant le haversine)."""
    dlat = math.degrees(rayon_km / RAYON_TERRE_KM)
    cos_lat = max(math.cos(math.radians(latitude)), 1e-6)
    dlon = math.degrees(rayon_km / (RAYON_TERRE_KM * cos_lat))
    return latitude - dlat, latitude + dlat, longitude - dlon, longitude + dlon


SQL_HAVERSINE = (
    f"(2 * {RAYON_TERRE_KM} * asin(sqrt("
    "power(sin(radians(d.latitude - :centre_lat) / 2), 2)"
    " + cos(radians(:centre_lat)) * cos(radians(d.latitude))"
    " * power(sin(radians(d.longitude - :centre_lon) / 2), 2))))"
)


def centre_du_filtre(filtres: Filtres) -> tuple[float, float] | None:
    if filtres.latitude is not None and filtres.longitude is not None:
        return filtres.latitude, filtres.longitude
    if filtres.rayon_km is not None and len(filtres.villes) == 1:
        ville = trouver_ville(filtres.villes[0])
        return ville.latitude, ville.longitude
    return None


def clauses_filtres(filtres: Filtres) -> tuple[list[str], dict[str, Any]]:
    """Clauses SQL (alias `d`) et paramètres des filtres durs."""
    clauses: list[str] = []
    params: dict[str, Any] = {}
    if filtres.sources:
        clauses.append("d.source = ANY(:f_sources)")
        params["f_sources"] = list(filtres.sources)
    if filtres.types:
        clauses.append("d.type = ANY(:f_types)")
        params["f_types"] = list(filtres.types)
    if filtres.villes:
        clauses.append("d.ville = ANY(:f_villes)")
        params["f_villes"] = list(filtres.villes)
    if filtres.prix_max is not None:
        clauses.append("(d.prix IS NULL OR d.prix <= :f_prix_max)")
        params["f_prix_max"] = filtres.prix_max
    centre = centre_du_filtre(filtres)
    if filtres.rayon_km is not None and centre is not None:
        lat_min, lat_max, lon_min, lon_max = boite_englobante(*centre, filtres.rayon_km)
        clauses.append("d.latitude BETWEEN :b_lat_min AND :b_lat_max "
                       "AND d.longitude BETWEEN :b_lon_min AND :b_lon_max")
        clauses.append(f"{SQL_HAVERSINE} <= :f_rayon")
        params |= {"b_lat_min": lat_min, "b_lat_max": lat_max, "b_lon_min": lon_min, "b_lon_max": lon_max,
                   "centre_lat": centre[0], "centre_lon": centre[1], "f_rayon": filtres.rayon_km}
    return clauses, params


def _where(clauses: list[str]) -> str:
    return " AND ".join(clauses) if clauses else "TRUE"


# --- Statistiques BM25 ---------------------------------------------------------------

@dataclass(frozen=True)
class StatistiquesBM25:
    cle: tuple
    nb_documents: int
    longueur_moyenne: float
    df: dict[str, int]


class MoteurRecherche:
    def __init__(self, encodeur: Encodeur, rrf_k: int = 60, nb_candidats: int = 50):
        self.encodeur = encodeur
        self.rrf_k = rrf_k
        self.nb_candidats = nb_candidats
        self._stats: StatistiquesBM25 | None = None
        self._verrou = threading.Lock()

    # Statistiques du corpus, relues seulement quand l'index a changé (nombre ou date de mise à jour).
    def statistiques(self, db: Session) -> StatistiquesBM25:
        cle = tuple(db.execute(text("SELECT count(*), max(maj_le), max(id) FROM documents_index")).one())
        with self._verrou:
            if self._stats is not None and self._stats.cle == cle:
                return self._stats
        nb = cle[0]
        longueur = db.execute(text(
            "SELECT coalesce(avg(l), 0) FROM (SELECT (SELECT sum(coalesce(array_length(positions, 1), 1)) "
            "FROM unnest(tsv)) AS l FROM documents_index) s")).scalar() or 0.0
        df = dict(db.execute(text("SELECT word, ndoc FROM ts_stat('SELECT tsv FROM documents_index')")).all()) \
            if nb else {}
        stats = StatistiquesBM25(cle, nb, float(longueur), df)
        with self._verrou:
            self._stats = stats
        return stats

    def lexemes(self, db: Session, requete: str) -> list[str]:
        """Lexèmes de la requête, normalisés exactement comme les documents."""
        tableau = db.execute(text(f"SELECT tsvector_to_array(to_tsvector('{CONFIG_FTS}', :t))"),
                             {"t": normaliser_fts(requete)}).scalar()
        return list(tableau or [])

    # --- Moteurs -------------------------------------------------------------------

    def bm25(self, db: Session, requete: str, filtres: Filtres, limite: int,
             ids: list[int] | None = None) -> list[tuple[int, float]]:
        """(id, score BM25) décroissants. `ids` : calcule le score de ces documents seulement."""
        stats = self.statistiques(db)
        termes = [(lex, idf_bm25(stats.nb_documents, stats.df[lex]))
                  for lex in self.lexemes(db, requete) if stats.df.get(lex)]
        if not termes or stats.nb_documents == 0:
            return []
        clauses, params = clauses_filtres(filtres)
        if ids is not None:
            clauses.append("d.id = ANY(:ids)")
            params["ids"] = ids
        tsquery = " | ".join("'" + lex.replace("\\", "\\\\").replace("'", "''") + "'" for lex, _ in termes)
        sql = f"""
            WITH q AS (SELECT unnest(CAST(:lexemes AS text[])) AS lexeme, unnest(CAST(:idf AS float8[])) AS idf)
            SELECT d.id,
                   sum(q.idf * t.tf * (:k1 + 1) / (t.tf + :k1 * (1 - :b + :b * dl.longueur / :moyenne))) AS score
            FROM documents_index d
            CROSS JOIN LATERAL (SELECT sum(coalesce(array_length(positions, 1), 1)) AS longueur
                                FROM unnest(d.tsv)) dl
            CROSS JOIN LATERAL (SELECT lexeme, coalesce(array_length(positions, 1), 1) AS tf
                                FROM unnest(d.tsv)) t
            JOIN q ON q.lexeme = t.lexeme
            WHERE d.tsv @@ CAST(:tsquery AS tsquery) AND {_where(clauses)}
            GROUP BY d.id
            ORDER BY score DESC, d.id
            LIMIT :limite"""
        params |= {"lexemes": [lex for lex, _ in termes], "idf": [i for _, i in termes], "k1": K1, "b": B,
                   "moyenne": max(stats.longueur_moyenne, 1.0), "tsquery": tsquery, "limite": limite}
        return [(i, float(s)) for i, s in db.execute(text(sql), params).all()]

    def vecteur(self, db: Session, vecteur_requete: str, filtres: Filtres, limite: int) -> list[tuple[int, float]]:
        """(id, cosinus) décroissants, via l'index HNSW."""
        clauses, params = clauses_filtres(filtres)
        db.execute(text("SET LOCAL hnsw.iterative_scan = relaxed_order"))
        db.execute(text(f"SET LOCAL hnsw.ef_search = {max(40, 2 * limite)}"))
        sql = f"""
            SELECT d.id, 1 - (d.embedding <=> CAST(:q AS vector)) AS cosinus
            FROM documents_index d
            WHERE {_where(clauses)}
            ORDER BY d.embedding <=> CAST(:q AS vector)
            LIMIT :limite"""
        lignes = db.execute(text(sql), params | {"q": vecteur_requete, "limite": limite}).all()
        # relaxed_order peut rendre quelques voisins dans le désordre : on retrie.
        return sorted(((i, float(c)) for i, c in lignes), key=lambda p: (-p[1], p[0]))

    def cosinus(self, db: Session, vecteur_requete: str, ids: list[int]) -> dict[int, float]:
        if not ids:
            return {}
        lignes = db.execute(text("SELECT id, 1 - (embedding <=> CAST(:q AS vector)) FROM documents_index "
                                 "WHERE id = ANY(:ids)"), {"q": vecteur_requete, "ids": ids}).all()
        return {i: float(c) for i, c in lignes}

    # --- Recherche complète ------------------------------------------------------------

    def rechercher(self, db: Session, requete: str, filtres: Filtres, k: int = 10, mode: str = "hybride",
                   langue: str = "fr", scores_complets: bool = True) -> dict[str, Any]:
        """`scores_complets=False` (évaluation) : chaque moteur ne note que ses propres candidats,
        pour mesurer la latence de chaque méthode seule."""
        debut = time.perf_counter()
        avertissements: list[str] = []
        mode_effectif = mode
        if mode in ("hybride", "vecteur") and not self.encodeur.est_pret:
            etat = self.encodeur.prechauffer()
            avertissements.append(AVERT_ERREUR_MODELE if etat == "erreur" else AVERT_CHARGEMENT)
            mode_effectif = "bm25"

        if self.statistiques(db).nb_documents == 0:
            avertissements.append(AVERT_INDEX_VIDE)

        n = max(self.nb_candidats, k)
        besoin_vecteur = mode_effectif in ("hybride", "vecteur") or (scores_complets and self.encodeur.est_pret)
        q_vec = litteral(self.encodeur.encoder_requete(requete)) if besoin_vecteur else None
        liste_bm25 = self.bm25(db, requete, filtres, n) if mode_effectif in ("hybride", "bm25") else []
        liste_vec = self.vecteur(db, q_vec, filtres, n) if mode_effectif in ("hybride", "vecteur") else []

        if mode_effectif == "hybride":
            ordre = fusion_rrf({"bm25": [i for i, _ in liste_bm25], "vecteur": [i for i, _ in liste_vec]},
                               self.rrf_k)
        else:
            ordre = [(i, None) for i, _ in (liste_bm25 if mode_effectif == "bm25" else liste_vec)]
        retenus = ordre[:k]
        ids = [i for i, _ in retenus]

        # Scores partiels complets pour l'explication : chaque moteur note aussi les documents
        # trouvés par l'autre (0 en BM25 si aucun mot commun).
        bm25 = dict(liste_bm25)
        manquants = [i for i in ids if i not in bm25]
        if manquants and scores_complets:
            bm25 |= dict(self.bm25(db, requete, Filtres(), len(manquants), ids=manquants))
        cos = dict(liste_vec)
        if q_vec is not None and scores_complets:
            cos |= self.cosinus(db, q_vec, [i for i in ids if i not in cos])
        rang_bm25 = {i: r for r, (i, _) in enumerate(liste_bm25, 1)}
        rang_vec = {i: r for r, (i, _) in enumerate(liste_vec, 1)}

        documents = self._documents(db, ids)
        centre = centre_du_filtre(filtres)
        resultats = []
        for rang, (ident, rrf) in enumerate(retenus, 1):
            d = documents[ident]
            distance = (round(distance_km(centre[0], centre[1], d["latitude"], d["longitude"]), 2)
                        if centre and d["latitude"] is not None else None)
            resultats.append({
                "rang": rang, "source": d["source"], "source_id": d["source_id"], "type": d["type"],
                "titre": titre_affiche(d, langue), "ville": d["ville"], "latitude": d["latitude"],
                "longitude": d["longitude"], "prix": d["prix"], "distance_km": distance,
                "lien": lien_document(d["source"], d["source_id"]),
                "scores": {"bm25": round(bm25[ident], 4) if ident in bm25 else (0.0 if scores_complets else None),
                           "rang_bm25": rang_bm25.get(ident),
                           "cosinus": round(cos[ident], 4) if ident in cos else None,
                           "rang_vecteur": rang_vec.get(ident),
                           "rrf": round(rrf, 6) if rrf is not None else None},
                "attributs": d["attributs"] or {},
            })
        return {
            "requete": requete, "mode_demande": mode, "mode_effectif": mode_effectif,
            "candidats": {"bm25": len(liste_bm25), "vecteur": len(liste_vec)},
            "resultats": resultats, "avertissements": avertissements, "modele": self.encodeur.nom,
            "latence_ms": round((time.perf_counter() - debut) * 1000),
        }

    def _documents(self, db: Session, ids: list[int]) -> dict[int, dict[str, Any]]:
        if not ids:
            return {}
        lignes = db.execute(text(
            "SELECT id, source, source_id, type, ville, latitude, longitude, prix, titre, titre_en, titre_ar, "
            "attributs FROM documents_index WHERE id = ANY(:ids)"), {"ids": ids}).mappings().all()
        return {ligne["id"]: dict(ligne) for ligne in lignes}


def titre_affiche(document: dict[str, Any], langue: str) -> str:
    traduit = document.get(f"titre_{langue}") if langue in ("en", "ar") else None
    return traduit or document["titre"]


def lien_document(source: str, source_id: int) -> str | None:
    """Page du site où réserver : détail d'activité, liste des hébergements ; un POI ne se réserve pas."""
    if source == "activite":
        return f"/activities/{source_id}"
    if source == "hebergement":
        return "/stays"
    return None
