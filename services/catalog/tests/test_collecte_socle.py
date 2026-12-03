"""Socle de collecte (lot 1) : migration, pipeline, publication, expiration, exécution, routes admin.

Base `voyara_catalog` réelle, transaction annulée à la fin de chaque test ; aucun appel réseau (les
connecteurs sont des doublures).
"""

from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import func, inspect, select

from app.collecte.contrat import OffreNormalisee
from app.collecte.migration import COLONNES, TABLES_OFFRES, appliquer
from app.collecte.modeles import Collecte, OffreImportee, SourceDonneesModele
from app.collecte.pipeline import empreinte, expirer, traiter
from app.collecte.planificateur import executer_source, sources_a_lancer
from app.models import Activity, Category, Flight, Stay

INSTANT = datetime(2026, 12, 10, 9, 0, tzinfo=UTC)


def source(db, nom="Agence Test", confiance="auto", canal="partenaire") -> SourceDonneesModele:
    s = SourceDonneesModele(nom=nom, canal=canal, confiance=confiance, frequence_min=60)
    db.add(s)
    db.flush()
    return s


def sejour(src, ref="S-1", prix=180.0, titre="Dar Test Collecte", **champs) -> OffreNormalisee:
    valeurs = {"type_offre": "sejour", "source_id": src.id, "ref_externe": ref, "titre": titre, "ville": "Djerba",
               "prix_dt": prix, "source_url": "https://agence.test/sejours/1", "collecte_le": INSTANT,
               "details": {"type": "maison_hotes", "description": "Maison d'hôtes au calme.",
                           "localisation": "Djerba, Houmt Souk", "capacite": 4}}
    return OffreNormalisee(**(valeurs | champs))


def vol(src, ref="V-1", depart="2026-12-20T08:00:00", arrivee="2026-12-20T09:00:00", numero="ZZ123"):
    return OffreNormalisee(type_offre="vol", source_id=src.id, ref_externe=ref, titre=f"Vol {numero}", ville="Djerba",
                           prix_dt=210.0, collecte_le=INSTANT,
                           details={"compagnie": "Test Air", "numero_vol": numero, "aeroport_depart": "tun",
                                    "aeroport_arrivee": "dje", "ville_depart": "Tunis", "ville_arrivee": "Djerba",
                                    "depart_le": depart, "arrivee_le": arrivee, "places_disponibles": 40})


class FauxConnecteur:
    canal = "partenaire"

    def __init__(self, offres=None, erreur: Exception | None = None):
        self.offres, self.erreur = offres or [], erreur

    def collecter(self, source):
        if self.erreur:
            raise self.erreur
        return self.offres


# --------------------------------------------------------------------------- migration


def test_migration_idempotente_et_colonnes_presentes(db):
    appliquer(db.connection())
    appliquer(db.connection())  # relancée : aucune erreur, rien de changé
    inspecteur = inspect(db.connection())
    for table in TABLES_OFFRES:
        colonnes = {c["name"] for c in inspecteur.get_columns(table)}
        assert {nom for nom, _ in COLONNES} <= colonnes, table
    assert {"sources_donnees", "collectes", "offres_importees"} <= set(inspecteur.get_table_names())


# --------------------------------------------------------------------------- publication et mise à jour


def test_source_de_confiance_publie_puis_met_a_jour_sans_doublon(db):
    src = source(db)
    bilan = traiter(db, src, [sejour(src, prix_promo_dt=150.0, promo_debut=date(2026, 12, 1),
                                     promo_fin=date(2026, 12, 31))], instant=INSTANT)
    assert (bilan.lues, bilan.creees, bilan.mises_a_jour) == (1, 1, 0)
    stay = db.scalar(select(Stay).where(Stay.source_id == src.id))
    assert (stay.nom, stay.prix_nuit, stay.prix_promo, stay.ref_externe) == ("Dar Test Collecte", 180.0, 150.0, "S-1")
    assert stay.source_url == "https://agence.test/sejours/1" and stay.actif

    bilan = traiter(db, src, [sejour(src, prix=200.0)], instant=INSTANT)  # nouvelle collecte : nouveau prix
    assert (bilan.creees, bilan.mises_a_jour) == (0, 1)
    assert db.scalar(select(func.count(Stay.id)).where(Stay.source_id == src.id)) == 1
    db.refresh(stay)
    assert stay.prix_nuit == 200.0 and stay.prix_promo is None


