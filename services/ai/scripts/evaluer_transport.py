"""Évaluation de la recherche transport du module 2 (étape 5) : exactitude des offres renvoyées.

Jeu : data/eval/transport_requetes.jsonl (dates relatives « J+n », résolues à l'exécution, pour que le
jeu reste valable). Chaque requête passe par le même code que `POST /api/ai/transport/rechercher`
(dérivation depuis une DemandeVoyage, cache, délais, post-contrôle) contre le vrai catalog.

Trois mesures :
1. **Exactitude** (critère de « fini » : 100 %) : chaque offre renvoyée est vérifiée contre les critères
   par un contrôle écrit ici, indépendamment du service (aéroports résolus via le référentiel de catalog,
   chaîne des segments, fenêtre de dates, places, classe, escales, capacité, bagages, lieux, prix).
2. **Dérivation** : critères déduits de la DemandeVoyage (villes → aéroports, dates, passagers) et
   champs manquants conformes à l'attendu.
3. **Comportement** : offres présentes quand attendu (« oui »), liste vide sinon (« non »), lieu inconnu.

Prérequis : catalog (:8002) démarré, seeds récents (vols sur 28 jours), postgres-ai (POI aéroports).
Usage (depuis services/ai) :
    ..\\..\\.venv\\Scripts\\python scripts\\evaluer_transport.py
Sortie : docs/ia/resultats/transport_eval.md et transport_eval.csv
"""

import asyncio
import csv
import json
import math
import re
import sys
import unicodedata
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.clients.catalog import ClientCatalog  # noqa: E402
from app.config import settings  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.dl import chemins  # noqa: E402
from app.transport.cache import CacheTTL  # noqa: E402
from app.transport.criteres import (RequeteTransport, deriver_recherches,  # noqa: E402
                                    recherches_explicites)
from app.transport.routes import aeroports_connus  # noqa: E402
from app.transport.service import ServiceTransport  # noqa: E402

JEU = chemins.RACINE_AI / "data" / "eval" / "transport_requetes.jsonl"
SORTIE = chemins.RESULTATS
RELATIF = re.compile(r"^J\+(\d+)(?:T(\d{2}:\d{2}))?$")
TOLERANCE_PRIX = 0.011


def resoudre_dates(valeur: Any, aujourd_hui: date) -> Any:
    """« J+7 » → date ISO, « J+7T10:00 » → date-heure ISO, récursivement."""
    if isinstance(valeur, dict):
        return {k: resoudre_dates(v, aujourd_hui) for k, v in valeur.items()}
    if isinstance(valeur, list):
        return [resoudre_dates(v, aujourd_hui) for v in valeur]
    if isinstance(valeur, str) and (m := RELATIF.match(valeur)):
        jour = aujourd_hui + timedelta(days=int(m.group(1)))
        return f"{jour.isoformat()}T{m.group(2)}:00" if m.group(2) else jour.isoformat()
    return valeur


def norm(texte: str | None) -> str:
    sans = unicodedata.normalize("NFKD", texte or "").encode("ascii", "ignore").decode().lower()
    return "".join(c for c in sans if c.isalnum())


# --- Contrôle indépendant des offres -------------------------------------------------

