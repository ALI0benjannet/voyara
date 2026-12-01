"""Jeu d'évaluation NLU (étape 4) : lecture, vocabulaire, règles dérivées, validation, écarts.

Source unique des règles de `data/eval/README.md` côté code : la génération des fichiers de
relecture, leur import et l'accord entre annotateurs passent tous par ce module.
Aucune dépendance au service (pas de base, pas de réseau) : utilisable seul depuis scripts/.
"""

import json
import re
import unicodedata
from datetime import date
from pathlib import Path
from typing import Any

DOSSIER_EVAL = Path(__file__).resolve().parents[1] / "data" / "eval"
FICHIER_HUMAINES = "demandes_humaines_a_annoter.jsonl"
FICHIERS_JEU = (FICHIER_HUMAINES, "nlu_dev.jsonl", "nlu_test.jsonl")
# Troisième jeu (pistes NLU, 28/11/2026) : choisir entre variantes sans toucher au test. Fichier à
# part, hors FICHIERS_JEU : la répartition dev / test (graine fixe) ne dépend jamais de lui.
FICHIER_VALIDATION = "nlu_validation.jsonl"
JEUX = ("dev", "test", "validation")

# --- Vocabulaire (README §2) ---------------------------------------------------
# Les 29 villes du référentiel du moteur IA (app/villes.py) : chefs-lieux des 24 gouvernorats
# + Sidi Bou Saïd, Hammamet, Djerba, Tabarka et Douz (09/11/2026)
VILLES_CATALOGUE = ("Djerba", "Tunis", "Sidi Bou Saïd", "Sousse", "Hammamet", "Monastir", "Tozeur", "Kairouan",
                    "Tabarka",
                    "Ariana", "Ben Arous", "La Manouba", "Nabeul", "Zaghouan", "Bizerte", "Béja", "Jendouba",
                    "Le Kef", "Siliana", "Mahdia", "Sfax", "Kasserine", "Sidi Bouzid", "Gabès", "Médenine",
                    "Tataouine", "Gafsa", "Kébili", "Douz")
# Thèmes de l'étape 2 (services/catalog/app/tags_ia.py)
THEMES = ("plage", "culture", "histoire", "nature", "gastronomie",
          "aventure", "detente", "shopping", "nautique", "desert")
TYPES_VOYAGE = ("famille", "couple", "solo", "amis", "groupe")
LANGUES = ("fr", "en", "ar", "darija")
BESOINS = ("oui", "non", "indifferent")
PRIORITES = ("prix", "confort")
BASES_BUDGET = ("total", "par_personne", "par_nuit", "par_jour")
CHAMPS_MANQUANTS = ("destination", "duree", "budget", "voyageurs", "ville_depart", "date_debut")
STATUTS = ("a_relire", "valide", "corrige")
STATUTS_RELUS = ("valide", "corrige")
DUREE_MAX_JOURS = 60  # au-delà de 14 : avertissement « planning limité à 14 jours » (étape 7)
LONGUEUR_MAX_ACTIVITE = 80


# --- Activités souhaitées : normalisation et appariement (F1) --------------------
# Les activités sont des textes courts tels que dits par le client : une comparaison exacte
# serait trop sévère (« musée du Bardo » vs « le musée du bardo »). Règle d'appariement
# (README §3) : après normalisation, deux activités correspondent si elles sont égales, si l'une
# contient l'autre, ou si leurs mots se recouvrent à 50 % ou plus (Jaccard) ; appariement un à un.

_MOTS_VIDES = {
    "le", "la", "les", "l", "un", "une", "des", "du", "de", "d", "au", "aux", "en", "et", "ou", "a",
    "the", "a", "an", "of", "to", "and", "or", "in", "on", "w", "f", "el", "l", "fil", "wala",
}


def normaliser_activite(texte: str) -> list[str]:
    """Mots significatifs : minuscules, sans accents ni ponctuation, sans mots vides ni « ال »."""
    sans_accents = "".join(c for c in unicodedata.normalize("NFKD", texte) if not unicodedata.combining(c))
    mots = re.findall(r"\w+", sans_accents.lower())
    sortie = []
    for mot in mots:
        if len(mot) > 3 and mot.startswith("ال"):
            mot = mot[2:]
        if mot not in _MOTS_VIDES:
            sortie.append(mot)
    return sortie


