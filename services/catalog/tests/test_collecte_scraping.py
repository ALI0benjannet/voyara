"""Scraping autorisé (lot 4) : règles de politesse, extraction, détection d'une page modifiée.

Aucun appel réseau : les pages sont des fichiers enregistrés (`tests/pages/`) servis par un transport
httpx simulé, et l'attente entre deux requêtes est enregistrée au lieu d'être subie.
"""

from pathlib import Path

import httpx
import pytest

from app.collecte.contrat import SourceDonneesSimple
from app.collecte.modeles import OffreImportee, SourceDonneesModele
from app.collecte.pipeline import maintenant
from app.collecte.planificateur import connecteur_pour, executer_source
from app.collecte.scraping import (
    AutorisationManquante,
    ConfigurationInvalide,
    ConnecteurScraping,
    InterditParRobots,
    PageModifiee,
    ScrapingBloque,
    extraire_offres,
    lire_prix,
    verifier_configuration,
)

PAGES = Path(__file__).parent / "pages"
SITE = "https://agence-exemple.test"
UA = "VoyaraBot-test/1.0 (+https://voyara.tn/robot)"

CONFIG = {
    "pages": [f"{SITE}/sejours"],
    "type_offre": "sejour",
    "element": "article.offre",
    "champs": {
        "ref_externe": {"css": None, "attr": "data-ref"},
        "titre": "h2",
        "ville": ".ville",
        "prix_dt": {"css": ".prix", "type": "prix"},
        "source_url": {"css": "a.detail", "attr": "href", "type": "url"},
    },
    "details": {
        "type": {"valeur": "maison_hotes"},
        "description": ".resume",
        "localisation": ".adresse",
        "capacite": {"css": ".capacite", "type": "entier"},
    },
    "page_suivante": "a.suivant",
    "pages_max": 5,
}


def page(nom: str) -> str:
    return (PAGES / nom).read_text(encoding="utf-8")


class Site:
    """Faux site : réponses par chemin, journal des requêtes et des User-Agent reçus."""

    def __init__(self, robots: str | int = "User-agent: *\nAllow: /\n",
                 pages: dict[str, httpx.Response] | None = None) -> None:
        self.robots = robots
        self.reponses = {"/sejours": httpx.Response(200, html=page("agence_sejours_p1.html")),
                         "/sejours?page=2": httpx.Response(200, html=page("agence_sejours_p2.html"))}
        self.reponses.update(pages or {})
        self.vus: list[str] = []
        self.agents: set[str] = set()

    def __call__(self, requete: httpx.Request) -> httpx.Response:
        chemin = requete.url.raw_path.decode()
        self.vus.append(f"{requete.url.host}{chemin}")
        self.agents.add(requete.headers.get("user-agent", ""))
        if chemin == "/robots.txt":
            return httpx.Response(self.robots) if isinstance(self.robots, int) else httpx.Response(200, text=self.robots)
        return self.reponses.get(chemin, httpx.Response(404))


def connecteur(site: Site, attentes: list[float] | None = None) -> ConnecteurScraping:
    attentes = [] if attentes is None else attentes
    return ConnecteurScraping(client=httpx.Client(transport=httpx.MockTransport(site)),
                              attendre=attentes.append, user_agent=UA, delai_s=5.0)


def source(configuration=None, preuve="Accord écrit de l'agence, courriel du 28/11/2026") -> SourceDonneesSimple:
    s = SourceDonneesSimple(id=7, nom="Agence Exemple", canal="scraping", configuration=configuration or CONFIG)
    object.__setattr__(s, "preuve_autorisation", preuve)  # attribut du modèle SQLAlchemy (lot 1)
    return s


# --------------------------------------------------------------------------- extraction


@pytest.mark.parametrize(("texte", "attendu"), [
    ("1 250,500 DT", 1250.5), ("189 TND", 189.0), ("320", 320.0), ("1.250,500 DT", 1250.5),
    ("1,250.50 €", 1250.5), (" 45,000 DT", 45.0),
])
def test_lecture_des_prix(texte, attendu):
    assert lire_prix(texte) == pytest.approx(attendu)


def test_prix_illisible():
    with pytest.raises(ValueError, match="prix illisible"):
        lire_prix("Prix sur demande")


