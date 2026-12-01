"""Évaluation du module 3 (étape 6) : recommandation des activités et classement du transport.

Activités — jeu `data/eval/reco_cas.jsonl` (profils DemandeVoyage + activités pertinentes annotées) :
- précision@5 (P@5 = pertinents dans le Top 5 / 5) et P@5 normalisée (/ min(5, nb pertinents)) ;
- référence étape 5 : les 5 premiers de la recherche hybride seule (même requête, mêmes filtres) ;
- ablation : sans chaque critère (poids à 0), sans MMR, pertinence seule ;
- couverture du catalogue (activités distinctes recommandées / activités indexées), diversité
  intra-liste (1 − similarité MMR moyenne entre paires du Top 5), latence de `recommander` ;
- IC à 95 % par bootstrap (1 000 tirages des profils, graine 2026) et écarts appariés avec le complet.
La recherche est faite UNE fois par profil ; l'ablation rejoue le classement pur (`moteur.classer`).
Météo : celle du profil (champ `meteo`, simulée) sinon aucune → résultats reproductibles. Notes : la
base review ne contient aucun avis (critère inactif) ; review n'est pas appelé.

Transport — jeu `data/eval/transport_classement_cas.jsonl` (20 cas, offres réelles de catalog FIGÉES par
`--capturer-transport`) : taux de Top 1 conforme. Le Top 1 acceptable est annoté par des règles
écrites ICI, indépendamment de `app/transport/classement.py` (voir `annoter_top1`).

Usage (depuis services/ai) :
    ..\\..\\.venv\\Scripts\\python scripts\\evaluer_reco.py                          # postgres-ai + index
    ..\\..\\.venv\\Scripts\\python scripts\\evaluer_reco.py --capturer-transport     # catalog démarré
Sorties : docs/ia/resultats/reco_eval.{md,csv}, reco_ablation.csv, transport_classement.{md,csv}
"""

import argparse
import asyncio
import csv
import json
import statistics
import sys
import time
from datetime import date, datetime
from itertools import combinations
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import text  # noqa: E402

from app.clients.catalog import ClientCatalog  # noqa: E402
from app.config import settings  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.dl import chemins  # noqa: E402
from app.nlu.schemas import DemandeVoyage  # noqa: E402
from app.recherche.encodeur import Encodeur  # noqa: E402
from app.recherche.moteur import MoteurRecherche  # noqa: E402
from app.recommandation.budget import calculer_budget  # noqa: E402
from app.recommandation.criteres import ResumeMeteo  # noqa: E402
from app.recommandation.diversite import similarite_activites  # noqa: E402
from app.recommandation.moteur import Contexte, Recommandeur, classer  # noqa: E402
from app.recommandation.parametres import CRITERES_ACTIVITES, FICHIER_DEFAUT, lire_parametres  # noqa: E402
from app.transport.cache import CacheTTL  # noqa: E402
from app.transport.classement import classer_offres  # noqa: E402
from app.transport.criteres import CriteresTransfert, CriteresVoiture, CriteresVol, RechercheTransport  # noqa: E402
from app.transport.service import ServiceTransport  # noqa: E402

DOSSIER = Path(__file__).resolve().parents[1] / "data" / "eval"
JEU_RECO = DOSSIER / "reco_cas.jsonl"
JEU_TRANSPORT = DOSSIER / "transport_classement_cas.jsonl"
SORTIE = chemins.RESULTATS
# Paramètres officiels de l'étape 6 (λ = 0,7), figés : reco_eval.* reste reproductible quand le service évolue.
PARAMETRES_ETAPE06 = FICHIER_DEFAUT.with_name("parametres_etape06.toml")
TIRAGES, GRAINE, K = 1000, 2026, 5


def lire_jsonl(chemin: Path) -> list[dict]:
    return [json.loads(ligne) for ligne in chemin.read_text(encoding="utf-8").splitlines() if ligne.strip()]


def ic_bootstrap(valeurs: list[float], rng: np.random.Generator) -> tuple[float, float]:
    tableau = np.array(valeurs)
    moyennes = [tableau[rng.integers(0, len(tableau), len(tableau))].mean() for _ in range(TIRAGES)]
    return float(np.percentile(moyennes, 2.5)), float(np.percentile(moyennes, 97.5))


# --- Activités ------------------------------------------------------------------------------------

def precision(ids: list[int], pertinents: set[int]) -> tuple[float, float]:
    touches = len(set(ids[:K]) & pertinents)
    return touches / K, touches / min(K, len(pertinents))


def diversite(activites: list[dict], p) -> float:
    paires = list(combinations(activites[:K], 2))
    if not paires:
        return 0.0
    return 1 - statistics.mean(similarite_activites(a, b, p.mmr) for a, b in paires)


