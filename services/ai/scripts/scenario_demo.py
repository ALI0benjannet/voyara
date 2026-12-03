"""Joue les 4 scénarios de l'agent par la route SSE et enregistre transcriptions et évaluation (étape 8, lot A4).

    cd services\\ai
    ..\\..\\.venv\\Scripts\\python scripts\\scenario_demo.py                    # données simulées, hors ligne
    ..\\..\\.venv\\Scripts\\python scripts\\scenario_demo.py --donnees reelles  # catalog et index réels
    ..\\..\\.venv\\Scripts\\python scripts\\scenario_demo.py --boucle simulee   # plan B : aucun LLM requis

Le service `ai` est démarré dans ce processus (`TestClient` avec lifespan) et chaque tour passe par
`POST /api/ai/agent/messages`, comme le site client.

- **Boucle** (`--boucle`) :
  - `auto` (défaut) : la boucle A1 d'Ons (`app.state.boucle`) si un LLM est disponible (Claude avec clé, ou
    Ollama joignable, selon `LLM_PROVIDER`), sinon la boucle simulée, avec un message ;
  - `reelle` : la boucle A1 obligatoirement ; s'arrête avant le premier tour, avec un message clair et le code
    de sortie 2, si aucun LLM n'est disponible ;
  - `simulee` : la **boucle simulée déterministe** `BoucleScenario`, même si `app.state.boucle` existe.
  La boucle A1 reçoit seulement le texte du voyageur ; avec la boucle simulée, la transcription le dit en tête.
  Avec `--donnees demo`, la NLU reste par règles (`app.state.llm = None`) : la boucle A1 reçoit alors le
  client LLM explicitement.
- **Données** : `demo` = sources simulées de `tests/` (Djerba, vols Tunis ↔ Djerba, voitures, transferts) et
  planificateur simulé daté du 10/12/2026 ; `reelles` = sources du service (étapes 5 et 6, catalog sur :8002,
  `documents_index` construit) et `app.state.planificateur`.
- **Base** : les conversations sont écrites dans la vraie base `voyara_ai` (postgres-ai doit tourner).

Sorties dans `docs/ia/resultats/` : `agent_scenarios_<date>_<boucle>_<donnees>.md` (transcription) et
`agent_scenarios_eval.csv` / `.md` (évaluation de la dernière exécution).
"""

import argparse
import asyncio
import csv
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

RACINE_AI = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RACINE_AI), str(RACINE_AI / "tests")]

from app.config import settings

RESULTATS = RACINE_AI.parents[1] / "docs" / "ia" / "resultats"
MODES_BOUCLE = ("auto", "reelle", "simulee")


class BoucleIndisponible(RuntimeError):
    """`--boucle reelle` demandée alors que la boucle A1 ne peut pas tourner."""


def etat_llm(llm: Any) -> tuple[bool, str]:
    """(disponible, description) de la couche LLM, avec les mêmes tests que `GET /api/ai/health`."""
    if llm is None:
        return False, "couche LLM absente (app.state.llm)"
    cle = bool(llm.claude.cle_presente)
    groq = getattr(llm, "groq", None)
    cle_groq = bool(groq is not None and groq.cle_presente)
    ollama = asyncio.run(llm.ollama.est_joignable()) if llm.mode in ("ollama", "auto") else None
    disponible = {"claude": cle, "ollama": bool(ollama), "groq": cle_groq}.get(
        llm.mode, cle or cle_groq or bool(ollama))
    description = f"LLM_PROVIDER={llm.mode}, clé Claude {'présente' if cle else 'absente'}"
    if groq is not None:
        description += f", clé Groq {'présente' if cle_groq else 'absente'} ({groq.modele})"
    if ollama is not None:
        description += f", Ollama {llm.ollama.modele} {'joignable' if ollama else 'injoignable'}"
    return disponible, description