def activites_correspondent(a: str, b: str) -> bool:
    ma, mb = normaliser_activite(a), normaliser_activite(b)
    if not ma or not mb:
        return False
    ja, jb = " ".join(ma), " ".join(mb)
    if ja == jb or f" {ja} " in f" {jb} " or f" {jb} " in f" {ja} ":
        return True
    sa, sb = set(ma), set(mb)
    return len(sa & sb) / len(sa | sb) >= 0.5


def apparier_activites(predites: list[str], attendues: list[str]) -> int:
    """Nombre de vrais positifs (appariement glouton un à un, dans l'ordre des attendues)."""
    libres = list(predites)
    vrais = 0
    for attendue in attendues:
        for i, predite in enumerate(libres):
            if activites_correspondent(predite, attendue):
                vrais += 1
                del libres[i]
                break
    return vrais


# --- Lecture / écriture ----------------------------------------------------------

def lire_jsonl(chemin: Path) -> list[dict]:
    return [json.loads(l) for l in chemin.read_text(encoding="utf-8").splitlines() if l.strip()]


def ecrire_jsonl(chemin: Path, lignes: list[dict]) -> None:
    chemin.write_text("".join(json.dumps(l, ensure_ascii=False) + "\n" for l in lignes), encoding="utf-8")


def charger_jeu(dossier: Path = DOSSIER_EVAL) -> dict[str, list[dict]]:
    """{nom de fichier: demandes}, dans l'ordre de FICHIERS_JEU."""
    return {nom: lire_jsonl(dossier / nom) for nom in FICHIERS_JEU if (dossier / nom).exists()}


# --- Règles dérivées -------------------------------------------------------------

def champs_manquants(a: dict) -> list[str]:
    """Règle des champs essentiels (README §3). Pas de question de budget s'il est illimité."""
    if a.get("hors_sujet"):
        return []
    manquants = []
    if a.get("destination") is None:
        manquants.append("destination")
    if a.get("duree_jours") is None:
        manquants.append("duree")
    if a.get("budget_montant") is None and not a.get("budget_illimite"):
        manquants.append("budget")
    if a.get("nb_voyageurs") is None:
        manquants.append("voyageurs")
    if (a.get("besoins_transport") or {}).get("vol") == "oui":
        if a.get("ville_depart") is None:
            manquants.append("ville_depart")
        if a.get("date_debut") is None:
            manquants.append("date_debut")
    return manquants


def deriver(a: dict) -> None:
    """Recalcule les champs qui découlent des autres (jamais saisis à la main)."""
    a["budget_total_dt"] = a.get("budget_montant") if a.get("budget_devise") == "TND" else None
    a["champs_manquants"] = champs_manquants(a)


# --- Validation ------------------------------------------------------------------

def _date_iso(valeur: Any) -> date | None:
    if valeur is None:
        return None
    return date.fromisoformat(str(valeur))


