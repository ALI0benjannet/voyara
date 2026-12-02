"""Banc LLM du module 1 : optimisation d'Ollama et comparaison de modèles gratuits, sur le jeu de
VALIDATION uniquement (29 demandes). Le jeu test n'est jamais lu : aucune option ne le permet.

    cd services\\ai
    ..\\..\\.venv\\Scripts\\python scripts\\banc_llm.py tailles --modele qwen2.5:3b
    ..\\..\\.venv\\Scripts\\python scripts\\banc_llm.py passage --nom optim-avant --phase optim --modele qwen2.5:3b
    ..\\..\\.venv\\Scripts\\python scripts\\banc_llm.py passage --nom banc-llama3.2-3b --phase banc --modele llama3.2:3b \\
        --num-ctx 3072 --num-predict 150 --schema minimal
    ..\\..\\.venv\\Scripts\\python scripts\\banc_llm.py choisir
    ..\\..\\.venv\\Scripts\\python scripts\\banc_llm.py rapport

Un **passage** = un modèle et une configuration (options Ollama, schéma), sur la route hybride réelle
(`comprendre`, variante B, garde-fou des voyageurs), sans délai pour pouvoir noter chaque sortie :
1. tous les modèles sont déchargés d'Ollama (départ comparable) ;
2. un préchauffage (même prompt) charge le modèle et construit le cache de prompt : sa durée est
   publiée (« chargement à froid ») mais exclue des latences ;
3. les demandes sont envoyées l'une après l'autre ; la RAM du conteneur Ollama est relevée toutes les
   2 s (`docker stats`, pic), le journal d'Ollama est lu à la fin (prompt tronqué ?).

Mesures (définitions fixées avant toute mesure, cf. rapport du banc) :
- **repli** = appel en erreur (délai client, JSON invalide…) ou appel de plus de 25 s
  (`NLU_DELAI_LLM_S` de la route : la route aurait répondu par les règles) ;
- **F1 macro hybride en conditions API** (critère) : les demandes en repli reçoivent la sortie des
  règles, comme la route ; **F1 sans délai** publié à côté ;
- **F1 des champs du LLM** : sortie brute du LLM, avant fusion et garde-fou (isole le modèle), sur
  nb_voyageurs, nb_adultes, nb_enfants, preferences, activites_souhaitees, mobilite_reduite,
  hors_sujet ; macro sur les champs de support ≥ 5 ;
- latences p50 / p95 (rang le plus proche) des appels LLM ; RAM au pic.

Choix du modèle (`choisir_modele`) : éligibles = replis < 10 % et aucun prompt tronqué ; parmi eux, le
meilleur F1 macro hybride en conditions API ; à 0,01 près, la plus petite p50, puis la plus petite p95.
Aucun éligible : statu quo (modèle de référence).
"""

import argparse
import asyncio
import csv
import ctypes
import json
import math
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

RACINE_SERVICE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE_SERVICE))

from scripts import evaluer_nlu as ev  # noqa: E402
from scripts import jeu_nlu as j  # noqa: E402

JEU = "validation"  # seul jeu autorisé : le choix ne se fait jamais sur le test
DELAI_ROUTE_S = 25.0
SEUIL_REPLIS = 0.10  # strictement moins de 10 %
TOLERANCE_F1 = 0.01
MODELE_REFERENCE = "qwen2.5:3b"
CONTENEUR_OLLAMA = "voyara-ollama-1"
DOSSIER_PASSAGES = ev.DOSSIER_RESULTATS / "llm_banc_passages"
DOSSIER_CACHE_BANC = ev.DOSSIER_CACHE / "banc"
FICHIER_TAILLES = DOSSIER_PASSAGES / "tailles.json"
SORTIE_RAPPORT = ev.DOSSIER_RESULTATS / "llm_banc"

# Champs remplis par le LLM en hybride : (nom, lecture dans l'annotation, type de comparaison).
CHAMPS_LLM = (
    ("nb_voyageurs", lambda a: a["nb_voyageurs"], "scalaire"),
    ("nb_adultes", lambda a: a["nb_adultes"], "scalaire"),
    ("nb_enfants", lambda a: a["nb_enfants"], "scalaire"),
    ("preferences", lambda a: a["preferences"], "liste"),
    ("activites_souhaitees", lambda a: a["activites_souhaitees"], "activites"),
    ("mobilite_reduite", lambda a: a["contraintes"]["mobilite_reduite"], "scalaire"),
    ("hors_sujet", lambda a: a["hors_sujet"], "scalaire"),
)

# Pire cas de la reformulation du module 3 : 6 phrases de 300 caractères (limite de la route), en
# arabe (langue la plus coûteuse en tokens), sortie plafonnée à MAX_TOKENS.
PHRASE_REFORMULATION_AR = ("هذا النشاط مناسب لعائلتكم لأنه قريب من الفندق ويحترم ميزانيتكم اليومية، "
                           "كما أن مستوى المشي فيه منخفض والتقييمات ممتازة. ")


# --- Règles de décision (fonctions pures, testées avant toute mesure) ------------------------------

def percentile(valeurs: list[float], q: float) -> float | None:
    """Percentile au rang le plus proche (sans interpolation) : p50 de 29 valeurs = la 15e."""
    if not valeurs:
        return None
    v = sorted(valeurs)
    return v[max(1, math.ceil(q * len(v))) - 1]