def configurations(p) -> dict:
    configs = {"complet": (p, True)}
    for critere in CRITERES_ACTIVITES:
        if critere != "pertinence":
            configs[f"sans_{critere}"] = (p.sans(critere), True)
    configs["sans_mmr"] = (p, False)
    seule = p.model_copy(deep=True)
    seule.poids_activites = {c: (1.0 if c == "pertinence" else 0.0) for c in CRITERES_ACTIVITES}
    configs["pertinence_seule"] = (seule, False)
    return configs


async def evaluer_activites(rng: np.random.Generator) -> tuple[list[dict], list[dict], dict]:
    p = lire_parametres(PARAMETRES_ETAPE06)
    cas = lire_jsonl(JEU_RECO)
    encodeur = Encodeur()
    debut = time.perf_counter()
    encodeur.prechauffer()
    while not encodeur.est_pret:
        if encodeur.prechauffer() == "erreur":
            raise SystemExit("modèle e5 indisponible")
        time.sleep(1)
    print(f"Modèle : {encodeur.nom} (chargé en {time.perf_counter() - debut:.1f} s)")
    reco = Recommandeur(MoteurRecherche(encodeur), p)  # ni transport, ni review : voir docstring
    configs = configurations(p)
    lignes, latences, contextes = [], [], []
    recommandes: dict[str, set[int]] = {nom: set() for nom in configs}
    with SessionLocal() as db:
        nb_activites = db.execute(text("SELECT count(*) FROM documents_index WHERE source = 'activite'")).scalar()
        await reco.recommander(db, DemandeVoyage(**cas[0]["demande"]), avec_transport=False)  # chauffe
        for c in cas:
            demande = DemandeVoyage(**c["demande"])
            pertinents = set(c["activites_pertinentes"])
            t0 = time.perf_counter()
            await reco.recommander(db, demande, avec_transport=False, aujourd_hui=date(2026, 11, 30))
            latences.append((time.perf_counter() - t0) * 1000)
            _, _, res_a, res_h, _, _ = reco._collecter(db, demande, "fr", date(2026, 11, 30))
            m = c.get("meteo")
            meteo = ResumeMeteo(demande.destination, m["nb_jours"], m["jours_pluie"], m["temp_max"]) if m else None
            ctx = Contexte(demande, res_a["resultats"], res_h["resultats"], calculer_budget(demande, p.budget),
                           meteo, {})
            contextes.append((c, ctx))
            resultats = {nom: classer(ctx, pc, K, 0, avec_mmr=m)["activites"] for nom, (pc, m) in configs.items()}
            base = [{"source_id": r["source_id"], "latitude": r["latitude"], "longitude": r["longitude"],
                     "attributs": r["attributs"]} for r in res_a["resultats"][:K]]
            resultats["recherche_etape5"] = base
            for nom, acts in resultats.items():
                ids = [a["source_id"] for a in acts]
                p5, p5n = precision(ids, pertinents)
                recommandes.setdefault(nom, set()).update(ids)
                lignes.append({"cas": c["id"], "langue": c["langue"], "configuration": nom, "p_at_5": p5,
                               "p_at_5_norm": round(p5n, 4), "diversite": round(diversite(acts, p), 4),
                               "nb_candidats": len(res_a["resultats"]), "top5": " ".join(map(str, ids)),
                               "pertinents": " ".join(map(str, sorted(pertinents)))})
    resume = []
    noms = list(configs) + ["recherche_etape5"]
    complet = {li["cas"]: li["p_at_5"] for li in lignes if li["configuration"] == "complet"}
    for nom in noms:
        sous = [li for li in lignes if li["configuration"] == nom]
        p5 = [li["p_at_5"] for li in sous]
        ecarts = [li["p_at_5"] - complet[li["cas"]] for li in sous]
        bas, haut = ic_bootstrap(p5, rng)
        e_bas, e_haut = ic_bootstrap(ecarts, rng) if nom != "complet" else (0.0, 0.0)
        resume.append({"configuration": nom, "p_at_5": round(statistics.mean(p5), 4), "ic_bas": round(bas, 4),
                       "ic_haut": round(haut, 4),
                       "p_at_5_norm": round(statistics.mean(li["p_at_5_norm"] for li in sous), 4),
                       "ecart_vs_complet": round(statistics.mean(ecarts), 4), "ecart_ic_bas": round(e_bas, 4),
                       "ecart_ic_haut": round(e_haut, 4),
                       "diversite": round(statistics.mean(li["diversite"] for li in sous), 4),
                       "couverture": round(len(recommandes[nom]) / nb_activites, 4)})
    latences.sort()
    info = {"nb_cas": len(cas), "nb_activites": nb_activites, "modele": encodeur.nom,
            "latence_p50": round(statistics.median(latences)), "latence_p95": round(latences[int(0.95 * (len(latences) - 1))]),
            "latence_max": round(max(latences))}
    info["sensibilite_mmr"] = sensibilite_mmr(contextes, p)
    return lignes, resume, info


