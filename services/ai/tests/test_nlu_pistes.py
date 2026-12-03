"""Pistes NLU (28/11/2026) : jeu de validation, variante B (priorité des règles), statut `delai`
dans `llm_appels`, préchauffage d'Ollama au démarrage. LLM simulés, aucun réseau ni base."""

import asyncio
import sys
from datetime import date

import pytest

from app.llm.base import LLMProvider, Message, ReponseLLM
from app.llm.fabrique import ClientLLM
from app.llm.journal import JournalMemoire
from app.models import STATUTS_APPEL_LLM
from app.nlu import prechauffage as p
from app.nlu.extraction import AVERTISSEMENT_REPLI, comprendre, fusionner
from app.nlu.regles import extraire
from scripts import evaluer_nlu, jeu_nlu

REF = date(2026, 11, 25)
A_DEUX = "On part de Tunis en avion, 4 jours à Djerba, 1200 DT à deux, avec une voiture"


def sortie_llm(**champs):
    base = {"type_voyage": None, "nb_voyageurs": None, "nb_adultes": None, "nb_enfants": None, "preferences": [],
            "activites_souhaitees": [], "niveau_marche_max": None, "mobilite_reduite": None, "hors_sujet": False}
    return base | champs


# --- 1. Jeu de validation ---------------------------------------------------------

def _toutes_validation():
    return jeu_nlu.lire_jsonl(jeu_nlu.DOSSIER_EVAL / jeu_nlu.FICHIER_VALIDATION)


def test_validation_propositions_annotees_et_valides():
    propositions = [d for d in _toutes_validation() if d["source"] == "genere"]
    assert 20 <= len(propositions) <= 30
    for d in propositions:
        assert d["jeu"] == "validation" and d["texte"].strip()
        assert jeu_nlu.valider(d) == [], d["id"]
    assert "V-001" not in {d["id"] for d in propositions}  # retirée : elle a servi à corriger les règles


def test_validation_entierement_relue():
    lignes = _toutes_validation()
    assert len(lignes) == 29 and len({d["id"] for d in lignes}) == 29
    assert {d["source"] for d in lignes} == {"genere"}  # pas de places « équipe » (abandonnées)
    for d in lignes:
        assert d["statut"] in jeu_nlu.STATUTS_RELUS and d["relu_par"] == "ali" and "a_trancher" not in d
    assert len(jeu_nlu.demandes_du_jeu("validation")) == 29


def test_validation_ignore_une_place_vide(tmp_path):
    vide = {"id": "V-101", "source": "humain", "jeu": "validation", "date_reference": "2026-11-25",
            "texte": "", "attendu": None, "statut": "a_relire", "tags": []}
    jeu_nlu.ecrire_jsonl(tmp_path / jeu_nlu.FICHIER_VALIDATION, [*_toutes_validation()[:2], vide])
    chargees = [d["id"] for d in jeu_nlu.demandes_validation(tmp_path, relues_seulement=False)]
    assert chargees == ["V-002", "V-003"]


def test_validation_seulement_relues_pour_evaluation():
    for d in jeu_nlu.demandes_du_jeu("validation"):
        assert d["statut"] in jeu_nlu.STATUTS_RELUS and d["jeu"] == "validation"


def test_validation_couverture():
    propositions = [d for d in _toutes_validation() if d["source"] == "genere"]
    langues = [d["attendu"]["langue"] for d in propositions]
    assert langues.count("ar") >= 5 and langues.count("darija") >= 3 and langues.count("en") >= 2
    marche = sum(d["attendu"]["contraintes"]["niveau_marche_max"] is not None for d in propositions)
    assert marche >= 5  # sinon `niveau_marche_max` sortirait de la moyenne macro
    assert sum(d["attendu"]["type_voyage"] is not None for d in propositions) >= 5
    assert sum("transport" in d["tags"] for d in propositions) >= 10


def test_validation_sans_fuite_et_dev_test_inchanges():
    assert jeu_nlu.fuites_validation() == []
    assert len(jeu_nlu.demandes_du_jeu("dev")) == 77 and len(jeu_nlu.demandes_du_jeu("test")) == 115
    assert jeu_nlu.FICHIER_VALIDATION not in jeu_nlu.FICHIERS_JEU


