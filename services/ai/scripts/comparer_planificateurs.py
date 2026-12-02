"""Comparaison chiffrée des planificateurs (étape 7, lot O2) : CP-SAT, glouton, simulation.

Banc d'essai reproductible, hors ligne :
- candidats : les 36 activités de Djerba du seed de démonstration de catalog (prix, durées, coordonnées
  réels), thèmes et niveau de marche par les règles de l'étape 2, score par les fonctions de l'étape 6
  (`criteres`, `agreger`) selon les préférences de chaque demande ;
- transport : les vols, voitures et transferts de démonstration des tests de l'agent (classés par
  `classer_offres`, étape 6) ;
- 60 demandes tirées avec une graine fixe (2026) : durée 2 à 6 jours, budget 150 à 3 000 DT, 1 à 6
  voyageurs, préférences, niveau de marche, avec ou sans vol, voiture oui / non / indifférent.

Mesures par planificateur : objectif (même formule pour tous), score total, nombre d'activités, budget
respecté, budget utilisé, km parcourus, temps de calcul. Sortie : docs/ia/resultats/itineraire_comparaison.csv
et .md.

Usage (depuis services/ai) :
    ..\\..\\.venv\\Scripts\\python scripts\\comparer_planificateurs.py
"""

import asyncio
import csv
import random
import statistics
import sys
import time
from pathlib import Path

RACINE_AI = Path(__file__).resolve().parents[1]
DEPOT = RACINE_AI.parents[1]
sys.path[:0] = [str(RACINE_AI), str(RACINE_AI / "tests")]
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from agent_donnees import DATE_DEBUT, PARAMETRES, options_transport

from app.agent.planification import ContextePlanification
from app.agent.simulation import PlanificateurSimule, distance_km
from app.itineraire.budget import plafond_budget
from app.itineraire.solveur import (
    Parametres,
    PlanificateurCPSAT,
    PlanificateurGlouton,
    km10,
)
from app.nlu.schemas import BesoinsTransport, Contraintes, DemandeVoyage
from app.recommandation import criteres as cr
from app.recommandation.raisons import generer_raisons

SORTIE = DEPOT / "docs" / "ia" / "resultats"
THEMES = ["plage", "culture", "histoire", "nature", "detente", "nautique", "shopping", "aventure", "gastronomie"]
CENTRE_DJERBA = {"latitude": 33.8076, "longitude": 10.8451}


_LECTURE_SEED = r"""
import json, sys
from datetime import time as heure
sys.path[:0] = ["scripts", "."]
import pre_etiqueter as pe
import seed_catalogue_demo as demo
sortie = []
for i, a in enumerate(demo.ACTIVITES, 1):
    if a["ville"] != "Djerba":
        continue
    t = pe.proposer_regles(pe.ActiviteSource(id=i, titre=a["fr"][0], description=a["fr"][1], categorie=a["categorie"],
                           duree=a["duree"], heures=[heure.fromisoformat(h) for h in a["heures"]])).tags
    sortie.append([1000 + i, a["fr"][0], float(a["prix"]), t.niveau_marche, a["latitude"], a["longitude"],
                   list(t.themes), int(a["duree"]), t.moment_ideal])
sys.stdout.write(json.dumps(sortie, ensure_ascii=True))
"""


def activites_djerba() -> list[tuple]:
    """(source_id, titre, prix, niveau_marche, lat, lon, thèmes, durée, moment) depuis le seed de catalog.

    Lu dans un processus séparé lancé depuis services/catalog : catalog et ai ont chacun un paquet `app`."""
    import json
    import subprocess

    sortie = subprocess.run([sys.executable, "-c", _LECTURE_SEED], cwd=DEPOT / "services" / "catalog",
                            capture_output=True, text=True, check=True).stdout
    return [tuple(a) for a in json.loads(sortie)]


def candidats(demande: DemandeVoyage, activites: list[tuple]) -> list[dict]:
    poids = PARAMETRES.poids_activites
    poids = poids.model_dump() if hasattr(poids, "model_dump") else dict(poids)
    sortie = []
    for sid, titre, prix, niveau, lat, lon, themes, duree, moment in activites:
        d = distance_km(CENTRE_DJERBA, {"latitude": lat, "longitude": lon})
        comp = {"themes": cr.themes(themes, list(demande.preferences)),
                "marche": cr.marche(niveau, demande, PARAMETRES.criteres.marche_penalite)[0],
                "prix": cr.prix(prix, 40.0),
                "distance": cr.distance(d, PARAMETRES.criteres.distance_echelle_km, "Djerba")}
        score, detail = cr.agreger(comp, poids)
        sortie.append({"source": "activite", "source_id": sid, "titre": titre, "ville": "Djerba", "prix": prix,
                       "latitude": lat, "longitude": lon, "score": score, "composantes": detail,
                       "raisons": generer_raisons(detail, "activite", PARAMETRES.criteres.mise_en_garde_seuil),
                       "attributs": {"niveau_marche": niveau, "themes": themes, "duree_min": duree,
                                     "moment_ideal": moment}})
    return sorted(sortie, key=lambda c: -c["score"])