LAMBDAS_EXPLORATOIRES = (0.5, 0.7, 0.8, 0.85, 0.9, 0.95, 1.0)


def sensibilite_mmr(contextes: list, p) -> list[dict]:
    """EXPLORATOIRE, décidée APRÈS la mesure officielle (λ = 0,7 figé) : P@5 et diversité selon λ, sur
    les mêmes profils. Ne sert pas à choisir λ sur ce jeu sans le signaler (risque de sur-ajustement)."""
    sortie = []
    for lam in LAMBDAS_EXPLORATOIRES:
        pl = p.model_copy(deep=True)
        pl.mmr.lambda_ = lam
        p5, div = [], []
        for c, ctx in contextes:
            acts = classer(ctx, pl, K, 0)["activites"]
            p5.append(precision([a["source_id"] for a in acts], set(c["activites_pertinentes"]))[0])
            div.append(diversite(acts, p))
        sortie.append({"lambda": lam, "p_at_5": round(statistics.mean(p5), 4), "diversite": round(statistics.mean(div), 4)})
    return sortie


# --- Transport : capture des offres et annotation indépendante -------------------------------------

def _heure(iso: str | None) -> datetime | None:
    return datetime.fromisoformat(iso) if iso else None


def identifiant(offre: dict) -> str:
    """Identifiant stable d'une offre : `id` catalog, ou numéros des vols d'un itinéraire (« 812+905 »)."""
    if offre.get("segments"):
        return "+".join(str(s["id"]) for s in offre["segments"])
    return str(offre["id"])


def horaires_corrects(offre: dict, retour: bool) -> bool:
    """Règle d'annotation : départ à 6 h ou plus (9 h ou plus pour un retour), arrivée avant 22 h le même jour."""
    dep, arr = _heure(offre.get("depart_le")), _heure(offre.get("arrivee_le"))
    if dep is None or arr is None:
        return True
    return dep.hour >= (9 if retour else 6) and arr.hour < 22 and arr.date() == dep.date()


RANG_VEHICULE = {"van": 4, "berline": 3, "minibus": 2, "taxi": 1}


def annoter_top1(type_: str, cle: str, priorite: str, offres: list[dict], passagers: int,
                 enfants: bool) -> tuple[list[int], str]:
    """Ensemble des Top 1 acceptables et règle appliquée (écrite indépendamment du classeur)."""
    retour = cle == "vol_retour"
    prix_min = min(o["prix_total"] for o in offres)
    if priorite == "prix":
        return [o["ident"] for o in offres if o["prix_total"] == prix_min], "prix : l'offre (ou les offres) au prix minimal"
    if priorite == "confort":
        if type_ == "vol":
            escales = min(o["escales"] for o in offres)
            directs = [o for o in offres if o["escales"] == escales]
            bons = [o for o in directs if horaires_corrects(o, retour)] or directs
            duree = min(o["duree_totale_min"] for o in bons)
            return ([o["ident"] for o in bons if o["duree_totale_min"] <= duree + 20],
                    "confort vol : moins d'escales, puis horaires corrects, puis durée ≤ la plus courte + 20 min")
        if type_ == "voiture":
            ordre = (["van", "suv", "compacte", "economique"] if enfants or passagers >= 5
                     else ["suv", "compacte", "van", "economique"])
            cle_confort = lambda o: (o["transmission"] == "automatique", -ordre.index(o["categorie"]))  # noqa: E731
            meilleur = max(cle_confort(o) for o in offres)
            return ([o["ident"] for o in offres if cle_confort(o) == meilleur],
                    "confort voiture : boîte automatique, puis catégorie (van/SUV d'abord avec des enfants ou à 5+)")
        meilleur = max(RANG_VEHICULE.get(o["type_vehicule"], 0) for o in offres)
        return ([o["ident"] for o in offres if RANG_VEHICULE.get(o["type_vehicule"], 0) == meilleur],
                "confort transfert : véhicule van > berline > minibus > taxi")

    # Équilibré : offres non dominées (prix, durée, escales, horaires), à 1,5 fois le prix minimal au plus.
    def critere(o):
        duree = o.get("duree_totale_min", o.get("duree_min")) or 0
        penal = 0 if type_ != "vol" or horaires_corrects(o, retour) else 1
        confort = 0 if type_ != "voiture" else -(o["transmission"] == "automatique")
        return (o["prix_total"], duree, o.get("escales", 0), penal, confort)

    candidats = [o for o in offres if o["prix_total"] <= 1.5 * prix_min]
    front = [o for o in candidats
             if not any(all(x <= y for x, y in zip(critere(a), critere(o))) and critere(a) != critere(o)
                        for a in candidats)]
    return [o["ident"] for o in front], "équilibre : offres non dominées (prix, durée, escales, horaires), prix ≤ 1,5 × minimum"