class Controleur:
    def __init__(self, aeroports: list[dict[str, Any]]):
        self.codes = {a["code_iata"] for a in aeroports}
        self.par_ville: dict[str, set[str]] = {}
        for a in aeroports:
            self.par_ville.setdefault(norm(a["ville"]), set()).add(a["code_iata"])

    def codes_de(self, lieu: str) -> set[str]:
        if lieu.upper() in self.codes:
            return {lieu.upper()}
        return self.par_ville.get(norm(lieu), set())

    def lieu_ok(self, lieu: str, code: str | None, ville: str | None, *textes: str | None) -> bool:
        if lieu.upper() in self.codes:
            return code == lieu.upper()
        if norm(lieu) == norm(ville):
            return True
        return any(norm(lieu) in norm(t) for t in textes if t)

    def vol(self, c: dict, o: dict) -> list[str]:
        e = []
        segs = o.get("segments") or []
        if o["aeroport_depart"] not in self.codes_de(c["origine"]):
            e.append(f"origine {o['aeroport_depart']}")
        if o["aeroport_arrivee"] not in self.codes_de(c["destination"]):
            e.append(f"destination {o['aeroport_arrivee']}")
        if not segs or segs[0]["aeroport_depart"] != o["aeroport_depart"] \
                or segs[-1]["aeroport_arrivee"] != o["aeroport_arrivee"]:
            e.append("segments incohérents")
        for a, b in zip(segs, segs[1:]):
            if a["aeroport_arrivee"] != b["aeroport_depart"] or b["depart_le"] <= a["arrivee_le"]:
                e.append("correspondance impossible")
        if len(segs) - 1 != o["escales"] or o["escales"] > c.get("escales_max", 1):
            e.append(f"escales {o['escales']}")
        jour = date.fromisoformat(o["depart_le"][:10])
        if abs((jour - date.fromisoformat(c["date"])).days) > c.get("tolerance_jours", 0):
            e.append(f"date {jour}")
        nb = c.get("nb_passagers", 1)
        if any(s["places_disponibles"] < nb for s in segs) or o["places_restantes"] < nb:
            e.append("places")
        if c.get("classe") and any(s["classe"] != c["classe"] for s in segs):
            e.append("classe")
        if abs(o["prix_par_passager"] - sum(s["prix"] for s in segs)) > TOLERANCE_PRIX:
            e.append("prix par passager")
        if abs(o["prix_total"] - o["prix_par_passager"] * nb) > TOLERANCE_PRIX * nb:
            e.append("prix total")
        return e

    def voiture(self, c: dict, o: dict) -> list[str]:
        e = []
        if not self.lieu_ok(c["lieu_prise"], o.get("aeroport"), o.get("ville"), o.get("localisation"),
                            o.get("agence")):
            e.append(f"lieu {o.get('agence')}")
        if o["nb_places"] < c.get("nb_places", 1):
            e.append("places")
        for champ in ("transmission", "categorie"):
            if c.get(champ) and o[champ] != c[champ]:
                e.append(champ)
        heures = (datetime.fromisoformat(c["retour_le"]) - datetime.fromisoformat(c["prise_le"])).total_seconds() / 3600
        if o["nb_jours"] != max(1, math.ceil(heures / 24)):
            e.append("nb_jours")
        if abs(o["prix_total"] - o["prix_jour"] * o["nb_jours"]) > TOLERANCE_PRIX:
            e.append("prix total")
        return e

    def transfert(self, c: dict, o: dict) -> list[str]:
        e = []
        if not self.lieu_ok(c["depart"], o.get("aeroport_depart"), o.get("ville_depart"), o.get("depart")):
            e.append(f"départ {o.get('depart')}")
        if not self.lieu_ok(c["arrivee"], o.get("aeroport_arrivee"), o.get("ville_arrivee"), o.get("arrivee")):
            e.append(f"arrivée {o.get('arrivee')}")
        nb = c.get("nb_passagers", 1)
        if o["capacite"] < nb:
            e.append("capacité")
        if o["bagages"] < c.get("bagages", 0):
            e.append("bagages")
        if o["depart_le"][:16] != c["date_heure"][:16]:
            e.append("date")
        if abs(o["prix_total"] - o["prix_par_passager"] * nb) > 0.01 * nb + TOLERANCE_PRIX:
            e.append("prix")
        return e


def sous_ensemble(attendu: dict, obtenu: dict) -> list[str]:
    return [f"{k}: {obtenu.get(k)!r} ≠ {v!r}" for k, v in attendu.items()
            if str(obtenu.get(k))[:len(str(v))] != str(v)]


def comportement_ok(attendu: str, statut: str) -> bool:
    return {"oui": statut == "ok", "non": statut == "vide", "lieu_inconnu": statut == "lieu_inconnu",
            "indifferent": statut in ("ok", "vide")}[attendu]