def valider(demande: dict) -> list[str]:
    """Liste des incohérences d'une demande annotée (vide = valide)."""
    erreurs: list[str] = []
    a = demande.get("attendu") or {}

    def err(message: str) -> None:
        erreurs.append(message)

    def dans(champ: str, valeur: Any, autorisees: tuple, nul_ok: bool = True) -> None:
        if valeur is None and nul_ok:
            return
        if valeur not in autorisees:
            err(f"{champ} = {valeur!r} interdit (attendu : {', '.join(map(str, autorisees))})")

    def entier(champ: str, valeur: Any, mini: int, maxi: int) -> None:
        if valeur is None:
            return
        if not isinstance(valeur, int) or isinstance(valeur, bool) or not mini <= valeur <= maxi:
            err(f"{champ} = {valeur!r} hors limites ({mini} à {maxi})")

    def booleen(champ: str, valeur: Any, nul_ok: bool = True) -> None:
        if valeur is None and nul_ok:
            return
        if not isinstance(valeur, bool):
            err(f"{champ} = {valeur!r} : vrai ou faux attendu")

    dans("source", demande.get("source"), ("humain", "genere"), nul_ok=False)
    dans("jeu", demande.get("jeu"), JEUX)
    dans("statut", demande.get("statut"), STATUTS, nul_ok=False)
    try:
        reference = _date_iso(demande.get("date_reference"))
        if reference is None:
            err("date_reference absente")
    except ValueError:
        reference = None
        err(f"date_reference = {demande.get('date_reference')!r} : format AAAA-MM-JJ attendu")

    dans("destination", a.get("destination"), VILLES_CATALOGUE)
    autres = a.get("autres_villes")
    if not isinstance(autres, list):
        err("autres_villes doit être une liste")
    else:
        for ville in autres:
            dans("autres_villes", ville, VILLES_CATALOGUE, nul_ok=False)
        if len(set(autres)) != len(autres):
            err("autres_villes contient un doublon")
        if a.get("destination") in autres:
            err("autres_villes répète la destination")
        if autres and a.get("destination") is None:
            err("autres_villes sans destination principale")

    try:
        debut = _date_iso(a.get("date_debut"))
        if debut and reference and debut < reference:
            err(f"date_debut {debut} antérieure à date_reference {reference}")
    except ValueError:
        err(f"date_debut = {a.get('date_debut')!r} : format AAAA-MM-JJ attendu")

    jours, nuits = a.get("duree_jours"), a.get("nb_nuits")
    entier("duree_jours", jours, 1, DUREE_MAX_JOURS)
    entier("nb_nuits", nuits, 0, DUREE_MAX_JOURS)
    if isinstance(jours, int) and isinstance(nuits, int) and nuits not in (jours - 1, jours):
        err(f"duree_jours {jours} et nb_nuits {nuits} incohérents (nuits = jours ou jours - 1)")
    if (jours is None) != (nuits is None):
        err("duree_jours et nb_nuits : renseigner les deux ou aucun (règle unique du README)")

    montant, devise, base = a.get("budget_montant"), a.get("budget_devise"), a.get("budget_base")
    if montant is not None and (not isinstance(montant, (int, float)) or isinstance(montant, bool) or montant <= 0):
        err(f"budget_montant = {montant!r} : nombre > 0 attendu")
    if (montant is None) != (devise is None):
        err("budget_montant et budget_devise : renseigner les deux ou aucun")
    if devise is not None and not (isinstance(devise, str) and len(devise) == 3 and devise.isalpha() and devise.isupper()):
        err(f"budget_devise = {devise!r} : code ISO en 3 majuscules attendu (TND, EUR…)")
    if (montant is None) != (base is None):
        err("budget_montant et budget_base : renseigner les deux ou aucun")
    dans("budget_base", base, BASES_BUDGET)
    booleen("budget_illimite", a.get("budget_illimite"), nul_ok=False)
    if a.get("budget_illimite") and montant is not None:
        err("budget_illimite = vrai mais budget_montant renseigné")

    voyageurs, adultes, enfants = a.get("nb_voyageurs"), a.get("nb_adultes"), a.get("nb_enfants")
    entier("nb_voyageurs", voyageurs, 1, 500)
    entier("nb_adultes", adultes, 1, 500)
    entier("nb_enfants", enfants, 0, 500)
    if (adultes is None) != (enfants is None):
        err("nb_adultes et nb_enfants : renseigner les deux ou aucun")
    if isinstance(adultes, int) and isinstance(enfants, int):
        if voyageurs != adultes + enfants:
            err(f"nb_voyageurs {voyageurs} ≠ adultes + enfants ({adultes} + {enfants})")
    dans("type_voyage", a.get("type_voyage"), TYPES_VOYAGE)
    if a.get("type_voyage") == "solo" and voyageurs not in (None, 1):
        err(f"type_voyage solo mais nb_voyageurs = {voyageurs}")
    if a.get("type_voyage") == "couple" and adultes not in (None, 2):
        err(f"type_voyage couple mais nb_adultes = {adultes}")

    prefs = a.get("preferences")
    if not isinstance(prefs, list):
        err("preferences doit être une liste")
    else:
        for theme in prefs:
            dans("preferences", theme, THEMES, nul_ok=False)
        if len(set(prefs)) != len(prefs):
            err("preferences contient un doublon")

    activites = a.get("activites_souhaitees")
    if not isinstance(activites, list):
        err("activites_souhaitees doit être une liste")
    else:
        for activite in activites:
            if not isinstance(activite, str) or not activite.strip():
                err(f"activites_souhaitees : texte non vide attendu ({activite!r})")
            elif len(activite) > LONGUEUR_MAX_ACTIVITE:
                err(f"activites_souhaitees : « {activite[:30]}… » dépasse {LONGUEUR_MAX_ACTIVITE} caractères")
            elif ";" in activite:
                err(f"activites_souhaitees : « {activite} » contient « ; » (séparateur réservé)")
        if len({x.strip().lower() for x in activites if isinstance(x, str)}) != len(activites):
            err("activites_souhaitees contient un doublon")

    c = a.get("contraintes") or {}
    entier("niveau_marche_max", c.get("niveau_marche_max"), 1, 3)
    booleen("mobilite_reduite", c.get("mobilite_reduite"))
    if c.get("horaires") is not None and not isinstance(c.get("horaires"), str):
        err("horaires doit être un texte")

    dans("langue", a.get("langue"), LANGUES, nul_ok=False)
    depart = a.get("ville_depart")
    if depart is not None and (not isinstance(depart, str) or not depart.strip()):
        err("ville_depart doit être un texte non vide")
    if depart is not None and depart == a.get("destination"):
        err("ville_depart identique à la destination")

    b = a.get("besoins_transport") or {}
    for cle in ("vol", "voiture", "transfert"):
        dans(f"besoins_transport.{cle}", b.get(cle), BESOINS, nul_ok=False)
    p = a.get("preferences_transport") or {}
    booleen("vol_direct", p.get("vol_direct"))
    booleen("boite_auto", p.get("boite_auto"))
    dans("priorite", p.get("priorite"), PRIORITES)
    booleen("budget_inclut_transport", a.get("budget_inclut_transport"), nul_ok=False)
    booleen("hors_sujet", a.get("hors_sujet"), nul_ok=False)
    if a.get("hors_sujet") and any(a.get(k) is not None for k in ("destination", "duree_jours", "budget_montant")):
        err("hors_sujet = vrai mais destination, durée ou budget renseigné")

    if a.get("champs_manquants") != champs_manquants(a):
        err(f"champs_manquants {a.get('champs_manquants')} ≠ règle {champs_manquants(a)}")
    return erreurs