def definitions_transport() -> list[dict]:
    """20 cas : vols (aller, retour, avec ou sans escale), voitures, transferts ; 3 priorités."""
    j = lambda jour: date(2026, 12, jour)  # noqa: E731
    h = lambda jour, heure: datetime(2026, 12, jour, heure)  # noqa: E731
    cas = []

    def vol(ident, cle, o, d, jour, pax, prio, escales=1):
        cas.append({"id": ident, "type": "vol", "cle": cle, "priorite": prio, "passagers": pax, "enfants": False,
                    "criteres": CriteresVol(origine=o, destination=d, date=j(jour), nb_passagers=pax,
                                            escales_max=escales).model_dump(mode="json")})

    vol("T-01", "vol_aller", "TUN", "DJE", 10, 2, "prix")
    vol("T-02", "vol_aller", "TUN", "DJE", 10, 2, "confort")
    vol("T-03", "vol_aller", "TUN", "DJE", 10, 2, "equilibre")
    vol("T-04", "vol_retour", "DJE", "TUN", 14, 2, "prix")
    vol("T-05", "vol_retour", "DJE", "TUN", 14, 2, "confort")
    vol("T-06", "vol_aller", "ORY", "DJE", 11, 2, "prix")       # 1 direct + 1 avec escale à Tunis
    vol("T-07", "vol_aller", "ORY", "DJE", 11, 2, "confort")
    vol("T-08", "vol_aller", "ORY", "DJE", 13, 3, "equilibre")
    vol("T-09", "vol_aller", "ORY", "TUN", 11, 2, "prix")       # 2 directs + 1 avec escale
    vol("T-10", "vol_aller", "ORY", "TUN", 11, 2, "confort")
    vol("T-11", "vol_aller", "CDG", "DJE", 15, 2, "equilibre")
    vol("T-12", "vol_aller", "TUN", "DJE", 17, 1, "confort")

    def voiture(ident, lieu, pax, enfants, prio):
        cas.append({"id": ident, "type": "voiture", "cle": "voiture", "priorite": prio, "passagers": pax,
                    "enfants": enfants, "criteres": CriteresVoiture(lieu_prise=lieu, prise_le=h(10, 10),
                                                                    retour_le=h(14, 10), nb_places=pax
                                                                    ).model_dump(mode="json")})

    voiture("T-13", "DJE", 2, False, "prix")
    voiture("T-14", "DJE", 2, False, "confort")
    voiture("T-15", "DJE", 4, True, "equilibre")
    voiture("T-16", "TUN", 2, False, "confort")
    voiture("T-17", "Tozeur", 4, True, "confort")

    def transfert(ident, depart, arrivee, pax, prio):
        cas.append({"id": ident, "type": "transfert", "cle": "transfert_arrivee", "priorite": prio,
                    "passagers": pax, "enfants": False,
                    "criteres": CriteresTransfert(depart=depart, arrivee=arrivee, date_heure=h(10, 12),
                                                  nb_passagers=pax, bagages=pax).model_dump(mode="json")})

    transfert("T-18", "DJE", "Djerba", 2, "prix")
    transfert("T-19", "DJE", "Djerba", 2, "confort")
    transfert("T-20", "TUN", "Tunis", 3, "equilibre")
    return cas


async def capturer_transport() -> None:
    service = ServiceTransport(ClientCatalog(settings.CATALOG_SERVICE_URL, settings.CATALOG_TIMEOUT_S), CacheTTL(0))
    sortie = []
    for c in definitions_transport():
        modele = {"vol": CriteresVol, "voiture": CriteresVoiture, "transfert": CriteresTransfert}[c["type"]]
        resultat = await service.executer_une(RechercheTransport(cle=c["cle"], type=c["type"],
                                                                 criteres=modele(**c["criteres"])), taille=10)
        offres = [{"ident": identifiant(o)} | {k: v for k, v in o.items() if k not in ("photos", "lien")}
                  for o in resultat.offres]
        if len(offres) < 2:
            print(f"{c['id']} : {len(offres)} offre(s), statut {resultat.statut} — cas à revoir")
        acceptables, regle = annoter_top1(c["type"], c["cle"], c["priorite"], offres, c["passagers"], c["enfants"]) \
            if offres else ([], "aucune offre")
        sortie.append(c | {"capture_le": date.today().isoformat(), "offres": offres,
                           "top1_acceptables": acceptables, "regle": regle})
        print(f"{c['id']} {c['type']:<9} {c['priorite']:<9} offres={len(offres):>2} acceptables={acceptables}")
    JEU_TRANSPORT.write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in sortie), encoding="utf-8")
    print(f"Écrit : {JEU_TRANSPORT}")


