"""Flux des partenaires (collecte, lot 3) par les routes, de bout en bout sur le pipeline du lot 1.

import / formulaire / API → source « partenaire » du prestataire → file d'attente → validation par
l'admin (lot 5) → catalogue ; puis mises à jour directes d'une offre validée, clés d'API, promotions.
"""

import csv
import io
from datetime import date, timedelta

import pytest
from sqlalchemy import func, select
from voyara_common.auth import TokenIdentity, get_current_identity, require_admin
from voyara_common.internal import internal_headers

from app.collecte.connecteurs.partenaire_import import COLONNES
from app.collecte.modeles import (
    CleApiPrestataire,
    Collecte,
    OffreImportee,
    SourceDonneesModele,
)
from app.collecte.pipeline import maintenant
from app.collecte.planificateur import sources_a_lancer
from app.main import app
from app.models import Activity, Category, Stay

PRESTATAIRE = 501
AUTRE = 502
URL = "/api/v1/prestataire"


def connecte(user_id: int) -> None:
    app.dependency_overrides[get_current_identity] = lambda: TokenIdentity(user_id=user_id, role=2)


@pytest.fixture
def prestataire(client):
    connecte(PRESTATAIRE)
    return client


@pytest.fixture
def categorie(db) -> Category:
    c = Category(nom="Aventure lot 3")
    db.add(c)
    db.flush()
    return c


def sejour(ref: str, **champs) -> dict:
    return {"type_offre": "sejour", "ref_externe": ref, "titre": f"Dar Lot Trois {ref}",
            "description": "Maison d'hôtes de test, petit-déjeuner compris, au calme.",
            "localisation": "Tozeur, médina", "prix": 140, "type_hebergement": "maison_hotes",
            "capacite": 4, **champs}


def activite(ref: str, categorie: str = "aventure LOT 3", **champs) -> dict:
    return {"type_offre": "activite", "ref_externe": ref, "titre": f"Balade test {ref}",
            "description": "Deux heures dans les dunes avec un guide, thé offert.",
            "localisation": "Tozeur", "prix": 60, "duree": 120, "categorie": categorie, **champs}


def csv_de(lignes: list[dict]) -> bytes:
    tampon = io.StringIO()
    ecrivain = csv.DictWriter(tampon, fieldnames=COLONNES, lineterminator="\n")
    ecrivain.writeheader()
    ecrivain.writerows(lignes)
    return tampon.getvalue().encode("utf-8")


def importer_csv(client, lignes: list[dict]):
    return client.post(f"{URL}/import", files={"fichier": ("offres.csv", csv_de(lignes), "text/csv")})


def source_de(db, prestataire_id: int = PRESTATAIRE) -> SourceDonneesModele:
    return db.scalar(select(SourceDonneesModele).where(SourceDonneesModele.prestataire_id == prestataire_id))


def valider_par_l_admin(client, db, ref: str) -> None:
    ligne = db.scalar(select(OffreImportee).where(OffreImportee.source_id == source_de(db).id,
                                                  OffreImportee.ref_externe == ref))
    app.dependency_overrides[require_admin] = lambda: None
    r = client.post(f"/api/v1/collecte/offres-importees/{ligne.id}/valider")
    assert r.status_code == 200, r.text
    assert r.json()["etat"] == "publiee"


# --------------------------------------------------------------------------- import → file → validation


def test_import_entre_dans_la_file_avec_rapport_ligne_par_ligne(db, prestataire, categorie):
    promo = {"prix_promo": 110, "promo_debut": "2026-12-01", "promo_fin": "2026-12-31"}
    r = importer_csv(prestataire, [sejour("S-1", **promo), activite("A-1"), sejour("S-2", prix="")])
    assert r.status_code == 200, r.text
    rapport = r.json()
    assert (rapport["lues"], rapport["en_attente"], rapport["rejetees"], rapport["creees"]) == (3, 2, 1, 0)
    assert rapport["erreurs"][0]["ligne"] == 4  # ligne physique du fichier (en-tête = 1)
    assert rapport["erreurs"][0]["messages"] == ["champ « prix » obligatoire"]

    source = source_de(db)
    assert (source.canal, source.confiance, source.nom) == ("partenaire", "manuelle", f"Prestataire n° {PRESTATAIRE}")
    collecte = db.scalar(select(Collecte).where(Collecte.source_id == source.id))
    assert (collecte.statut, collecte.lues, collecte.en_attente, collecte.rejetees) == ("ok", 3, 2, 1)
    # Rien n'est visible des voyageurs avant la validation de l'admin.
    assert db.scalar(select(Stay).where(Stay.ref_externe == "S-1")) is None

    valider_par_l_admin(prestataire, db, "S-1")
    valider_par_l_admin(prestataire, db, "A-1")
    stay = db.scalar(select(Stay).where(Stay.source_id == source.id, Stay.ref_externe == "S-1"))
    assert (stay.nom, stay.type, stay.prix_nuit, stay.prix_promo) == ("Dar Lot Trois S-1", "maison_hotes", 140, 110)
    act = db.scalar(select(Activity).where(Activity.source_id == source.id, Activity.ref_externe == "A-1"))
    assert act.category_id == categorie.id  # catégorie retrouvée sans tenir compte de la casse
    assert act.prestataire_id == PRESTATAIRE  # « Mes activités » la retrouve


