"""Banc few-shot du module 1 : exemples fixes ou dynamiques (k plus proches demandes du dev, e5), sur
le jeu de VALIDATION uniquement (29 demandes). Le jeu test n'est jamais lu : aucune option ne le permet.

    cd services\\ai
    ..\\..\\.venv\\Scripts\\python scripts\\banc_fewshot.py tailles --modele qwen2.5:3b
    ..\\..\\.venv\\Scripts\\python scripts\\banc_fewshot.py passage --modele qwen2.5:3b --exemples dynamiques --k 3 --repetition 1
    ..\\..\\.venv\\Scripts\\python scripts\\banc_fewshot.py choisir
    ..\\..\\.venv\\Scripts\\python scripts\\banc_fewshot.py rapport

Configuration commune (celle du banc LLM du 02/12/2026) : variante B, garde-fou des voyageurs, schéma
minimal, num_ctx 3072, num_predict 150. Six configurations : {qwen2.5:3b, qwen2.5:1.5b} ×
{fixes (les 5 exemples de `prompt.IDS_EXEMPLES`), dynamiques k = 3, dynamiques k = 5}, deux passages
chacune (ordre alterné, cf. rapport). Un passage = départ à froid (modèles déchargés), préchauffage
avec la même configuration (publié, exclu des latences), puis les 29 demandes l'une après l'autre.
L'encodeur e5 est chargé dans tous les passages, fixes compris, comme dans le service (même pression
mémoire) ; en dynamique, la réserve du dev est encodée avant le préchauffage.

Définitions (fixées avant la mesure) :
- latence d'une demande = choix des exemples (encodage e5 + cosinus, 0 en fixes) + appel LLM ; c'est
  ce que paie la route, dont le délai de 25 s couvre maintenant les deux ;
- repli = appel en erreur ou latence > 25 s (la route aurait répondu par les règles) ;
- F1 API = F1 macro hybride où les demandes en repli reçoivent la sortie des règles ;
- par configuration : replis = total des deux passages (sur 58), p50 / p95 sur les 58 latences, F1 API
  = moyenne des F1 API des deux passages.

Critère (`choisir_configuration`, codé et testé avant la mesure ; consigne de l'utilisateur) :
1. éligibles : passages complets, aucun prompt tronqué, au plus autant de replis que « 3b fixes », et
   p95 ≤ 20 s (marge sous le délai de 25 s) ;
2. seules comptent les éligibles qui font strictement mieux que la configuration actuelle
   (« 3b fixes », F1 API arrondi à 3 décimales) ; aucune → on garde l'actuelle ;
3. parmi elles, le meilleur F1 API ; à 0,01 près, la plus petite p50 (puis p95).
Le résultat ne change AUCUNE valeur par défaut : la configuration à activer est écrite dans le rapport.
"""

import argparse
import asyncio
import csv
import json
import re
import sys
import time
from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

RACINE_SERVICE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE_SERVICE))

from scripts import banc_llm as banc  # noqa: E402
from scripts import evaluer_nlu as ev  # noqa: E402

JEU = banc.JEU  # "validation" : seul jeu autorisé
DELAI_ROUTE_S = banc.DELAI_ROUTE_S
P95_MAX_MS = 20_000
TOLERANCE_F1 = 0.01
NB_PASSAGES = 2
NUM_CTX, NUM_PREDICT = 3072, 150  # configuration retenue par le banc LLM
MODELES = ("qwen2.5:3b", "qwen2.5:1.5b")
REFERENCE = ("qwen2.5:3b", "fixes", None)  # configuration actuelle (F1 API 0,851 au banc LLM)
DOSSIER_PASSAGES = ev.DOSSIER_RESULTATS / "llm_fewshot_passages"
DOSSIER_CACHE = ev.DOSSIER_CACHE / "fewshot"
FICHIER_TAILLES = DOSSIER_PASSAGES / "tailles.json"
SORTIE_RAPPORT = ev.DOSSIER_RESULTATS / "llm_fewshot"


# --- Règles de décision (fonctions pures, testées avant toute mesure) ------------------------------

def cle_config(modele: str, exemples: str, k: int | None) -> tuple[str, str, int | None]:
    return (modele, exemples, None if exemples == "fixes" else k)


