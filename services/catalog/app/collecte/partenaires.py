"""Flux des partenaires (collecte, lot 3) : un prestataire publie lui-même ses offres.

Trois entrées, un seul chemin :

- import d'un fichier CSV/JSON depuis l'Espace prestataire ;
- une offre saisie dans le formulaire de l'Espace prestataire (un import d'une ligne) ;
- l'API du prestataire (`POST /prestataire/api/offres`, clé `X-Api-Key`).

Chaque prestataire a **sa source** dans le registre du lot 1 (`sources_donnees`, canal `partenaire`,
`prestataire_id`), créée à son premier envoi. Les lignes valides deviennent des `OffreNormalisee` et
passent par le **pipeline du lot 1** (contrôles, doublons entre canaux, file `offres_importees`,
publication) : c'est la même modération que pour les autres canaux. Une source en confiance
« manuelle » (par défaut) envoie ses nouvelles offres dans la file d'attente de l'admin (lot 5) ; une
offre déjà validée est mise à jour directement (prix, promotion), sans repasser par la file.

Chaque envoi laisse une ligne `collectes` (journal visible par l'admin) et renvoie au prestataire un
rapport ligne par ligne : erreurs du fichier, puis motifs de rejet ou de doublon du pipeline.
"""

import hashlib
import secrets
from datetime import datetime
from typing import Any

from fastapi import Depends, Header, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.collecte.connecteurs.partenaire_import import (
    ConnecteurPartenaireImport,
    ErreurLigne,
)
from app.collecte.contrat import OffreNormalisee
from app.collecte.modeles import (
    CleApiPrestataire,
    Collecte,
    OffreImportee,
    SourceDonneesModele,
)
from app.collecte.pipeline import maintenant, traiter
from app.database import get_db
from app.models import Category

MAX_CLES_ACTIVES = 5
PREFIXE_CLE = "vya_"


class RapportImport(BaseModel):
    lues: int
    creees: int  # publiées pour la première fois (source en confiance « auto »)
    mises_a_jour: int  # offres déjà validées, mises à jour
    en_attente: int  # nouvelles offres, en attente de validation par l'admin
    rejetees: int
    doublons: int
    erreurs: list[ErreurLigne]


# --------------------------------------------------------------------------- source du prestataire


def source_du_prestataire(db: Session, prestataire_id: int) -> SourceDonneesModele:
    """Source `partenaire` du prestataire, créée à son premier envoi (validation admin par défaut)."""
    source = db.scalar(select(SourceDonneesModele).where(
        SourceDonneesModele.canal == "partenaire", SourceDonneesModele.prestataire_id == prestataire_id))
    if source is None:
        source = SourceDonneesModele(nom=f"Prestataire n° {prestataire_id}", canal="partenaire",
                                     prestataire_id=prestataire_id, configuration={}, confiance="manuelle",
                                     actif=True)
        db.add(source)
        db.flush()
    return source


def _categories_exactes(db: Session, offres: list[OffreNormalisee], numeros: dict[str, int],
                        erreurs: list[ErreurLigne]) -> list[OffreNormalisee]:
    """Catégorie d'activité désignée par son nom, sans tenir compte de la casse → nom exact du catalogue
    (le pipeline compare au nom exact). Catégorie inconnue → erreur sur la ligne, avec la liste."""
    noms = list(db.scalars(select(Category.nom)))
    par_cle = {n.lower(): n for n in noms}
    sortie = []
    for offre in offres:
        if offre.type_offre != "activite":
            sortie.append(offre)
            continue
        exact = par_cle.get(str(offre.details.get("categorie", "")).lower())
        if exact is None:
            erreurs.append(ErreurLigne(ligne=numeros.get(offre.ref_externe, 0), ref_externe=offre.ref_externe,
                                       messages=[(f"catégorie « {offre.details.get('categorie')} » inconnue "
                                                  f"(catégories : {', '.join(sorted(noms))})")]))
            continue
        sortie.append(offre.model_copy(update={"details": offre.details | {"categorie": exact}}))
    return sortie


def _types_coherents(db: Session, source: SourceDonneesModele, offres: list[OffreNormalisee],
                     numeros: dict[str, int], erreurs: list[ErreurLigne]) -> list[OffreNormalisee]:
    """Une référence désigne toujours la même offre : la réutiliser pour un autre type est refusé."""
    deja = dict(db.execute(select(OffreImportee.ref_externe, OffreImportee.type_offre).where(
        OffreImportee.source_id == source.id,
        OffreImportee.ref_externe.in_([o.ref_externe for o in offres]))).all())
    sortie = []
    for offre in offres:
        ancien = deja.get(offre.ref_externe)
        if ancien is not None and ancien != offre.type_offre:
            erreurs.append(ErreurLigne(ligne=numeros.get(offre.ref_externe, 0), ref_externe=offre.ref_externe,
                                       messages=[(f"référence « {offre.ref_externe} » déjà utilisée pour "
                                                  f"un(e) {ancien}")]))
            continue
        sortie.append(offre)
    return sortie


