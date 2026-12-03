"""Routes du flux des partenaires (collecte, lot 3), sous `/api/v1/prestataire`.

Espace prestataire (JWT, tout utilisateur connecté) :
- `GET  /prestataire/import/modele?format=csv|json` : modèle de fichier, avec un séjour et une activité ;
- `POST /prestataire/import` : fichier .csv ou .json → rapport ligne par ligne ;
- `POST /prestataire/offres` : une ou plusieurs offres en JSON (formulaire « Proposer un séjour ») ;
- `GET  /prestataire/offres-importees` : mes offres envoyées, avec leur état et le motif d'un rejet ;
- `GET|POST /prestataire/cles`, `DELETE /prestataire/cles/{id}` : clés d'API ;
- `PATCH /prestataire/activities/{id}/promo` : promotion datée sur une de mes activités.

API du partenaire (en-tête `X-Api-Key`, sans JWT) :
- `POST /prestataire/api/offres` : même format et mêmes contrôles que l'import JSON ;
- `GET  /prestataire/api/offres` : état de mes offres, pour la synchronisation.

Toutes les offres passent par `partenaires.importer`, donc par le pipeline et la file du lot 1.
"""

from datetime import datetime
from typing import Any, Literal

from fastapi import (
    APIRouter,
    Body,
    Depends,
    File,
    HTTPException,
    Query,
    UploadFile,
    status,
)
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload
from voyara_common.auth import TokenIdentity, get_current_identity

from app.collecte.connecteurs.partenaire_import import (
    MAX_LIGNES,
    TAILLE_MAX_OCTETS,
    ErreurFichier,
    lire_fichier,
    modele_csv,
    modele_json,
)
from app.collecte.modeles import CleApiPrestataire
from app.collecte.partenaires import (
    RapportImport,
    creer_cle,
    importer,
    offres_du_prestataire,
    prestataire_par_cle,
)
from app.collecte.pipeline import maintenant
from app.database import get_db
from app.models import Activity
from app.promotions import PromoIn, verifier_promo
from app.schemas import ActivityRead

partenaires_router = APIRouter(prefix="/prestataire", tags=["Espace prestataire — flux des partenaires"])


def _lignes_json(offres: Any) -> list[tuple[int, Any]]:
    """Corps JSON (liste, ou {"offres": [...]}) → lignes numérotées, cellules vides retirées."""
    if isinstance(offres, dict):
        offres = offres.get("offres", [offres])
    if not isinstance(offres, list) or not offres:
        raise HTTPException(status_code=422, detail='Corps attendu : {"offres": [...]} non vide')
    if len(offres) > MAX_LIGNES:
        raise HTTPException(status_code=422, detail=f"{MAX_LIGNES} offres au maximum par envoi")
    return [(n, {k: v for k, v in o.items() if v not in (None, "")} if isinstance(o, dict) else o)
            for n, o in enumerate(offres, start=1)]


def _importer(db: Session, prestataire_id: int, lignes: list[tuple[int, Any]]) -> RapportImport:
    rapport = importer(db, prestataire_id, lignes)
    db.commit()
    return rapport


# --------------------------------------------------------------------------- import et formulaire


