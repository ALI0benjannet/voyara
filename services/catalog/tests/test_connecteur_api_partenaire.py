"""Connecteur générique « API partenaire » (lot 2) : correspondance, pagination, rejets, erreurs — sans réseau.

Pages de `tests/donnees/api_partenaire/` (partenaire fictif, construites pour les tests) servies par
`httpx.MockTransport`. Règle d'équipe vérifiée ici : un élément invalide est écarté avec son indice et son
motif, les autres sont publiés ; la collecte n'échoue que si une requête échoue, si la structure est invalide
ou si tous les éléments sont invalides.
"""

import json
from datetime import date, datetime
from pathlib import Path

import httpx
import pytest
from pydantic import SecretStr

from app.collecte import SourceDonneesSimple
from app.collecte.cles import lire_cle
from app.collecte.connecteurs.api_partenaire import ConnecteurApiPartenaire
from app.collecte.connecteurs.commun import FUSEAU_TUNIS
from app.collecte.erreurs import (
    CleAbsente,
    ConfigurationInvalide,
    ReponseInvalide,
    SourceIndisponible,
)

DONNEES = Path(__file__).parent / "donnees" / "api_partenaire"
FAUSSE_CLE = "cle-partenaire-FACTICE-pour-les-tests-42"
TAUX_TEST = {"date": "2026-12-01", "source": "TEST — taux fictifs, pas la BCT", "taux": {"EUR": 3.5}}
MAINTENANT = datetime(2026, 12, 2, 10, 0, tzinfo=FUSEAU_TUNIS)
CONFIG = {
    "url": "https://partenaire.example/v1/offres",
    "parametres": {"ville": "toutes"},
    "cle_env": "PARTENAIRE_TEST_CLE", "entete_cle": "X-Api-Key", "prefixe_cle": "",
    "type_offre": "sejour", "chemin_liste": "data.offres",
    "pagination": {"type": "page", "parametre": "page", "max_pages": 5},
    "correspondance": {"ref_externe": "id", "titre": "nom", "prix_dt": "tarif.montant", "ville": "lieu.ville",
                       "source_url": "lien", "prix_promo_dt": "promo.prix", "promo_debut": "promo.debut",
                       "promo_fin": "promo.fin", "valide_jusqu_au": "fin_validite"},
    "details": {"capacite": "capacite", "etoiles": "classement"},
}


@pytest.fixture(autouse=True)
def aucun_reseau(monkeypatch):
    def interdit(*_args, **_kwargs):
        raise AssertionError("appel réseau interdit dans les tests")

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", interdit)


def charger(nom: str) -> dict:
    return json.loads((DONNEES / nom).read_text(encoding="utf-8"))


def source(**config) -> SourceDonneesSimple:
    return SourceDonneesSimple(id=7, nom="Agence fictive", canal="api", configuration=CONFIG | config)


class FauxPartenaire:
    """Sert la page demandée (paramètre `page`) ou une réponse fixe ; enregistre les requêtes."""

    def __init__(self, pages: dict[str, object] | None = None, fixe: object = None):
        self.pages = pages if pages is not None else {
            "1": charger("page_1.json"), "2": charger("page_2.json"), "3": charger("page_3_vide.json")}
        self.fixe = fixe
        self.requetes: list[httpx.Request] = []

    def __call__(self, requete: httpx.Request) -> httpx.Response:
        self.requetes.append(requete)
        reponse = self.fixe if self.fixe is not None else self.pages[requete.url.params.get("page", "")]
        return reponse if isinstance(reponse, httpx.Response) else httpx.Response(200, json=reponse)


def connecteur(faux, attentes: list | None = None, lire=None) -> ConnecteurApiPartenaire:
    return ConnecteurApiPartenaire(
        transport=httpx.MockTransport(faux), lire_cle=lire or (lambda _nom: SecretStr(FAUSSE_CLE)),
        maintenant=lambda: MAINTENANT, attendre=attentes.append if attentes is not None else lambda _s: None)


