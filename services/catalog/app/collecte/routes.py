"""Routes admin du socle de collecte (lot 1), sous `/api/v1/collecte` (rôle admin obligatoire).

Elles servent la page « Sources & collectes » de l'admin (lot 5) :
- registre des sources : lister, ajouter, modifier (activer, fréquence, preuve d'autorisation) ;
- lancer une collecte maintenant, voir l'historique des collectes ;
- file d'attente : lister les offres importées, valider (publier) ou rejeter avec un motif.
"""

from datetime import date
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session
from voyara_common.auth import require_admin

from app.collecte.modeles import Collecte, OffreImportee, SourceDonneesModele
from app.collecte.pipeline import publier, rejeter
from app.collecte.planificateur import executer_source
from app.database import get_db

collecte_router = APIRouter(prefix="/collecte", tags=["Collecte des offres (admin)"],
                            dependencies=[Depends(require_admin)])

Canal = Literal["partenaire", "api", "scraping"]
MOTS_SECRETS = ("cle", "key", "token", "secret", "password", "mot_de_passe")


def verifier_sans_secret(configuration: dict[str, Any]) -> dict[str, Any]:
    """Une clé ne se stocke jamais en base : seulement le NOM de sa variable d'environnement (`cle_env`)."""
    suspects = [k for k in configuration if k != "cle_env" and any(m in k.lower() for m in MOTS_SECRETS)]
    if suspects:
        raise ValueError(f"secret interdit dans la configuration ({', '.join(suspects)}) : utiliser "
                         "« cle_env » avec le nom de la variable d'environnement")
    return configuration
Confiance = Literal["auto", "manuelle"]