def test_extraction_d_une_page_enregistree():
    offres, trouves, ecartes = extraire_offres(page("agence_sejours_p1.html"), f"{SITE}/sejours", CONFIG, 7,
                                               maintenant())
    assert trouves == 3
    assert [o.ref_externe for o in offres] == ["SJ-101", "SJ-102"]
    dar = offres[0]
    assert (dar.titre, dar.ville, dar.prix_dt) == ("Dar Yasmine", "Djerba", 1250.5)
    assert dar.source_url == f"{SITE}/sejours/sj-101"  # lien relatif rendu absolu
    assert dar.details == {"type": "maison_hotes", "description": "Maison d'hôtes avec patio, à deux pas de Houmt Souk.",
                           "localisation": "Djerba, Houmt Souk", "capacite": 4}
    assert len(ecartes) == 1 and "offre n° 3" in ecartes[0]  # sans prix : écartée, pas inventée
    texte = repr([o.model_dump() for o in offres])
    assert "reservation@" not in texte and "+216" not in texte and "Mme Exemple" not in texte


# --------------------------------------------------------------------------- règles de politesse


def test_collecte_polie_robots_puis_pages_avec_delai_et_robot_identifie():
    site, attentes = Site(), []
    offres = connecteur(site, attentes).collecter(source())
    assert site.vus == ["agence-exemple.test/robots.txt", "agence-exemple.test/sejours",
                        "agence-exemple.test/sejours?page=2"]  # le lien vers autre-site.test n'est pas suivi
    assert site.agents == {UA}
    assert len(attentes) == 2 and all(4.9 < a <= 5.0 for a in attentes)  # 5 s avant chaque nouvelle requête
    assert sorted(o.ref_externe for o in offres) == ["SJ-101", "SJ-102", "SJ-104"]  # SJ-102 gardée une fois


def test_sans_preuve_d_autorisation_aucune_requete():
    site = Site()
    with pytest.raises(AutorisationManquante):
        connecteur(site).collecter(source(preuve="  "))
    assert site.vus == []


def test_robots_txt_interdit_la_page():
    site = Site(robots="User-agent: *\nDisallow: /sejours\n")
    with pytest.raises(InterditParRobots):
        connecteur(site).collecter(source())
    assert site.vus == ["agence-exemple.test/robots.txt"]


def test_robots_txt_viser_notre_robot():
    site = Site(robots="User-agent: VoyaraBot-test\nDisallow: /\n\nUser-agent: *\nAllow: /\n")
    with pytest.raises(InterditParRobots):
        connecteur(site).collecter(source())


def test_crawl_delay_plus_long_respecte():
    site, attentes = Site(robots="User-agent: *\nCrawl-delay: 12\nAllow: /\n"), []
    connecteur(site, attentes).collecter(source())
    assert len(attentes) == 2 and all(a > 11.9 for a in attentes)  # le Crawl-delay du site l'emporte


def test_robots_absent_tout_est_permis():
    assert len(connecteur(Site(robots=404)).collecter(source())) == 3


@pytest.mark.parametrize("code", [401, 403])
def test_robots_refuse(code):
    site = Site(robots=code)
    with pytest.raises((InterditParRobots, ScrapingBloque)):
        connecteur(site).collecter(source())
    assert site.vus == ["agence-exemple.test/robots.txt"]


@pytest.mark.parametrize("code", [403, 429])
def test_arret_immediat_sur_403_ou_429(code):
    site = Site(pages={"/sejours": httpx.Response(code)})
    with pytest.raises(ScrapingBloque, match=str(code)):
        connecteur(site).collecter(source())
    assert site.vus == ["agence-exemple.test/robots.txt", "agence-exemple.test/sejours"]  # pas de page 2


def test_redirection_non_suivie():
    site = Site(pages={"/sejours": httpx.Response(302, headers={"location": "https://ailleurs.test/"})})
    with pytest.raises(Exception, match="HTTP 302"):
        connecteur(site).collecter(source())
    assert all(v.startswith("agence-exemple.test") for v in site.vus)


def test_page_modifiee_detectee():
    site = Site(pages={"/sejours": httpx.Response(200, html=page("agence_modifiee.html"))})
    with pytest.raises(PageModifiee, match="probablement changé"):
        connecteur(site).collecter(source())


def test_page_qui_n_est_plus_du_html():
    site = Site(pages={"/sejours": httpx.Response(200, json={"erreur": "maintenance"})})
    with pytest.raises(PageModifiee, match="HTML"):
        connecteur(site).collecter(source())


def test_pages_max_borne_la_lecture():
    site = Site()
    connecteur(site).collecter(source(CONFIG | {"pages_max": 1}))
    assert site.vus == ["agence-exemple.test/robots.txt", "agence-exemple.test/sejours"]


# --------------------------------------------------------------------------- configuration


