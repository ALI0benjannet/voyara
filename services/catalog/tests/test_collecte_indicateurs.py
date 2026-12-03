"""Indicateurs de la collecte (lot 6) : fraîcheur, retard à 2 × fréquence, taux de rejet et de doublons, motifs,
âge des offres, offres expirées par source, doublons entre canaux, route admin, export CSV.

Base `voyara_catalog` réelle, transaction annulée à la fin de chaque test ; aucun appel réseau. Les sources
déjà présentes dans la base (poste d'Ons) sont ignorées : chaque test ne lit que les siennes.
"""

import csv
from datetime import UTC, datetime, timedelta

import pytest

from app.collecte.contrat import OffreNormalisee
from app.collecte.indicateurs import calculer, famille_motif
from app.collecte.modeles import Collecte, SourceDonneesModele
from app.collecte.pipeline import expirer, traiter

INSTANT = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)


def source(db, nom, canal="partenaire", frequence_min=60, actif=True, cree_le=INSTANT - timedelta(days=30),
           confiance="auto") -> SourceDonneesModele:
    s = SourceDonneesModele(nom=nom, canal=canal, frequence_min=frequence_min, actif=actif, cree_le=cree_le,
                            confiance=confiance)
    db.add(s)
    db.flush()
    return s


def collecte(db, src, debut, statut="ok", lues=0, rejetees=0, doublons=0) -> Collecte:
    c = Collecte(source_id=src.id, debut=debut, fin=debut + timedelta(seconds=5), statut=statut, lues=lues,
                 rejetees=rejetees, doublons=doublons)
    db.add(c)
    db.flush()
    return c


def sejour(src, ref, titre="Dar Indicateurs", ville="Djerba", collecte_le=INSTANT, prix=180.0, **champs):
    return OffreNormalisee(**({"type_offre": "sejour", "source_id": src.id, "ref_externe": ref, "titre": titre,
                               "ville": ville, "prix_dt": prix, "collecte_le": collecte_le,
                               "details": {"type": "maison_hotes", "description": "Au calme.",
                                           "localisation": f"{ville}, centre", "capacite": 4}} | champs))


def de(resultat, src) -> dict:
    return next(s for s in resultat["sources"] if s["source_id"] == src.id)


# ------------------------------------------------------------------------------------------ fraîcheur et retard


@pytest.mark.parametrize("minutes, en_retard", [(119, False), (121, True)])
def test_retard_a_deux_fois_la_frequence(db, minutes, en_retard):
    src = source(db, "Source horaire")
    collecte(db, src, INSTANT - timedelta(minutes=minutes))
    ind = de(calculer(db, INSTANT), src)
    assert ind["en_retard"] is en_retard
    assert ind["age_derniere_reussie_h"] == round(minutes / 60, 1)
    if en_retard:
        assert ind["motif_retard"] == "aucune collecte réussie depuis 2 h (attendu : toutes les 1 h)"


def test_erreurs_recentes_ne_comptent_pas_comme_reussies(db):
    src = source(db, "Source en panne", frequence_min=360)
    collecte(db, src, INSTANT - timedelta(hours=30))
    for h in (18, 12, 6):
        collecte(db, src, INSTANT - timedelta(hours=h), statut="erreur")
    ind = de(calculer(db, INSTANT), src)
    assert (ind["dernier_statut"], ind["en_retard"], ind["collectes_en_erreur"]) == ("erreur", True, 3)
    assert ind["motif_retard"].startswith("aucune collecte réussie depuis 30 h (attendu : toutes les 6 h)")


def test_source_inactive_jamais_en_retard(db):
    src = source(db, "Source inactive", actif=False)
    collecte(db, src, INSTANT - timedelta(days=10))
    assert de(calculer(db, INSTANT), src)["en_retard"] is False


def test_source_jamais_reussie(db):
    src = source(db, "Source neuve", cree_le=INSTANT - timedelta(hours=3))
    ind = de(calculer(db, INSTANT), src)
    assert ind["en_retard"] is True and ind["derniere_reussie"] is None
    assert ind["motif_retard"] == "jamais réussie, créée il y a 3 h (attendu : toutes les 1 h)"
    recente = source(db, "Source toute neuve", cree_le=INSTANT - timedelta(minutes=30))
    assert de(calculer(db, INSTANT), recente)["en_retard"] is False


def test_collectes_futures_ignorees(db):
    """Indicateurs « à un instant donné » (démo jour par jour) : une collecte postérieure n'est pas vue."""
    src = source(db, "Source chronologie")
    collecte(db, src, INSTANT - timedelta(hours=5))
    collecte(db, src, INSTANT + timedelta(hours=1))
    ind = de(calculer(db, INSTANT), src)
    assert ind["en_retard"] is True and ind["collectes"] == 1


# ------------------------------------------------------------------------------------------ taux et motifs