def choisir_num_predict(tokens_sortie_max: int) -> int:
    """Plus petit multiple de 50 ≥ 1,5 × la plus longue sortie observée (au moins 50)."""
    return max(50, math.ceil(1.5 * tokens_sortie_max / 50) * 50)


def choisir_num_ctx(usages: dict[str, tuple[int, int]]) -> int:
    """`usages` = {usage: (tokens du prompt complet, plafond de sortie)} → plus petit multiple de 512
    ≥ 1,1 × (prompt + sortie) du plus gros usage. Une seule valeur pour tous les usages (en changer
    d'un appel à l'autre recharge le modèle)."""
    besoin = max(p + s for p, s in usages.values())
    return math.ceil(1.1 * besoin / 512) * 512


def choisir_num_thread(p50: dict[int | None, float]) -> tuple[int | None, str]:
    """`p50` = {valeur de num_thread (None = défaut d'Ollama): p50 en ms}. Meilleure p50, sauf si elle
    gagne moins de 5 % sur le défaut : on garde alors le défaut (réglage de moins)."""
    if None not in p50:
        raise ValueError("la mesure du défaut d'Ollama (None) est obligatoire")
    meilleur = min(p50, key=lambda k: (p50[k], k is not None, k or 0))
    gain = (p50[None] - p50[meilleur]) / p50[None]
    if meilleur is None or gain < 0.05:
        return None, f"défaut conservé (meilleur gain {gain:.1%} < 5 %)"
    return meilleur, f"num_thread = {meilleur} (p50 {p50[meilleur]:.0f} ms, gain {gain:.1%} sur le défaut)"


def choisir_schema(historique: dict[str, float], minimal: dict[str, float]) -> tuple[bool, str]:
    """Schéma minimal retenu si F1 macro hybride (sans délai) ≥ historique − 0,01 et p50 ≤ historique."""
    f1_ok = minimal["f1_sans_delai"] >= historique["f1_sans_delai"] - TOLERANCE_F1
    p50_ok = minimal["p50"] <= historique["p50"]
    motif = (f"F1 {minimal['f1_sans_delai']:.3f} contre {historique['f1_sans_delai']:.3f} "
             f"({'ok' if f1_ok else 'trop bas'}), p50 {minimal['p50'] / 1000:.1f} s contre "
             f"{historique['p50'] / 1000:.1f} s ({'ok' if p50_ok else 'plus lent'})")
    return f1_ok and p50_ok, motif


def choisir_modele(passages: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, list[str]]:
    """Critère fixé avant la mesure. Chaque passage : nom, modele, n, replis, troncature, f1_api,
    p50, p95. Rend (passage retenu ou None = statu quo, trace du raisonnement)."""
    trace = []
    eligibles = []
    for p in passages:
        taux = p["replis"] / p["n"] if p["n"] else 1.0
        if p["troncature"]:
            trace.append(f"{p['modele']} : écarté (prompt tronqué par Ollama)")
        elif taux >= SEUIL_REPLIS:
            trace.append(f"{p['modele']} : écarté ({p['replis']}/{p['n']} replis = {taux:.1%} ≥ 10 %)")
        elif p["f1_api"] is None:
            trace.append(f"{p['modele']} : écarté (F1 non mesuré)")
        else:
            trace.append(f"{p['modele']} : éligible ({p['replis']}/{p['n']} replis, F1 API {p['f1_api']:.3f})")
            eligibles.append(p)
    if not eligibles:
        trace.append(f"aucun modèle éligible : statu quo ({MODELE_REFERENCE})")
        return None, trace
    meilleur_f1 = max(p["f1_api"] for p in eligibles)
    proches = [p for p in eligibles if p["f1_api"] >= meilleur_f1 - TOLERANCE_F1 - 1e-12]
    trace.append(f"meilleur F1 API {meilleur_f1:.3f} ; à 0,01 près : "
                 + ", ".join(f"{p['modele']} ({p['f1_api']:.3f}, p50 {p['p50'] / 1000:.1f} s)" for p in proches))
    retenu = min(proches, key=lambda p: (p["p50"], p["p95"]))
    trace.append(f"retenu : {retenu['modele']} (plus petite p50 parmi eux, puis p95)")
    return retenu, trace


# --- Mesures ----------------------------------------------------------------------------------------

def f1_champs_llm(paires_brutes: list[tuple[dict, dict | None]]) -> dict[str, Any]:
    """paires = [(annotation, sortie brute du LLM ou None si erreur)] → F1 par champ et macro."""
    from app.nlu import normalisation as n

    compteurs = {nom: ev.Compteur() for nom, _, _ in CHAMPS_LLM}
    for attendu, brut in paires_brutes:
        brut = brut or {}
        for nom, lire, champ_type in CHAMPS_LLM:
            valeur = brut.get(nom)
            if nom.startswith("nb_"):
                valeur = n.entier_ou_none(valeur)
            elif champ_type != "scalaire":
                valeur = [v for v in (valeur or []) if isinstance(v, str)]
            elif nom == "mobilite_reduite":
                valeur = True if valeur is True else None
            vp, p, a, exact = ev.comparer(champ_type, valeur, lire(attendu))
            c = compteurs[nom]
            c.vp, c.predits, c.attendus = c.vp + vp, c.predits + p, c.attendus + a
            c.exacts, c.total = c.exacts + int(exact), c.total + 1
    s = ev.scores(compteurs)
    return {"f1_macro": s["f1_macro"], "champs_macro": s["champs_macro"],
            "par_champ": {nom: {"support": c.attendus, "precision": c.precision, "rappel": c.rappel, "f1": c.f1}
                          for nom, c in compteurs.items()}}