@pytest.mark.parametrize(("modif", "motif"), [
    ({"type_offre": "croisiere"}, "type_offre"),
    ({"element": ""}, "element"),
    ({"champs": {"titre": "h2", "ville": ".v", "prix_dt": ".p"}}, "ref_externe"),
    ({"details": {"email_contact": ".mail"}}, "personnelles"),
    ({"details": {"telephone": ".tel"}}, "personnelles"),
    ({"champs": CONFIG["champs"] | {"capacite": ".c"}}, "hors contrat"),
    ({"pages": ["ftp://agence-exemple.test/x"]}, "invalide"),
])
def test_configuration_refusee(modif, motif):
    with pytest.raises(ConfigurationInvalide, match=motif):
        verifier_configuration(CONFIG | modif)


def test_pages_d_un_autre_site_refusees():
    site = Site()
    with pytest.raises(ConfigurationInvalide, match="même site"):
        connecteur(site).collecter(source(CONFIG | {"pages": [f"{SITE}/sejours", "https://autre.test/x"]}))
    assert site.vus == []


# --------------------------------------------------------------------------- dans le pipeline (base réelle)


def _source_db(db, preuve="Accord écrit du 28/11/2026") -> SourceDonneesModele:
    s = SourceDonneesModele(nom="Agence Exemple (scraping)", canal="scraping", url=f"{SITE}/sejours",
                            configuration=CONFIG, confiance="manuelle", frequence_min=1440,
                            preuve_autorisation=preuve)
    db.add(s)
    db.flush()
    return s


def test_scraping_dans_le_pipeline_va_en_file_d_attente(db):
    src = _source_db(db)
    collecte = executer_source(db, src, connecteur=connecteur(Site()))
    assert (collecte.statut, collecte.lues, collecte.en_attente, collecte.creees) == ("ok", 3, 3, 0)
    etats = {o.ref_externe: o.etat for o in db.query(OffreImportee).filter_by(source_id=src.id)}
    assert etats == {"SJ-101": "en_attente", "SJ-102": "en_attente", "SJ-104": "en_attente"}


def test_scraping_bloque_journalise_l_erreur(db):
    src = _source_db(db)
    collecte = executer_source(db, src, connecteur=connecteur(Site(pages={"/sejours": httpx.Response(429)})))
    assert collecte.statut == "erreur" and "429" in collecte.erreur and "ScrapingBloque" in collecte.erreur
    assert db.query(OffreImportee).filter_by(source_id=src.id).count() == 0


def test_connecteur_enregistre_au_demarrage():
    import app.main  # noqa: F401 — l'import enregistre les connecteurs

    assert isinstance(connecteur_pour("scraping"), ConnecteurScraping)


def test_user_agent_par_defaut_en_ascii():
    """Un en-tête HTTP n'accepte pas les accents : bogue trouvé lors de la première collecte réelle."""
    from app.config import settings

    settings.COLLECTE_USER_AGENT.encode("ascii")
    assert ConnecteurScraping().user_agent.startswith("VoyaraBot/")


def test_configuration_traveltodo_sur_une_page_enregistree():
    """La configuration livrée pour Traveltodo extrait bien les cartes (structure relevée le 02/12/2026)."""
    import json

    cfg = json.loads((Path(__file__).parent.parent / "app" / "collecte" / "sources" / "traveltodo.json")
                     .read_text(encoding="utf-8"))["configuration"]
    verifier_configuration(cfg)
    offres, trouves, ecartes = extraire_offres(page("traveltodo_carte.html"), "https://www.traveltodo.com/", cfg, 1,
                                               maintenant())
    assert (trouves, len(offres), ecartes) == (2, 2, [])
    promo, simple = offres
    assert (promo.ref_externe, promo.titre, promo.ville) == ("1110", "Djerba Plaza Thalasso & Spa", "Djerba")
    assert (promo.prix_dt, promo.prix_promo_dt) == (135.0, 96.0)  # prix barré = prix normal, prix affiché = promo
    assert promo.details["etoiles"] == 4 and promo.details["capacite"] == 2
    assert promo.source_url == "https://www.traveltodo.com/hotels-tunisie/djerba/djerba-plaza-thalasso-spa-1110.html"
    assert (simple.prix_dt, simple.prix_promo_dt) == (161.0, None)
    assert "Sousse" in simple.details["description"]


def test_page_secondaire_en_echec_ignoree():
    """Une page secondaire qui redirige ou disparaît n'empêche pas de lire les autres (bogue de la 1re collecte
    Promohotel : une page thématique en 302) ; la page principale, elle, doit répondre."""
    site = Site(pages={"/sejours?page=2": httpx.Response(302, headers={"location": "/"})})
    offres = connecteur(site).collecter(source())
    assert sorted(o.ref_externe for o in offres) == ["SJ-101", "SJ-102"]