def choisir_boucle(mode: str, boucle_app: Any, llm: Any, llm_disponible: bool, description: str) -> Any:
    """Boucle A1 à utiliser, ou None pour la boucle simulée. Lève `BoucleIndisponible` en mode `reelle`."""
    if mode not in MODES_BOUCLE:
        raise ValueError(f"mode de boucle inconnu : {mode!r}")
    if mode == "simulee":
        return None
    if boucle_app is None or not llm_disponible:
        if mode == "auto":
            return None
        if boucle_app is None:
            raise BoucleIndisponible("--boucle reelle impossible : app.state.boucle est absente "
                                     "(boucle A1 non branchée dans app/main.py). Relancez avec --boucle simulee.")
        raise BoucleIndisponible(
            f"--boucle reelle impossible : aucun LLM disponible ({description}). Démarrez Ollama "
            "(docker compose --profile ollama up -d ollama, puis docker compose exec ollama ollama pull "
            "qwen2.5:3b) ou renseignez ANTHROPIC_API_KEY dans services/ai/.env ; sinon relancez avec "
            "--boucle simulee.")
    from app.agent.boucle import BoucleLLM

    # La BoucleLLM du service lit `app.state.llm`, que les données `demo` retirent (NLU par règles) :
    # on lui donne le client explicitement.
    if isinstance(boucle_app, BoucleLLM) and boucle_app.client_llm is None:
        return BoucleLLM(client_llm=llm, config=boucle_app.config)
    return boucle_app


def _preparer(donnees: str) -> None:
    settings.NLU_PRECHAUFFAGE = False  # aucun préchauffage Ollama imposé par la démo
    if donnees == "demo":
        settings.RECHERCHE_PRECHAUFFAGE = False  # e5 inutile avec les sources simulées
    # Les 9 tours s'enchaînent en quelques secondes : la limite de 6 messages par minute ne s'applique pas ici.
    settings.AGENT_LIMITE_MESSAGES = "1000/minute"


def _sources_demo(app, garder_llm: bool = False) -> None:
    from agent_donnees import planificateur
    from itineraire_donnees import (
        SEJOURS_DJERBA,
        SourceHebergementSimulee,
        SourceParDemande,
    )

    app.state.planificateur = planificateur()
    app.state.source_candidats = SourceParDemande()
    app.state.source_hebergement = SourceHebergementSimulee(SEJOURS_DJERBA[:3])
    if not garder_llm:
        # Boucle simulée : NLU par règles, démo déterministe. Avec la boucle A1 réelle, on garde le LLM
        # (sinon la boucle n'a plus de modèle : bogue relevé par Ali le 03/12/2026).
        app.state.llm = None