def paires_api(run: Any, regles_par_id: dict[str, dict], delai_s: float = DELAI_ROUTE_S) -> list[tuple[dict, dict]]:
    """Ce que la route aurait rendu : appel > délai → sortie des règles (les erreurs y sont déjà)."""
    paires = []
    for x in run.resultats:
        lent = x.methode == "hybride" and (x.llm_latence_ms or 0) > delai_s * 1000
        paires.append((x.demande["attendu"], regles_par_id[x.demande["id"]] if lent else x.predit))
    return paires


def ram_libre_windows_go() -> float | None:
    class Etat(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
    try:
        etat = Etat()
        etat.dwLength = ctypes.sizeof(Etat)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(etat))  # type: ignore[attr-defined]
        return round(etat.ullAvailPhys / 1024 ** 3, 2)
    except (AttributeError, OSError):
        return None


_UNITES = {"b": 1, "kib": 1024, "mib": 1024 ** 2, "gib": 1024 ** 3, "kb": 1e3, "mb": 1e6, "gb": 1e9}


def octets(texte: str) -> float | None:
    """« 1.93GiB » → octets."""
    m = re.match(r"\s*([\d.]+)\s*([a-zA-Z]+)", texte)
    if not m or m.group(2).lower() not in _UNITES:
        return None
    return float(m.group(1)) * _UNITES[m.group(2).lower()]


class SondeRAM(threading.Thread):
    """Relève la mémoire du conteneur Ollama toutes les 2 s (`docker stats`), garde le pic."""

    def __init__(self, conteneur: str = CONTENEUR_OLLAMA, periode_s: float = 2.0):
        super().__init__(daemon=True)
        self.conteneur, self.periode_s = conteneur, periode_s
        self.pic: float | None = None
        self.limite: float | None = None
        self._stop = threading.Event()

    def run(self) -> None:
        while not self._stop.is_set():
            try:
                sortie = subprocess.run(["docker", "stats", "--no-stream", "--format", "{{.MemUsage}}", self.conteneur],
                                        capture_output=True, text=True, timeout=20).stdout
                utilise, _, limite = sortie.partition("/")
                valeur = octets(utilise)
                if valeur is not None:
                    self.pic = max(self.pic or 0, valeur)
                    self.limite = octets(limite) or self.limite
            except (OSError, subprocess.SubprocessError):
                pass
            self._stop.wait(self.periode_s)

    def arreter(self) -> None:
        self._stop.set()
        self.join(timeout=30)


