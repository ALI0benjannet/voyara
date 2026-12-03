"""Connecteur « partenaire » (collecte, lot 3) : import CSV/JSON et API partenaire.

Le prestataire publie lui-même ses offres. Ce module ne touche pas à la base :

1. `lire_fichier` découpe un fichier CSV ou JSON en lignes brutes numérotées ;
2. `valider_lignes` contrôle chaque ligne et produit un rapport d'erreurs lisible
   (« ligne 12 : date de fin de promo avant la date de début ») ;
3. `vers_offre_normalisee` convertit une ligne valide en `OffreNormalisee`, le
   contrat commun du lot 1 : les offres passent ensuite par le pipeline d'Ons
   (contrôles, doublons, file d'attente, publication), comme celles des autres canaux.

Une ligne erronée n'empêche pas les autres d'être importées. Les mêmes règles
servent à l'import de fichier et à l'API (`POST /prestataire/api/offres`).
Types d'offres acceptés : séjours et activités (ceux de l'Espace prestataire).
"""

import csv
import io
import json
from datetime import UTC, date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from app.collecte.contrat import OffreNormalisee
from app.lieux import ville_de_localisation
from app.promotions import verifier_promo

MAX_LIGNES = 1000
TAILLE_MAX_OCTETS = 1_000_000  # 1 Mo
TYPES_HEBERGEMENT = ("hotel", "riad", "maison_hotes", "appartement")

# Ordre des colonnes du modèle CSV téléchargeable.
COLONNES = (
    "type_offre",
    "ref_externe",
    "titre",
    "description",
    "localisation",
    "prix",
    "prix_promo",
    "promo_debut",
    "promo_fin",
    "type_hebergement",
    "etoiles",
    "capacite",
    "equipements",
    "duree",
    "categorie",
)
COLONNES_OBLIGATOIRES = ("type_offre", "ref_externe", "titre", "prix")
# Nombres décimaux : la virgule française est acceptée (« 89,5 »).
COLONNES_DECIMALES = ("prix", "prix_promo")


class ErreurFichier(ValueError):
    """Le fichier entier est illisible (format, encodage, taille, colonnes)."""


