"""Textes indexés, normalisation plein texte et ville des documents (étape 5).

Deux textes par document :
- `texte_indexe` (BM25, affichage) : titre + description + tags en fr, puis en et ar quand ils
  existent ; le français d'une activité garde exactement le format de la validation DL d'Ons
  (`scripts/dl_recherche_catalogue.py::texte_activite`) ;
- `texte_embedding` (e5) : le bloc français (format validé : nDCG@10 0,796) suivi des seuls
  titres anglais et arabe. Environ deux fois moins de tokens que le texte complet : la
  réindexation complète sur CPU reste sous 2 min ; e5 étant multilingue, une requête en arabe
  retrouve un texte français (validation DL : nDCG@10 0,658 en arabe).
"""

import hashlib
import re
import unicodedata
from typing import Any

from app.collecte import ville_la_plus_proche
from app.villes import VILLES, normaliser as normaliser_nom_ville

# Une offre dont la `localisation` ne commence pas par l'une des 29 villes est rattachée à la
# ville la plus proche dans ce rayon, sinon elle n'a pas de ville (une ville NULL vaut mieux qu'une
# fausse : à 30 km, Korbous, au Cap Bon, tombait sur Sidi Bou Saïd, de l'autre côté du golfe).
RAYON_VILLE_KM = 15.0

LIBELLES_POI = {
    "restaurant": ("Restaurant", "Restaurant", "مطعم"),
    "plage": ("Plage", "Beach", "شاطئ"),
    "musee": ("Musée", "Museum", "متحف"),
    "monument": ("Monument historique", "Historic monument", "معلم تاريخي"),
    "souk": ("Souk, marché", "Souk, market", "سوق"),
    "parc": ("Parc, jardin", "Park, garden", "حديقة"),
    "cafe": ("Café", "Café", "مقهى"),
    "aeroport": ("Aéroport", "Airport", "مطار"),
}
LIBELLES_HEBERGEMENT = {
    "hotel": ("Hôtel", "Hotel", "فندق"),
    "maison_hotes": ("Maison d'hôtes", "Guest house", "دار ضيافة"),
    "appartement": ("Appartement", "Apartment", "شقة"),
}
# Tags OSM utiles à la recherche (cuisine d'un restaurant, nature d'un site historique...)
TAGS_POI_UTILES = ("cuisine", "historic", "tourism", "leisure", "natural", "shop", "religion")

_DIACRITIQUES_ARABES = re.compile("[ؐ-ًؚ-ٰٟۖ-ۭـ]")
_ALIFS = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ة": "ه"})
_APOSTROPHES = re.compile("[’'`´]")


def normaliser_fts(texte: str) -> str:
    """Normalisation commune au document et à la requête avant `to_tsvector('voyara_simple')`.

    Minuscules (NFKC) ; arabe : diacritiques et tatweel retirés, formes de l'alif, alif maqsura et
    ta marbuta unifiées ; apostrophes → espace (« l'île » → « l île »). Les accents latins sont
    retirés par le dictionnaire `unaccent` de la configuration."""
    texte = unicodedata.normalize("NFKC", texte).lower()
    texte = _DIACRITIQUES_ARABES.sub("", texte).translate(_ALIFS)
    return " ".join(_APOSTROPHES.sub(" ", texte).split())


def ville_canonique(nom: str | None) -> str | None:
    """Nom officiel de l'une des 29 villes (« monastir » → « Monastir »), sinon None."""
    if not nom:
        return None
    cle = normaliser_nom_ville(nom)
    return next((v.nom for v in VILLES if normaliser_nom_ville(v.nom) == cle), None)


def ville_du_document(localisation: str | None, latitude: float | None, longitude: float | None,
                      ville: str | None = None) -> str | None:
    """Ville d'une offre catalog : champ `ville`, sinon préfixe de `localisation` (« Djerba, Midoun »),
    s'il fait partie des 29 villes ; sinon la ville la plus proche à moins de 30 km."""
    for candidat in (ville, (localisation or "").split(",", 1)[0]):
        trouvee = ville_canonique(candidat)
        if trouvee:
            return trouvee
    if latitude is not None and longitude is not None:
        proche = ville_la_plus_proche(latitude, longitude, max_km=RAYON_VILLE_KM)
        return proche.nom if proche else None
    return None