def _md_transcription(resultats, boucle: str, donnees: str, planificateur: str, debut: datetime) -> str:
    from scripts.scenarios_agent import BOUCLE_SIMULEE

    simulee = boucle.startswith("BoucleScenario")
    lignes = [f"# Transcriptions des 4 scénarios de l'agent ({debut:%d/%m/%Y %H:%M})", "",
              f"- **Boucle** : {BOUCLE_SIMULEE if simulee else boucle + ' (boucle A1 réelle)'}",
              f"- **Données** : {donnees} · **planificateur** : {planificateur}",
              ("- Générées par `services/ai/scripts/scenario_demo.py` ; chaque tour passe par "
              "`POST /api/ai/agent/messages` (SSE)."), ""]
    if simulee:
        lignes += [("> **Boucle simulée.** Les réponses de l'agent sont écrites par un script fixe qui appelle les "
                   "vrais outils et ne reprend que leurs résultats. Elles ne mesurent pas un LLM : elles prouvent "
                   "que la chaîne outils → mémoire → SSE fonctionne. La boucle A1 d'Ons la remplacera dès que "
                   "`app.state.boucle` existera."), ""]
    for r in resultats:
        vraiment, motifs = r.vraiment
        lignes += [f"## {r.scenario.titre}", "", (f"Conversation `{r.conversation_id}` · "
                   f"{'réussi' if r.reussi else '**échec**'} · vraiment réussi : "
                   f"{'oui' if vraiment else 'non (' + '; '.join(motifs) + ')'}"), ""]
        for i, t in enumerate(r.tours, 1):
            c = t.controles
            lignes += [f"### Tour {i} ({t.duree_s:.2f} s)", "", f"**Voyageur** : {t.texte_voyageur}", ""]
            for a in t.appels:
                lignes.append(f"- outil `{a['nom']}` → {a['statut']} ({a['duree_ms']} ms)"
                              + (f" — {a['message']}" if a["message"] else ""))
            for v in t.versions:
                lignes.append(f"- événement `itineraire_mis_a_jour` : version {v['version']} "
                              f"({v['origine']}), total {v['itineraire']['budget']['total']:.2f} DT")
            erreur = next((d for n, d in t.evenements if n == "erreur"), None)
            lignes += ["", f"**Agent** : {t.texte_agent or '(aucune réponse)'}", ""]
            if erreur:
                lignes += [f"**Erreur** : `{erreur['code']}` — {erreur['message']}", ""]
            lignes += [(f"Contrôles : fin {'oui' if c['fin'] else 'non'} · itérations {c['iterations']} · "
                       f"réservation : {'aucune' if c['aucune_reservation'] else '**oui**'} · valeurs inventées : "
                       f"{', '.join(c['valeurs_inventees']) or 'aucune'}"
                       + (f" · **manque** : {', '.join(c['attendus_manquants'])}"
                          if c.get("attendus_manquants") else "")), ""]
    return "\n".join(lignes)


def _evaluation(resultats) -> list[dict]:
    lignes = []
    for r in resultats:
        tours = r.tours
        vraiment, motifs = r.vraiment
        lignes.append({
            "scenario": r.scenario.cle,
            "reussi": "oui" if r.reussi else "non",
            "vraiment_reussi": "oui" if vraiment else "non",
            "motifs": "; ".join(motifs),
            "tours": len(tours),
            "outils_appeles": sum(t.controles["nb_outils"] for t in tours),
            "outils_par_tour": "/".join(str(t.controles["nb_outils"]) for t in tours),
            "versions_creees": sum(len(t.versions) for t in tours),
            "iterations_max": max((t.controles["iterations"] or 0) for t in tours),
            "temps_s": round(sum(t.duree_s for t in tours), 2),
            "aucune_reservation": "oui" if all(t.controles["aucune_reservation"] for t in tours) else "non",
            "valeurs_inventees": sum(len(t.controles["valeurs_inventees"]) for t in tours),
            "reponses_sans_invention": f"{sum(not t.controles['valeurs_inventees'] for t in tours)}/{len(tours)}",
            "boucle": r.boucle,
        })
    return lignes


def _md_evaluation(lignes: list[dict], boucle: str, donnees: str, debut: datetime, fichier: str) -> str:
    entetes = ["Scénario", "Réussi", "Vraiment réussi", "Tours", "Outils appelés (par tour)", "Versions créées", "Itérations max",
               "Temps (s)", "Aucune réservation", "Réponses sans valeur inventée"]
    sortie = [f"# Évaluation des scénarios de l'agent ({debut:%d/%m/%Y %H:%M})", "",
              f"Boucle : **{boucle}** · données : **{donnees}** · transcription : [{fichier}]({fichier})", "",
              "| " + " | ".join(entetes) + " |", "|" + "---|" * len(entetes)]
    for e in lignes:
        vraiment = e["vraiment_reussi"] + (f" ({e['motifs']})" if e["motifs"] else "")
        sortie.append(f"| {e['scenario']} | {e['reussi']} | {vraiment} | {e['tours']} | {e['outils_appeles']} "
                      f"({e['outils_par_tour']}) | {e['versions_creees']} | {e['iterations_max']} | {e['temps_s']} | "
                      f"{e['aucune_reservation']} | {e['reponses_sans_invention']} |")
    sortie += ["", f"**Vraiment réussis : {sum(e['vraiment_reussi'] == 'oui' for e in lignes)}/{len(lignes)}** "
               "(outil clé de chaque tour appelé, version d'itinéraire créée quand il la modifie ; "
               "`OUTILS_CLES` de `scripts/scenarios_agent.py`)."]
    return "\n".join(sortie) + "\n"