@partenaires_router.get("/import/modele")
def modele_import(format: Literal["csv", "json"] = Query("csv")) -> Response:
    """Modèle de fichier d'import, avec un séjour et une activité d'exemple."""
    if format == "json":
        contenu, media = modele_json(), "application/json"
    else:
        # BOM : Excel ouvre alors le fichier en UTF-8 (accents et arabe corrects).
        contenu, media = "﻿" + modele_csv(), "text/csv"
    return Response(content=contenu.encode("utf-8"), media_type=f"{media}; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="modele-offres-voyara.{format}"'})


@partenaires_router.post("/import", response_model=RapportImport)
async def importer_fichier(
    fichier: UploadFile = File(...),
    identite: TokenIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> RapportImport:
    """Fichier .csv ou .json d'offres : les lignes valides entrent dans la file (ou mettent à jour une offre
    déjà validée), les autres sont listées avec leur motif."""
    contenu = await fichier.read(TAILLE_MAX_OCTETS + 1)
    try:
        lignes = lire_fichier(contenu, fichier.filename or "")
    except ErreurFichier as exc:
        raise HTTPException(status_code=422, detail=f"Fichier refusé : {exc}") from exc
    return _importer(db, int(identite.user_id), lignes)


@partenaires_router.post("/offres", response_model=RapportImport)
def envoyer_offres(
    corps: list[Any] | dict[str, Any] = Body(...),
    identite: TokenIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> RapportImport:
    """Une ou plusieurs offres en JSON (formulaire de l'Espace prestataire), mêmes règles que l'import."""
    return _importer(db, int(identite.user_id), _lignes_json(corps))


@partenaires_router.get("/offres-importees")
def mes_offres_importees(
    identite: TokenIdentity = Depends(get_current_identity), db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    return offres_du_prestataire(db, int(identite.user_id))


# --------------------------------------------------------------------------- promotion d'une activité


@partenaires_router.patch("/activities/{activity_id}/promo", response_model=ActivityRead)
def promo_de_mon_activite(
    activity_id: int,
    corps: PromoIn,
    identite: TokenIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> Activity:
    """Pose (ou retire, champs à null) une promotion datée. Autorisé quel que soit le statut : une promo
    ne change que le prix, pas le contenu modéré."""
    activite = db.get(Activity, activity_id)
    if activite is None or activite.prestataire_id != int(identite.user_id):
        raise HTTPException(status_code=404, detail="Activité introuvable")
    erreurs = verifier_promo(activite.prix, corps.prix_promo, corps.promo_debut, corps.promo_fin)
    if erreurs:
        raise HTTPException(status_code=422, detail=" ; ".join(erreurs))
    activite.prix_promo, activite.promo_debut, activite.promo_fin = corps.prix_promo, corps.promo_debut, corps.promo_fin
    db.commit()
    return db.scalar(select(Activity).options(joinedload(Activity.category)).where(Activity.id == activity_id))


# --------------------------------------------------------------------------- clés d'API


class CleIn(BaseModel):
    nom: str = Field(min_length=1, max_length=100, description="Ex. « Synchro site agence »")


class CleRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    nom: str
    prefixe: str
    cree_le: datetime
    derniere_utilisation: datetime | None = None
    revoquee_le: datetime | None = None


class CleCreee(CleRead):
    cle: str  # montrée UNE seule fois : seule son empreinte est stockée


@partenaires_router.get("/cles", response_model=list[CleRead])
def mes_cles(identite: TokenIdentity = Depends(get_current_identity), db: Session = Depends(get_db)):
    return db.scalars(select(CleApiPrestataire).where(CleApiPrestataire.prestataire_id == int(identite.user_id))
                      .order_by(CleApiPrestataire.id.desc())).all()


@partenaires_router.post("/cles", response_model=CleCreee, status_code=status.HTTP_201_CREATED)
def creer_ma_cle(corps: CleIn, identite: TokenIdentity = Depends(get_current_identity),
                 db: Session = Depends(get_db)) -> CleCreee:
    enregistrement, cle = creer_cle(db, int(identite.user_id), corps.nom)
    db.commit()
    return CleCreee(**CleRead.model_validate(enregistrement).model_dump(), cle=cle)


@partenaires_router.delete("/cles/{cle_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoquer_ma_cle(cle_id: int, identite: TokenIdentity = Depends(get_current_identity),
                    db: Session = Depends(get_db)) -> None:
    cle = db.get(CleApiPrestataire, cle_id)
    if cle is None or cle.prestataire_id != int(identite.user_id):
        raise HTTPException(status_code=404, detail="Clé introuvable")
    if cle.revoquee_le is None:
        cle.revoquee_le = maintenant()
        db.commit()


# --------------------------------------------------------------------------- API du partenaire (X-Api-Key)


@partenaires_router.post("/api/offres", response_model=RapportImport)
def api_envoyer_offres(
    corps: list[Any] | dict[str, Any] = Body(
        ..., examples=[{"offres": [{"type_offre": "sejour", "ref_externe": "HOT-001"}]}]),
    prestataire_id: int = Depends(prestataire_par_cle),
    db: Session = Depends(get_db),
) -> RapportImport:
    """Poussée automatique par le système du partenaire (en-tête `X-Api-Key`)."""
    return _importer(db, prestataire_id, _lignes_json(corps))


@partenaires_router.get("/api/offres")
def api_etat_des_offres(prestataire_id: int = Depends(prestataire_par_cle),
                        db: Session = Depends(get_db)) -> dict[str, Any]:
    """État des offres du partenaire (référence, état, motif), pour sa synchronisation."""
    return {"offres": offres_du_prestataire(db, prestataire_id)}