def _ollama(chemin: str, corps: dict | None = None, timeout: float = 30) -> dict:
    from app.config import settings

    url = f"{settings.OLLAMA_URL.rstrip('/')}{chemin}"
    requete = urllib.request.Request(url, data=json.dumps(corps).encode() if corps is not None else None,
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(requete, timeout=timeout) as r:
        return json.loads(r.read() or b"{}")


def decharger_tout() -> list[str]:
    """Décharge tous les modèles d'Ollama (`keep_alive: 0`) : chaque passage part du même état."""
    noms = [m["name"] for m in _ollama("/api/ps").get("models", [])]
    for nom in noms:
        _ollama("/api/generate", {"model": nom, "keep_alive": 0}, timeout=60)
    for _ in range(30):
        if not _ollama("/api/ps").get("models"):
            break
        time.sleep(1)
    return noms


def troncature_dans_journal(depuis: str) -> list[str]:
    """Lignes du journal d'Ollama signalant un prompt tronqué depuis `depuis` (ISO 8601 UTC)."""
    try:
        sortie = subprocess.run(["docker", "logs", "--since", depuis, CONTENEUR_OLLAMA], capture_output=True,
                                text=True, encoding="utf-8", errors="replace", timeout=30)
    except (OSError, subprocess.SubprocessError):
        return ["journal d'Ollama illisible"]
    return lignes_tronquees(sortie.stdout + sortie.stderr)


# llama.cpp écrit « truncated = 0 » à chaque requête : seul un nombre non nul (ou l'avertissement
# d'Ollama « truncating input prompt ») signale un prompt tronqué.
_RE_TRONCATURE = re.compile(r"truncated\s*=\s*[1-9]|truncating input", re.IGNORECASE)


def lignes_tronquees(journal: str) -> list[str]:
    return [ligne.strip() for ligne in journal.splitlines() if _RE_TRONCATURE.search(ligne)]


def creer_client(modele: str, num_ctx: int | None, num_thread: int | None, timeout_s: float = 180.0):
    """ClientLLM en mode `ollama` imposé (aucun appel payant possible), journal `llm_appels`."""
    from app.config import settings
    from app.database import SessionLocal
    from app.llm.claude import ClaudeProvider
    from app.llm.fabrique import ClientLLM
    from app.llm.journal import JournalLLM
    from app.llm.ollama import OllamaProvider

    ollama = OllamaProvider(settings.OLLAMA_URL, modele, timeout_s, keep_alive="30m",
                            num_ctx=num_ctx, num_thread=num_thread)
    return ClientLLM("ollama", ClaudeProvider(api_key=None, modele=settings.CLAUDE_MODEL), ollama,
                     JournalLLM(SessionLocal))


class PlafondSortie:
    """Impose `num_predict` (max_tokens) à l'appel hybride, sans modifier la constante du module."""

    def __init__(self, client: Any, num_predict: int | None):
        self.client, self.num_predict = client, num_predict
        self.derniere: Any = None

    async def generer(self, messages, **params):
        if self.num_predict:
            params["max_tokens"] = self.num_predict
        self.derniere = await self.client.generer(messages, **params)
        return self.derniere


# --- Commandes --------------------------------------------------------------------------------------

def demandes_validation(limite: int | None) -> list[dict]:
    demandes = sorted(j.demandes_du_jeu(JEU), key=lambda d: d["id"])
    if any(d.get("jeu") != JEU for d in demandes):
        raise SystemExit("garde-fou : une demande hors du jeu de validation")
    return demandes[:limite] if limite else demandes


def config_passage(args: argparse.Namespace) -> dict[str, Any]:
    return {"modele": args.modele, "num_ctx": args.num_ctx, "num_thread": args.num_thread,
            "num_predict": args.num_predict, "schema": args.schema, "limite": args.limite}


def commande_passage(args: argparse.Namespace) -> None:
    from app.nlu.prechauffage import TEXTE_PRECHAUFFAGE
    from app.nlu.extraction import MAX_TOKENS_HYBRIDE, comprendre

    if not re.fullmatch(r"[a-z0-9][a-z0-9.\-]*", args.nom):
        raise SystemExit("--nom : minuscules, chiffres, points et tirets")
    config = config_passage(args)
    info = ev.info_ollama(args.modele)  # avant d'enregistrer la configuration : un nom faux ne la fige pas
    if not info["digest"]:
        raise SystemExit(f"{args.modele} absent d'Ollama (nom exact de `ollama list`, ex. phi3.5:latest) : "
                         f"docker compose exec ollama ollama pull {args.modele}")
    DOSSIER_CACHE_BANC.mkdir(parents=True, exist_ok=True)
    DOSSIER_PASSAGES.mkdir(parents=True, exist_ok=True)
    fichier_config = DOSSIER_CACHE_BANC / f"{args.nom}.config.json"
    if fichier_config.exists() and json.loads(fichier_config.read_text(encoding="utf-8")) != config:
        raise SystemExit(f"{args.nom} existe avec une autre configuration : choisir un autre --nom")
    fichier_config.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")

    demandes = demandes_validation(args.limite)
    minimal = args.schema == "minimal"
    client = creer_client(args.modele, args.num_ctx, args.num_thread)
    plafond = PlafondSortie(client, args.num_predict)
    cache = ev.ClientLLMCache(plafond, DOSSIER_CACHE_BANC / f"{args.nom}.jsonl", modele=args.modele)
    deja = len(cache.entrees)

    ram_debut = ram_libre_windows_go()
    debut_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    sonde = SondeRAM()
    sonde.start()
    prechauffage: dict[str, Any] = {"fait": False}
    if deja < len(demandes):  # passage à (re)prendre : départ à froid, puis préchauffage
        decharges = decharger_tout()
        print(f"Modèles déchargés : {decharges or 'aucun'} · RAM libre Windows {ram_debut} Go", flush=True)
        t0 = time.perf_counter()
        # Client à délai long (mêmes options, donc aucun rechargement ensuite) : le chargement à froid
        # peut dépasser les 180 s des appels mesurés.
        chauffe = PlafondSortie(creer_client(args.modele, args.num_ctx, args.num_thread, timeout_s=600.0),
                                args.num_predict)
        rep = asyncio.run(comprendre(TEXTE_PRECHAUFFAGE, date.today(), client_llm=chauffe, methode="hybride",
                                     priorite_regles=True, schema_minimal=minimal))
        r = chauffe.derniere
        prechauffage = {"fait": True, "methode": rep.methode, "duree_ms": round((time.perf_counter() - t0) * 1000),
                        "tokens_prompt_froid": getattr(r, "tokens_entree", None)}
        print(f"Préchauffage : {rep.methode} en {prechauffage['duree_ms'] / 1000:.1f} s "
              f"(prompt {prechauffage['tokens_prompt_froid']} tokens)", flush=True)
    ps = next((m for m in _ollama("/api/ps").get("models", []) if m.get("name") == args.modele), {})

    run = asyncio.run(ev.executer("hybride", demandes, cache, priorite_regles=True, schema_minimal=minimal))
    sonde.arreter()
    tronques = troncature_dans_journal(debut_iso) if prechauffage["fait"] else []

    regles = asyncio.run(ev._predictions_regles(demandes))
    regles_par_id = {d["id"]: p for d, p in zip(demandes, regles)}
    paires = [(x.demande["attendu"], x.predit) for x in run.resultats]
    p_api = paires_api(run, regles_par_id)
    s = ev.scores(ev.mesurer(paires))
    retenus = set(s["champs_macro"])
    ic, ic_api = ev.ic_bootstrap(paires, retenus), ev.ic_bootstrap(p_api, retenus)
    s_api_meme = ev.scores(ev.mesurer(p_api), retenus=retenus)

    lignes, bruts = [], []
    for x in run.resultats:
        e = next((v for k, v in cache.entrees.items() if k.startswith(cache.cle(x.demande) + ":")), {})
        erreur = e.get("erreur")
        lat = e.get("latence_ms")
        repli = bool(erreur) or (lat or 0) > DELAI_ROUTE_S * 1000
        lignes.append({"id": x.demande["id"], "langue": x.demande["attendu"]["langue"], "latence_ms": lat,
                       "tokens_entree": e.get("tokens_entree"), "tokens_sortie": e.get("tokens_sortie"),
                       "erreur": erreur, "repli": repli, "methode": x.methode})
        bruts.append((x.demande["attendu"], None if erreur else e.get("donnees")))
    latences = [x["latence_ms"] for x in lignes if x["latence_ms"] is not None]
    sorties = [x["tokens_sortie"] for x in lignes if x["tokens_sortie"]]
    resultat = {
        "nom": args.nom, "phase": args.phase, "jeu": JEU, **config,
        "num_predict_effectif": args.num_predict or MAX_TOKENS_HYBRIDE,
        "digest": info["digest"], "version_ollama": info["version"],
        "commit": ev._git("rev-parse", "--short", "HEAD"),
        "modifications_non_commitees": bool(ev._git("status", "--porcelain")),
        "date": datetime.now().strftime("%Y-%m-%d %H:%M"), "pile": args.pile, "note": args.note,
        "ram_libre_windows_debut_go": ram_debut, "ram_pic_conteneur_mo": round(sonde.pic / 1024 ** 2) if sonde.pic else None,
        "ram_limite_conteneur_mo": round(sonde.limite / 1024 ** 2) if sonde.limite else None,
        "ollama_ps": {"taille_mo": round(ps["size"] / 1024 ** 2) if ps.get("size") else None,
                      "contexte": ps.get("context_length")},
        "prechauffage": prechauffage, "sorties_en_cache_au_depart": deja,
        "appels_reels": run.appels_reels, "troncature": bool(tronques), "journal_troncature": tronques[:5],
        "n": len(lignes), "replis": sum(x["repli"] for x in lignes),
        "replis_erreur": sum(bool(x["erreur"]) for x in lignes),
        "p50": percentile(latences, 0.50), "p95": percentile(latences, 0.95),
        "latence_moyenne": round(sum(latences) / len(latences)) if latences else None,
        "latence_max": max(latences) if latences else None,
        "tokens_sortie_max": max(sorties) if sorties else None,
        "f1_sans_delai": s["f1_macro"], "ic_sans_delai": ic["f1_macro"],
        "f1_api": s_api_meme["f1_macro"], "ic_api": ic_api["f1_macro"],
        "f1_transport_sans_delai": ev.scores(ev.mesurer(paires), ev.CHAMPS_TRANSPORT)["f1_macro"],
        "champs_macro": s["champs_macro"], "f1_llm": f1_champs_llm(bruts), "demandes": lignes,
    }
    (DOSSIER_PASSAGES / f"{args.nom}.json").write_text(json.dumps(resultat, ensure_ascii=False, indent=1),
                                                       encoding="utf-8")
    print(f"\n{args.nom} · {args.modele} · n={resultat['n']} · replis {resultat['replis']} "
          f"(dont erreurs {resultat['replis_erreur']}) · p50 {resultat['p50'] / 1000:.1f} s · "
          f"p95 {resultat['p95'] / 1000:.1f} s · max {resultat['latence_max'] / 1000:.1f} s")
    print(f"F1 macro hybride : API {_f(resultat['f1_api'])} {ev._ic(ic_api['f1_macro'])} · sans délai "
          f"{_f(resultat['f1_sans_delai'])} {ev._ic(ic['f1_macro'])} · F1 champs LLM {_f(resultat['f1_llm']['f1_macro'])}")
    print(f"RAM : pic conteneur {resultat['ram_pic_conteneur_mo']} Mo · ollama ps {resultat['ollama_ps']} · "
          f"sortie max {resultat['tokens_sortie_max']} tokens · troncature : {resultat['troncature']}")


def _f(x: float | None) -> str:
    return "—" if x is None else f"{x:.3f}"


def commande_tailles(args: argparse.Namespace) -> None:
    """Tokens du prompt complet de chaque usage d'Ollama (appels à froid, modèle déchargé avant
    chacun) → `choisir_num_ctx`. Demande la plus longue de la validation pour le module 1."""
    from app.nlu.extraction import MAX_TOKENS_COMPLET, MAX_TOKENS_HYBRIDE
    from app.nlu.prompt import construire_messages
    from app.nlu.schemas import schema_llm_complet, schema_llm_hybride
    from app.recommandation import reformulation as rf

    plus_longue = max(demandes_validation(None), key=lambda d: len(d["texte"]))
    phrase = (PHRASE_REFORMULATION_AR * 4)[:300]
    sys_rf, msgs_rf = rf.messages("ar", [phrase] * 6)
    usages = {
        "nlu_hybride": (*construire_messages(plus_longue["texte"]), schema_llm_hybride(), MAX_TOKENS_HYBRIDE),
        "nlu_hybride_minimal": (*construire_messages(plus_longue["texte"], minimal=True),
                                schema_llm_hybride(minimal=True), MAX_TOKENS_HYBRIDE),
        "nlu_complet": (*construire_messages(plus_longue["texte"], complet=True), schema_llm_complet(),
                        MAX_TOKENS_COMPLET),
        "reco_reformulation": (sys_rf, msgs_rf, rf.schema(6), rf.MAX_TOKENS),
    }
    client = creer_client(args.modele, args.num_ctx, args.num_thread, timeout_s=args.timeout_s)
    mesures = {}
    for usage, (systeme, messages, schema, plafond) in usages.items():
        decharger_tout()
        r = asyncio.run(client.generer(messages, systeme=systeme, schema_sortie=schema, max_tokens=plafond,
                                       temperature=0.0, usage=f"banc_{usage}"))
        mesures[usage] = {"tokens_prompt": r.tokens_entree, "tokens_sortie": r.tokens_sortie, "plafond_sortie": plafond,
                          "latence_ms": r.latence_ms}
        print(f"{usage:22s} prompt {r.tokens_entree:5d} · sortie {r.tokens_sortie:4d} / {plafond} · "
              f"{r.latence_ms / 1000:.1f} s", flush=True)
    contexte = choisir_num_ctx({u: (m["tokens_prompt"], m["plafond_sortie"]) for u, m in mesures.items()})
    DOSSIER_PASSAGES.mkdir(parents=True, exist_ok=True)
    tailles = json.loads(FICHIER_TAILLES.read_text(encoding="utf-8")) if FICHIER_TAILLES.exists() else {}
    tailles[args.modele] = {"date": datetime.now().strftime("%Y-%m-%d %H:%M"), "demande_nlu": plus_longue["id"],
                            "usages": mesures, "num_ctx_regle": contexte}
    FICHIER_TAILLES.write_text(json.dumps(tailles, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"→ num_ctx selon la règle : {contexte}")


def _http_json(url: str, corps: dict | None = None, timeout: float = 60) -> tuple[int, dict]:
    requete = urllib.request.Request(url, data=json.dumps(corps).encode() if corps is not None else None,
                                     headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(requete, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as exc:
        return exc.code, {}
    except (urllib.error.URLError, TimeoutError, ConnectionError):
        return 0, {}  # service saturé ou injoignable : 0 = pas de réponse (repli pour une demande)


def commande_route(args: argparse.Namespace) -> None:
    """Conditions réelles : la pile de dev tourne, le service a fini son préchauffage, puis les demandes
    de validation sont envoyées l'une après l'autre à `POST /api/ai/comprendre` (délai 25 s de la route,
    repli sur les règles au-delà). Mesure comparable au « 12/29 » des pistes NLU."""
    from app.nlu.extraction import AVERTISSEMENT_REPLI
    from app.nlu.schemas import DemandeVoyage

    base = args.url.rstrip("/")
    debut = time.perf_counter()
    while True:  # attendre la fin du préchauffage du service (ou son absence)
        code, sante = _http_json(f"{base}/api/ai/health", timeout=10)
        prechauffage = ((sante.get("llm") or {}).get("ollama") or {}).get("prechauffage") or {}
        if code == 200 and prechauffage.get("statut") not in ("en_cours", None):
            break
        if time.perf_counter() - debut > args.attente_s:
            raise SystemExit(f"préchauffage non terminé après {args.attente_s:.0f} s ({prechauffage})")
        time.sleep(5)
    print(f"Préchauffage : {prechauffage} · modèle {sante['llm']['ollama'].get('modele')}", flush=True)
    demandes = demandes_validation(None)
    ram_debut = ram_libre_windows_go()
    lignes, paires = [], []
    for d in demandes:
        t0 = time.perf_counter()
        code, rep = _http_json(f"{base}/api/ai/comprendre",
                               {"texte": d["texte"], "date_reference": d["date_reference"]}, timeout=60)
        duree = round((time.perf_counter() - t0) * 1000)
        repli = code != 200 or rep.get("methode") != "hybride" or AVERTISSEMENT_REPLI in rep.get("avertissements", [])
        lignes.append({"id": d["id"], "code": code, "duree_ms": duree, "methode": rep.get("methode"), "repli": repli})
        if code == 200:
            paires.append((d["attendu"], DemandeVoyage.model_validate(rep["demande"]).vers_attendu()))
        print(f"  {d['id']} {code} {rep.get('methode')} {duree / 1000:.1f} s", flush=True)
    s = ev.scores(ev.mesurer(paires))
    durees = [x["duree_ms"] for x in lignes]
    resultat = {"nom": args.nom, "url": base, "modele": sante["llm"]["ollama"].get("modele"),
                "prechauffage": prechauffage, "date": datetime.now().strftime("%Y-%m-%d %H:%M"),
                "commit": ev._git("rev-parse", "--short", "HEAD"), "note": args.note,
                "ram_libre_windows_debut_go": ram_debut, "n": len(lignes), "replis": sum(x["repli"] for x in lignes),
                "erreurs_http": sum(x["code"] != 200 for x in lignes), "p50": percentile(durees, 0.5),
                "p95": percentile(durees, 0.95), "f1_macro_route": s["f1_macro"], "demandes": lignes}
    DOSSIER_PASSAGES.mkdir(parents=True, exist_ok=True)
    (DOSSIER_PASSAGES / f"route-{args.nom}.json").write_text(json.dumps(resultat, ensure_ascii=False, indent=1),
                                                             encoding="utf-8")
    print(f"\nroute-{args.nom} · {resultat['modele']} · replis {resultat['replis']}/{resultat['n']} · "
          f"p50 {resultat['p50'] / 1000:.1f} s · p95 {resultat['p95'] / 1000:.1f} s · F1 macro {_f(s['f1_macro'])}")


def lire_routes() -> list[dict]:
    return [json.loads(f.read_text(encoding="utf-8")) for f in sorted(DOSSIER_PASSAGES.glob("route-*.json"))]


def lire_passages(phase: str | None = None) -> list[dict]:
    passages = [json.loads(f.read_text(encoding="utf-8")) for f in sorted(DOSSIER_PASSAGES.glob("*.json"))
                if f.name != FICHIER_TAILLES.name and not f.name.startswith("route-")]
    return [p for p in passages if phase is None or p["phase"] == phase]


def commande_choisir(args: argparse.Namespace) -> None:
    passages = [p for p in lire_passages("banc") if not p.get("limite")]
    retenu, trace = choisir_modele(passages)
    print("\n".join(trace))
    print(f"→ OLLAMA_MODEL = {retenu['modele'] if retenu else MODELE_REFERENCE}")


def commande_rapport(args: argparse.Namespace) -> None:
    """docs/ia/resultats/llm_banc.{md,csv} depuis les passages enregistrés (aucun appel LLM)."""
    passages = lire_passages()
    banc = [p for p in passages if p["phase"] == "banc" and not p.get("limite")]
    retenu, trace = choisir_modele(banc)
    colonnes = ["nom", "phase", "modele", "digest", "schema", "num_ctx", "num_thread", "num_predict_effectif",
                "limite", "n", "replis", "replis_erreur", "p50", "p95", "latence_moyenne", "latence_max",
                "f1_api", "f1_sans_delai", "f1_llm_macro", "f1_transport_sans_delai", "ram_pic_conteneur_mo",
                "taille_ollama_mo", "contexte_ollama", "prechauffage_ms", "tokens_sortie_max", "troncature",
                "ram_libre_windows_debut_go", "pile", "date", "commit"]
    SORTIE_RAPPORT.parent.mkdir(parents=True, exist_ok=True)
    with SORTIE_RAPPORT.with_suffix(".csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(colonnes)
        for p in passages:
            w.writerow([p.get(c) if c not in ("f1_llm_macro", "taille_ollama_mo", "contexte_ollama", "prechauffage_ms")
                        else {"f1_llm_macro": p["f1_llm"]["f1_macro"], "taille_ollama_mo": p["ollama_ps"]["taille_mo"],
                              "contexte_ollama": p["ollama_ps"]["contexte"],
                              "prechauffage_ms": p["prechauffage"].get("duree_ms")}[c] for c in colonnes])

    def s(ms):
        return "—" if ms is None else f"{ms / 1000:.1f} s"

    def ligne(p):
        ic = p.get("ic_api")
        return (f"| `{p['nom']}` | {p['modele']} | {p['schema']} | {p['num_ctx'] or 'défaut'} | "
                f"{p['num_thread'] or 'défaut'} | {p['num_predict_effectif']} | {p['n']} | "
                f"**{p['replis']}** ({p['replis'] / p['n']:.0%}) | {s(p['p50'])} | {s(p['p95'])} | "
                f"**{_f(p['f1_api'])}** {ev._ic(ic) if ic else ''} | {_f(p['f1_sans_delai'])} | "
                f"{_f(p['f1_llm']['f1_macro'])} | {p['ram_pic_conteneur_mo'] or '—'} Mo | "
                f"{s(p['prechauffage'].get('duree_ms'))} | {'oui' if p['troncature'] else 'non'} |")

    entete = ("| Passage | Modèle | Schéma | num_ctx | num_thread | num_predict | n | Replis | p50 | p95 | "
              "F1 API [IC 95 %] | F1 sans délai | F1 champs LLM | RAM pic | Préchauffage | Tronqué |\n"
              "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    md = ["# Banc LLM du module 1 — jeu de validation (29 demandes)", "",
          "Généré par `scripts/banc_llm.py rapport` depuis `docs/ia/resultats/llm_banc_passages/*.json` "
          "(un fichier par passage, provenance complète). Jeu test jamais utilisé.", "",
          "## Définitions (fixées avant la mesure)", "",
          f"- Repli : appel en erreur ou de plus de {DELAI_ROUTE_S:g} s (`NLU_DELAI_LLM_S`).",
          "- F1 API : F1 macro hybride (variante B, garde-fou) où les demandes en repli reçoivent la sortie des "
          "règles, comme la route ; champs de la macro = ceux du passage sans délai (support ≥ 5).",
          "- F1 champs LLM : sortie brute du LLM avant fusion (nb_voyageurs, nb_adultes, nb_enfants, preferences, "
          "activites_souhaitees, mobilite_reduite, hors_sujet), macro sur support ≥ 5.",
          "- p50 / p95 : latence des appels LLM, rang le plus proche ; préchauffage exclu.",
          "- RAM pic : `docker stats` du conteneur Ollama toutes les 2 s.", ""]
    for phase, titre in (("optim", "Partie 1 — optimisation d'Ollama (qwen2.5:3b)"), ("banc", "Partie 2 — banc de modèles")):
        liste = [p for p in passages if p["phase"] == phase]
        if liste:
            md += [f"## {titre}", "", entete, *[ligne(p) for p in liste], ""]
            if any(p.get("limite") for p in liste):
                md += ["Les passages `optim-thread-*` ne portent que sur les 10 premières demandes (réglage de "
                       "`num_thread` sur la latence) : leur F1 n'est pas comparable à celui des passages de 29 demandes.", ""]
    if banc:
        md += ["## Choix du modèle (critère fixé avant la mesure)", "", *[f"- {t}" for t in trace], ""]
    md += ["## Provenance des passages", "",
           "| Passage | Digest | Ollama | Commit (modifs) | Date | Pile de dev | RAM libre Windows au départ | "
           "Limite conteneur | Contexte chargé | Appels réels |", "|---|---|---|---|---|---|---|---|---|---|"]
    for p in passages:
        md.append(f"| `{p['nom']}` | `{p['digest']}` | {p['version_ollama']} | `{p['commit']}` "
                  f"({'oui' if p['modifications_non_commitees'] else 'non'}) | {p['date']} | {p['pile']} | "
                  f"{p['ram_libre_windows_debut_go']} Go | {p['ram_limite_conteneur_mo']} Mo | "
                  f"{p['ollama_ps']['contexte'] or '—'} | {p['appels_reels']} |")
    routes = lire_routes()
    if routes:
        md += ["", "## Conditions réelles : `POST /api/ai/comprendre` (pile de dev lancée, mesure lancée à la fin "
               "du préchauffage du service, qu'il ait réussi ou non)", "",
               "| Mesure | Modèle | Replis (règles) | p50 | p95 | F1 macro (route) | Préchauffage | RAM libre au départ | "
               "Date | Note |", "|---|---|---|---|---|---|---|---|---|---|"]
        for r in routes:
            pc = r["prechauffage"]
            md.append(f"| `{r['nom']}` | {r['modele']} | **{r['replis']}/{r['n']}** | {s(r['p50'])} | {s(r['p95'])} | "
                      f"{_f(r['f1_macro_route'])} | {pc.get('statut')} {pc.get('duree_s', '')} s | "
                      f"{r['ram_libre_windows_debut_go']} Go | {r['date']} | {r.get('note') or ''} |")
    if FICHIER_TAILLES.exists():
        md += ["", "## Taille des prompts (appels à froid) → num_ctx", "",
               "| Modèle | Usage | Tokens du prompt | Sortie observée / plafond |", "|---|---|---|---|"]
        for modele, t in json.loads(FICHIER_TAILLES.read_text(encoding="utf-8")).items():
            for usage, m in t["usages"].items():
                md.append(f"| {modele} | {usage} | {m['tokens_prompt']} | {m['tokens_sortie']} / {m['plafond_sortie']} |")
            md.append(f"| {modele} | **num_ctx selon la règle** | **{t['num_ctx_regle']}** | |")
    SORTIE_RAPPORT.with_suffix(".md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"→ {SORTIE_RAPPORT.with_suffix('.md')}")
    print("\n".join(trace) if banc else "(aucun passage de banc)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sous = parser.add_subparsers(dest="commande", required=True)
    p = sous.add_parser("passage", help="un modèle et une configuration sur la validation")
    p.add_argument("--nom", required=True)
    p.add_argument("--phase", choices=("optim", "banc"), required=True)
    p.add_argument("--modele", default=MODELE_REFERENCE)
    p.add_argument("--num-ctx", type=int)
    p.add_argument("--num-thread", type=int)
    p.add_argument("--num-predict", type=int)
    p.add_argument("--schema", choices=("historique", "minimal"), default="historique")
    p.add_argument("--limite", type=int, help="seulement les N premières demandes (réglage de num_thread)")
    p.add_argument("--pile", default="arrêtée (postgres, postgres-ai, ollama seulement)")
    p.add_argument("--note")
    t = sous.add_parser("tailles", help="tokens des prompts de chaque usage → num_ctx")
    t.add_argument("--modele", default=MODELE_REFERENCE)
    t.add_argument("--num-ctx", type=int)
    t.add_argument("--num-thread", type=int)
    t.add_argument("--timeout-s", type=float, default=600.0, help="délai client par appel à froid")
    r = sous.add_parser("route", help="les demandes de validation envoyées à POST /api/ai/comprendre (pile lancée)")
    r.add_argument("--nom", required=True)
    r.add_argument("--url", default="http://127.0.0.1:8000")
    r.add_argument("--attente-s", type=float, default=600.0, help="attente maximale de la fin du préchauffage")
    r.add_argument("--note")
    sous.add_parser("choisir", help="applique le critère de choix aux passages du banc")
    sous.add_parser("rapport", help="écrit docs/ia/resultats/llm_banc.{md,csv}")
    args = parser.parse_args()
    {"passage": commande_passage, "tailles": commande_tailles, "route": commande_route, "choisir": commande_choisir,
     "rapport": commande_rapport}[args.commande](args)


if __name__ == "__main__":
    main()