def test_recouvrement_textes():
    assert jeu_nlu.recouvrement_textes("3 jours à Djerba en famille", "3 jours a djerba en famille") == 1.0
    assert jeu_nlu.recouvrement_textes("plage Sousse", "désert Tozeur") == 0.0


@pytest.mark.parametrize("argv, message", [
    (["--jeu", "validation", "--erreurs"], "--erreurs est réservé au jeu dev"),
    (["--jeu", "test", "--erreurs"], "--erreurs est réservé au jeu dev"),
    (["--methode", "regles", "--priorite-regles"], "--priorite-regles ne concerne que"),
    (["--etiquette", "final/../x"], "--etiquette"),
])
def test_script_refus_avant_toute_lecture(monkeypatch, argv, message):
    monkeypatch.setattr(sys, "argv", ["evaluer_nlu.py", *argv])
    monkeypatch.setattr(evaluer_nlu, "regenerer_nlu_demandes", lambda: pytest.fail("jeu lu malgré le refus"))
    with pytest.raises(SystemExit) as exc:
        evaluer_nlu.main()
    assert message in str(exc.value)


def test_origines_validation_publiees_a_part(tmp_path):
    def resultat(ident, source):
        attendu = jeu_nlu.lire_jsonl(jeu_nlu.DOSSIER_EVAL / jeu_nlu.FICHIER_VALIDATION)[0]["attendu"]
        demande = {"id": ident, "source": source, "jeu": "validation", "attendu": attendu}
        return evaluer_nlu.Resultat(demande, attendu, 0, "regles", False)

    run = evaluer_nlu.Run("regles", "validation", [resultat("V-002", "genere"), resultat("V-003", "genere")])
    sortie = evaluer_nlu.analyser(run, tmp_path / "nlu_regles_validation", "")
    assert sortie["par_groupe"]["origine = propositions"]["n"] == 2
    assert not any(g.startswith("source =") for g in sortie["par_groupe"])


# --- 1-bis. Relecture Excel du jeu de validation -------------------------------------

def _scripts():
    chemin = str(jeu_nlu.DOSSIER_EVAL.parents[1] / "scripts")
    if chemin not in sys.path:
        sys.path.insert(0, chemin)
    import generer_relecture as g
    import importer_relecture as imp

    return g, imp


@pytest.fixture
def validation_copie(tmp_path):
    """Copie du jeu de validation remise « à relire », avec une place vide, pour rejouer la relecture."""
    dossier = tmp_path / "eval"
    dossier.mkdir()
    lignes = _toutes_validation()
    for d in lignes:
        d["statut"] = "a_relire"
        d.pop("relu_par", None)
    lignes.append({"id": "V-101", "source": "humain", "jeu": "validation", "date_reference": "2026-11-25",
                   "texte": "", "attendu": None, "statut": "a_relire", "tags": []})
    jeu_nlu.ecrire_jsonl(dossier / jeu_nlu.FICHIER_VALIDATION, lignes)
    return dossier


def test_excel_validation_format_et_listes(validation_copie, tmp_path):
    from openpyxl import load_workbook

    g, _ = _scripts()
    chemin = g.generer_validation(tmp_path / "relecture", dossier_eval=validation_copie)
    classeur = load_workbook(chemin)
    assert classeur.sheetnames == [g.FEUILLE, "Lisez-moi"]
    feuille = classeur[g.FEUILLE]
    assert [c.value for c in feuille[1]] == list(g.EN_TETES_VALIDATION)
    ids = [feuille.cell(r, 1).value for r in range(2, feuille.max_row + 1)]
    assert len(ids) == 30 and ids[0] == "V-002" and ids[-1] == "V-101"
    col = {nom: feuille.cell(1, i).column_letter for i, nom in enumerate(g.EN_TETES_VALIDATION, start=1)}
    listes = {str(v.sqref).split(":")[0].rstrip("0123456789"): v.formula1 for v in feuille.data_validations.dataValidation}
    assert listes[col["statut"]] == '"valide,corrige"'
    assert listes[col["relu_par"]] == '"' + ",".join(g.RELECTEURS) + '"'
    assert col["type_voyage"] in listes and col["vol"] in listes and col["destination"] in listes
    aide = " ".join(str(r[0].value) for r in classeur["Lisez-moi"].iter_rows())
    assert "--validation" in aide and "relu_par" in aide