def test_offre_validee_mise_a_jour_directement_sans_doublon(db, prestataire, categorie):
    importer_csv(prestataire, [sejour("S-1")])
    valider_par_l_admin(prestataire, db, "S-1")
    r = importer_csv(prestataire, [sejour("S-1", prix=125, prix_promo=99, promo_debut="2026-12-10",
                                          promo_fin="2026-12-20")])
    assert (r.json()["mises_a_jour"], r.json()["en_attente"]) == (1, 0)
    stays = db.scalars(select(Stay).where(Stay.ref_externe == "S-1", Stay.source_id == source_de(db).id)).all()
    assert len(stays) == 1 and (stays[0].prix_nuit, stays[0].prix_promo) == (125, 99)


def test_formulaire_une_offre_meme_chemin(db, prestataire):
    r = prestataire.post(f"{URL}/offres", json=sejour("F-1", prix=90))
    assert r.status_code == 200, r.text
    assert r.json()["en_attente"] == 1
    r = prestataire.post(f"{URL}/offres", json={"offres": []})
    assert r.status_code == 422


def test_categorie_inconnue_listee(db, prestataire, categorie):
    rapport = importer_csv(prestataire, [activite("A-9", categorie="Plongée lunaire")]).json()
    assert rapport["rejetees"] == 1
    assert "catégorie « Plongée lunaire » inconnue" in rapport["erreurs"][0]["messages"][0]
    assert "Aventure lot 3" in rapport["erreurs"][0]["messages"][0]


def test_reference_reutilisee_pour_un_autre_type(db, prestataire, categorie):
    importer_csv(prestataire, [sejour("R-1")])
    rapport = importer_csv(prestataire, [activite("R-1")]).json()
    assert rapport["erreurs"][0]["messages"] == ["référence « R-1 » déjà utilisée pour un(e) sejour"]


def test_doublon_d_une_offre_deja_au_catalogue(db, prestataire):
    db.add(Stay(nom="Dar Lot Trois D-1", type="riad", description="Saisi à la main par l'admin, déjà là.",
                localisation="Tozeur, médina", prix_nuit=150, capacite=4, actif=True))
    db.flush()
    rapport = importer_csv(prestataire, [sejour("D-1")]).json()
    assert rapport["doublons"] == 1 and rapport["rejetees"] == 0
    assert rapport["erreurs"][0]["messages"][0].startswith("doublon : hébergement déjà présent dans le catalogue")


def test_fichier_illisible_refuse(prestataire):
    r = prestataire.post(f"{URL}/import", files={"fichier": ("offres.xlsx", b"PK...", "application/octet-stream")})
    assert r.status_code == 422 and "format non pris en charge" in r.json()["detail"]


def test_modele_csv_avec_bom(prestataire):
    r = prestataire.get(f"{URL}/import/modele", params={"format": "csv"})
    assert r.status_code == 200 and r.content.startswith("﻿".encode())
    assert "attachment" in r.headers["content-disposition"]


def test_mes_offres_seulement(db, prestataire):
    importer_csv(prestataire, [sejour("M-1")])
    connecte(AUTRE)
    importer_csv(prestataire, [sejour("M-2")])
    refs = [o["ref_externe"] for o in prestataire.get(f"{URL}/offres-importees").json()]
    assert refs == ["M-2"]
    connecte(PRESTATAIRE)
    [mienne] = prestataire.get(f"{URL}/offres-importees").json()
    assert (mienne["ref_externe"], mienne["etat"]) == ("M-1", "en_attente")


# --------------------------------------------------------------------------- clés d'API