def test_source_manuelle_attend_la_validation_admin(db, admin_client):
    src = source(db, confiance="manuelle")
    bilan = traiter(db, src, [sejour(src)], instant=INSTANT)
    assert bilan.en_attente == 1 and db.scalar(select(Stay).where(Stay.source_id == src.id)) is None
    ligne = db.scalar(select(OffreImportee).where(OffreImportee.source_id == src.id))

    r = admin_client.get("/api/v1/collecte/offres-importees", params={"etat": "en_attente", "source_id": src.id})
    assert r.status_code == 200 and [o["ref_externe"] for o in r.json()] == ["S-1"]
    r = admin_client.post(f"/api/v1/collecte/offres-importees/{ligne.id}/valider")
    assert r.status_code == 200 and r.json()["etat"] == "publiee"
    assert db.scalar(select(Stay).where(Stay.source_id == src.id)).id == r.json()["offre_id"]
    # Une fois validée, une nouvelle collecte met l'offre à jour directement.
    bilan = traiter(db, src, [sejour(src, prix=190.0)], instant=INSTANT)
    assert bilan.mises_a_jour == 1
    assert admin_client.post(f"/api/v1/collecte/offres-importees/{ligne.id}/valider").status_code == 409


def test_rejet_par_l_admin(db, admin_client):
    src = source(db, confiance="manuelle")
    traiter(db, src, [sejour(src)], instant=INSTANT)
    ligne = db.scalar(select(OffreImportee).where(OffreImportee.source_id == src.id))
    r = admin_client.post(f"/api/v1/collecte/offres-importees/{ligne.id}/rejeter", json={"motif": "photos absentes"})
    assert r.status_code == 200 and (r.json()["etat"], r.json()["motif_rejet"]) == ("rejetee", "photos absentes")


# --------------------------------------------------------------------------- contrôles


@pytest.mark.parametrize("offre, motif", [
    (lambda s: sejour(s, details={"type": "hotel"}), "champs manquants"),
    (lambda s: sejour(s, prix=0.0), "prix nul"),
    (lambda s: sejour(s, valide_jusqu_au=INSTANT - timedelta(hours=1)), "déjà expirée"),
    (lambda s: vol(s, arrivee="2026-12-20T07:00:00"), "arrivée du vol avant"),
    (lambda s: vol(s, depart="demain matin"), "illisibles"),
])
def test_controles_de_base(db, offre, motif):
    src = source(db)
    bilan = traiter(db, src, [offre(src)], instant=INSTANT)
    ligne = db.scalar(select(OffreImportee).where(OffreImportee.source_id == src.id))
    assert bilan.rejetees == 1 and ligne.etat == "rejetee" and motif in ligne.motif_rejet


def test_activite_de_categorie_inconnue_rejetee_sans_exception(db):
    src = source(db)
    offre = OffreNormalisee(type_offre="activite", source_id=src.id, ref_externe="A-1", titre="Atelier test",
                            ville="Djerba", prix_dt=30.0, collecte_le=INSTANT,
                            details={"description": "x", "duree": 90, "localisation": "Djerba",
                                     "categorie": "Catégorie inexistante"})
    traiter(db, src, [offre], instant=INSTANT)
    ligne = db.scalar(select(OffreImportee).where(OffreImportee.source_id == src.id))
    assert ligne.etat == "rejetee" and "catégorie inconnue" in ligne.motif_rejet