def test_excel_validation_jamais_ecrase_une_relecture(validation_copie, tmp_path):
    from openpyxl import load_workbook

    g, _ = _scripts()
    dossier = tmp_path / "relecture"
    chemin = g.generer_validation(dossier, dossier_eval=validation_copie)
    with pytest.raises(SystemExit, match="existe déjà"):
        g.generer_validation(dossier, dossier_eval=validation_copie)
    g.generer_validation(dossier, ecraser=True, dossier_eval=validation_copie)  # rien de saisi : permis
    classeur = load_workbook(chemin)
    feuille = classeur[g.FEUILLE]
    feuille.cell(2, g.EN_TETES_VALIDATION.index("statut") + 1).value = "valide"
    classeur.save(chemin)
    with pytest.raises(SystemExit, match="relecture commencée"):
        g.generer_validation(dossier, ecraser=True, dossier_eval=validation_copie)


def test_import_validation_aller_retour(validation_copie, tmp_path):
    from openpyxl import load_workbook

    g, imp = _scripts()
    dossier = tmp_path / "relecture"
    chemin = g.generer_validation(dossier, dossier_eval=validation_copie)
    # Un fichier de relecture « classique » dans le même dossier ne doit pas être lu en mode validation.
    from openpyxl import Workbook

    Workbook().save(dossier / "relecture_ali.xlsx")  # illisible en mode classique : prouve qu'il est ignoré
    avant = jeu_nlu.lire_jsonl(validation_copie / jeu_nlu.FICHIER_VALIDATION)

    classeur = load_workbook(chemin)
    feuille = classeur[g.FEUILLE]
    col = {nom: i for i, nom in enumerate(g.EN_TETES_VALIDATION, start=1)}
    rangee = {feuille.cell(r, 1).value: r for r in range(2, feuille.max_row + 1)}
    for ident, valeurs in {
        "V-002": {"statut": "valide", "relu_par": "ali"},
        "V-003": {"nb_nuits": 3, "statut": "corrige", "relu_par": "ons", "commentaire": "3 nuits"},
        "V-004": {"statut": "valide"},                       # relu_par manquant → erreur
        "V-101": {"statut": "valide", "relu_par": "ali"},    # place vide → erreur
    }.items():
        for nom, valeur in valeurs.items():
            feuille.cell(rangee[ident], col[nom]).value = valeur
    classeur.save(chemin)

    simulation = imp.importer(dossier, validation_copie, appliquer=False, validation=True)
    assert jeu_nlu.lire_jsonl(validation_copie / jeu_nlu.FICHIER_VALIDATION) == avant
    rapport = imp.importer(dossier, validation_copie, appliquer=True, validation=True)
    assert rapport.appliquees == simulation.appliquees == {"valide": 1, "corrige": 1}
    assert any("V-004" in e and "relu_par" in e for e in rapport.erreurs)
    assert any("V-101" in e and "place encore vide" in e for e in rapport.erreurs)
    apres = {d["id"]: d for d in jeu_nlu.lire_jsonl(validation_copie / jeu_nlu.FICHIER_VALIDATION)}
    assert apres["V-002"]["statut"] == "valide" and apres["V-002"]["relu_par"] == "ali"
    assert "a_trancher" not in apres["V-002"]
    v003 = apres["V-003"]
    assert v003["statut"] == "corrige" and v003["relu_par"] == "ons" and v003["attendu"]["nb_nuits"] == 3
    assert apres["V-004"]["statut"] == "a_relire" and apres["V-101"]["attendu"] is None
    # Seul le fichier de validation a été écrit dans le dossier du jeu.
    assert sorted(p.name for p in validation_copie.iterdir()) == [jeu_nlu.FICHIER_VALIDATION]


def test_import_classique_ignore_le_fichier_de_validation(validation_copie, tmp_path):
    g, imp = _scripts()
    dossier = tmp_path / "relecture"
    g.generer_validation(dossier, dossier_eval=validation_copie)
    rapport = imp.importer(dossier, validation_copie, appliquer=False)
    assert rapport.erreurs == [f"aucun fichier relecture_*.xlsx dans {dossier}"]


# --- 2. Variante B : priorité des règles ------------------------------------------