def test_cle_d_api_montree_une_fois_puis_poussee(db, prestataire):
    r = prestataire.post(f"{URL}/cles", json={"nom": "Synchro site"})
    assert r.status_code == 201
    cle = r.json()["cle"]
    assert cle.startswith("vya_") and r.json()["prefixe"] == cle[:12]
    enregistree = db.get(CleApiPrestataire, r.json()["id"])
    assert cle not in (enregistree.empreinte, enregistree.prefixe)  # seule l'empreinte est stockée
    assert "cle" not in prestataire.get(f"{URL}/cles").json()[0]

    app.dependency_overrides.pop(get_current_identity)  # l'API du partenaire n'a pas de JWT
    r = prestataire.post(f"{URL}/api/offres", json={"offres": [sejour("API-1")]}, headers={"X-Api-Key": cle})
    assert r.status_code == 200 and r.json()["en_attente"] == 1
    etat = prestataire.get(f"{URL}/api/offres", headers={"X-Api-Key": cle}).json()["offres"]
    assert [(o["ref_externe"], o["etat"]) for o in etat] == [("API-1", "en_attente")]
    assert db.get(CleApiPrestataire, enregistree.id).derniere_utilisation is not None


def test_cle_invalide_ou_revoquee(db, prestataire):
    cle = prestataire.post(f"{URL}/cles", json={"nom": "k"}).json()
    assert prestataire.delete(f"{URL}/cles/{cle['id']}").status_code == 204
    corps = {"offres": [sejour("X")]}
    assert prestataire.post(f"{URL}/api/offres", json=corps, headers={"X-Api-Key": cle["cle"]}).status_code == 401
    assert prestataire.post(f"{URL}/api/offres", json=corps, headers={"X-Api-Key": "vya_faux"}).status_code == 401
    assert prestataire.post(f"{URL}/api/offres", json=corps).status_code == 401


def test_cinq_cles_actives_au_plus_et_cle_d_un_autre(db, prestataire):
    ids = [prestataire.post(f"{URL}/cles", json={"nom": f"k{i}"}).json()["id"] for i in range(5)]
    assert prestataire.post(f"{URL}/cles", json={"nom": "k6"}).status_code == 409
    connecte(AUTRE)
    assert prestataire.delete(f"{URL}/cles/{ids[0]}").status_code == 404


# --------------------------------------------------------------------------- promotions


def test_promo_sur_mon_activite(db, prestataire, categorie):
    act = Activity(titre="Quad du prestataire", description="Une heure de quad dans les dunes.", prix=100,
                   duree=60, localisation="Douz", category_id=categorie.id, prestataire_id=PRESTATAIRE)
    db.add(act)
    db.flush()
    aujourd_hui = date.today()
    corps = {"prix_promo": 80, "promo_debut": str(aujourd_hui - timedelta(days=1)),
             "promo_fin": str(aujourd_hui + timedelta(days=1))}
    r = prestataire.patch(f"{URL}/activities/{act.id}/promo", json=corps)
    assert r.status_code == 200, r.text
    assert (r.json()["promo_active"], r.json()["prix_actuel"]) == (True, 80)
    # Le booking-service facture le prix du jour.
    [lot] = prestataire.get("/internal/activities/batch", params={"ids": str(act.id)},
                            headers=internal_headers()).json()
    assert (lot["prix"], lot["prix_normal"]) == (80, 100)

    assert prestataire.patch(f"{URL}/activities/{act.id}/promo", json={**corps, "prix_promo": 120}).status_code == 422
    retrait = prestataire.patch(f"{URL}/activities/{act.id}/promo",
                                json={"prix_promo": None, "promo_debut": None, "promo_fin": None})
    assert retrait.json()["prix_actuel"] == 100
    connecte(AUTRE)
    assert prestataire.patch(f"{URL}/activities/{act.id}/promo", json=corps).status_code == 404


def test_promo_d_un_sejour_hors_de_ses_dates(db, prestataire):
    hier = date.today() - timedelta(days=1)
    db.add(Stay(nom="Séjour promo finie", type="hotel", description="Hôtel de test, promo terminée hier.",
                localisation="Sousse", prix_nuit=200, capacite=2, actif=True, prix_promo=150,
                promo_debut=hier - timedelta(days=5), promo_fin=hier))
    db.flush()
    sejours = prestataire.get("/api/v1/offres/sejours").json()
    s = next(x for x in sejours if x["nom"] == "Séjour promo finie")
    assert (s["promo_active"], s["prix_actuel"]) == (False, 200)  # le prix normal revient seul


# --------------------------------------------------------------------------- planificateur


def test_sources_partenaires_jamais_planifiees(db, prestataire):
    importer_csv(prestataire, [sejour("P-1")])
    source = source_de(db)
    assert source.actif and source not in sources_a_lancer(db, maintenant())
    assert db.scalar(select(func.count(SourceDonneesModele.id)).where(
        SourceDonneesModele.prestataire_id == PRESTATAIRE)) == 1  # une seule source, réutilisée