def test_activite_publiee_dans_une_categorie_existante(db):
    categorie = db.scalar(select(Category).limit(1)) or Category(nom="Culture")
    db.add(categorie)
    db.flush()
    src = source(db)
    offre = OffreNormalisee(type_offre="activite", source_id=src.id, ref_externe="A-2", titre="Visite test collecte",
                            ville="Djerba", prix_dt=0.0, collecte_le=INSTANT,
                            details={"description": "Visite gratuite", "duree": 60, "localisation": "Djerba",
                                     "categorie": categorie.nom})
    assert traiter(db, src, [offre], instant=INSTANT).creees == 1
    activite = db.scalar(select(Activity).where(Activity.source_id == src.id))
    assert (activite.titre, activite.statut, activite.prix) == ("Visite test collecte", "publiee", 0.0)


# --------------------------------------------------------------------------- doublons


def test_meme_offre_par_deux_sources_un_seul_exemplaire(db):
    a, b = source(db, "Source A"), source(db, "Source B")
    traiter(db, a, [sejour(a, ref="A-9")], instant=INSTANT)
    bilan = traiter(db, b, [sejour(b, ref="B-4")], instant=INSTANT)
    assert bilan.doublons == 1
    assert db.scalar(select(func.count(Stay.id)).where(Stay.nom == "Dar Test Collecte")) == 1
    assert empreinte(sejour(a, ref="A-9")) == empreinte(sejour(b, ref="B-4"))


def test_vol_deja_saisi_a_la_main_detecte(db):
    db.add(Flight(compagnie="Test Air", numero_vol="ZZ777", aeroport_depart="TUN", aeroport_arrivee="DJE",
                  ville_depart="Tunis", ville_arrivee="Djerba", depart_le=datetime(2026, 12, 21, 8, 0),
                  arrivee_le=datetime(2026, 12, 21, 9, 0), prix=200.0, places_disponibles=10, places_totales=10))
    db.flush()
    src = source(db)
    bilan = traiter(db, src, [vol(src, numero="ZZ777", depart="2026-12-21T08:00:00", arrivee="2026-12-21T09:00:00")],
                    instant=INSTANT)
    assert bilan.doublons == 1


# --------------------------------------------------------------------------- expiration


def test_expiration_des_offres_et_des_promotions(db):
    src = source(db)
    traiter(db, src, [sejour(src, ref="S-exp", titre="Séjour bientôt expiré", valide_jusqu_au=INSTANT + timedelta(days=1)),
                      sejour(src, ref="S-promo", titre="Séjour en promo", prix_promo_dt=150.0,
                             promo_debut=date(2026, 12, 1), promo_fin=date(2026, 12, 15))], instant=INSTANT)
    manuel = Stay(nom="Séjour manuel", type="hotel", description="x", localisation="Djerba", prix_nuit=99.0,
                  capacite=2, actif=True)
    db.add(manuel)
    db.flush()

    # La base de dev peut contenir de vraies offres collectées (promos Promohotel…) : on vérifie nos lignes,
    # pas le total, qui compte aussi les leurs.
    expirer(db, INSTANT)
    assert db.scalar(select(Stay.actif).where(Stay.ref_externe == "S-exp"))  # rien d'échu pour nos offres
    plus_tard = INSTANT + timedelta(days=10)
    assert expirer(db, plus_tard) >= 1
    expire = db.scalar(select(Stay).where(Stay.ref_externe == "S-exp"))
    promo = db.scalar(select(Stay).where(Stay.ref_externe == "S-promo"))
    db.refresh(expire)
    db.refresh(promo)
    db.refresh(manuel)
    assert not expire.actif
    assert promo.actif and promo.prix_promo is None and promo.promo_fin is None and promo.prix_nuit == 180.0
    assert manuel.actif  # une offre saisie à la main n'est jamais touchée