# --- Annotation d'origine de l'équipe (brut/demandes_equipe.json) ---------------

_LANGUES_EQUIPE = {"fr": "fr", "en": "en", "arabe": "ar", "darija_arabe": "ar", "darija_latin": "darija"}
_TYPES_EQUIPE = {"famille_enfants": "famille"}
_BASES_EQUIPE = {"total": "total", "par_personne": "par_personne", "par_jour": "par_jour", "par_nuit": "par_nuit"}


def attendu_equipe(e: dict) -> dict:
    """Annotation de l'équipe traduite dans le vocabulaire du jeu (champs comparables seulement)."""
    transport = set(e.get("transport") or [])
    villes = list(e.get("villes") or [])
    montant = e.get("budget_montant")
    manquants = {"personnes": "voyageurs"}
    return {
        "destination": villes[0] if villes else None,
        "autres_villes": villes[1:],
        "langue": _LANGUES_EQUIPE.get(e.get("langue"), e.get("langue")),
        "type_voyage": _TYPES_EQUIPE.get(e.get("type_groupe"), e.get("type_groupe")),
        "nb_voyageurs": e.get("nb_personnes"),
        "duree_jours": e.get("duree_jours"),
        "budget_montant": montant,
        "budget_devise": e.get("budget_devise"),
        "budget_base": _BASES_EQUIPE.get(e.get("budget_type"), "total" if montant is not None else None),
        "ville_depart": e.get("vol_depuis") or None,
        "vol": "oui" if "vol" in transport else "indifferent",
        "voiture": ("oui" if "location_voiture" in transport
                    else "non" if transport & {"sans_voiture", "voiture_perso"} else "indifferent"),
        "transfert": "oui" if transport & {"transfert_aeroport", "chauffeur_prive"} else "indifferent",
        "champs_manquants": sorted(manquants.get(m, m) for m in e.get("infos_manquantes") or []),
        # Codes normalisés de l'équipe (v2) : seul leur nombre est comparable aux textes du jeu.
        "nb_activites": len(e.get("activites") or []),
    }


def valeur_comparable(a: dict, champ: str) -> Any:
    """Valeur d'un champ de `attendu` sous la forme utilisée par attendu_equipe()."""
    if champ in ("vol", "voiture", "transfert"):
        return a["besoins_transport"][champ]
    if champ == "champs_manquants":
        return sorted(a["champs_manquants"])
    return a.get(champ)


CHAMPS_COMPARES = ("destination", "autres_villes", "langue", "type_voyage", "nb_voyageurs", "duree_jours",
                   "budget_montant", "budget_devise", "budget_base", "ville_depart", "vol", "voiture",
                   "transfert", "champs_manquants")


