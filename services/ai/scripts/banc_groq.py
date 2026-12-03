"""Banc Groq du module 1 (niveau gratuit) : compréhension sur le jeu de VALIDATION uniquement (29 demandes),
comparée à qwen2.5:3b du banc LLM du 02/12/2026. Le jeu test n'est jamais lu : aucune option ne le permet.

    cd services\\ai
    ..\\..\\.venv\\Scripts\\python scripts\\banc_groq.py passage --modele openai/gpt-oss-20b
    ..\\..\\.venv\\Scripts\\python scripts\\banc_groq.py passage --modele openai/gpt-oss-120b
    ..\\..\\.venv\\Scripts\\python scripts\\banc_groq.py passage --modele qwen/qwen3.8-27b
    ..\\..\\.venv\\Scripts\\python scripts\\banc_groq.py choisir
    ..\\..\\.venv\\Scripts\\python scripts\\banc_groq.py rafale --modele openai/gpt-oss-20b
    ..\\..\\.venv\\Scripts\\python scripts\\banc_groq.py rapport

Un **passage** = un modèle Groq, avec exactement la configuration de la référence : route hybride réelle
(`comprendre`, variante B, garde-fou des voyageurs), **schéma minimal, 5 exemples fixes**, même prompt, mode
`groq` imposé (aucune bascule sur Ollama pendant la mesure), journal `llm_appels`. Sans délai, pour noter
chaque sortie ; les conditions API sont reconstituées ensuite (règle du banc).

Rythme : le quota gratuit est de 8 000 jetons par minute et par modèle. Avant chaque appel, le banc attend la
remise à zéro annoncée par Groq si les jetons restants (`x-ratelimit-remaining-tokens`) ne couvrent pas le
prochain appel, et laisse au moins 2 s entre deux appels (30 requêtes par minute). Les 429 qui arrivent malgré
tout sont comptées. La pause n'entre pas dans les latences ; une attente sur 429 (une reprise au plus, si
`retry-after` ≤ 3 s), elle, y entre : la route l'attendrait aussi.

La **rafale** (10 demandes sans pause) décrit le comportement face à la limite ; elle ne compte pas pour
le critère.

Critère fixé le 03/12/2026, AVANT la mesure, codé dans `choisir_groq` et `recommander` (testés) :
1. modèle Groq : règle du banc (`banc_llm.choisir_modele`) — replis < 10 %, meilleur F1 macro hybride en
   conditions API, à 0,01 près la plus petite p50 puis p95 ;
2. Groq est recommandé par défaut si son F1 API ≥ F1 API de qwen2.5:3b (banc du 02/12) − 0,01 **et** sa
   p95 ≤ 5 s ; sinon Ollama reste par défaut.
"""

import argparse
import asyncio
import csv
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

RACINE_SERVICE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE_SERVICE))

from scripts import banc_llm as banc  # noqa: E402
from scripts import evaluer_nlu as ev  # noqa: E402

MODELES_GROQ = ("openai/gpt-oss-20b", "openai/gpt-oss-120b", "qwen/qwen3.8-27b")
P95_MAX_MS = 5000
TOLERANCE_F1 = 0.01
ECART_MIN_S = 2.0  # 30 requêtes par minute
JETONS_PAR_APPEL_DEFAUT = 2000  # estimation avant le premier appel (prompt ≈ 900 + sortie et raisonnement)
TAILLE_RAFALE = 10
DOSSIER_PASSAGES = ev.DOSSIER_RESULTATS / "llm_groq_passages"
DOSSIER_CACHE_GROQ = ev.DOSSIER_CACHE / "groq"
SORTIE_RAPPORT = ev.DOSSIER_RESULTATS / "llm_groq"
FICHIER_REFERENCE = banc.DOSSIER_PASSAGES / "banc-qwen2.5-3b.json"


# --- Règles de décision (fonctions pures, testées avant toute mesure) ------------------------------------

def choisir_groq(passages: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, list[str]]:
    """Règle du banc LLM appliquée aux seuls passages Groq (un par modèle)."""
    retenu, trace = banc.choisir_modele([dict(p, troncature=False) for p in passages])
    if retenu is None:
        trace[-1] = "aucun modèle Groq éligible : Ollama reste par défaut"
    return retenu, trace