def _bloc(*morceaux: str | None) -> str:
    return " ".join(m.strip() for m in morceaux if m and m.strip())


def _bloc_fr_activite(a: dict[str, Any]) -> str:
    cat = a.get("category") or {}
    themes = ", ".join(a.get("themes") or [])
    public = ", ".join(a.get("public") or [])
    fr = (f"{a['titre']}. {a.get('description') or ''} Catégorie : {cat.get('nom') or ''}. "
          f"Thèmes : {themes}. Lieu : {a.get('localisation') or ''}")
    return fr + (f". Public : {public}" if public else "")


def _titres_traduits(en: str | None, ar: str | None) -> str:
    return _bloc(en and f"{en}.", ar and f"{ar}.")


def embedding_activite(a: dict[str, Any]) -> str:
    return "\n".join(b for b in (_bloc_fr_activite(a), _titres_traduits(a.get("titre_en"), a.get("titre_ar"))) if b)


def embedding_hebergement(h: dict[str, Any]) -> str:
    fr = texte_hebergement(h).split("\n", 1)[0]
    return "\n".join(b for b in (fr, _titres_traduits(h.get("nom_en"), h.get("nom_ar"))) if b)


def texte_activite(a: dict[str, Any]) -> str:
    cat = a.get("category") or {}
    fr = _bloc_fr_activite(a)
    en = _bloc(a.get("titre_en") and f"{a['titre_en']}.", a.get("description_en"),
               cat.get("nom_en") and f"Category: {cat['nom_en']}.")
    ar = _bloc(a.get("titre_ar") and f"{a['titre_ar']}.", a.get("description_ar"),
               cat.get("nom_ar") and f"الفئة: {cat['nom_ar']}.")
    return "\n".join(b for b in (fr, en, ar) if b)


def texte_hebergement(h: dict[str, Any]) -> str:
    lib_fr, lib_en, lib_ar = LIBELLES_HEBERGEMENT.get(h.get("type") or "", (h.get("type") or "",) * 3)
    equipements = ", ".join(h.get("equipements") or [])
    etoiles = f" {h['etoiles']} étoiles." if h.get("etoiles") else ""
    fr = (f"{h['nom']}. {lib_fr} à {h.get('ville') or ''}.{etoiles} {h.get('description') or ''} "
          f"Équipements : {equipements}. Capacité : {h.get('capacite') or '?'} personnes. "
          f"Lieu : {h.get('localisation') or ''}")
    en = _bloc(h.get("nom_en") and f"{h['nom_en']}.", f"{lib_en}.", h.get("description_en"))
    ar = _bloc(h.get("nom_ar") and f"{h['nom_ar']}.", f"{lib_ar}.", h.get("description_ar"))
    return "\n".join(b for b in (fr, en, ar) if b)


def texte_poi(p: dict[str, Any]) -> str:
    lib_fr, lib_en, lib_ar = LIBELLES_POI.get(p["type"], (p["type"],) * 3)
    tags = p.get("tags") or {}
    details = ", ".join(str(tags[t]).replace(";", ", ").replace("_", " ") for t in TAGS_POI_UTILES if tags.get(t))
    fr = f"{p['nom']}. {lib_fr} à {p['ville']}." + (f" {details}." if details else "")
    en = _bloc(p.get("nom_en") and f"{p['nom_en']}.", f"{lib_en} in {p['ville']}.")
    ar = _bloc(p.get("nom_ar") and f"{p['nom_ar']}.", f"{lib_ar}.")
    return "\n".join(b for b in (fr, en, ar) if b)


def empreinte(modele: str, texte: str) -> str:
    """Empreinte de `texte_embedding` : change si le texte encodé ou le modèle change → seul ce
    document est réencodé."""
    return hashlib.sha256(f"{modele}\n{texte}".encode("utf-8")).hexdigest()