def ecarts_equipe(demande: dict) -> list[str]:
    """« champ : équipe → jeu » pour chaque champ où l'annotation diffère de celle de l'équipe."""
    e = demande.get("annotation_equipe")
    if not e:
        return []
    equipe, a = attendu_equipe(e), demande["attendu"]
    sortie = []
    for champ in CHAMPS_COMPARES:
        v_equipe, v_jeu = equipe[champ], valeur_comparable(a, champ)
        if v_equipe != v_jeu:
            sortie.append(f"{champ} : {v_equipe} → {v_jeu}")
    return sortie


# --- Répartition dev / test des demandes humaines (README : « jeu": null ») -------
GRAINE_REPARTITION = 20261109
PART_DEV = 0.4


def repartir_dev_test(demandes: list[dict], graine: int = GRAINE_REPARTITION,
                      part_dev: float = PART_DEV) -> dict[str, str]:
    """{id: "dev" | "test"} pour toutes les demandes. Un `jeu` déjà renseigné est respecté ; les
    demandes à `jeu` null sont réparties langue par langue (stratification) : chaque groupe, trié par
    id puis mélangé avec la graine fixe, envoie ses round(part_dev × n) premières demandes au dev.
    Déterministe : même graine et mêmes demandes → même répartition, quel que soit l'ordre des fichiers."""
    import random

    jeux = {d["id"]: d["jeu"] for d in demandes if d.get("jeu") in ("dev", "test")}
    alea = random.Random(graine)
    a_repartir = [d for d in demandes if d.get("jeu") not in ("dev", "test")]
    for langue in sorted({d["attendu"]["langue"] for d in a_repartir}):
        groupe = sorted(d["id"] for d in a_repartir if d["attendu"]["langue"] == langue)
        alea.shuffle(groupe)
        nb_dev = round(part_dev * len(groupe))
        for i, ident in enumerate(groupe):
            jeux[ident] = "dev" if i < nb_dev else "test"
    return jeux


def demandes_validation(dossier: Path = DOSSIER_EVAL, relues_seulement: bool = True) -> list[dict]:
    """Jeu de validation (`nlu_validation.jsonl`). Les places « équipe » encore vides (texte à
    écrire) sont ignorées ; par défaut, seulement les demandes relues."""
    chemin = dossier / FICHIER_VALIDATION
    if not chemin.exists():
        return []
    return [{**d, "jeu": "validation"} for d in lire_jsonl(chemin)
            if (d.get("texte") or "").strip() and d.get("attendu")
            and (not relues_seulement or d.get("statut") in STATUTS_RELUS)]


SEUIL_FUITE = 0.6


def recouvrement_textes(a: str, b: str) -> float:
    """Indice de Jaccard des mots normalisés (accents, casse, mots vides retirés) de deux textes."""
    ma, mb = set(normaliser_activite(a)), set(normaliser_activite(b))
    return len(ma & mb) / len(ma | mb) if ma | mb else 0.0


def fuites_validation(dossier: Path = DOSSIER_EVAL, seuil: float = SEUIL_FUITE) -> list[tuple[str, str, float]]:
    """(id validation, id dev ou test, recouvrement) pour chaque demande de validation trop proche
    d'une demande du dev ou du test. Ne renvoie que des identifiants : les textes du test ne sont
    jamais affichés."""
    autres = demandes_du_jeu("dev", dossier, relues_seulement=False) + demandes_du_jeu("test", dossier, relues_seulement=False)
    fuites = []
    for v in demandes_validation(dossier, relues_seulement=False):
        for d in autres:
            r = recouvrement_textes(v["texte"], d["texte"])
            if r >= seuil:
                fuites.append((v["id"], d["id"], round(r, 3)))
    return fuites


def demandes_du_jeu(jeu: str, dossier: Path = DOSSIER_EVAL, relues_seulement: bool = True) -> list[dict]:
    """Demandes d'un jeu (`dev`, `test` ou `validation`), humaines comprises, avec `jeu` renseigné ;
    par défaut seulement les demandes relues (`valide` ou `corrige`), seules admises à l'évaluation."""
    if jeu == "validation":
        return demandes_validation(dossier, relues_seulement)
    toutes = [d for lignes in charger_jeu(dossier).values() for d in lignes]
    repartition = repartir_dev_test(toutes)
    return [{**d, "jeu": repartition[d["id"]]} for d in toutes
            if repartition[d["id"]] == jeu and (not relues_seulement or d.get("statut") in STATUTS_RELUS)]