def evaluer_transport() -> tuple[list[dict], dict]:
    p = lire_parametres(PARAMETRES_ETAPE06).transport
    lignes = []
    for c in lire_jsonl(JEU_TRANSPORT):
        nb_adultes = max(c["passagers"] - (2 if c["enfants"] else 0), 1)
        demande = DemandeVoyage(nb_adultes=nb_adultes, nb_enfants=2 if c["enfants"] else 0,
                                besoins_transport={"vol": "oui" if c["type"] == "vol" or c["type"] == "voiture" else "indifferent"},
                                preferences_transport={"priorite": None if c["priorite"] == "equilibre" else c["priorite"]})
        options = classer_offres(c["type"], c["cle"], c["offres"], demande, p)
        top1 = options[0]["offre"]["ident"] if options else None
        lignes.append({"cas": c["id"], "type": c["type"], "priorite": c["priorite"], "nb_offres": len(c["offres"]),
                       "top1": top1, "top3": " ".join(o["offre"]["ident"] for o in options),
                       "acceptables": " ".join(map(str, c["top1_acceptables"])),
                       "conforme": top1 in c["top1_acceptables"], "regle": c["regle"]})
    conformes = sum(li["conforme"] for li in lignes)
    return lignes, {"nb_cas": len(lignes), "conformes": conformes}


# --- Sorties ----------------------------------------------------------------------------------------

def ecrire_csv(chemin: Path, lignes: list[dict]) -> None:
    with open(chemin, "w", newline="", encoding="utf-8") as f:
        ecrivain = csv.DictWriter(f, fieldnames=list(lignes[0]))
        ecrivain.writeheader()
        ecrivain.writerows(lignes)


def ecrire_md(resume: list[dict], info: dict, lignes: list[dict], t_lignes: list[dict], t_info: dict) -> None:
    complet = {li["cas"]: li for li in lignes if li["configuration"] == "complet"}
    md = ["# Module 3 — recommandation et classement du transport (étape 6)", "",
          f"> Généré le {datetime.now():%Y-%m-%d %H:%M} par `scripts/evaluer_reco.py`. Jeu : `data/eval/reco_cas.jsonl` "
          f"({info['nb_cas']} profils, activités pertinentes annotées par Claude, à relire), index `documents_index` "
          f"({info['nb_activites']} activités), modèle {info['modele']}. IC à 95 % : bootstrap, {TIRAGES} tirages, graine {GRAINE}.",
          "", "## Activités : précision@5 et ablation", "",
          "| Configuration | P@5 [IC 95 %] | P@5 normalisée | Écart vs complet [IC 95 %] | Diversité | Couverture |",
          "|---|---:|---:|---:|---:|---:|"]
    for r in resume:
        ecart = "—" if r["configuration"] == "complet" else \
            f"{r['ecart_vs_complet']:+.3f} [{r['ecart_ic_bas']:+.3f} ; {r['ecart_ic_haut']:+.3f}]"
        md.append(f"| {r['configuration']} | {r['p_at_5']:.3f} [{r['ic_bas']:.3f} ; {r['ic_haut']:.3f}] | "
                  f"{r['p_at_5_norm']:.3f} | {ecart} | {r['diversite']:.3f} | {r['couverture']:.3f} |")
    md += ["", "Lecture : un écart **négatif** quand on retire un critère signifie que ce critère aide.",
           "`recherche_etape5` = 5 premiers de la recherche hybride seule (référence).", "",
           f"Latence de `recommander` (sans transport ni review, modèle chargé) : p50 {info['latence_p50']} ms, "
           f"p95 {info['latence_p95']} ms, max {info['latence_max']} ms.", "",
           "## Sensibilité à λ du MMR — EXPLORATOIRE (après la mesure officielle, mêmes profils)", "",
           "λ = 0,7 était figé avant la mesure ; ce tableau ne doit pas servir à choisir λ sur ce même jeu "
           "sans le signaler.", "", "| λ | P@5 | Diversité |", "|---:|---:|---:|"]
    md += [f"| {s['lambda']} | {s['p_at_5']:.3f} | {s['diversite']:.3f} |" for s in info["sensibilite_mmr"]]
    md += ["", "## Activités : détail par profil (configuration complète)", "",
           "| Profil | Langue | P@5 | Top 5 | Pertinents |", "|---|---|---:|---|---|"]
    for cas, li in complet.items():
        md.append(f"| {cas} | {li['langue']} | {li['p_at_5']:.1f} | {li['top5']} | {li['pertinents']} |")
    md += ["", "## Transport : Top 1 conforme", "",
           f"**{t_info['conformes']} / {t_info['nb_cas']}** cas conformes "
           f"({100 * t_info['conformes'] / t_info['nb_cas']:.0f} %).", "",
           "| Cas | Type | Priorité | Offres | Top 1 | Acceptables | Conforme |", "|---|---|---|---:|---:|---|---|"]
    for li in t_lignes:
        md.append(f"| {li['cas']} | {li['type']} | {li['priorite']} | {li['nb_offres']} | {li['top1']} | "
                  f"{li['acceptables']} | {'oui' if li['conforme'] else '**non**'} |")
    (SORTIE / "reco_eval.md").write_text("\n".join(md) + "\n", encoding="utf-8")