def recommander(groq: dict[str, Any] | None, reference: dict[str, Any]) -> tuple[bool, list[str]]:
    """Groq par défaut si F1 API ≥ référence − 0,01 et p95 ≤ 5 s ; sinon Ollama reste par défaut."""
    if groq is None:
        return False, ["aucun modèle Groq retenu : Ollama (qwen2.5:3b) reste par défaut"]
    seuil = reference["f1_api"] - TOLERANCE_F1
    f1_ok = groq["f1_api"] >= seuil - 1e-12
    p95_ok = groq["p95"] is not None and groq["p95"] <= P95_MAX_MS
    trace = [
        f"F1 API {groq['f1_api']:.3f} contre {reference['f1_api']:.3f} pour {reference['modele']} "
        f"(seuil {seuil:.3f}) : {'ok' if f1_ok else 'trop bas'}",
        f"p95 {groq['p95'] / 1000:.1f} s (seuil {P95_MAX_MS / 1000:g} s) : {'ok' if p95_ok else 'trop lent'}",
    ]
    if f1_ok and p95_ok:
        trace.append(f"→ Groq ({groq['modele']}) recommandé par défaut (activation laissée à l'utilisateur)")
    else:
        trace.append(f"→ Ollama ({reference['modele']}) reste par défaut")
    return f1_ok and p95_ok, trace


def pause_avant_appel(limites: dict[str, Any], besoin: int, depuis_dernier_s: float | None) -> float:
    """Secondes à attendre avant le prochain appel : remise à zéro des jetons si les jetons restants ne
    couvrent pas `besoin`, et au moins ECART_MIN_S entre deux appels."""
    pause = 0.0
    if depuis_dernier_s is not None:
        pause = max(0.0, ECART_MIN_S - depuis_dernier_s)
    restants, remise = limites.get("jetons_restants"), limites.get("remise_jetons_s")
    if restants is not None and restants < besoin:
        attente = (remise if remise is not None else 60.0) + 0.5
        if depuis_dernier_s is not None:
            attente -= depuis_dernier_s  # la remise est annoncée depuis la fin de l'appel précédent
        pause = max(pause, attente)
    return pause


# --- Client mesuré ----------------------------------------------------------------------------------------

def creer_fournisseur(modele: str) -> Any:
    from app.config import settings
    from app.llm.groq import GroqProvider

    if not (settings.GROQ_API_KEY or "").strip():
        raise SystemExit("GROQ_API_KEY absente de services/ai/.env (niveau gratuit uniquement)")
    return GroqProvider(settings.GROQ_API_KEY, modele, timeout_s=settings.GROQ_TIMEOUT_S,
                        attente_429_max_s=settings.GROQ_ATTENTE_429_MAX_S,
                        raisonnement=settings.GROQ_RAISONNEMENT,
                        marge_raisonnement=settings.GROQ_MARGE_RAISONNEMENT,
                        exiger_gratuit=True, tpm_max_gratuit=settings.GROQ_TPM_MAX_GRATUIT)


def creer_client(fournisseur: Any) -> Any:
    """ClientLLM en mode `groq` imposé : ni Claude ni Ollama, journal `llm_appels`."""
    from app.config import settings
    from app.database import SessionLocal
    from app.llm.claude import ClaudeProvider
    from app.llm.fabrique import ClientLLM
    from app.llm.journal import JournalLLM
    from app.llm.ollama import OllamaProvider

    return ClientLLM("groq", ClaudeProvider(api_key=None, modele=settings.CLAUDE_MODEL),
                     OllamaProvider(settings.OLLAMA_URL, settings.OLLAMA_MODEL), JournalLLM(SessionLocal),
                     groq=fournisseur)