def test_taux_sur_la_fenetre(db):
    src = source(db, "Source taux")
    collecte(db, src, INSTANT - timedelta(days=1), lues=10, rejetees=2, doublons=1)
    collecte(db, src, INSTANT - timedelta(days=2), lues=10, rejetees=3, doublons=0)
    collecte(db, src, INSTANT - timedelta(days=9), lues=100, rejetees=100)  # hors fenêtre de 7 jours
    ind = de(calculer(db, INSTANT, fenetre_jours=7), src)
    assert (ind["collectes"], ind["lues"], ind["rejetees"], ind["doublons"]) == (2, 20, 5, 1)
    assert (ind["taux_rejet"], ind["taux_doublons"]) == (0.25, 0.05)
    assert de(calculer(db, INSTANT, fenetre_jours=10), src)["lues"] == 120


def test_source_sans_collecte_taux_absents(db):
    src = source(db, "Source vide")
    ind = de(calculer(db, INSTANT), src)
    assert (ind["taux_rejet"], ind["taux_doublons"], ind["collectes"]) == (None, None, 0)


@pytest.mark.parametrize("motif, famille", [
    ("prix de 9999 DT hors des bornes pour un(e) séjour (20–3000 DT par nuit)",
     "prix de N DT hors des bornes pour un(e) séjour"),
    ("champs manquants pour un(e) sejour : type, description", "champs manquants pour un(e) sejour"),
    ("remise de 92 % au-delà du maximum (80 %)", "remise de N % au-delà du maximum"),
    ("ville inconnue : Atlantide", "ville inconnue"),
    ("objet : prix promo (120.0 DT) supérieur ou égal au prix normal (100.0 DT)",
     "prix promo supérieur ou égal au prix normal"),
])
def test_famille_de_motif(motif, famille):
    assert famille_motif(motif) == famille


def test_motifs_des_offres_rejetees_par_famille(db):
    src = source(db, "Source motifs")
    traiter(db, src, [sejour(src, "A", prix=9000.0), sejour(src, "B", prix=8000.0, titre="Autre dar"),
                      sejour(src, "C", details={"type": "hotel"})], instant=INSTANT)
    ind = de(calculer(db, INSTANT), src)
    assert ind["motifs_rejet"] == [{"famille": "prix de N DT hors des bornes pour un(e) séjour", "offres": 2},
                                   {"famille": "champs manquants pour un(e) sejour", "offres": 1}]


# ------------------------------------------------------------------------------------------ offres publiées


def test_age_des_offres_et_offres_expirees(db):
    src = source(db, "Source âges")
    traiter(db, src, [sejour(src, "A", titre="Dar Ancienne", collecte_le=INSTANT - timedelta(hours=10),
                             valide_jusqu_au=INSTANT + timedelta(hours=2)),
                      sejour(src, "B", titre="Dar Récente", collecte_le=INSTANT - timedelta(hours=2),
                             valide_jusqu_au=INSTANT + timedelta(days=5)),
                      sejour(src, "C", titre="Dar Moyenne", collecte_le=INSTANT - timedelta(hours=6))],
            instant=INSTANT - timedelta(hours=1))
    ind = de(calculer(db, INSTANT), src)
    assert ind["offres_publiees"] == 3 and ind["offres_expirees"] == 0
    assert (ind["age_moyen_offres_h"], ind["age_median_offres_h"], ind["age_max_offres_h"]) == (6.0, 6.0, 10.0)

    plus_tard = INSTANT + timedelta(hours=3)
    expirer(db, plus_tard)  # la 1re offre est retirée (actif = false)
    ind = de(calculer(db, plus_tard), src)
    assert ind["offres_publiees"] == 2 and ind["offres_expirees"] == 1


def test_doublons_entre_canaux(db):
    partenaire = source(db, "Partenaire indicateurs", canal="partenaire")
    scraping = source(db, "Site indicateurs", canal="scraping")
    autre_partenaire = source(db, "Partenaire bis", canal="partenaire")
    traiter(db, partenaire, [sejour(partenaire, "P-1", titre="Hôtel Les Dunes Indic"),
                             sejour(partenaire, "P-2", titre="Dar Seule Indic")], instant=INSTANT)
    traiter(db, scraping, [sejour(scraping, "S-1", titre="HOTEL LES DUNES INDIC")], instant=INSTANT)  # même hôtel
    traiter(db, autre_partenaire, [sejour(autre_partenaire, "B-2", titre="Dar Seule Indic")], instant=INSTANT)
    r = calculer(db, INSTANT)
    assert {"canal_a": "partenaire", "canal_b": "scraping", "offres_communes": 1} in r["doublons_entre_canaux"]
    assert de(r, partenaire)["doublons_entre_canaux"] == 1 and de(r, scraping)["doublons_entre_canaux"] == 1
    assert de(r, autre_partenaire)["doublons_entre_canaux"] == 0  # même canal : pas « entre canaux »


def test_resume(db):
    src = source(db, "Source résumé", frequence_min=60)
    collecte(db, src, INSTANT - timedelta(hours=5), lues=4, rejetees=1)
    r = calculer(db, INSTANT)
    assert "Source résumé" in r["resume"]["sources_en_retard"]
    assert r["fenetre_jours"] == 7 and r["instant"] == INSTANT.isoformat()