# --- Choix du MMR (sous-tâche ia/etape-06-mmr) ----------------------------------------------------
# Critère FIXÉ AVANT LA MESURE (décision de l'utilisateur, 01/12/2026) : parmi {λ = 0,7 ; λ = 0,9 ; sans MMR},
# retenir la configuration de meilleure précision@5 sur le jeu de VALIDATION ; si plusieurs sont à 0,04 près
# (2 activités sur 50 places), la plus diversifiée ; à égalité encore, la configuration actuelle (λ = 0,7).
# Puis UN SEUL passage sur reco_cas.jsonl avec la configuration retenue (étiquette « final »).

JEU_VALIDATION = DOSSIER / "reco_validation.jsonl"
CONFIGS_MMR = {"lambda_0.7": 0.7, "lambda_0.9": 0.9, "sans_mmr": None}  # None : classement sans MMR
SEUIL_EGALITE = 0.04
CONFIG_ACTUELLE = "lambda_0.7"


def choisir_configuration(resume: list[dict], seuil: float = SEUIL_EGALITE,
                          defaut: str = CONFIG_ACTUELLE) -> tuple[str, str]:
    """(configuration retenue, explication) selon le critère fixé avant la mesure."""
    meilleure = max(r["p_at_5"] for r in resume)
    proches = [r for r in resume if meilleure - r["p_at_5"] <= seuil + 1e-9]
    div_max = max(r["diversite"] for r in proches)
    gagnants = [r["configuration"] for r in proches if div_max - r["diversite"] <= 1e-9]
    retenue = defaut if defaut in gagnants else gagnants[0]
    noms = ", ".join(r["configuration"] for r in proches)
    return retenue, (f"P@5 maximale {meilleure:.3f} ; à {seuil:.2f} près : {noms} ; "
                     f"la plus diversifiée : {', '.join(gagnants)} → {retenue}")


def parametres_config(p, nom: str):
    """(paramètres, avec_mmr) d'une configuration de CONFIGS_MMR."""
    lam = CONFIGS_MMR[nom]
    if lam is None:
        return p, False
    pc = p.model_copy(deep=True)
    pc.mmr.lambda_ = lam
    return pc, True


def charger_encodeur() -> Encodeur:
    encodeur = Encodeur()
    debut = time.perf_counter()
    encodeur.prechauffer()
    while not encodeur.est_pret:
        if encodeur.prechauffer() == "erreur":
            raise SystemExit("modèle e5 indisponible")
        time.sleep(1)
    print(f"Modèle : {encodeur.nom} (chargé en {time.perf_counter() - debut:.1f} s)")
    return encodeur


async def collecter_contextes(cas: list[dict], p, encodeur: Encodeur) -> tuple[list, int]:
    """Recherche une seule fois par profil : (profil, contexte, Top 5 de la recherche seule)."""
    reco = Recommandeur(MoteurRecherche(encodeur), p)
    contextes = []
    with SessionLocal() as db:
        nb_activites = db.execute(text("SELECT count(*) FROM documents_index WHERE source = 'activite'")).scalar()
        for c in cas:
            demande = DemandeVoyage(**c["demande"])
            _, _, res_a, res_h, _, _ = reco._collecter(db, demande, "fr", date(2026, 12, 1))
            m = c.get("meteo")
            meteo = ResumeMeteo(demande.destination, m["nb_jours"], m["jours_pluie"], m["temp_max"]) if m else None
            ctx = Contexte(demande, res_a["resultats"], res_h["resultats"], calculer_budget(demande, p.budget), meteo, {})
            base = [{"source_id": r["source_id"], "latitude": r["latitude"], "longitude": r["longitude"],
                     "attributs": r["attributs"]} for r in res_a["resultats"][:K]]
            contextes.append((c, ctx, base))
    return contextes, nb_activites