class ClientRythme:
    """Respecte le quota par minute (pause hors latence) et relève, par demande, les 429 du fournisseur."""

    def __init__(self, client: Any, fournisseur: Any, rythme: bool = True):
        self.client, self.fournisseur, self.rythme = client, fournisseur, rythme
        self.cache: Any = None  # ClientLLMCache, pour connaître la demande en cours
        self.fin_dernier: float | None = None
        self.besoin = JETONS_PAR_APPEL_DEFAUT
        self.pause_totale_s = 0.0
        self.par_demande: dict[str, dict[str, Any]] = {}

    async def generer(self, messages, **params):
        if self.rythme:
            depuis = None if self.fin_dernier is None else time.perf_counter() - self.fin_dernier
            pause = pause_avant_appel(self.fournisseur.dernieres_limites, self.besoin, depuis)
            if pause > 0:
                self.pause_totale_s += pause
                await asyncio.sleep(pause)
        avant = (self.fournisseur.nb_429, self.fournisseur.nb_reprises_429, self.fournisseur.attente_429_ms)
        try:
            r = await self.client.generer(messages, **params)
            total = r.tokens_entree + r.tokens_sortie
            self.besoin = max(JETONS_PAR_APPEL_DEFAUT // 2, round(total * 1.3))
            return r
        finally:
            self.fin_dernier = time.perf_counter()
            apres = (self.fournisseur.nb_429, self.fournisseur.nb_reprises_429, self.fournisseur.attente_429_ms)
            cle = self.cache.cle_courante.split(":")[0] if self.cache is not None else "?"
            self.par_demande[cle] = {"n429": apres[0] - avant[0], "reprises_429": apres[1] - avant[1],
                                     "attente_429_ms": apres[2] - avant[2],
                                     "limites": dict(self.fournisseur.dernieres_limites)}


def _nom_par_defaut(modele: str, prefixe: str = "groq") -> str:
    return f"{prefixe}-" + re.sub(r"[^a-z0-9.\-]+", "-", modele.lower()).strip("-")


def mesurer_passage(modele: str, nom: str, demandes: list[dict], rythme: bool, note: str | None) -> dict[str, Any]:
    fournisseur = creer_fournisseur(modele)
    client = ClientRythme(creer_client(fournisseur), fournisseur, rythme=rythme)
    DOSSIER_CACHE_GROQ.mkdir(parents=True, exist_ok=True)
    cache = ev.ClientLLMCache(client, DOSSIER_CACHE_GROQ / f"{nom}.jsonl", modele=modele)
    client.cache = cache
    deja = len(cache.entrees)
    fichier_evenements = DOSSIER_CACHE_GROQ / f"{nom}.limites.jsonl"
    debut = time.perf_counter()
    run = asyncio.run(ev.executer("hybride", demandes, cache, priorite_regles=True, schema_minimal=True))
    duree_s = time.perf_counter() - debut
    with fichier_evenements.open("a", encoding="utf-8") as f:  # 429 relevées pendant les appels réels
        for cle, e in client.par_demande.items():
            f.write(json.dumps({"cle": cle, **e}, ensure_ascii=False) + "\n")
    evenements: dict[str, dict] = {}
    if fichier_evenements.exists():
        for ligne in fichier_evenements.read_text(encoding="utf-8").splitlines():
            if ligne.strip():
                e = json.loads(ligne)
                evenements[e["cle"]] = e

    regles = asyncio.run(ev._predictions_regles(demandes))
    regles_par_id = {d["id"]: p for d, p in zip(demandes, regles)}
    paires = [(x.demande["attendu"], x.predit) for x in run.resultats]
    p_api = banc.paires_api(run, regles_par_id)
    s = ev.scores(ev.mesurer(paires))
    retenus = set(s["champs_macro"])
    ic, ic_api = ev.ic_bootstrap(paires, retenus), ev.ic_bootstrap(p_api, retenus)
    s_api = ev.scores(ev.mesurer(p_api), retenus=retenus)

    lignes, bruts = [], []
    for x in run.resultats:
        cle = cache.cle(x.demande)
        e = next((v for k, v in cache.entrees.items() if k.startswith(cle + ":")), {})
        erreur, lat = e.get("erreur"), e.get("latence_ms")
        ev429 = evenements.get(x.demande["id"], {})
        lignes.append({
            "id": x.demande["id"], "langue": x.demande["attendu"]["langue"], "latence_ms": lat,
            "tokens_entree": e.get("tokens_entree"), "tokens_sortie": e.get("tokens_sortie"),
            "jetons_raisonnement": (e.get("durees") or {}).get("jetons_raisonnement"),
            "erreur": erreur, "repli": bool(erreur) or (lat or 0) > banc.DELAI_ROUTE_S * 1000,
            "refus_limite": bool(erreur and erreur.startswith("LLMLimiteDebit")), "methode": x.methode,
            "n429": ev429.get("n429", 0), "reprises_429": ev429.get("reprises_429", 0),
            "attente_429_ms": ev429.get("attente_429_ms", 0),
        })
        bruts.append((x.demande["attendu"], None if erreur else e.get("donnees")))
    # Même définition que `banc_llm` : tous les appels, erreurs comprises (une erreur lente compte).
    latences = [x["latence_ms"] for x in lignes if x["latence_ms"] is not None]
    jetons = sum((x["tokens_entree"] or 0) + (x["tokens_sortie"] or 0) for x in lignes)
    from app.config import settings

    return {
        "nom": nom, "fournisseur": "groq", "modele": modele, "jeu": banc.JEU, "rythme": rythme,
        "schema": "minimal", "exemples": "fixes", "variante": "B + garde-fou",
        "raisonnement": fournisseur.effort_raisonnement(), "marge_raisonnement": settings.GROQ_MARGE_RAISONNEMENT
        if fournisseur._raisonneur() else 0, "attente_429_max_s": fournisseur.attente_429_max_s,
        "commit": ev._git("rev-parse", "--short", "HEAD"),
        "modifications_non_commitees": bool(ev._git("status", "--porcelain")),
        "date": datetime.now().strftime("%Y-%m-%d %H:%M"), "note": note,
        "sorties_en_cache_au_depart": deja, "appels_reels": run.appels_reels, "duree_s": round(duree_s, 1),
        "pause_rythme_s": round(client.pause_totale_s, 1), "limites_fin": fournisseur.dernieres_limites,
        "hors_gratuit": fournisseur.hors_gratuit,
        "n": len(lignes), "replis": sum(x["repli"] for x in lignes),
        "replis_erreur": sum(bool(x["erreur"]) for x in lignes),
        "refus_limite": sum(x["refus_limite"] for x in lignes),
        "n429": sum(x["n429"] for x in lignes), "reprises_429": sum(x["reprises_429"] for x in lignes),
        "p50": banc.percentile(latences, 0.50), "p95": banc.percentile(latences, 0.95),
        "latence_moyenne": round(sum(latences) / len(latences)) if latences else None,
        "latence_max": max(latences) if latences else None, "jetons_total": jetons,
        "jetons_par_demande": round(jetons / max(1, sum(not x["erreur"] for x in lignes))),
        "f1_sans_delai": s["f1_macro"], "ic_sans_delai": ic["f1_macro"],
        "f1_api": s_api["f1_macro"], "ic_api": ic_api["f1_macro"],
        "f1_transport_sans_delai": ev.scores(ev.mesurer(paires), ev.CHAMPS_TRANSPORT)["f1_macro"],
        "champs_macro": s["champs_macro"], "f1_llm": banc.f1_champs_llm(bruts), "demandes": lignes,
    }


def _resume(p: dict[str, Any]) -> str:
    def s(ms):
        return "—" if ms is None else f"{ms / 1000:.1f} s"
    return (f"{p['nom']} · {p['modele']} · n={p['n']} · replis {p['replis']} (dont erreurs {p['replis_erreur']}, "
            f"refus de la limite {p['refus_limite']}) · 429 {p['n429']} (reprises {p['reprises_429']}) · "
            f"p50 {s(p['p50'])} · p95 {s(p['p95'])} · max {s(p['latence_max'])}\n"
            f"F1 macro hybride : API {banc._f(p['f1_api'])} {ev._ic(p['ic_api'])} · sans délai "
            f"{banc._f(p['f1_sans_delai'])} · F1 champs LLM {banc._f(p['f1_llm']['f1_macro'])} · "
            f"jetons {p['jetons_total']} ({p['jetons_par_demande']}/demande) · pause de rythme {p['pause_rythme_s']} s")


# --- Commandes --------------------------------------------------------------------------------------------

# Champs qui décrivent l'exécution réelle : gardés quand un passage est recalculé depuis le cache (0 appel).
CHAMPS_EXECUTION = ("appels_reels", "duree_s", "pause_rythme_s", "limites_fin", "hors_gratuit", "date", "commit",
                    "modifications_non_commitees", "sorties_en_cache_au_depart", "provenance_reconstituee")


def enregistrer(nom: str, resultat: dict[str, Any]) -> None:
    DOSSIER_PASSAGES.mkdir(parents=True, exist_ok=True)
    fichier = DOSSIER_PASSAGES / f"{nom}.json"
    if fichier.exists() and resultat["appels_reels"] == 0:
        ancien = json.loads(fichier.read_text(encoding="utf-8"))
        resultat.update({c: ancien[c] for c in CHAMPS_EXECUTION if c in ancien})
        resultat["recalcule"] = {"date": datetime.now().strftime("%Y-%m-%d %H:%M"),
                                 "commit": ev._git("rev-parse", "--short", "HEAD")}
    fichier.write_text(json.dumps(resultat, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\n" + _resume(resultat))


def commande_passage(args: argparse.Namespace) -> None:
    if args.modele not in MODELES_GROQ:
        raise SystemExit(f"--modele : un de {', '.join(MODELES_GROQ)}")
    nom = args.nom or _nom_par_defaut(args.modele)
    demandes = banc.demandes_validation(args.limite)
    resultat = mesurer_passage(args.modele, nom, demandes, rythme=True, note=args.note)
    resultat["phase"] = "banc" if not args.limite else "essai"
    enregistrer(nom, resultat)


def commande_rafale(args: argparse.Namespace) -> None:
    nom = args.nom or _nom_par_defaut(args.modele, "rafale")
    demandes = banc.demandes_validation(TAILLE_RAFALE)
    resultat = mesurer_passage(args.modele, nom, demandes, rythme=False, note=args.note)
    resultat["phase"] = "rafale"
    enregistrer(nom, resultat)


def lire_passages(phase: str | None = None) -> list[dict]:
    if not DOSSIER_PASSAGES.exists():
        return []
    passages = [json.loads(f.read_text(encoding="utf-8")) for f in sorted(DOSSIER_PASSAGES.glob("*.json"))]
    return [p for p in passages if phase is None or p.get("phase") == phase]


def lire_reference() -> dict[str, Any]:
    return json.loads(FICHIER_REFERENCE.read_text(encoding="utf-8"))


def decision() -> tuple[dict | None, list[str], bool, list[str]]:
    retenu, trace = choisir_groq(lire_passages("banc"))
    recommande, trace_reco = recommander(retenu, lire_reference())
    return retenu, trace, recommande, trace_reco


def commande_choisir(args: argparse.Namespace) -> None:
    _, trace, _, trace_reco = decision()
    print("\n".join(trace + trace_reco))


def commande_rapport(args: argparse.Namespace) -> None:
    passages, ref = lire_passages(), lire_reference()
    _, trace, _, trace_reco = decision()
    colonnes = ["nom", "phase", "modele", "raisonnement", "marge_raisonnement", "rythme", "n", "replis",
                "replis_erreur", "refus_limite", "n429", "reprises_429", "p50", "p95", "latence_moyenne",
                "latence_max", "f1_api", "f1_sans_delai", "f1_llm_macro", "f1_transport_sans_delai", "jetons_total",
                "jetons_par_demande", "pause_rythme_s", "duree_s", "appels_reels", "hors_gratuit", "date", "commit"]
    SORTIE_RAPPORT.parent.mkdir(parents=True, exist_ok=True)
    with SORTIE_RAPPORT.with_suffix(".csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(colonnes)
        for p in passages:
            w.writerow([p["f1_llm"]["f1_macro"] if c == "f1_llm_macro" else p.get(c) for c in colonnes])

    def s(ms):
        return "—" if ms is None else f"{ms / 1000:.1f} s"

    entete = ("| Passage | Modèle | Raisonnement | n | Replis | Refus (limite) | 429 (reprises) | p50 | p95 | "
              "F1 API [IC 95 %] | F1 sans délai | F1 champs LLM | Jetons / demande |\n"
              "|---|---|---|---|---|---|---|---|---|---|---|---|---|")

    def ligne(p):
        return (f"| `{p['nom']}` | {p['modele']} | {p['raisonnement'] or '—'} | {p['n']} | **{p['replis']}** "
                f"({p['replis'] / p['n']:.0%}) | {p['refus_limite']} | {p['n429']} ({p['reprises_429']}) | "
                f"{s(p['p50'])} | {s(p['p95'])} | **{banc._f(p['f1_api'])}** {ev._ic(p['ic_api'])} | "
                f"{banc._f(p['f1_sans_delai'])} | {banc._f(p['f1_llm']['f1_macro'])} | {p['jetons_par_demande']} |")

    md = ["# Banc Groq du module 1 — jeu de validation (29 demandes), niveau gratuit", "",
          "Généré par `scripts/banc_groq.py rapport` depuis `docs/ia/resultats/llm_groq_passages/*.json`. "
          "Jeu test jamais utilisé.", "",
          "## Définitions (identiques au banc LLM, fixées avant la mesure)", "",
          "- Configuration de la référence : variante B, garde-fou, schéma minimal, 5 exemples fixes, même prompt.",
          f"- Repli : appel en erreur (dont refus de la limite gratuite) ou de plus de {banc.DELAI_ROUTE_S:g} s.",
          "- F1 API : F1 macro hybride où les demandes en repli reçoivent la sortie des règles, comme la route.",
          "- p50 / p95 : latence de tous les appels, erreurs comprises, comme le banc LLM (attente d'une reprise "
          "après 429 comprise, pause de rythme exclue).",
          "- 429 : réponses « limite atteinte » de Groq ; reprises = nouvelle tentative après `retry-after` ≤ 3 s.", "",
          "## Référence (banc LLM du 02/12/2026, non relancée)", "",
          "| Passage | Modèle | n | Replis | p50 | p95 | F1 API [IC 95 %] | F1 champs LLM |",
          "|---|---|---|---|---|---|---|---|",
          f"| `{ref['nom']}` | {ref['modele']} | {ref['n']} | {ref['replis']} | {s(ref['p50'])} | "
          f"{s(ref['p95'])} | **{banc._f(ref['f1_api'])}** {ev._ic(ref['ic_api'])} | "
          f"{banc._f(ref['f1_llm']['f1_macro'])} |", ""]
    for phase, titre in (("banc", "Passages Groq (rythme sous la limite par minute)"),
                         ("rafale", f"Rafale ({TAILLE_RAFALE} demandes sans pause, hors critère)"),
                         ("essai", "Essais partiels (hors critère)")):
        liste = [p for p in passages if p.get("phase") == phase]
        if liste:
            md += [f"## {titre}", "", entete, *[ligne(p) for p in liste], ""]
    md += ["## Décision (critère fixé avant la mesure)", "", *[f"- {t}" for t in trace + trace_reco], ""]
    md += ["## Provenance", "", "| Passage | Commit (modifs) | Date | Appels réels | Durée | Pause de rythme | "
           "Limites lues à la fin | Hors gratuit |", "|---|---|---|---|---|---|---|---|"]
    for p in passages:
        lim = p.get("limites_fin") or {}
        md.append(f"| `{p['nom']}` | `{p['commit']}` ({'oui' if p['modifications_non_commitees'] else 'non'}) | "
                  f"{p['date']} | {p['appels_reels']} | {p['duree_s']} s | {p['pause_rythme_s']} s | "
                  f"{lim.get('requetes_jour')} req/jour, {lim.get('jetons_minute')} jetons/min | "
                  f"{'**oui**' if p['hors_gratuit'] else 'non'} |")
    SORTIE_RAPPORT.with_suffix(".md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"→ {SORTIE_RAPPORT.with_suffix('.md')}")
    print("\n".join(trace + trace_reco))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sous = parser.add_subparsers(dest="commande", required=True)
    p = sous.add_parser("passage", help="un modèle Groq sur les 29 demandes de validation")
    p.add_argument("--modele", required=True, choices=MODELES_GROQ)
    p.add_argument("--nom")
    p.add_argument("--limite", type=int, help="seulement les N premières demandes (essai, hors critère)")
    p.add_argument("--note")
    r = sous.add_parser("rafale", help=f"{TAILLE_RAFALE} demandes sans pause (comportement face à la limite)")
    r.add_argument("--modele", required=True, choices=MODELES_GROQ)
    r.add_argument("--nom")
    r.add_argument("--note")
    sous.add_parser("choisir", help="applique le critère aux passages enregistrés (aucun appel)")
    sous.add_parser("rapport", help="écrit docs/ia/resultats/llm_groq.{md,csv} (aucun appel)")
    args = parser.parse_args()
    {"passage": commande_passage, "rafale": commande_rafale, "choisir": commande_choisir,
     "rapport": commande_rapport}[args.commande](args)


if __name__ == "__main__":
    main()