class SourceEcriture(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nom: str = Field(..., min_length=2, max_length=150)
    canal: Canal
    url: str | None = Field(None, max_length=2000)
    prestataire_id: int | None = None
    configuration: dict[str, Any] = Field(default_factory=dict)
    frequence_min: int = Field(1440, ge=15, le=7 * 1440)
    preuve_autorisation: str | None = Field(None, max_length=2000)
    autorisation_le: date | None = None
    actif: bool = True
    confiance: Confiance = "manuelle"

    @field_validator("configuration")
    @classmethod
    def _sans_secret(cls, v: dict[str, Any]) -> dict[str, Any]:
        return verifier_sans_secret(v)


class SourceModification(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str | None = Field(None, max_length=2000)
    configuration: dict[str, Any] | None = None
    frequence_min: int | None = Field(None, ge=15, le=7 * 1440)
    preuve_autorisation: str | None = Field(None, max_length=2000)
    autorisation_le: date | None = None
    actif: bool | None = None
    confiance: Confiance | None = None

    @field_validator("configuration")
    @classmethod
    def _sans_secret(cls, v: dict[str, Any] | None) -> dict[str, Any] | None:
        return None if v is None else verifier_sans_secret(v)


def _source(s: SourceDonneesModele) -> dict[str, Any]:
    return {c: getattr(s, c) for c in ("id", "nom", "canal", "url", "prestataire_id", "configuration",
                                       "frequence_min", "preuve_autorisation", "autorisation_le", "actif",
                                       "confiance", "dernier_passage", "prochain_passage", "cree_le")}


def _collecte(c: Collecte) -> dict[str, Any]:
    return {k: getattr(c, k) for k in ("id", "source_id", "debut", "fin", "statut", "lues", "creees",
                                       "mises_a_jour", "en_attente", "rejetees", "doublons", "expirees", "erreur")}


def _importee(o: OffreImportee) -> dict[str, Any]:
    return {"id": o.id, "source_id": o.source_id, "collecte_id": o.collecte_id, "type_offre": o.type_offre,
            "ref_externe": o.ref_externe, "etat": o.etat, "motif_rejet": o.motif_rejet, "offre_id": o.offre_id,
            "titre": o.donnees.get("titre"), "prix_dt": o.donnees.get("prix_dt"),
            "source_url": o.donnees.get("source_url"), "collecte_le": o.donnees.get("collecte_le"),
            "donnees": o.donnees, "maj_le": o.maj_le}


def _trouver_source(db: Session, source_id: int) -> SourceDonneesModele:
    s = db.get(SourceDonneesModele, source_id)
    if s is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source inconnue.")
    return s


# --------------------------------------------------------------------------- sources


@collecte_router.get("/sources")
def lister_sources(db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    return [_source(s) for s in db.scalars(select(SourceDonneesModele).order_by(SourceDonneesModele.id))]


@collecte_router.post("/sources", status_code=status.HTTP_201_CREATED)
def ajouter_source(corps: SourceEcriture, db: Session = Depends(get_db)) -> dict[str, Any]:
    if db.scalar(select(SourceDonneesModele.id).where(SourceDonneesModele.nom == corps.nom)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Une source porte déjà ce nom.")
    source = SourceDonneesModele(**corps.model_dump())
    db.add(source)
    db.commit()
    return _source(source)


@collecte_router.patch("/sources/{source_id}")
def modifier_source(source_id: int, corps: SourceModification, db: Session = Depends(get_db)) -> dict[str, Any]:
    source = _trouver_source(db, source_id)
    for champ, valeur in corps.model_dump(exclude_unset=True).items():
        setattr(source, champ, valeur)
    db.commit()
    return _source(source)


@collecte_router.post("/sources/{source_id}/lancer")
def lancer_source(source_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Collecte maintenant (bouton « Lancer maintenant ») ; même chemin que la collecte planifiée."""
    collecte = executer_source(db, _trouver_source(db, source_id))
    db.commit()
    return _collecte(collecte)


# --------------------------------------------------------------------------- collectes


@collecte_router.get("/collectes")
def lister_collectes(source_id: int | None = None, limite: int = Query(50, ge=1, le=500),
                     db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    stmt = select(Collecte).order_by(Collecte.debut.desc(), Collecte.id.desc()).limit(limite)
    if source_id is not None:
        stmt = stmt.where(Collecte.source_id == source_id)
    return [_collecte(c) for c in db.scalars(stmt)]


# --------------------------------------------------------------------------- file d'attente


@collecte_router.get("/offres-importees")
def lister_offres_importees(etat: Literal["en_attente", "publiee", "rejetee", "doublon"] | None = None,
                            source_id: int | None = None, limite: int = Query(100, ge=1, le=500),
                            db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    stmt = select(OffreImportee).order_by(OffreImportee.maj_le.desc(), OffreImportee.id.desc()).limit(limite)
    if etat:
        stmt = stmt.where(OffreImportee.etat == etat)
    if source_id is not None:
        stmt = stmt.where(OffreImportee.source_id == source_id)
    return [_importee(o) for o in db.scalars(stmt)]


class Rejet(BaseModel):
    model_config = ConfigDict(extra="forbid")
    motif: str = Field(..., min_length=3, max_length=500)


def _en_attente(db: Session, offre_id: int) -> OffreImportee:
    o = db.get(OffreImportee, offre_id)
    if o is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Offre importée inconnue.")
    if o.etat != "en_attente":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Offre déjà traitée (état : {o.etat}).")
    return o


@collecte_router.post("/offres-importees/{offre_id}/valider")
def valider_offre(offre_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    o = _en_attente(db, offre_id)
    publier(db, o)  # une catégorie inconnue la passe en « rejetee » avec le motif
    db.commit()
    return _importee(o)


@collecte_router.post("/offres-importees/{offre_id}/rejeter")
def rejeter_offre(offre_id: int, corps: Rejet, db: Session = Depends(get_db)) -> dict[str, Any]:
    o = _en_attente(db, offre_id)
    rejeter(o, corps.motif)
    db.commit()
    return _importee(o)