class LigneImport(BaseModel):
    """Une offre telle que le prestataire la décrit (une ligne CSV ou un objet JSON)."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="ignore")

    type_offre: Literal["sejour", "activite"]
    ref_externe: str = Field(min_length=1, max_length=100)
    titre: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=10)
    localisation: str = Field(min_length=2, max_length=255)
    prix: float = Field(gt=0, description="Prix en DT : par nuit (séjour) ou par personne")
    prix_promo: float | None = None
    promo_debut: date | None = None
    promo_fin: date | None = None
    # Séjour
    type_hebergement: Literal["hotel", "riad", "maison_hotes", "appartement"] | None = None
    etoiles: int | None = Field(default=None, ge=1, le=5)
    capacite: int | None = Field(default=None, gt=0, le=50)
    equipements: str | None = None
    # Activité
    duree: int | None = Field(default=None, gt=0, description="Minutes")
    categorie: str | None = Field(default=None, max_length=100)

    @model_validator(mode="after")
    def _regles_metier(self):
        erreurs = []
        if self.type_offre == "sejour":
            if self.type_hebergement is None:
                erreurs.append(
                    "« type_hebergement » obligatoire pour un séjour ("
                    + ", ".join(TYPES_HEBERGEMENT) + ")"
                )
            if self.capacite is None:
                erreurs.append("« capacite » obligatoire pour un séjour")
        else:
            if self.duree is None:
                erreurs.append("« duree » (en minutes) obligatoire pour une activité")
            if not self.categorie:
                erreurs.append("« categorie » obligatoire pour une activité")
        erreurs += verifier_promo(self.prix, self.prix_promo, self.promo_debut, self.promo_fin)
        if erreurs:
            raise ValueError(" ; ".join(erreurs))
        return self


class ErreurLigne(BaseModel):
    ligne: int
    ref_externe: str | None = None
    messages: list[str]


# ---------------------------------------------------------------------------
# Lecture du fichier
# ---------------------------------------------------------------------------

def _sans_vides(donnees: dict[str, Any]) -> dict[str, Any]:
    """Une cellule vide vaut « non renseigné » (et non une chaîne vide)."""
    return {
        cle.strip(): valeur
        for cle, valeur in donnees.items()
        if cle and valeur is not None and not (isinstance(valeur, str) and not valeur.strip())
    }


def _lire_csv(texte: str) -> list[tuple[int, dict[str, Any]]]:
    premiere_ligne = texte.split("\n", 1)[0]
    # Excel en français enregistre avec « ; » : on suit le séparateur de l'en-tête.
    separateur = ";" if premiere_ligne.count(";") > premiere_ligne.count(",") else ","
    lecteur = csv.DictReader(io.StringIO(texte), delimiter=separateur)
    entetes = [e.strip() for e in (lecteur.fieldnames or [])]
    manquantes = [c for c in COLONNES_OBLIGATOIRES if c not in entetes]
    if manquantes:
        raise ErreurFichier(
            "colonnes manquantes dans l'en-tête : " + ", ".join(manquantes)
            + " (téléchargez le modèle de fichier)"
        )
    lignes = []
    for brute in lecteur:
        donnees = _sans_vides({(k or ""): v for k, v in brute.items()})
        if not donnees:
            continue  # ligne vide
        for colonne in COLONNES_DECIMALES:
            if isinstance(donnees.get(colonne), str):
                donnees[colonne] = donnees[colonne].replace(",", ".").replace(" ", "")
        # `line_num` = ligne physique du fichier (en-tête = ligne 1), comme dans un tableur.
        lignes.append((lecteur.line_num, donnees))
    return lignes


def _lire_json(texte: str) -> list[tuple[int, dict[str, Any] | Any]]:
    try:
        contenu = json.loads(texte)
    except json.JSONDecodeError as exc:
        raise ErreurFichier(f"JSON invalide (ligne {exc.lineno}, colonne {exc.colno})") from exc
    if isinstance(contenu, dict) and isinstance(contenu.get("offres"), list):
        contenu = contenu["offres"]
    if not isinstance(contenu, list):
        raise ErreurFichier("le JSON doit être une liste d'offres, ou un objet {\"offres\": [...]}")
    return [
        (numero, _sans_vides(element) if isinstance(element, dict) else element)
        for numero, element in enumerate(contenu, start=1)
    ]


def lire_fichier(contenu: bytes, nom_fichier: str) -> list[tuple[int, Any]]:
    """Découpe le fichier en `(numéro de ligne, données)`. Lève `ErreurFichier`."""
    if len(contenu) > TAILLE_MAX_OCTETS:
        raise ErreurFichier("fichier trop volumineux (1 Mo au maximum)")
    try:
        texte = contenu.decode("utf-8-sig")  # le BOM d'Excel est retiré
    except UnicodeDecodeError as exc:
        raise ErreurFichier("encodage non pris en charge : enregistrez le fichier en UTF-8") from exc
    nom = (nom_fichier or "").lower()
    if nom.endswith(".json"):
        lignes = _lire_json(texte)
    elif nom.endswith(".csv"):
        lignes = _lire_csv(texte)
    else:
        raise ErreurFichier("format non pris en charge : fichier .csv ou .json attendu")
    if not lignes:
        raise ErreurFichier("le fichier ne contient aucune offre")
    if len(lignes) > MAX_LIGNES:
        raise ErreurFichier(f"trop de lignes ({len(lignes)}) : {MAX_LIGNES} au maximum par fichier")
    return lignes


# ---------------------------------------------------------------------------
# Contrôle ligne par ligne
# ---------------------------------------------------------------------------

def _nombre(valeur: Any) -> str:
    """« 0 » plutôt que « 0.0 » dans les messages."""
    return f"{valeur:g}" if isinstance(valeur, float) else str(valeur)


def _message(erreur: dict[str, Any]) -> list[str]:
    """Traduit une erreur Pydantic en phrase française lisible par un prestataire."""
    champ = ".".join(str(x) for x in erreur.get("loc", ()))
    genre, ctx = erreur["type"], erreur.get("ctx") or {}
    if genre == "value_error":
        return str(erreur["msg"]).removeprefix("Value error, ").split(" ; ")
    if genre == "missing":
        return [f"champ « {champ} » obligatoire"]
    if genre in ("float_parsing", "float_type"):
        return [f"« {champ} » doit être un nombre"]
    if genre in ("int_parsing", "int_type", "int_from_float"):
        return [f"« {champ} » doit être un nombre entier"]
    if genre == "greater_than":
        return [f"« {champ} » doit être supérieur à {_nombre(ctx.get('gt'))}"]
    if genre == "greater_than_equal":
        return [f"« {champ} » doit être au moins {_nombre(ctx.get('ge'))}"]
    if genre == "less_than_equal":
        return [f"« {champ} » doit être au plus {_nombre(ctx.get('le'))}"]
    if genre.startswith("date"):
        return [f"« {champ} » doit être une date au format AAAA-MM-JJ"]
    if genre == "string_too_short":
        return [f"« {champ} » trop court ({ctx.get('min_length')} caractères au minimum)"]
    if genre == "string_too_long":
        return [f"« {champ} » trop long ({ctx.get('max_length')} caractères au maximum)"]
    if genre == "literal_error":
        return [f"« {champ} » doit valoir : {ctx.get('expected')}"]
    return [f"« {champ} » invalide"]


def valider_lignes(
    lignes: list[tuple[int, Any]],
) -> tuple[list[tuple[int, LigneImport]], list[ErreurLigne]]:
    """Sépare les lignes valides des lignes erronées (avec leurs messages)."""
    valides: list[tuple[int, LigneImport]] = []
    erreurs: list[ErreurLigne] = []
    # Une référence = une offre du prestataire, quel que soit son type (clé de la file du lot 1).
    deja_vues: dict[str, int] = {}
    for numero, donnees in lignes:
        if not isinstance(donnees, dict):
            erreurs.append(ErreurLigne(ligne=numero, messages=["une offre doit être un objet JSON"]))
            continue
        ref = str(donnees.get("ref_externe")) if donnees.get("ref_externe") is not None else None
        try:
            ligne = LigneImport.model_validate(donnees)
        except ValidationError as exc:
            messages = [m for e in exc.errors() for m in _message(e)]
            erreurs.append(ErreurLigne(ligne=numero, ref_externe=ref, messages=messages))
            continue
        cle = ligne.ref_externe
        if cle in deja_vues:
            erreurs.append(
                ErreurLigne(
                    ligne=numero,
                    ref_externe=ref,
                    messages=[f"référence « {ligne.ref_externe} » déjà utilisée ligne {deja_vues[cle]}"],
                )
            )
            continue
        deja_vues[cle] = numero
        valides.append((numero, ligne))
    return valides, erreurs


# ---------------------------------------------------------------------------
# Conversion vers le contrat commun
# ---------------------------------------------------------------------------

def vers_offre_normalisee(
    ligne: LigneImport, source_id: int, collecte_le: datetime | None = None
) -> OffreNormalisee:
    details: dict[str, Any] = {
        "description": ligne.description,
        "localisation": ligne.localisation,
    }
    if ligne.type_offre == "sejour":
        # Noms des détails attendus par le pipeline du lot 1 (`pipeline.CHAMPS_REQUIS`, `_colonnes`).
        details |= {
            "type": ligne.type_hebergement,
            "etoiles": ligne.etoiles,
            "capacite": ligne.capacite,
            "equipements": ligne.equipements,
        }
    else:
        details |= {"duree": ligne.duree, "categorie": ligne.categorie}
    return OffreNormalisee(
        type_offre=ligne.type_offre,
        source_id=source_id,
        ref_externe=ligne.ref_externe,
        source_url=None,  # le partenaire publie directement : pas de page d'origine
        titre=ligne.titre,
        ville=ville_de_localisation(ligne.localisation),
        prix_dt=ligne.prix,
        prix_promo_dt=ligne.prix_promo,
        promo_debut=ligne.promo_debut,
        promo_fin=ligne.promo_fin,
        valide_jusqu_au=None,
        details=details,
        collecte_le=collecte_le or datetime.now(UTC),
    )


class ConnecteurPartenaireImport:
    """Connecteur du canal « partenaire » (interface `Connecteur` du lot 1).

    Les lignes rejetées restent disponibles dans `self.erreurs` après `collecter`."""

    canal: Literal["partenaire"] = "partenaire"

    def __init__(self, lignes: list[tuple[int, Any]]):
        self.lignes = lignes
        self.erreurs: list[ErreurLigne] = []

    @classmethod
    def depuis_fichier(cls, contenu: bytes, nom_fichier: str) -> "ConnecteurPartenaireImport":
        return cls(lire_fichier(contenu, nom_fichier))

    def collecter(self, source) -> list[OffreNormalisee]:
        valides, self.erreurs = valider_lignes(self.lignes)
        maintenant = datetime.now(UTC)
        return [vers_offre_normalisee(ligne, source.id, maintenant) for _, ligne in valides]


# ---------------------------------------------------------------------------
# Modèles de fichier téléchargeables
# ---------------------------------------------------------------------------

EXEMPLES: list[dict[str, Any]] = [
    {
        "type_offre": "sejour",
        "ref_externe": "HOT-001",
        "titre": "Dar Jerba — chambre double vue mer",
        "description": "Maison d'hôtes au calme, petit-déjeuner compris, à 5 minutes de la plage.",
        "localisation": "Djerba, Houmt Souk",
        "prix": 180,
        "prix_promo": 150,
        "promo_debut": "2026-12-01",
        "promo_fin": "2026-12-20",
        "type_hebergement": "maison_hotes",
        "etoiles": 3,
        "capacite": 2,
        "equipements": "wifi,climatisation,piscine",
    },
    {
        "type_offre": "activite",
        "ref_externe": "ACT-001",
        "titre": "Balade en quad au coucher du soleil",
        "description": "Deux heures de quad dans les dunes avec guide, thé à la menthe offert.",
        "localisation": "Douz",
        "prix": 95,
        "duree": 120,
        "categorie": "Aventure",
    },
]


def modele_csv() -> str:
    tampon = io.StringIO()
    ecrivain = csv.DictWriter(tampon, fieldnames=COLONNES, lineterminator="\n")
    ecrivain.writeheader()
    for exemple in EXEMPLES:
        ecrivain.writerow(exemple)
    return tampon.getvalue()


def modele_json() -> str:
    return json.dumps({"offres": EXEMPLES}, ensure_ascii=False, indent=2)