def demandes(n: int, graine: int = 2026) -> list[DemandeVoyage]:
    r = random.Random(graine)
    sortie = []
    for _ in range(n):
        adultes, enfants = r.randint(1, 4), r.randint(0, 2)
        avec_vol = r.random() < 0.5
        champs = {"destination": "Djerba", "date_debut": DATE_DEBUT,
                  "duree_jours": r.randint(2, 6) if avec_vol else r.randint(1, 6),
                  "budget_montant": float(r.randrange(150, 3001, 50)), "budget_devise": "TND",
                  "nb_adultes": adultes, "nb_enfants": enfants, "nb_voyageurs": adultes + enfants,
                  "preferences": r.sample(THEMES, r.randint(1, 3)),
                  "contraintes": Contraintes(niveau_marche_max=r.choice([None, None, 2, 1]))}
        if avec_vol:
            champs |= {"ville_depart": "Tunis", "budget_inclut_transport": r.random() < 0.5,
                       "besoins_transport": BesoinsTransport(vol="oui", voiture=r.choice(["oui", "non", "indifferent"]),
                                                             transfert="indifferent")}
        sortie.append(DemandeVoyage(**champs))
    return sortie


def mesurer(planificateur, demande, contexte, base) -> dict:
    debut = time.perf_counter()
    it = asyncio.run(planificateur.planifier(demande, contexte))
    temps = (time.perf_counter() - debut) * 1000
    places = [e for j in it.jours for c in j.creneaux for e in c.etapes if e.type == "activite"]
    par_id = {c["source_id"]: c for c in contexte.candidats_activites}
    km = sum(km10(base, par_id[e.source_id]) for e in places) / 10
    charge = [sum(1 for c in j.creneaux for e in c.etapes if e.type == "activite") for j in it.jours]
    p = Parametres()
    score = sum(par_id[e.source_id]["score"] for e in places)
    plafond, _ = plafond_budget(demande)
    soumis = it.budget.montant_soumis_au_budget
    return {"objectif": round(score - p.alpha_km * km - p.beta_equilibre * (max(charge) - min(charge) if charge else 0)
                              - p.gamma_transport_dt * it.budget.transport, 4),
            "score": round(score, 4), "activites": len(places), "km": round(km, 1),
            "budget_respecte": plafond is None or soumis <= plafond + 0.01,
            "part_budget": round(soumis / plafond, 3) if plafond else None, "temps_ms": round(temps, 1),
            "repli": bool(getattr(planificateur, "derniere_resolution", {}).get("repli")),
            "statut": getattr(planificateur, "derniere_resolution", {}).get("statut", "")}