def mesurer(contextes: list, noms: list[str], p, nb_activites: int, rng: np.random.Generator,
            avec_recherche: bool = False) -> tuple[list[dict], list[dict]]:
    lignes = []
    for c, ctx, base in contextes:
        pertinents = set(c["activites_pertinentes"])
        resultats = {}
        for nom in noms:
            pc, avec_mmr = parametres_config(p, nom)
            resultats[nom] = classer(ctx, pc, K, 0, avec_mmr=avec_mmr)["activites"]
        if avec_recherche:
            resultats["recherche_etape5"] = base
        for nom, acts in resultats.items():
            ids = [a["source_id"] for a in acts]
            p5, p5n = precision(ids, pertinents)
            lignes.append({"cas": c["id"], "langue": c["langue"], "configuration": nom, "p_at_5": p5,
                           "p_at_5_norm": round(p5n, 4), "diversite": round(diversite(acts, p), 4),
                           "top5": " ".join(map(str, ids)), "pertinents": " ".join(map(str, sorted(pertinents)))})
    resume = []
    references = {li["cas"]: li["p_at_5"] for li in lignes if li["configuration"] == "recherche_etape5"}
    for nom in list(dict.fromkeys(li["configuration"] for li in lignes)):
        sous = [li for li in lignes if li["configuration"] == nom]
        p5 = [li["p_at_5"] for li in sous]
        bas, haut = ic_bootstrap(p5, rng)
        ligne = {"configuration": nom, "p_at_5": round(statistics.mean(p5), 4), "ic_bas": round(bas, 4),
                 "ic_haut": round(haut, 4), "p_at_5_norm": round(statistics.mean(li["p_at_5_norm"] for li in sous), 4),
                 "diversite": round(statistics.mean(li["diversite"] for li in sous), 4),
                 "couverture": round(len({i for li in sous for i in li["top5"].split()}) / nb_activites, 4)}
        if references and nom != "recherche_etape5":
            ecarts = [li["p_at_5"] - references[li["cas"]] for li in sous]
            e_bas, e_haut = ic_bootstrap(ecarts, rng)
            ligne |= {"ecart_vs_recherche": round(statistics.mean(ecarts), 4), "ecart_ic_bas": round(e_bas, 4),
                      "ecart_ic_haut": round(e_haut, 4)}
        resume.append(ligne)
    return lignes, resume


def tableau_md(resume: list[dict]) -> list[str]:
    md = ["| Configuration | P@5 [IC 95 %] | P@5 normalisée | Diversité | Couverture | Écart vs recherche seule [IC 95 %] |",
          "|---|---:|---:|---:|---:|---:|"]
    for r in resume:
        ecart = (f"{r['ecart_vs_recherche']:+.3f} [{r['ecart_ic_bas']:+.3f} ; {r['ecart_ic_haut']:+.3f}]"
                 if "ecart_vs_recherche" in r else "—")
        md.append(f"| {r['configuration']} | {r['p_at_5']:.3f} [{r['ic_bas']:.3f} ; {r['ic_haut']:.3f}] | "
                  f"{r['p_at_5_norm']:.3f} | {r['diversite']:.3f} | {r['couverture']:.3f} | {ecart} |")
    return md


def detail_md(lignes: list[dict], nom: str) -> list[str]:
    md = ["| Profil | Langue | P@5 | Top 5 | Pertinents |", "|---|---|---:|---|---|"]
    md += [f"| {li['cas']} | {li['langue']} | {li['p_at_5']:.1f} | {li['top5']} | {li['pertinents']} |"
           for li in lignes if li["configuration"] == nom]
    return md