def test_meme_hotel_sous_deux_noms():
    from app.collecte.pipeline import nom_hebergement

    assert nom_hebergement("HOTEL MARHABA CLUB", "Sousse") == nom_hebergement("Marhaba Club", "Sousse")
    assert nom_hebergement("Hôtel Nesrine Hammamet", "Hammamet") == nom_hebergement("Nesrine", "Hammamet")
    assert nom_hebergement("The Russelior Hotel & Spa") == nom_hebergement("Hotel The Russelior Hotel Spa")
    assert nom_hebergement("Iberostar Kuriat Palace") != nom_hebergement("Iberostar Selection Kuriat Palace")


def test_doublon_entre_sites_de_scraping(db):
    """Un hôtel publié depuis un site n'est pas recréé quand un autre site le propose sous un autre nom."""
    from app.collecte.contrat import OffreNormalisee
    from app.collecte.pipeline import traiter

    a = SourceDonneesModele(nom="Site A (test)", canal="scraping", confiance="auto")
    b = SourceDonneesModele(nom="Site B (test)", canal="scraping", confiance="auto")
    db.add_all([a, b])
    db.flush()

    def offre(src, titre):
        return OffreNormalisee(type_offre="sejour", source_id=src.id, ref_externe="x", titre=titre, ville="Sousse",
                               prix_dt=90.0, collecte_le=maintenant(),
                               details={"type": "hotel", "description": "Hôtel test.", "localisation": "Sousse - Tunisie",
                                        "capacite": 2})

    assert traiter(db, a, [offre(a, "Marhaba Club Test")]).creees == 1
    bilan = traiter(db, b, [offre(b, "HOTEL MARHABA CLUB TEST")])
    assert (bilan.creees, bilan.doublons) == (0, 1)


def test_delai_partage_entre_deux_sources_du_meme_site():
    """Deux sources sur le même site lancées l'une après l'autre : le robots.txt de la 2e attend aussi 5 s."""
    site, attentes = Site(), []
    c = connecteur(site, attentes)
    c.collecter(source(CONFIG | {"pages_max": 1}))
    c.collecter(source(CONFIG | {"pages_max": 1}))
    assert len(attentes) == 3 and all(4.9 < a <= 5.0 for a in attentes)


def test_pages_de_detail_suivies_et_champs_de_page():
    """Configuration du patrimoine (AMVPPC) : liste → fiches, titre hors du bloc, ville depuis le titre ou
    l'adresse, prix non-résident, description sans horaires si la fiche n'en a pas."""
    import json

    cfg = json.loads((Path(__file__).parent.parent / "app" / "collecte" / "sources" / "patrimoine_amvppc.json")
                     .read_text(encoding="utf-8"))["configuration"]
    racine = "https://www.patrimoinedetunisie.com.tn"
    cfg = cfg | {"pages": [f"{racine}/fr/musees/"]}
    reponses = {"/fr/musees/": page("patrimoine_liste.html"),
                "/fr/musees/musee-test-de-sousse/apercu/": page("patrimoine_musee.html"),
                "/fr/monuments/fort-test-mahdia/apercu/": page("patrimoine_fort.html")}
    vus = []

    def site(requete):
        chemin = requete.url.raw_path.decode()
        vus.append(f"{requete.url.host}{chemin}")
        if chemin == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /typo3/\n")
        return httpx.Response(200, html=reponses[chemin]) if chemin in reponses else httpx.Response(404)

    c = ConnecteurScraping(client=httpx.Client(transport=httpx.MockTransport(site)), attendre=lambda s: None,
                           user_agent=UA, delai_s=5.0)
    offres = {o.ref_externe: o for o in c.collecter(source(cfg))}
    assert all(v.startswith("www.patrimoinedetunisie.com.tn") for v in vus)  # lien vers un autre site ignoré
    assert len(vus) == 4  # robots, liste, 2 fiches (la fiche citée deux fois n'est lue qu'une fois)
    musee, fort = offres["musees/musee-test-de-sousse"], offres["monuments/fort-test-mahdia"]
    assert (musee.titre, musee.ville, musee.prix_dt, musee.details["prix_resident"]) == (
        "Musée test de Sousse", "Sousse", 13.0, 8.0)
    assert "Fermé lundi" in musee.details["description"] and musee.details["categorie"] == "Culture"
    assert (fort.titre, fort.ville, fort.prix_dt) == ("Le fort test", "Mahdia", 8.0)  # ville tirée de l'adresse
    assert "horaires non publiés" in fort.details["description"]