async def evaluer() -> tuple[list[dict], list[dict], list[str]]:
    aujourd_hui = date.today()
    catalog = ClientCatalog(settings.CATALOG_SERVICE_URL, settings.CATALOG_TIMEOUT_S)
    service = ServiceTransport(catalog, CacheTTL(settings.TRANSPORT_CACHE_S), settings.TRANSPORT_DELAI_S)
    controleur = Controleur((await catalog.aeroports())["items"])
    with SessionLocal() as db:
        aeroports = aeroports_connus(db)
    lignes, offres_csv, erreurs_derivation = [], [], []
    for brut in JEU.read_text(encoding="utf-8").splitlines():
        if not brut.strip():
            continue
        q = resoudre_dates(json.loads(brut), aujourd_hui)
        attendu = q.pop("attendu")
        ident, description = q.pop("id"), q.pop("description")
        requete = RequeteTransport(**q)
        recherches, manquants, avert = ([], [], [])
        if requete.demande is not None:
            recherches, manquants, avert = deriver_recherches(requete.demande, aeroports, requete.types)
        recherches += recherches_explicites(requete)
        resultats = await service.executer(recherches, requete.nb_offres)

        derivation = []
        if "champs_manquants" in attendu and sorted(attendu["champs_manquants"]) != sorted(manquants):
            derivation.append(f"champs manquants {manquants} ≠ {attendu['champs_manquants']}")
        obtenus = {r.cle: r for r in resultats}
        for cle, crit in attendu.get("criteres", {}).items():
            if cle not in obtenus:
                derivation.append(f"{cle} absente")
            else:
                derivation += [f"{cle}.{d}" for d in sous_ensemble(crit, obtenus[cle].criteres)]
        if not attendu.get("criteres") and attendu.get("resultats") == {} and recherches:
            derivation.append(f"recherches inattendues : {[r.cle for r in recherches]}")
        erreurs_derivation += [f"{ident} {d}" for d in derivation]

        for cle, attente in attendu.get("resultats", {}).items():
            r = obtenus.get(cle)
            statut = r.statut if r else "absente"
            offres_ok = 0
            for o in (r.offres if r else []):
                erreurs = getattr(controleur, r.type)(r.criteres, o)
                offres_ok += not erreurs
                offres_csv.append({"requete": ident, "recherche": cle, "type": r.type,
                                   "offre": o.get("id") or "+".join(str(s["id"]) for s in o.get("segments", [])),
                                   "exacte": not erreurs, "erreurs": "; ".join(erreurs)})
            lignes.append({"requete": ident, "description": description, "recherche": cle, "attendu": attente,
                           "statut": statut, "source": r.source if r else None,
                           "comportement_ok": bool(r) and comportement_ok(attente, statut),
                           "offres": len(r.offres) if r else 0, "offres_exactes": offres_ok,
                           "rejets_service": r.rejets_controle if r else 0,
                           "avertissement": (r.avertissement if r else None) or "; ".join(avert)})
        if not attendu.get("resultats"):
            lignes.append({"requete": ident, "description": description, "recherche": "—", "attendu": "aucune",
                           "statut": "aucune recherche" if not recherches else "recherches inattendues",
                           "source": None, "comportement_ok": not recherches, "offres": 0, "offres_exactes": 0,
                           "rejets_service": 0, "avertissement": "; ".join(avert + [f"manquants : {manquants}"])})
    return lignes, offres_csv, erreurs_derivation


def main() -> None:
    debut = datetime.now()
    lignes, offres, derivation = asyncio.run(evaluer())
    nb_offres = len(offres)
    exactes = sum(o["exacte"] for o in offres)
    comportements = sum(l["comportement_ok"] for l in lignes)
    requetes = len({l["requete"] for l in lignes})
    exactitude = exactes / nb_offres if nb_offres else 1.0
    md = [
        "# Recherche transport — module 2 (étape 5)", "",
        f"> Généré le {debut:%Y-%m-%d %H:%M} par `services/ai/scripts/evaluer_transport.py` · jeu "
        f"`data/eval/transport_requetes.jsonl` ({requetes} requêtes, dates relatives résolues au {date.today()}) · "
        "catalog réel (seeds sur 28 jours).", "",
        "| Mesure | Résultat |", "|---|---:|",
        f"| **Exactitude des offres** (chaque offre respecte tous les filtres) | **{exactes} / {nb_offres} = "
        f"{exactitude * 100:.1f} %** |",
        f"| Dérivation DemandeVoyage → critères (écarts) | {len(derivation)} écart(s) |",
        f"| Comportement attendu (offres / liste vide / lieu inconnu / aucune recherche) | "
        f"{comportements} / {len(lignes)} |",
        f"| Offres écartées par le post-contrôle du service | {sum(l['rejets_service'] for l in lignes)} |", "",
    ]
    if derivation:
        md += ["Écarts de dérivation :", ""] + [f"- {d}" for d in derivation] + [""]
    md += ["| Requête | Recherche | Attendu | Statut | Offres (exactes) | Source | OK | Avertissement |",
           "|---|---|---|---|---:|---|---|---|"]
    for l in lignes:
        md.append(f"| {l['requete']} | {l['recherche']} | {l['attendu']} | {l['statut']} | "
                  f"{l['offres']} ({l['offres_exactes']}) | {l['source'] or '—'} | "
                  f"{'oui' if l['comportement_ok'] else '**non**'} | {l['avertissement'] or ''} |")
    fautives = [o for o in offres if not o["exacte"]]
    if fautives:
        md += ["", "Offres non conformes :", ""] + [f"- {o['requete']} {o['recherche']} offre {o['offre']} : "
                                                    f"{o['erreurs']}" for o in fautives]
    SORTIE.mkdir(parents=True, exist_ok=True)
    (SORTIE / "transport_eval.md").write_text("\n".join(md) + "\n", encoding="utf-8", newline="\n")
    with (SORTIE / "transport_eval.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["requete", "recherche", "type", "offre", "exacte", "erreurs"])
        w.writeheader()
        w.writerows(offres)
    print("\n".join(md))


if __name__ == "__main__":
    main()