def test_pagination_offres_valides_publiees_et_rejets_expliques():
    faux, attentes = FauxPartenaire(), []
    resultat = connecteur(faux, attentes).collecter_detaille(source())
    assert [r.url.params["page"] for r in faux.requetes] == ["1", "2", "3"]  # arrêt sur la page vide
    assert resultat.requetes == 3 and attentes == [1.0, 1.0]
    assert [o.ref_externe for o in resultat.offres] == ["SEJ-001", "SEJ-002", "SEJ-004"]
    assert resultat.nb_rejets == 4
    rejets = {r.indice: r for r in resultat.rejets}
    assert rejets.keys() == {2, 4, 5, 6}
    assert rejets[2].ref_externe == "SEJ-003" and "« prix_dt » absent (chemin tarif.montant)" in rejets[2].motif
    assert rejets[4].ref_externe == "SEJ-001" and "en double" in rejets[4].motif
    assert rejets[5].ref_externe is None and "pas un objet JSON" in rejets[5].motif
    assert rejets[6].ref_externe == "SEJ-005" and "supérieur ou égal au prix normal" in rejets[6].motif
    assert resultat.avertissements == []


def test_conversion_d_un_sejour_avec_promo():
    offres = {o.ref_externe: o for o in connecteur(FauxPartenaire()).collecter(source())}
    dar = offres["SEJ-001"]
    assert dar.type_offre == "sejour" and dar.source_id == 7
    assert (dar.titre, dar.ville, dar.prix_dt, dar.prix_promo_dt) == ("Dar Yasmine, Houmt Souk", "Djerba", 180.0, 150.0)
    assert (dar.promo_debut, dar.promo_fin) == (date(2026, 12, 1), date(2026, 12, 20))
    assert dar.valide_jusqu_au == datetime(2027, 1, 31, 23, 59, tzinfo=FUSEAU_TUNIS)  # sans fuseau → Tunis
    assert dar.source_url == "https://partenaire.example/sejours/SEJ-001"
    assert dar.details == {"capacite": 4, "etoiles": 3}
    assert dar.collecte_le == MAINTENANT
    studio = offres["SEJ-002"]
    assert studio.prix_dt == 95.5  # « 95,500 »
    assert studio.details == {"capacite": 2, "etoiles": None}
    assert studio.prix_promo_dt is None and studio.valide_jusqu_au is None


def test_cle_dans_l_entete_choisi_et_parametres_fixes():
    faux = FauxPartenaire()
    connecteur(faux).collecter(source())
    requete = faux.requetes[0]
    assert requete.method == "GET"
    assert requete.headers["X-Api-Key"] == FAUSSE_CLE
    assert "Authorization" not in requete.headers
    assert dict(requete.url.params) == {"ville": "toutes", "page": "1"}


def test_prefixe_bearer_par_defaut():
    faux = FauxPartenaire()
    config = {k: v for k, v in CONFIG.items() if k not in ("entete_cle", "prefixe_cle")}
    ConnecteurApiPartenaire(transport=httpx.MockTransport(faux), lire_cle=lambda _n: SecretStr(FAUSSE_CLE),
                            attendre=lambda _s: None).collecter(
        SourceDonneesSimple(id=7, nom="Agence fictive", canal="api", configuration=config))
    assert faux.requetes[0].headers["Authorization"] == f"Bearer {FAUSSE_CLE}"


def test_api_sans_cle():
    appels = []
    faux = FauxPartenaire(fixe={"data": {"offres": charger("page_1.json")["data"]["offres"]}})
    connecteur(faux, lire=lambda nom: appels.append(nom)).collecter(source(cle_env=None, pagination=None))
    assert appels == [] and "X-Api-Key" not in faux.requetes[0].headers
    assert len(faux.requetes) == 1  # sans pagination : une seule requête


def test_pagination_par_curseur():
    pages = {
        "": {"resultats": [{"ref": "A", "t": "Offre A", "p": 10}], "meta": {"suivant": "c2"}},
        "c2": {"resultats": [{"ref": "B", "t": "Offre B", "p": 20}], "meta": {"suivant": None}},
    }

    def servir(requete: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=pages[requete.url.params.get("curseur", "")])

    offres = connecteur(servir).collecter(source(
        chemin_liste="resultats", pagination={"type": "curseur", "parametre": "curseur", "chemin_suivant": "meta.suivant"},
        correspondance={"ref_externe": "ref", "titre": "t", "prix_dt": "p"}, details={}, type_offre="activite"))
    assert [(o.ref_externe, o.prix_dt, o.type_offre) for o in offres] == [("A", 10.0, "activite"), ("B", 20.0, "activite")]


def test_borne_max_pages_signalee():
    faux = FauxPartenaire(fixe={"data": {"offres": [{"id": "X", "nom": "Toujours là", "tarif": {"montant": 1}}]}})
    resultat = connecteur(faux).collecter_detaille(source(pagination={"type": "page", "max_pages": 2}))
    assert len(faux.requetes) == 2
    assert resultat.avertissements == [("API partenaire « Agence fictive » : lecture arrêtée à max_pages = 2 "
                                        "(d'autres pages existent peut-être)")]