def choisir_lambda() -> None:
    p = lire_parametres(PARAMETRES_ETAPE06)
    cas = lire_jsonl(JEU_VALIDATION)
    contextes, nb = asyncio.run(collecter_contextes(cas, p, charger_encodeur()))
    lignes, resume = mesurer(contextes, list(CONFIGS_MMR), p, nb, np.random.default_rng(GRAINE))
    retenue, explication = choisir_configuration(resume)
    for r in resume:
        r["retenue"] = r["configuration"] == retenue
    ecrire_csv(SORTIE / "reco_validation.csv", resume)
    ecrire_csv(SORTIE / "reco_validation_profils.csv", lignes)
    md = ["# Choix du MMR sur le jeu de validation (sous-tâche ia/etape-06-mmr)", "",
          f"> Généré le {datetime.now():%Y-%m-%d %H:%M} par `scripts/evaluer_reco.py --choisir-lambda`. "
          f"Jeu : `data/eval/reco_validation.jsonl` ({len(cas)} profils, annotés par Claude à l'aveugle, relus par ali). "
          f"IC à 95 % : bootstrap, {TIRAGES} tirages, graine {GRAINE}.", "",
          "Critère fixé avant la mesure : meilleure P@5 ; à 0,04 près, la plus diversifiée ; à égalité, λ = 0,7.", ""]
    md += tableau_md(resume) + ["", f"**Décision : {retenue}** — {explication}", ""]
    for nom in CONFIGS_MMR:
        md += [f"## Détail : {nom}", ""] + detail_md(lignes, nom) + [""]
    (SORTIE / "reco_validation.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    for r in resume:
        print(f"{r['configuration']:<11} P@5 {r['p_at_5']:.3f} [{r['ic_bas']:.3f} ; {r['ic_haut']:.3f}]  "
              f"div {r['diversite']:.3f}  couv {r['couverture']:.3f}")
    print(f"Décision : {retenue} — {explication}")
    print(f"Écrit : {SORTIE / 'reco_validation.md'}")


def passage_final(etiquette: str) -> None:
    """Un seul passage sur reco_cas.jsonl avec la configuration retenue sur la validation."""
    sortie_md = SORTIE / f"reco_{etiquette}.md"
    if sortie_md.exists():
        raise SystemExit(f"{sortie_md.name} existe déjà : le passage final est unique (rien n'est écrasé).")
    choix = [r for r in csv.DictReader(open(SORTIE / "reco_validation.csv", encoding="utf-8")) if r["retenue"] == "True"]
    if len(choix) != 1:
        raise SystemExit("aucune configuration retenue : lancer d'abord --choisir-lambda")
    retenue = choix[0]["configuration"]
    p = lire_parametres(PARAMETRES_ETAPE06)
    cas = lire_jsonl(JEU_RECO)
    contextes, nb = asyncio.run(collecter_contextes(cas, p, charger_encodeur()))
    lignes, resume = mesurer(contextes, [retenue], p, nb, np.random.default_rng(GRAINE), avec_recherche=True)
    ecrire_csv(SORTIE / f"reco_{etiquette}.csv", resume)
    ecrire_csv(SORTIE / f"reco_{etiquette}_profils.csv", lignes)
    md = [f"# Passage {etiquette} sur le jeu officiel (sous-tâche ia/etape-06-mmr)", "",
          f"> Généré le {datetime.now():%Y-%m-%d %H:%M} par `scripts/evaluer_reco.py --final`. Configuration retenue "
          f"sur la validation : **{retenue}**. Jeu : `data/eval/reco_cas.jsonl` ({len(cas)} profils). Passage unique ; "
          "les résultats officiels de l'étape 6 (`reco_eval.*`, λ = 0,7) ne sont pas modifiés.", ""]
    md += tableau_md(resume) + ["", f"## Détail : {retenue}", ""] + detail_md(lignes, retenue) + [""]
    sortie_md.write_text("\n".join(md) + "\n", encoding="utf-8")
    for r in resume:
        ecart = f"  écart vs recherche {r['ecart_vs_recherche']:+.3f} [{r['ecart_ic_bas']:+.3f} ; {r['ecart_ic_haut']:+.3f}]" \
            if "ecart_vs_recherche" in r else ""
        print(f"{r['configuration']:<17} P@5 {r['p_at_5']:.3f} [{r['ic_bas']:.3f} ; {r['ic_haut']:.3f}]  "
              f"div {r['diversite']:.3f}{ecart}")
    print(f"Écrit : {sortie_md}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--capturer-transport", action="store_true",
                        help="interroge catalog et fige les offres des 20 cas transport (catalog démarré)")
    parser.add_argument("--choisir-lambda", action="store_true",
                        help="compare λ = 0,7, λ = 0,9 et sans MMR sur reco_validation.jsonl et applique le critère")
    parser.add_argument("--final", action="store_true",
                        help="passage unique sur reco_cas.jsonl avec la configuration retenue (reco_final.*)")
    args = parser.parse_args()
    if args.capturer_transport:
        asyncio.run(capturer_transport())
        return
    if args.choisir_lambda:
        choisir_lambda()
        return
    if args.final:
        passage_final("final")
        return
    rng = np.random.default_rng(GRAINE)
    lignes, resume, info = asyncio.run(evaluer_activites(rng))
    t_lignes, t_info = evaluer_transport()
    SORTIE.mkdir(parents=True, exist_ok=True)
    ecrire_csv(SORTIE / "reco_eval.csv", lignes)
    ecrire_csv(SORTIE / "reco_ablation.csv", resume)
    ecrire_csv(SORTIE / "transport_classement.csv", t_lignes)
    ecrire_csv(SORTIE / "reco_sensibilite_mmr.csv", info["sensibilite_mmr"])
    ecrire_md(resume, info, lignes, t_lignes, t_info)
    for r in resume:
        print(f"{r['configuration']:<18} P@5 {r['p_at_5']:.3f} [{r['ic_bas']:.3f} ; {r['ic_haut']:.3f}]  "
              f"écart {r['ecart_vs_complet']:+.3f} [{r['ecart_ic_bas']:+.3f} ; {r['ecart_ic_haut']:+.3f}]  "
              f"div {r['diversite']:.3f}  couv {r['couverture']:.3f}")
    print("Sensibilité MMR (exploratoire) : " + ", ".join(f"λ={x['lambda']} P@5 {x['p_at_5']:.3f} div {x['diversite']:.3f}"
                                                          for x in info["sensibilite_mmr"]))
    print(f"Latence recommander : p50 {info['latence_p50']} ms, p95 {info['latence_p95']} ms")
    print(f"Transport : Top 1 conforme {t_info['conformes']} / {t_info['nb_cas']}")
    print(f"Écrit : {SORTIE / 'reco_eval.md'}")


if __name__ == "__main__":
    main()