def importer(db: Session, prestataire_id: int, lignes: list[tuple[int, Any]],
             instant: datetime | None = None) -> RapportImport:
    """Contrôle les lignes, fait passer les valides par le pipeline du lot 1, journalise l'envoi et rend
    le rapport ligne par ligne. Une ligne erronée n'empêche pas les autres. Ne valide pas la transaction."""
    instant = instant or maintenant()
    source = source_du_prestataire(db, prestataire_id)
    connecteur = ConnecteurPartenaireImport(lignes)
    offres = connecteur.collecter(source)
    erreurs = list(connecteur.erreurs)
    numeros = {str(d.get("ref_externe")): n for n, d in lignes if isinstance(d, dict)}
    offres = _categories_exactes(db, offres, numeros, erreurs)
    offres = _types_coherents(db, source, offres, numeros, erreurs)

    collecte = Collecte(source_id=source.id, debut=instant, statut="en_cours")
    db.add(collecte)
    db.flush()
    with db.begin_nested():  # tout ou rien pour les offres valides de cet envoi
        bilan = traiter(db, source, offres, collecte.id, instant)

    # Motifs du pipeline (contrôles de base, doublon d'une autre source ou du catalogue), par ligne.
    if offres:
        refusees = db.execute(select(OffreImportee.ref_externe, OffreImportee.etat, OffreImportee.motif_rejet).where(
            OffreImportee.source_id == source.id, OffreImportee.collecte_id == collecte.id,
            OffreImportee.etat.in_(("rejetee", "doublon")))).all()
        for ref, etat, motif in refusees:
            prefixe = "doublon : " if etat == "doublon" else ""
            erreurs.append(ErreurLigne(ligne=numeros.get(ref, 0), ref_externe=ref, messages=[prefixe + (motif or etat)]))
    erreurs.sort(key=lambda e: e.ligne)

    rejetees = len(erreurs) - bilan.doublons
    collecte.lues, collecte.creees, collecte.mises_a_jour = len(lignes), bilan.creees, bilan.mises_a_jour
    collecte.en_attente, collecte.rejetees, collecte.doublons = bilan.en_attente, rejetees, bilan.doublons
    collecte.statut, collecte.fin = "ok", maintenant()
    source.dernier_passage = instant
    db.flush()
    return RapportImport(lues=len(lignes), creees=bilan.creees, mises_a_jour=bilan.mises_a_jour,
                         en_attente=bilan.en_attente, rejetees=rejetees, doublons=bilan.doublons, erreurs=erreurs)


def offres_du_prestataire(db: Session, prestataire_id: int, limite: int = 500) -> list[dict[str, Any]]:
    """Offres envoyées par le prestataire, avec leur état (en attente, publiée, rejetée, doublon) et le motif."""
    source = db.scalar(select(SourceDonneesModele).where(
        SourceDonneesModele.canal == "partenaire", SourceDonneesModele.prestataire_id == prestataire_id))
    if source is None:
        return []
    lignes = db.scalars(select(OffreImportee).where(OffreImportee.source_id == source.id)
                        .order_by(OffreImportee.maj_le.desc(), OffreImportee.id.desc()).limit(limite))
    return [{"id": o.id, "type_offre": o.type_offre, "ref_externe": o.ref_externe, "etat": o.etat,
             "motif_rejet": o.motif_rejet, "offre_id": o.offre_id, "titre": o.donnees.get("titre"),
             "prix_dt": o.donnees.get("prix_dt"), "prix_promo_dt": o.donnees.get("prix_promo_dt"),
             "promo_debut": o.donnees.get("promo_debut"), "promo_fin": o.donnees.get("promo_fin"),
             "maj_le": o.maj_le} for o in lignes]


# --------------------------------------------------------------------------- clés d'API


def empreinte_cle(cle: str) -> str:
    return hashlib.sha256(cle.encode("utf-8")).hexdigest()


def generer_cle() -> str:
    """Clé aléatoire de 256 bits, préfixée pour être reconnaissable (scanners de secrets)."""
    return PREFIXE_CLE + secrets.token_urlsafe(32)


def creer_cle(db: Session, prestataire_id: int, nom: str) -> tuple[CleApiPrestataire, str]:
    """Nouvelle clé ; la valeur en clair n'est renvoyée qu'ici, une seule fois."""
    actives = db.scalar(select(func.count(CleApiPrestataire.id)).where(
        CleApiPrestataire.prestataire_id == prestataire_id, CleApiPrestataire.revoquee_le.is_(None)))
    if (actives or 0) >= MAX_CLES_ACTIVES:
        raise HTTPException(status_code=409,
                            detail=f"{MAX_CLES_ACTIVES} clés actives au maximum : révoquez-en une d'abord")
    cle = generer_cle()
    enregistrement = CleApiPrestataire(prestataire_id=prestataire_id, nom=nom, prefixe=cle[:12],
                                       empreinte=empreinte_cle(cle))
    db.add(enregistrement)
    db.flush()
    return enregistrement, cle


def prestataire_par_cle(x_api_key: str | None = Header(default=None, alias="X-Api-Key"),
                        db: Session = Depends(get_db)) -> int:
    """Dépendance FastAPI : identifie le prestataire par sa clé d'API (en-tête `X-Api-Key`)."""
    if not x_api_key:
        raise HTTPException(status_code=401, detail="En-tête X-Api-Key manquant")
    cle = db.scalar(select(CleApiPrestataire).where(CleApiPrestataire.empreinte == empreinte_cle(x_api_key),
                                                   CleApiPrestataire.revoquee_le.is_(None)))
    if cle is None:
        raise HTTPException(status_code=401, detail="Clé d'API invalide ou révoquée")
    cle.derniere_utilisation = maintenant()
    db.commit()
    return cle.prestataire_id