def analyser_arguments(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--donnees", choices=["demo", "reelles"], default="demo")
    parser.add_argument("--boucle", choices=MODES_BOUCLE, default="auto",
                        help="auto : boucle A1 si un LLM est disponible, sinon simulée ; reelle : A1 ou arrêt ; "
                             "simulee : BoucleScenario (plan B, aucun LLM)")
    parser.add_argument("--sortie", type=Path, default=RESULTATS)
    return parser.parse_args(argv)


def main() -> int:
    args = analyser_arguments()
    _preparer(args.donnees)

    from fastapi.testclient import TestClient
    from voyara_common.limiter import limiter

    from app.main import app
    from scripts.scenarios_agent import SCENARIOS, jouer, journal_outils

    debut = datetime.now()
    with TestClient(app) as client:  # lifespan : base, LLM, sources réelles et éventuelle boucle A1
        llm = getattr(app.state, "llm", None)
        disponible, description = etat_llm(llm) if args.boucle != "simulee" else (False, "non testé")
        try:
            boucle_reelle = choisir_boucle(args.boucle, getattr(app.state, "boucle", None), llm, disponible,
                                           description)
        except BoucleIndisponible as exc:
            print(f"ERREUR : {exc}", file=sys.stderr)
            return 2
        if args.boucle == "auto" and boucle_reelle is None:
            print(f"Aucun LLM disponible ({description}) : boucle simulée.")
        if args.donnees == "demo":
            _sources_demo(app, garder_llm=boucle_reelle is not None)
        planificateur = type(app.state.planificateur).__name__
        print(f"Boucle : {type(boucle_reelle).__name__ + ' (A1)' if boucle_reelle else 'BoucleScenario (SIMULÉE)'}"
              f" · données : {args.donnees} · planificateur : {planificateur}")
        with journal_outils() as journal:
            resultats = []
            for scenario in SCENARIOS:
                r = jouer(client, app, scenario, journal, boucle_reelle, avant_tour=limiter.reset)
                resultats.append(r)
                print(f"  {scenario.cle:10} {'réussi' if r.reussi else 'ÉCHEC'} "
                      f"(vraiment : {'oui' if r.vraiment[0] else 'non'}) · "
                      + " · ".join(f"{t.duree_s:.2f} s / {t.controles['nb_outils']} outil(s)" for t in r.tours))
        if not boucle_reelle:
            app.state.boucle = None

    boucle = "boucle A1 (" + type(boucle_reelle).__name__ + ")" if boucle_reelle else "BoucleScenario (simulée)"
    args.sortie.mkdir(parents=True, exist_ok=True)
    suffixe = "a1" if boucle_reelle else "simulee"
    fichier = f"agent_scenarios_{debut:%Y%m%d-%H%M}_{suffixe}_{args.donnees}.md"
    (args.sortie / fichier).write_text(_md_transcription(resultats, boucle, args.donnees, planificateur, debut),
                                       encoding="utf-8")
    lignes = _evaluation(resultats)
    with open(args.sortie / "agent_scenarios_eval.csv", "w", encoding="utf-8", newline="") as f:
        ecrivain = csv.DictWriter(f, fieldnames=list(lignes[0]))
        ecrivain.writeheader()
        ecrivain.writerows(lignes)
    (args.sortie / "agent_scenarios_eval.md").write_text(
        _md_evaluation(lignes, boucle, args.donnees, debut, fichier), encoding="utf-8")
    print(f"Transcription : {args.sortie / fichier}")
    print(f"Évaluation    : {args.sortie / 'agent_scenarios_eval.md'}")
    return 0 if all(r.reussi for r in resultats) else 1


if __name__ == "__main__":
    sys.exit(main())