def test_devises_converties_ou_ecartees():
    elements = [{"id": "E1", "nom": "En euros", "tarif": {"montant": 100, "devise": "EUR"}},
                {"id": "E2", "nom": "En dinars", "tarif": {"montant": 80, "devise": "TND"}},
                {"id": "E3", "nom": "En yens", "tarif": {"montant": 5000, "devise": "JPY"}}]
    resultat = connecteur(FauxPartenaire(fixe={"data": {"offres": elements}})).collecter_detaille(
        source(pagination=None, champ_devise="tarif.devise", taux_change=TAUX_TEST))
    offres = {o.ref_externe: o for o in resultat.offres}
    assert offres["E1"].prix_dt == 350.0
    assert offres["E1"].details["montant_origine"] == 100.0 and offres["E1"].details["devise_origine"] == "EUR"
    assert offres["E1"].details["taux_change"]["source"].startswith("TEST")
    assert offres["E2"].prix_dt == 80.0 and "devise_origine" not in offres["E2"].details
    assert [(r.ref_externe, "JPY" in r.motif) for r in resultat.rejets] == [("E3", True)]


@pytest.mark.parametrize("reponse", [
    {"data": {}},                       # chemin_liste absent
    {"data": {"offres": {"id": 1}}},    # pas une liste
    [{"id": "SEJ-001"}],                # liste à la racine alors qu'un objet est attendu
])
def test_structure_invalide_fait_echouer_la_collecte(reponse):
    with pytest.raises(ReponseInvalide, match="data.offres n'est pas une liste"):
        connecteur(FauxPartenaire(fixe=reponse)).collecter(source())


def test_tous_les_elements_invalides_font_echouer_la_collecte():
    faux = FauxPartenaire(fixe={"data": {"offres": [{"id": "Z1"}, "cassé"]}})
    with pytest.raises(ReponseInvalide, match="les 2 éléments reçus sont tous invalides"):
        connecteur(faux).collecter(source(pagination=None))


def test_reponse_vide_n_est_pas_une_erreur():
    resultat = connecteur(FauxPartenaire(fixe={"data": {"offres": []}})).collecter_detaille(source(pagination=None))
    assert (resultat.offres, resultat.rejets) == ([], [])


def test_echec_d_une_page_ne_renvoie_aucune_offre():
    pages = {"1": charger("page_1.json"), "2": httpx.Response(503, text="maintenance")}
    with pytest.raises(SourceIndisponible) as exc:
        connecteur(FauxPartenaire(pages=pages)).collecter(source())
    assert str(exc.value).startswith("API partenaire « Agence fictive » : erreur du serveur (HTTP 503)")


def test_cle_absente(monkeypatch, tmp_path):
    monkeypatch.delenv("PARTENAIRE_TEST_CLE", raising=False)
    faux = FauxPartenaire()
    with pytest.raises(CleAbsente, match="PARTENAIRE_TEST_CLE"):
        connecteur(faux, lire=lambda nom: lire_cle(nom, tmp_path / ".env")).collecter(source())
    assert faux.requetes == []


def test_cle_jamais_dans_les_messages_ni_les_journaux(caplog):
    caplog.set_level("DEBUG")
    with pytest.raises(SourceIndisponible) as exc:
        connecteur(FauxPartenaire(fixe=httpx.Response(500, json={"detail": "panne"}))).collecter(source())
    assert "panne" in str(exc.value)
    assert FAUSSE_CLE not in str(exc.value) and FAUSSE_CLE not in caplog.text


@pytest.mark.parametrize(("config", "extrait"), [
    ({"correspondance": {"ref_externe": "id", "prix_dt": "p"}}, "obligatoire(s) absent(s) titre"),
    ({"correspondance": CONFIG["correspondance"] | {"prix_ttc": "x"}}, "inconnu(s) prix_ttc"),
    ({"devise": "EUR"}, "devise EUR sans taux_change"),
    ({"pagination": {"type": "curseur"}}, "curseur sans chemin_suivant"),
    ({"url": "ftp://partenaire.example/offres"}, "http(s)"),
    ({"type_offre": "croisiere"}, "type_offre"),
    ({"option_inconnue": True}, "option_inconnue"),
])
def test_configuration_invalide_avant_tout_appel(config, extrait):
    faux = FauxPartenaire()
    with pytest.raises(ConfigurationInvalide, match="Agence fictive") as exc:
        connecteur(faux).collecter(source(**config))
    assert extrait in str(exc.value)
    assert faux.requetes == []