def test_variante_b_type_voyage_jamais_du_llm():
    regles = extraire(A_DEUX, REF)
    assert regles.brut["type_voyage"] is None  # « à deux » : les règles ne tranchent pas
    llm = sortie_llm(type_voyage="amis")
    assert fusionner(regles, llm, A_DEUX)["type_voyage"] == "amis"  # variante A (actuelle)
    assert fusionner(regles, llm, A_DEUX, priorite_regles=True)["type_voyage"] is None


def test_variante_b_niveau_marche_jamais_du_llm():
    texte = "3 jours à Sousse avec ma femme, 800 DT"
    regles = extraire(texte, REF)
    assert regles.brut["contraintes"]["niveau_marche_max"] is None
    llm = sortie_llm(niveau_marche_max=2, mobilite_reduite=True)
    a = fusionner(regles, llm, texte)
    b = fusionner(regles, llm, texte, priorite_regles=True)
    assert a["contraintes"]["niveau_marche_max"] == 2 and b["contraintes"]["niveau_marche_max"] is None
    assert b["contraintes"]["mobilite_reduite"] is True  # inchangé : hors du périmètre de la variante B


def test_variante_b_garde_la_valeur_sure_des_regles():
    texte = "Avec ma femme et nos 2 enfants, 4 jours à Hammamet, 1500 DT"
    regles = extraire(texte, REF)
    assert regles.brut["type_voyage"] == "famille"
    b = fusionner(regles, sortie_llm(type_voyage="amis"), texte, priorite_regles=True)
    assert b["type_voyage"] == "famille"


class FauxLLM:
    def __init__(self, donnees):
        self.donnees = donnees

    async def generer(self, messages, **params):
        return ReponseLLM(texte="", provider="ollama", modele="qwen2.5:3b", donnees=self.donnees, latence_ms=5)


@pytest.mark.anyio
async def test_comprendre_transmet_priorite_regles():
    faux = FauxLLM(sortie_llm(type_voyage="amis"))
    a = await comprendre(A_DEUX, REF, client_llm=faux)
    b = await comprendre(A_DEUX, REF, client_llm=faux, priorite_regles=True)
    assert a.methode == b.methode == "hybride"
    assert a.demande.type_voyage == "amis" and b.demande.type_voyage is None


def test_route_variante_b_activee_par_defaut():
    from app.config import Settings

    assert Settings.model_fields["NLU_PRIORITE_REGLES"].default is True  # retenue sur la validation


# --- 3. Statut `delai` dans llm_appels ----------------------------------------------

class Lent(LLMProvider):
    nom = "ollama"

    def __init__(self, attente_s: float):
        self.attente_s = attente_s

    @property
    def modele(self):
        return "qwen2.5:3b"

    async def generer(self, messages, systeme=None, outils=None, schema_sortie=None, max_tokens=16000,
                      temperature=None):
        await asyncio.sleep(self.attente_s)
        return ReponseLLM(texte="", provider="ollama", modele=self.modele, donnees={}, latence_ms=1)


def client_lent(attente_s=5.0):
    journal = JournalMemoire()
    return ClientLLM("ollama", Lent(0), Lent(attente_s), journal), journal


def test_statut_delai_declare():
    assert "delai" in STATUTS_APPEL_LLM


@pytest.mark.anyio
async def test_appel_coupe_par_le_delai_journalise():
    llm, journal = client_lent()
    with pytest.raises(asyncio.TimeoutError):
        await asyncio.wait_for(llm.generer([Message("user", "x")], usage="nlu"), timeout=0.05)
    assert len(journal.lignes) == 1
    ligne = journal.lignes[0]
    assert (ligne["provider"], ligne["statut"], ligne["usage"]) == ("ollama", "delai", "nlu")
    assert ligne["latence_ms"] >= 40 and "délai" in ligne["erreur"]


@pytest.mark.anyio
async def test_comprendre_repli_et_ligne_delai():
    llm, journal = client_lent()
    r = await comprendre(A_DEUX, REF, client_llm=llm, delai_s=0.05)
    assert r.methode == "regles" and AVERTISSEMENT_REPLI in r.avertissements
    assert [ligne["statut"] for ligne in journal.lignes] == ["delai"]


@pytest.mark.anyio
async def test_appel_rapide_reste_en_succes():
    llm, journal = client_lent(attente_s=0)
    await asyncio.wait_for(llm.generer([Message("user", "x")], usage="nlu"), timeout=1)
    assert [ligne["statut"] for ligne in journal.lignes] == ["succes"]