def nom_config(cle: tuple[str, str, int | None]) -> str:
    modele, exemples, k = cle
    return f"{modele} · {exemples}" + (f" k={k}" if k else "")


def agreger(passages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Passages → une ligne par configuration (définitions du module)."""
    groupes: dict[tuple, list[dict]] = defaultdict(list)
    for p in passages:
        groupes[cle_config(p["modele"], p["exemples"], p.get("k"))].append(p)
    configs = []
    for cle, liste in groupes.items():
        latences = [x["latence_totale_ms"] for p in liste for x in p["demandes"] if x["latence_totale_ms"] is not None]
        f1s = [p["f1_api"] for p in liste if p["f1_api"] is not None]
        configs.append({
            "cle": cle, "nom": nom_config(cle), "passages": len(liste),
            "n": sum(p["n"] for p in liste), "replis": sum(p["replis"] for p in liste),
            "troncature": any(p["troncature"] for p in liste),
            "p50": banc.percentile(latences, 0.50), "p95": banc.percentile(latences, 0.95),
            "f1_api": round(sum(f1s) / len(f1s), 4) if len(f1s) == len(liste) and f1s else None,
            "f1_api_passages": [p["f1_api"] for p in liste],
            "f1_sans_delai_passages": [p["f1_sans_delai"] for p in liste],
        })
    return sorted(configs, key=lambda c: (c["cle"][0], c["cle"][1], c["cle"][2] or 0))


def choisir_configuration(configs: list[dict[str, Any]], reference: tuple = REFERENCE,
                          nb_passages: int = NB_PASSAGES) -> tuple[dict[str, Any] | None, list[str]]:
    """Critère fixé avant la mesure. Rend (configuration retenue ou None = on garde l'actuelle, trace)."""
    trace: list[str] = []
    ref = next((c for c in configs if c["cle"] == reference), None)
    if ref is None or ref["passages"] < nb_passages or ref["f1_api"] is None:
        return None, [f"référence {nom_config(reference)} non mesurée : on garde l'actuelle"]
    trace.append(f"référence {ref['nom']} : {ref['replis']}/{ref['n']} replis, F1 API {ref['f1_api']:.3f}, "
                 f"p50 {ref['p50'] / 1000:.1f} s, p95 {ref['p95'] / 1000:.1f} s")
    meilleures = []
    for c in configs:
        if c["passages"] < nb_passages or c["f1_api"] is None:
            trace.append(f"{c['nom']} : écartée (mesure incomplète : {c['passages']}/{nb_passages} passages)")
        elif c["troncature"]:
            trace.append(f"{c['nom']} : écartée (prompt tronqué par Ollama)")
        elif c["replis"] > ref["replis"]:
            trace.append(f"{c['nom']} : écartée ({c['replis']} replis > {ref['replis']} pour la référence)")
        elif c["p95"] is None or c["p95"] > P95_MAX_MS:
            trace.append(f"{c['nom']} : écartée (p95 {(c['p95'] or 0) / 1000:.1f} s > {P95_MAX_MS / 1000:g} s)")
        elif c["cle"] == reference:
            trace.append(f"{c['nom']} : éligible (configuration actuelle)")
        elif round(c["f1_api"], 3) <= round(ref["f1_api"], 3):
            trace.append(f"{c['nom']} : éligible mais pas meilleure (F1 API {c['f1_api']:.3f} ≤ {ref['f1_api']:.3f})")
        else:
            trace.append(f"{c['nom']} : éligible et meilleure (F1 API {c['f1_api']:.3f} > {ref['f1_api']:.3f}, "
                         f"{c['replis']} replis, p95 {c['p95'] / 1000:.1f} s)")
            meilleures.append(c)
    if not meilleures:
        trace.append(f"aucune configuration ne fait mieux : on garde l'actuelle ({ref['nom']})")
        return None, trace
    top = max(c["f1_api"] for c in meilleures)
    proches = [c for c in meilleures if c["f1_api"] >= top - TOLERANCE_F1 - 1e-12]
    retenue = min(proches, key=lambda c: (c["p50"], c["p95"]))
    trace.append(f"meilleur F1 API {top:.3f} ; à 0,01 près : "
                 + ", ".join(f"{c['nom']} (p50 {c['p50'] / 1000:.1f} s)" for c in proches))
    trace.append(f"retenue : {retenue['nom']} (plus petite p50 parmi elles)")
    return retenue, trace


def reglages_a_activer(cle: tuple[str, str, int | None]) -> dict[str, str]:
    """Variables d'environnement du service `ai` qui activent une configuration."""
    modele, exemples, k = cle
    reglages = {"OLLAMA_MODEL": modele, "NLU_EXEMPLES": exemples}
    if k:
        reglages["NLU_EXEMPLES_K"] = str(k)
    return reglages


def latences_api(lignes: list[dict[str, Any]]) -> list[bool]:
    """Repli par demande : erreur ou latence totale > délai de la route."""
    return [bool(x["erreur"]) or (x["latence_totale_ms"] or 0) > DELAI_ROUTE_S * 1000 for x in lignes]


# --- Mesures ----------------------------------------------------------------------------------------

def demandes_validation() -> list[dict]:
    demandes = banc.demandes_validation(None)
    if any(d.get("jeu") != JEU for d in demandes):
        raise SystemExit("garde-fou : une demande hors du jeu de validation")
    return demandes


def nom_passage(modele: str, exemples: str, k: int | None, repetition: int) -> str:
    taille = re.sub(r"[^0-9a-z.]", "", modele.split(":")[-1])
    return f"fewshot-{taille}-{exemples if exemples == 'fixes' else f'dyn{k}'}-r{repetition}"


def creer_selecteur(k: int) -> tuple[Any, float]:
    from app.nlu.exemples import SelecteurExemples
    from app.recherche.encodeur import Encodeur

    debut = time.perf_counter()
    selecteur = SelecteurExemples(Encodeur(), k)
    selecteur.preparer()
    return selecteur, round(time.perf_counter() - debut, 1)


def commande_passage(args: argparse.Namespace) -> None:
    from app.nlu.prechauffage import TEXTE_PRECHAUFFAGE
    from app.nlu.extraction import comprendre
    from app.recherche.encodeur import Encodeur

    if args.exemples == "dynamiques" and args.k is None:
        raise SystemExit("--k obligatoire avec --exemples dynamiques")
    k = args.k if args.exemples == "dynamiques" else None
    nom = nom_passage(args.modele, args.exemples, k, args.repetition)
    info = ev.info_ollama(args.modele)
    if not info["digest"]:
        raise SystemExit(f"{args.modele} absent d'Ollama : docker compose exec ollama ollama pull {args.modele}")
    DOSSIER_CACHE.mkdir(parents=True, exist_ok=True)
    DOSSIER_PASSAGES.mkdir(parents=True, exist_ok=True)
    if (DOSSIER_PASSAGES / f"{nom}.json").exists() and not args.refaire:
        raise SystemExit(f"{nom} déjà mesuré (--refaire pour l'écraser)")
    fichier_cache = DOSSIER_CACHE / f"{nom}.jsonl"
    if fichier_cache.exists():
        fichier_cache.unlink()  # un passage mesure toujours des appels réels (latence)

    demandes = demandes_validation()
    # e5 chargé dans tous les passages (fixes compris) : même pression mémoire que le service.
    if k:
        selecteur, preparation_s = creer_selecteur(k)
    else:
        debut = time.perf_counter()
        encodeur = Encodeur()
        encodeur.charger()
        selecteur, preparation_s = None, round(time.perf_counter() - debut, 1)
    print(f"{nom} : e5 prêt en {preparation_s} s", flush=True)

    client = banc.creer_client(args.modele, NUM_CTX, None)
    plafond = banc.PlafondSortie(client, NUM_PREDICT)
    cache = ev.ClientLLMCache(plafond, fichier_cache, modele=args.modele)
    ram_debut = banc.ram_libre_windows_go()
    debut_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    sonde = banc.SondeRAM()
    sonde.start()
    decharges = banc.decharger_tout()
    print(f"Modèles déchargés : {decharges or 'aucun'} · RAM libre Windows {ram_debut} Go", flush=True)
    t0 = time.perf_counter()
    chauffe = banc.PlafondSortie(banc.creer_client(args.modele, NUM_CTX, None, timeout_s=600.0), NUM_PREDICT)
    rep = asyncio.run(comprendre(TEXTE_PRECHAUFFAGE, date.today(), client_llm=chauffe, methode="hybride",
                                 priorite_regles=True, schema_minimal=True, selecteur=selecteur))
    prechauffage = {"methode": rep.methode, "duree_ms": round((time.perf_counter() - t0) * 1000),
                    "tokens_prompt_froid": getattr(chauffe.derniere, "tokens_entree", None)}
    print(f"Préchauffage : {rep.methode} en {prechauffage['duree_ms'] / 1000:.1f} s", flush=True)
    ps = next((m for m in banc._ollama("/api/ps").get("models", []) if m.get("name") == args.modele), {})

    run = asyncio.run(ev.executer("hybride", demandes, cache, priorite_regles=True, schema_minimal=True,
                                  selecteur=selecteur))
    sonde.arreter()
    tronques = banc.troncature_dans_journal(debut_iso)

    regles = asyncio.run(ev._predictions_regles(demandes))
    regles_par_id = {d["id"]: p for d, p in zip(demandes, regles)}
    lignes, bruts = [], []
    for x in run.resultats:
        e = next((v for c, v in cache.entrees.items() if c.startswith(cache.cle(x.demande) + ":")), {})
        choix = x.exemples or {}
        attendu_ids = None if k is None else choix.get("ids")
        lat_llm = e.get("latence_ms")
        lignes.append({
            "id": x.demande["id"], "langue": x.demande["attendu"]["langue"], "methode": x.methode,
            "erreur": e.get("erreur"), "latence_llm_ms": lat_llm, "choix_exemples_ms": choix.get("duree_ms", 0.0),
            "latence_totale_ms": None if lat_llm is None else round(lat_llm + choix.get("duree_ms", 0.0)),
            "tokens_entree": e.get("tokens_entree"), "tokens_sortie": e.get("tokens_sortie"),
            "durees_ollama": e.get("durees"), "exemples": attendu_ids, "similarites": choix.get("similarites"),
            # Repli du sélecteur (encodeur pas prêt) : la demande a reçu les exemples fixes.
            "repli_selecteur": bool(k) and lat_llm is not None and not choix,
        })
        bruts.append((x.demande["attendu"], None if e.get("erreur") else e.get("donnees")))
    replis = latences_api(lignes)
    for ligne, r in zip(lignes, replis):
        ligne["repli"] = r
    paires = [(x.demande["attendu"], x.predit) for x in run.resultats]
    paires_api = [(x.demande["attendu"], regles_par_id[x.demande["id"]] if r and x.methode == "hybride" else x.predit)
                  for x, r in zip(run.resultats, replis)]
    s = ev.scores(ev.mesurer(paires))
    retenus = set(s["champs_macro"])
    ic, ic_api = ev.ic_bootstrap(paires, retenus), ev.ic_bootstrap(paires_api, retenus)
    s_api = ev.scores(ev.mesurer(paires_api), retenus=retenus)
    latences = [x["latence_totale_ms"] for x in lignes if x["latence_totale_ms"] is not None]
    prompt_ms = [x["durees_ollama"]["prompt_ms"] for x in lignes if (x["durees_ollama"] or {}).get("prompt_ms") is not None]
    tokens = [x["tokens_entree"] for x in lignes if x["tokens_entree"]]
    choix_ms = [x["choix_exemples_ms"] for x in lignes if k]
    resultat = {
        "nom": nom, "jeu": JEU, "modele": args.modele, "exemples": args.exemples, "k": k,
        "repetition": args.repetition, "num_ctx": NUM_CTX, "num_predict": NUM_PREDICT, "schema": "minimal",
        "variante": "B + garde-fou", "digest": info["digest"], "version_ollama": info["version"],
        "commit": ev._git("rev-parse", "--short", "HEAD"),
        "modifications_non_commitees": bool(ev._git("status", "--porcelain")),
        "date": datetime.now().strftime("%Y-%m-%d %H:%M"), "pile": args.pile, "note": args.note,
        "e5_preparation_s": preparation_s, "ram_libre_windows_debut_go": ram_debut,
        "ram_pic_conteneur_mo": round(sonde.pic / 1024 ** 2) if sonde.pic else None,
        "ollama_ps": {"taille_mo": round(ps["size"] / 1024 ** 2) if ps.get("size") else None,
                      "contexte": ps.get("context_length")},
        "prechauffage": prechauffage, "appels_reels": run.appels_reels,
        "troncature": bool(tronques), "journal_troncature": tronques[:5],
        "n": len(lignes), "replis": sum(replis), "replis_erreur": sum(bool(x["erreur"]) for x in lignes),
        "replis_selecteur": sum(x["repli_selecteur"] for x in lignes),
        "p50": banc.percentile(latences, 0.50), "p95": banc.percentile(latences, 0.95),
        "latence_max": max(latences) if latences else None,
        "prompt_ms_p50": banc.percentile(prompt_ms, 0.50), "tokens_entree_p50": banc.percentile(tokens, 0.50),
        "tokens_entree_max": max(tokens) if tokens else None,
        "choix_exemples_ms_p50": banc.percentile(choix_ms, 0.50) if choix_ms else None,
        "choix_exemples_ms_max": max(choix_ms) if choix_ms else None,
        "f1_sans_delai": s["f1_macro"], "ic_sans_delai": ic["f1_macro"],
        "f1_api": s_api["f1_macro"], "ic_api": ic_api["f1_macro"],
        "champs_macro": s["champs_macro"], "f1_llm": banc.f1_champs_llm(bruts), "demandes": lignes,
    }
    (DOSSIER_PASSAGES / f"{nom}.json").write_text(json.dumps(resultat, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n{nom} · n={resultat['n']} · replis {resultat['replis']} (erreurs {resultat['replis_erreur']}, "
          f"sélecteur non prêt {resultat['replis_selecteur']}) · p50 {resultat['p50'] / 1000:.1f} s · "
          f"p95 {resultat['p95'] / 1000:.1f} s · max {resultat['latence_max'] / 1000:.1f} s")
    print(f"F1 API {banc._f(resultat['f1_api'])} {ev._ic(ic_api['f1_macro'])} · sans délai "
          f"{banc._f(resultat['f1_sans_delai'])} · F1 champs LLM {banc._f(resultat['f1_llm']['f1_macro'])}")
    print(f"Prompt : tokens évalués p50 {resultat['tokens_entree_p50']} (max {resultat['tokens_entree_max']}) · "
          f"évaluation p50 {resultat['prompt_ms_p50']} ms · choix des exemples p50 {resultat['choix_exemples_ms_p50']} ms · "
          f"troncature : {resultat['troncature']}")


def commande_tailles(args: argparse.Namespace) -> None:
    """Pire cas de taille du prompt (appels à froid, modèle déchargé, donc sans cache) : demande de
    validation la plus longue + les 5 exemples du dev les plus longs ; et le prompt des exemples fixes.
    Vérifie que prompt + num_predict tient dans num_ctx (3072)."""
    from app.nlu.exemples import reserve_dev
    from app.nlu.extraction import MAX_TOKENS_HYBRIDE
    from app.nlu.prompt import construire_messages
    from app.nlu.schemas import schema_llm_hybride

    plus_longue = max(demandes_validation(), key=lambda d: len(d["texte"]))
    longues = sorted(reserve_dev(), key=lambda d: len(d["texte"]), reverse=True)[:5]
    usages = {"fixes": None, "dynamiques_k5_pire_cas": longues}
    client = banc.creer_client(args.modele, NUM_CTX, None, timeout_s=600.0)
    mesures = {}
    for usage, exemples in usages.items():
        systeme, messages = construire_messages(plus_longue["texte"], minimal=True, exemples=exemples)
        banc.decharger_tout()
        r = asyncio.run(client.generer(messages, systeme=systeme, schema_sortie=schema_llm_hybride(minimal=True),
                                       max_tokens=NUM_PREDICT, temperature=0.0, usage="banc_fewshot_tailles"))
        mesures[usage] = {"tokens_prompt": r.tokens_entree, "tokens_sortie": r.tokens_sortie,
                          "marge": NUM_CTX - r.tokens_entree - MAX_TOKENS_HYBRIDE, "latence_ms": r.latence_ms,
                          "exemples": [d["id"] for d in exemples] if exemples else "fixes"}
        print(f"{args.modele} {usage:24s} prompt {r.tokens_entree:5d} · marge sous num_ctx "
              f"{mesures[usage]['marge']} · {r.latence_ms / 1000:.1f} s", flush=True)
    DOSSIER_PASSAGES.mkdir(parents=True, exist_ok=True)
    tailles = json.loads(FICHIER_TAILLES.read_text(encoding="utf-8")) if FICHIER_TAILLES.exists() else {}
    tailles[args.modele] = {"date": datetime.now().strftime("%Y-%m-%d %H:%M"), "demande": plus_longue["id"],
                            "usages": mesures}
    FICHIER_TAILLES.write_text(json.dumps(tailles, ensure_ascii=False, indent=1), encoding="utf-8")


def lire_passages() -> list[dict]:
    if not DOSSIER_PASSAGES.exists():
        return []
    return [json.loads(f.read_text(encoding="utf-8")) for f in sorted(DOSSIER_PASSAGES.glob("fewshot-*.json"))]


def commande_choisir(args: argparse.Namespace) -> None:
    retenue, trace = choisir_configuration(agreger(lire_passages()))
    print("\n".join(trace))
    if retenue:
        print("→ à activer après la démo : " + " ".join(f"{k}={v}" for k, v in reglages_a_activer(retenue["cle"]).items()))
    else:
        print("→ aucune modification : configuration actuelle conservée")


def commande_rapport(args: argparse.Namespace) -> None:
    """docs/ia/resultats/llm_fewshot.{md,csv} depuis les passages enregistrés (aucun appel LLM)."""
    passages = lire_passages()
    configs = agreger(passages)
    retenue, trace = choisir_configuration(configs)

    def s(ms):
        return "—" if ms is None else f"{ms / 1000:.1f} s"

    colonnes = ["nom", "modele", "exemples", "k", "repetition", "n", "replis", "replis_erreur", "replis_selecteur",
                "p50", "p95", "latence_max", "f1_api", "f1_sans_delai", "f1_llm_macro", "tokens_entree_p50",
                "tokens_entree_max", "prompt_ms_p50", "choix_exemples_ms_p50", "prechauffage_ms", "ram_pic_conteneur_mo",
                "ram_libre_windows_debut_go", "troncature", "digest", "version_ollama", "commit", "date", "pile"]
    SORTIE_RAPPORT.parent.mkdir(parents=True, exist_ok=True)
    with SORTIE_RAPPORT.with_suffix(".csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(colonnes)
        for p in passages:
            extra = {"f1_llm_macro": p["f1_llm"]["f1_macro"], "prechauffage_ms": p["prechauffage"]["duree_ms"]}
            w.writerow([extra[c] if c in extra else p.get(c) for c in colonnes])

    md = ["# Exemples few-shot fixes ou dynamiques — module 1, jeu de validation (29 demandes)", "",
          "Généré par `scripts/banc_fewshot.py rapport` depuis `docs/ia/resultats/llm_fewshot_passages/*.json` "
          "(un fichier par passage, provenance complète). Jeu test jamais utilisé.", "",
          "Configuration commune : variante B + garde-fou, schéma minimal, num_ctx 3072, num_predict 150, "
          "température 0 ; e5 chargé dans tous les passages.", "",
          "## Par configuration (2 passages chacune)", "",
          "| Configuration | Replis (sur 58) | p50 | p95 | F1 API (moyenne) | F1 API par passage | "
          "F1 sans délai par passage |", "|---|---|---|---|---|---|---|"]
    for c in configs:
        md.append(f"| {c['nom']} | **{c['replis']}**/{c['n']} | {s(c['p50'])} | {s(c['p95'])} | "
                  f"**{banc._f(c['f1_api'])}** | {' · '.join(banc._f(x) for x in c['f1_api_passages'])} | "
                  f"{' · '.join(banc._f(x) for x in c['f1_sans_delai_passages'])} |")
    md += ["", "## Critère (fixé avant la mesure)", "", *[f"- {t}" for t in trace], ""]
    if retenue:
        md += ["**À activer après la démo** (aucune valeur par défaut n'a été changée) : "
               + ", ".join(f"`{k}={v}`" for k, v in reglages_a_activer(retenue["cle"]).items()), ""]
    md += ["## Par passage", "",
           "Tokens du prompt : `prompt_eval_count` d'Ollama, qui compte le prompt entier même quand son "
           "préfixe est en cache ; l'effet du cache se lit dans le temps d'évaluation du prompt.", "",
           "| Passage | Replis | p50 | p95 | max | F1 API [IC 95 %] | F1 champs LLM | Tokens du prompt p50 (max) | "
           "Évaluation du prompt p50 | Choix des exemples p50 | Préchauffage | RAM pic | RAM libre au départ | Tronqué |",
           "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for p in passages:
        md.append(f"| `{p['nom']}` | {p['replis']}/{p['n']} | {s(p['p50'])} | {s(p['p95'])} | {s(p['latence_max'])} | "
                  f"{banc._f(p['f1_api'])} {ev._ic(p['ic_api'])} | {banc._f(p['f1_llm']['f1_macro'])} | "
                  f"{p['tokens_entree_p50']} ({p['tokens_entree_max']}) | {p['prompt_ms_p50']} ms | "
                  f"{'—' if p['choix_exemples_ms_p50'] is None else str(p['choix_exemples_ms_p50']) + ' ms'} | "
                  f"{s(p['prechauffage']['duree_ms'])} | {p['ram_pic_conteneur_mo']} Mo | "
                  f"{p['ram_libre_windows_debut_go']} Go | {'oui' if p['troncature'] else 'non'} |")
    md += ["", "## Provenance", "", "| Passage | Digest | Ollama | Commit (modifs) | Date | Pile | Appels réels |",
           "|---|---|---|---|---|---|---|"]
    for p in passages:
        md.append(f"| `{p['nom']}` | `{p['digest']}` | {p['version_ollama']} | `{p['commit']}` "
                  f"({'oui' if p['modifications_non_commitees'] else 'non'}) | {p['date']} | {p['pile']} | "
                  f"{p['appels_reels']} |")
    if FICHIER_TAILLES.exists():
        md += ["", "## Taille du prompt (appels à froid, sans cache)", "",
               "| Modèle | Prompt | Tokens | Marge sous num_ctx (− num_predict) |", "|---|---|---|---|"]
        for modele, t in json.loads(FICHIER_TAILLES.read_text(encoding="utf-8")).items():
            for usage, m in t["usages"].items():
                md.append(f"| {modele} | {usage} | {m['tokens_prompt']} | {m['marge']} |")
    SORTIE_RAPPORT.with_suffix(".md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"→ {SORTIE_RAPPORT.with_suffix('.md')}")
    print("\n".join(trace))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sous = parser.add_subparsers(dest="commande", required=True)
    p = sous.add_parser("passage", help="une configuration sur la validation (appels réels)")
    p.add_argument("--modele", choices=MODELES, required=True)
    p.add_argument("--exemples", choices=("fixes", "dynamiques"), required=True)
    p.add_argument("--k", type=int, choices=(3, 5))
    p.add_argument("--repetition", type=int, choices=(1, 2), required=True)
    p.add_argument("--refaire", action="store_true")
    p.add_argument("--pile", default="arrêtée (postgres, postgres-ai, ollama seulement)")
    p.add_argument("--note")
    t = sous.add_parser("tailles", help="pire cas de taille du prompt (k = 5) contre num_ctx")
    t.add_argument("--modele", choices=MODELES, required=True)
    sous.add_parser("choisir", help="applique le critère aux passages enregistrés")
    sous.add_parser("rapport", help="écrit docs/ia/resultats/llm_fewshot.{md,csv}")
    args = parser.parse_args()
    {"passage": commande_passage, "tailles": commande_tailles, "choisir": commande_choisir,
     "rapport": commande_rapport}[args.commande](args)


if __name__ == "__main__":
    main()