def test_vol_expire_n_est_plus_proposable(db):
    src = source(db)
    traiter(db, src, [vol(src).model_copy(update={"valide_jusqu_au": INSTANT + timedelta(hours=2)})], instant=INSTANT)
    expirer(db, INSTANT + timedelta(hours=3))
    assert db.scalar(select(Flight).where(Flight.source_id == src.id)).places_disponibles == 0


# --------------------------------------------------------------------------- exécution et journal


def test_execution_journalisee_et_prochain_passage(db):
    # Canal « api » : une source « partenaire » reçoit ses offres et n'est jamais planifiée (lot 3).
    src = source(db, canal="api")
    collecte = executer_source(db, src, INSTANT, connecteur=FauxConnecteur([sejour(src), vol(src)]))
    assert (collecte.statut, collecte.lues, collecte.creees, collecte.erreur) == ("ok", 2, 2, None)
    assert src.dernier_passage == INSTANT and src.prochain_passage == INSTANT + timedelta(minutes=60)
    assert src not in sources_a_lancer(db, INSTANT + timedelta(minutes=30))
    assert src in sources_a_lancer(db, INSTANT + timedelta(minutes=61))


def test_panne_du_connecteur_rien_publie(db):
    src = source(db)
    collecte = executer_source(db, src, INSTANT, connecteur=FauxConnecteur(erreur=TimeoutError("site injoignable")))
    assert collecte.statut == "erreur" and "site injoignable" in collecte.erreur
    assert db.scalar(select(func.count(OffreImportee.id)).where(OffreImportee.source_id == src.id)) == 0


def test_canal_sans_connecteur(db):
    src = source(db, canal="partenaire")  # lot 3 pas encore branché (le canal « api » a son aiguilleur, lot 2)
    collecte = executer_source(db, src, INSTANT)
    assert collecte.statut == "erreur" and "aucun connecteur" in collecte.erreur


# --------------------------------------------------------------------------- routes admin


def test_routes_reservees_a_l_admin(client):
    assert client.get("/api/v1/collecte/sources").status_code in (401, 403)


def test_registre_des_sources_par_l_admin(db, admin_client):
    r = admin_client.post("/api/v1/collecte/sources", json={
        "nom": "Agence partenaire Djerba", "canal": "scraping", "url": "https://agence.test",
        "preuve_autorisation": "Accord écrit du 25/11/2026", "autorisation_le": "2026-11-25",
        "configuration": {"cle_env": "AGENCE_DJERBA_CLE"}})
    assert r.status_code == 201
    sid = r.json()["id"]
    assert admin_client.post("/api/v1/collecte/sources", json={"nom": "Agence partenaire Djerba",
                                                               "canal": "api"}).status_code == 409
    r = admin_client.patch(f"/api/v1/collecte/sources/{sid}", json={"frequence_min": 360, "actif": False})
    assert r.status_code == 200 and (r.json()["frequence_min"], r.json()["actif"]) == (360, False)
    assert [s["nom"] for s in admin_client.get("/api/v1/collecte/sources").json()].count("Agence partenaire Djerba") == 1


def test_aucun_secret_dans_la_configuration(admin_client):
    r = admin_client.post("/api/v1/collecte/sources", json={"nom": "Fuite", "canal": "api",
                                                            "configuration": {"api_key": "abc123"}})
    assert r.status_code == 422 and "secret interdit" in r.text


def test_lancer_et_historique(db, admin_client):
    src = source(db, canal="api")
    r = admin_client.post(f"/api/v1/collecte/sources/{src.id}/lancer")
    assert r.status_code == 200 and r.json()["statut"] == "erreur"  # aucun connecteur « api » (lot 2)
    historique = admin_client.get("/api/v1/collecte/collectes", params={"source_id": src.id}).json()
    assert [c["id"] for c in historique] == [r.json()["id"]]
    assert db.get(Collecte, r.json()["id"]) is not None