# --- 4. Préchauffage au démarrage --------------------------------------------------

class FauxOllama:
    url = "http://127.0.0.1:11434"

    def __init__(self, joignable=True):
        self.joignable = joignable

    async def est_joignable(self):
        return self.joignable


class FauxClient:
    def __init__(self, mode="ollama", cle=False, joignable=True, donnees=None, attente_s=0.0):
        self.mode = mode
        self.claude = type("C", (), {"cle_presente": cle})()
        self.ollama = FauxOllama(joignable)
        self.donnees = sortie_llm() if donnees is None else donnees
        self.attente_s = attente_s
        self.appels: list[dict] = []

    async def generer(self, messages, **params):
        self.appels.append(params)
        await asyncio.sleep(self.attente_s)
        return ReponseLLM(texte="", provider="ollama", modele="qwen2.5:3b", donnees=self.donnees, latence_ms=5)


@pytest.mark.parametrize("mode, cle, attendu", [
    ("ollama", True, True), ("ollama", False, True), ("auto", False, True), ("auto", True, False),
    ("claude", False, False),
])
def test_cible_ollama_jamais_claude(mode, cle, attendu):
    assert p.cible_ollama(FauxClient(mode, cle)) is attendu


@pytest.mark.parametrize("mode, cle_groq, attendu", [
    ("auto", True, False),   # auto avec Groq : l'appel irait vers Groq (quota gratuit), pas de préchauffage
    ("auto", False, True),   # Groq présent mais sans clé : Ollama, comme avant
    ("groq", True, False), ("groq", False, False), ("ollama", True, True),
])
def test_cible_ollama_jamais_groq(mode, cle_groq, attendu):
    client = FauxClient(mode, cle=False)
    client.groq = type("G", (), {"cle_presente": cle_groq})()
    assert p.cible_ollama(client) is attendu


@pytest.mark.anyio
async def test_prechauffage_appel_hybride_puis_pret():
    client, etat = FauxClient(), {}
    await p.prechauffer(client, 5, etat)
    assert etat["statut"] == "pret" and "duree_s" in etat
    assert len(client.appels) == 1 and client.appels[0]["usage"] == "nlu"
    # Même schéma réduit que la route : c'est ce cache de prompt qu'il faut construire.
    assert "budget_montant" not in client.appels[0]["schema_sortie"]["properties"]


@pytest.mark.anyio
@pytest.mark.parametrize("client, statut", [
    (FauxClient(mode="auto", cle=True), "ignore"),
    (FauxClient(mode="claude"), "ignore"),
    (FauxClient(joignable=False), "injoignable"),
    (None, "ignore"),
])
async def test_prechauffage_sans_appel(client, statut):
    etat = {}
    await p.prechauffer(client, 5, etat)
    assert etat["statut"] == statut
    assert client is None or client.appels == []


@pytest.mark.anyio
async def test_prechauffage_trop_lent_finit_en_repli():
    etat = {}
    await p.prechauffer(FauxClient(attente_s=1), 0.05, etat)
    assert etat["statut"] == "repli"


class Etat:
    pass


class FauxApp:
    def __init__(self, llm):
        self.state = Etat()
        self.state.llm = llm


class Reglages:
    NLU_PRECHAUFFAGE = True
    NLU_DELAI_PRECHAUFFAGE_S = 5


@pytest.mark.anyio
async def test_lancer_prechauffage_ne_bloque_pas():
    app = FauxApp(FauxClient(attente_s=0.2))
    tache = p.lancer_prechauffage(app, Reglages)
    assert tache is not None and not tache.done()  # le démarrage n'attend pas
    await tache
    assert app.state.prechauffage["statut"] == "pret"


@pytest.mark.anyio
async def test_lancer_prechauffage_desactive():
    class Off(Reglages):
        NLU_PRECHAUFFAGE = False

    app = FauxApp(FauxClient())
    assert p.lancer_prechauffage(app, Off) is None
    assert app.state.prechauffage == {"statut": "desactive"}


def test_tests_sans_prechauffage():
    from app.config import settings

    assert settings.NLU_PRECHAUFFAGE is False  # conftest : aucun appel LLM réel dans les tests