# ------------------------------------------------------------------------------------------ route et script


def test_route_reservee_a_l_admin(client):
    assert client.get("/api/v1/collecte/indicateurs").status_code in (401, 403)


def test_route_admin(db, admin_client):
    src = source(db, "Source route", cree_le=datetime.now(UTC))
    r = admin_client.get("/api/v1/collecte/indicateurs", params={"fenetre_jours": 3})
    assert r.status_code == 200
    corps = r.json()
    assert corps["fenetre_jours"] == 3 and set(corps) == {"instant", "fenetre_jours", "sources",
                                                          "doublons_entre_canaux", "resume"}
    assert any(s["source_id"] == src.id for s in corps["sources"])
    assert admin_client.get("/api/v1/collecte/indicateurs", params={"fenetre_jours": 0}).status_code == 422


def test_export_csv(db, tmp_path):
    import scripts.indicateurs_collecte as script

    src = source(db, "Source export")
    collecte(db, src, INSTANT - timedelta(hours=1), lues=3, rejetees=1)
    traiter(db, src, [sejour(src, "A", titre="Dar Export", collecte_le=INSTANT - timedelta(hours=1))],
            instant=INSTANT)
    script.exporter(db, INSTANT, 7, tmp_path)
    attendus = {"collecte_sources.csv", "collecte_doublons_canaux.csv", "collecte_collectes.csv",
                "collecte_offres_age.csv"}
    assert attendus <= {p.name for p in tmp_path.iterdir()}
    with open(tmp_path / "collecte_sources.csv", encoding="utf-8") as f:
        ligne = next(r for r in csv.DictReader(f) if r["nom"] == "Source export")
    assert (ligne["lues"], ligne["rejetees"], ligne["taux_rejet"], ligne["offres_publiees"]) == ("3", "1", "0.333", "1")
    with open(tmp_path / "collecte_offres_age.csv", encoding="utf-8") as f:
        assert {"source": "Source export", "canal": "partenaire", "type_offre": "sejour", "age_h": "1.0"} in list(
            csv.DictReader(f))


# ------------------------------------------------------------------------------------------ démo du lot 6


@pytest.fixture
def aucun_reseau(monkeypatch):
    import httpx

    def interdit(*_args, **_kwargs):
        raise AssertionError("appel réseau interdit dans les tests")

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", interdit)


def test_demo_transaction_annulee_et_csv(test_engine, tmp_path, aucun_reseau):
    from scripts.demo_qualite import TABLES, compter, jouer_demo

    avant = compter(test_engine)
    r = jouer_demo(test_engine, tmp_path)
    assert compter(test_engine) == avant and r["comptes"] == (avant, avant) and set(avant) == set(TABLES)
    attendus = {"collecte_sources.csv", "collecte_doublons_canaux.csv", "collecte_collectes.csv",
                "collecte_offres_age.csv", "collecte_motifs.csv", "collecte_retard.csv", "collecte_controles.csv",
                "collecte_indicateurs.md"}
    assert attendus <= {p.name for p in tmp_path.iterdir()}
    sources = {s["nom"]: s for s in r["indicateurs"]["sources"]}
    assert len(sources) == 4  # seules les sources de la démo, même si la base en contient d'autres
    duffel = sources["DÉMO Duffel (réponse enregistrée)"]
    assert duffel["collectes_en_erreur"] == 12  # panne du jour 3 au jour 5 : 3 jours × 4 passages
    en_retard = {x["instant"] for releve in r["retard"] for x in releve
                 if x["source"] == duffel["nom"] and x["en_retard"]}
    assert min(en_retard) == "2026-12-03T12:00:00+01:00" and max(en_retard) == "2026-12-06T00:00:00+01:00"
    assert r["indicateurs"]["doublons_entre_canaux"] == [
        {"canal_a": "partenaire", "canal_b": "scraping", "offres_communes": 2}]
    controles = {c["controle"]: c for c in r["controles"]}
    assert (controles["prix"]["offres_refusees"], controles["remise"]["offres_refusees"]) == (1, 1)
    assert controles["promo_sans_fin"]["actif"] is False and controles["promo_sans_fin"]["offres_refusees"] == 2
    # API partenaire fictive : par collecte, 7 éléments lus, 3 invalides voulus + SEJ-005 (promo > prix) écartés
    # par le connecteur, 3 offres publiées
    api = sources["DÉMO API partenaire fictive"]
    assert (api["lues"], api["rejetees"], api["offres_publiees"]) == (49, 28, 3)
    familles = {m["famille"]: m["offres"] for m in r["motifs"] if m["source"] == api["nom"]}
    assert familles == {"champ « prix_dt » absent (chemin tarif.montant)": 7,
                        "ref_externe SEJ-N en double dans la réponse": 7,
                        "élément qui n'est pas un objet JSON": 7,
                        "prix promo supérieur ou égal au prix normal": 7}  # aucun rejet du pipeline