def main() -> None:
    activites = activites_djerba()
    lignes = []
    planificateurs = {"cp-sat": PlanificateurCPSAT, "glouton": PlanificateurGlouton, "simulation": PlanificateurSimule}
    for k, demande in enumerate(demandes(60), 1):
        contexte = ContextePlanification(candidats_activites=candidats(demande, activites),
                                         options_transport=options_transport(demande) if demande.besoins_transport.vol == "oui" else {})
        # Même point de départ que le solveur : centre des activités placables (après niveau de marche).
        base = PlanificateurCPSAT()._preparer(demande, contexte)[1]
        for nom, classe in planificateurs.items():
            lignes.append({"demande": k, "planificateur": nom, "jours": demande.duree_jours,
                           "budget_dt": demande.budget_montant, "voyageurs": demande.nb_voyageurs,
                           "avec_vol": demande.besoins_transport.vol == "oui",
                           **mesurer(classe(date_reference=DATE_DEBUT), demande, contexte, base)})
        print(f"demande {k:2} : " + " · ".join(f"{l['planificateur']} {l['objectif']:+.3f} ({l['temps_ms']:.0f} ms)"
                                                for l in lignes[-3:]))

    SORTIE.mkdir(parents=True, exist_ok=True)
    with (SORTIE / "itineraire_comparaison.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(lignes[0]))
        w.writeheader()
        w.writerows(lignes)

    par_demande = {}
    for l in lignes:
        par_demande.setdefault(l["demande"], {})[l["planificateur"]] = l
    # Budget impossible : même sans activité, transport + hébergement + repas dépassent le plafond
    # (prouvé par le CP-SAT). Aucune méthode ne peut alors respecter le budget.
    impossibles = {k for k, d in par_demande.items() if d["cp-sat"]["statut"] == "budget_insuffisant"}
    possibles = [k for k in par_demande if k not in impossibles]

    def tableau(cles: list[int]) -> list[str]:
        sortie = [("| Planificateur | Objectif moyen | Score moyen | Activités moy. | Budget respecté | Part du budget (méd.) "
                  "| km moy. | Temps médian | Temps max | Objectif ≥ CP-SAT |"),
                  "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
        for nom in planificateurs:
            ls = [par_demande[k][nom] for k in cles]
            egal = sum(1 for k in cles if par_demande[k][nom]["objectif"] >= par_demande[k]["cp-sat"]["objectif"] - 1e-6)
            parts = [l["part_budget"] for l in ls if l["part_budget"] is not None]
            sortie.append(
                f"| {nom} | {statistics.mean(l['objectif'] for l in ls):.3f} | {statistics.mean(l['score'] for l in ls):.3f} "
                f"| {statistics.mean(l['activites'] for l in ls):.2f} | {sum(l['budget_respecte'] for l in ls)}/{len(ls)} "
                f"| {statistics.median(parts):.2f} | {statistics.mean(l['km'] for l in ls):.1f} "
                f"| {statistics.median(l['temps_ms'] for l in ls):.0f} ms | {max(l['temps_ms'] for l in ls):.0f} ms "
                f"| {egal}/{len(ls)} |")
        return sortie

    ecarts = [par_demande[k]["cp-sat"]["objectif"] - par_demande[k]["glouton"]["objectif"] for k in possibles]
    sim_ok = [k for k in possibles if par_demande[k]["simulation"]["budget_respecte"]]
    ecarts_sim = [par_demande[k]["cp-sat"]["objectif"] - par_demande[k]["simulation"]["objectif"] for k in sim_ok]
    replis = sum(1 for l in lignes if l["planificateur"] == "cp-sat" and l["repli"])
    texte = ("# Comparaison des planificateurs (étape 7, lot O2)\n\n"
             "60 demandes (graine 2026), 36 activités de Djerba du seed de catalog (scores par l'étape 6), transport "
             "de démonstration. Objectif = Σ score − 0,01 × km − 0,2 × déséquilibre entre les jours − 0,001 × coût "
             "du transport (DT), calculé de la même façon pour les trois planificateurs. La simulation (lot A2) ne "
             "tient pas compte du budget : construction.py retire ensuite des activités ; ici, elle est mesurée seule.\n\n"
             f"## Demandes au budget possible ({len(possibles)}/60)\n\n" + "\n".join(tableau(possibles)) + "\n\n"
             f"## Budget impossible même sans activité ({len(impossibles)}/60)\n\n"
             "Transport, hébergement et repas (forfait de 25 DT par personne et par repas) dépassent déjà le plafond. "
             "CP-SAT et glouton ne gardent que les activités gratuites ; construction.py signale le dépassement.\n\n"
             + ("\n".join(tableau(sorted(impossibles))) if impossibles else "(aucune)") + "\n\n"
             "## À retenir\n\n"
             f"- CP-SAT ≥ glouton sur {sum(1 for e in ecarts if e > -1e-6)}/{len(possibles)} demandes possibles, "
             f"strictement meilleur sur {sum(1 for e in ecarts if e > 1e-6)} ; écart moyen {statistics.mean(ecarts):+.4f}, "
             f"max {max(ecarts):+.4f}.\n"
             f"- Sur les {len(sim_ok)} demandes possibles où la simulation respecte aussi le budget : écart CP-SAT − "
             f"simulation moyen {statistics.mean(ecarts_sim):+.4f} ; CP-SAT ≥ simulation sur "
             f"{sum(1 for e in ecarts_sim if e > -1e-6)}/{len(sim_ok)}.\n"
             f"- La simulation dépasse le budget sur {sum(1 for k in possibles if not par_demande[k]['simulation']['budget_respecte'])}"
             f"/{len(possibles)} demandes possibles ; CP-SAT et glouton jamais.\n"
             f"- Replis du CP-SAT sur le glouton (aucune solution à temps) : {replis}/60.\n")
    (SORTIE / "itineraire_comparaison.md").write_text(texte, encoding="utf-8")
    print("\n" + texte)


if __name__ == "__main__":
    main()
