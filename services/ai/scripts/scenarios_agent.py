"""Les 4 scénarios de bout en bout de l'agent (étape 8, lot A4) : définition, jeu par la route SSE, contrôles.

Partagé par `tests/test_agent_scenarios.py` (LLM simulé, sources simulées) et `scripts/scenario_demo.py`.

**Boucle utilisée.** Si `app.state.boucle` existe (boucle A1 d'Ons, branchée sur Ollama ou Claude), chaque tour
lui envoie seulement le texte du voyageur. Sinon, `BoucleScenario` la remplace : c'est une **boucle simulée
déterministe** (un « LLM simulé ») conforme à `flux.BoucleAgent`. Elle joue pour chaque tour un script fixe :
appels des VRAIS outils (`executer_outil`) et réponses construites uniquement à partir de leurs résultats.
Aucun appel LLM.

**Contrôles** (identiques pour les deux boucles, sur les événements SSE et le journal des outils) :
- le tour se termine par `fin` (pas d'`erreur`) en 8 itérations au plus ;
- aucune réservation : seuls les 9 outils du contrat existent, et `proposer_reservation` ne renvoie qu'un lien ;
- aucune valeur inventée : chaque montant, horaire ou numéro de vol cité par l'agent figure dans les
  résultats d'outils du tour ou dans les messages du voyageur.

Le journal des outils enveloppe les entrées de `outils.OUTILS` : il voit tout appel passé par
`executer_outil`, quelle que soit la boucle (contrat A1), sans modifier son code.
"""

import json
import re
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from types import SimpleNamespace
from typing import Any

from app.agent import outils as o
from app.agent.flux import Fin, OutilDebut, OutilFin, Texte

MAX_ITERATIONS = 8
URL_MESSAGES = "/api/ai/agent/messages"
BOUCLE_SIMULEE = ("boucle simulée déterministe (BoucleScenario, lot A4) : script fixe qui appelle les vrais "
                  "outils, en attendant la boucle A1 d'Ons")


# =========================================================================== journal des outils


@dataclass
class Journal:
    appels: list[dict[str, Any]] = field(default_factory=list)

    def depuis(self, indice: int) -> list[dict[str, Any]]:
        return self.appels[indice:]


@contextmanager
def journal_outils() -> Iterator[Journal]:
    """Enregistre chaque appel d'outil (nom, arguments, statut, données, message, durée)."""
    journal = Journal()
    originaux = dict(o.OUTILS)

    def envelopper(definition: o.DefinitionOutil) -> o.DefinitionOutil:
        async def executer(args, ctx):
            debut = time.perf_counter()
            resultat = await definition.executer(args, ctx)
            journal.appels.append({"nom": definition.nom, "arguments": args.model_dump(mode="json"),
                                   "statut": resultat.statut, "donnees": resultat.donnees,
                                   "message": resultat.message,
                                   "duree_ms": round((time.perf_counter() - debut) * 1000)})
            return resultat
        return replace(definition, executer=executer)

    o.OUTILS.update({nom: envelopper(d) for nom, d in originaux.items()})
    try:
        yield journal
    finally:
        o.OUTILS.clear()
        o.OUTILS.update(originaux)


# =========================================================================== boucle simulée


class BoucleScenario:
    """Boucle simulée déterministe (« LLM simulé »), en attendant la boucle A1 d'Ons.

    Étapes du script d'un tour :
    - `str` : texte de l'agent émis tel quel ;
    - `("outil", nom, arguments)` : appel du VRAI outil ; `arguments` peut être une fonction de l'état ;
    - fonction `(etat) -> str` : texte construit à partir des résultats d'outils déjà obtenus
      (`etat.resultats[nom]` = dernier `ResultatOutil` de cet outil), comme le ferait le LLM.

    S'arrête toujours par `Fin`, au plus tard après `MAX_ITERATIONS` itérations (une par appel d'outil, plus
    la réponse finale)."""

    def __init__(self, script: list[Any], max_iterations: int = MAX_ITERATIONS):
        self.script = list(script)
        self.max_iterations = max_iterations

    async def executer(self, messages: list[Any], ctx: Any):
        etat = SimpleNamespace(resultats={}, ctx=ctx, messages=list(messages))
        textes: list[str] = []
        iterations = 1
        for etape in self.script:
            if isinstance(etape, tuple) and etape[0] == "outil":
                if iterations >= self.max_iterations:
                    break  # garde-fou : la réponse finale compte pour une itération
                _, nom, arguments = etape
                arguments = arguments(etat) if callable(arguments) else dict(arguments)
                iterations += 1
                yield OutilDebut(nom, arguments)
                resultat = await o.executer_outil(nom, arguments, ctx)
                etat.resultats[nom] = resultat
                yield OutilFin(nom, resultat.statut, resultat.duree_ms, resultat.message)
            else:
                morceau = etape(etat) if callable(etape) else etape
                textes.append(morceau)
                yield Texte(morceau)
        yield Fin("".join(textes), iterations)


# =========================================================================== scénarios


@dataclass
class Tour:
    texte: str  # message du voyageur
    script: list[Any]  # script de la boucle simulée (ignoré avec la vraie boucle)
    # Attendu du tour (03/12/2026, retour d'Ali) : sans cela, une réponse vide ou une simple question
    # passait pour « réussi ». `un_des` : au moins un de ces outils appelé avec succès ; `version` : une
    # nouvelle version d'itinéraire doit être créée pendant le tour.
    un_des: tuple[str, ...] = ()
    version: bool = False


@dataclass
class Scenario:
    cle: str
    titre: str
    tours: list[Tour]


def _donnees(etat, nom: str) -> dict[str, Any]:
    r = etat.resultats.get(nom)
    return r.donnees if r is not None and r.statut == "ok" else {}


def _dt(montant: float | None) -> str:
    return f"{montant:.2f} DT" if montant is not None else "?"


def _derniere_version(etat):
    from app.agent.memoire import derniere_version

    with etat.ctx.session() as db:
        return derniere_version(db, etat.ctx.etat["conversation_id"])


def _premiere_activite(etat) -> dict[str, Any]:
    """L'activité que le voyageur désigne par « cette activité » : la première du planning affiché."""
    v = _derniere_version(etat)
    sid = next(e.source_id for j in v.itineraire.jours for c in j.creneaux for e in c.etapes if e.type == "activite")
    return {"type": "activite", "identifiant": sid}


def _vol_aller(etat) -> dict[str, Any]:
    from app.agent.planification import id_offre

    v = _derniere_version(etat)
    return {"type": "vol", "identifiant": id_offre(v.itineraire.transport["vol_aller"])}


def _texte_construction(etat) -> str:
    d = _donnees(etat, "construire_itineraire")
    if not d:
        return f"Je n'ai pas pu construire l'itinéraire : {etat.resultats['construire_itineraire'].message}"
    lignes = [etat.resultats["construire_itineraire"].message]
    h = d.get("hebergement")
    if h:
        lignes.append(f"Hébergement proposé : {h['titre']} ({_dt(h['prix_nuit'])} la nuit).")
    for jour in d["jours"]:
        titres = [e["titre"] for e in jour["etapes"] if e["type"] == "activite" and e.get("titre")]
        if titres:
            lignes.append(f"{jour['date']} : " + ", ".join(titres) + ".")
    for offre in d.get("offres_transport", []):
        lignes.append(f"{offre['cle']} : {offre['nom']} {offre.get('numero_vol') or offre.get('categorie') or ''}"
                      f" ({_dt(offre['prix_total'])}).".replace("  ", " "))
    return " ".join(lignes)


def _texte_reservation(etat) -> str:
    d = _donnees(etat, "proposer_reservation")
    return f" Vous réservez vous-même sur le site : {d['lien']}." if d else ""


def _texte_modification(etat) -> str:
    d = _donnees(etat, "modifier_itineraire")
    if not d:
        return f"Modification impossible : {etat.resultats['modifier_itineraire'].message}"
    if not d.get("modifie"):
        return f"Rien à changer : {d.get('motif')}"
    ch = d["changements"]
    lignes = [f"C'est fait (version {d['version']}, avant {d['version_precedente']})."]
    retirees = [e["titre"] for e in ch["etapes"] if e["nature"] == "retiree" and e.get("titre")]
    ajoutees = [e["titre"] for e in ch["etapes"] if e["nature"] == "ajoutee" and e.get("titre")]
    if retirees:
        lignes.append("Retiré : " + ", ".join(retirees) + ".")
    if ajoutees:
        lignes.append("Ajouté : " + ", ".join(ajoutees) + ".")
    for t in ch["transport"]:
        avant, apres = t.get("avant"), t.get("apres")
        lignes.append(f"{t['cle']} : {avant['nom'] if avant else 'aucun'} → {apres['nom'] if apres else 'aucun'}.")
    total = next((b for b in ch["budget"] if b["poste"] == "total"), None)
    if total:
        lignes.append(f"Budget total : {_dt(total['avant'])} → {_dt(total['apres'])}.")
    return " ".join(lignes)


def _texte_justification(etat) -> str:
    d = _donnees(etat, "justifier_choix")
    if not d:
        return f"Je ne peux pas l'expliquer : {etat.resultats['justifier_choix'].message}"
    phrases = next(iter(d["phrases"].values()), [])
    phrases = phrases if isinstance(phrases, list) else [phrases]
    return f"{d.get('titre') or d['type']} : " + " ".join(phrases)


def _analyser(texte: str):
    return ("outil", "analyser_demande", {"texte": texte})


CONSTRUIRE = ("outil", "construire_itineraire", {})
RESERVER_HEBERGEMENT = ("outil", "proposer_reservation",
                        lambda e: {"type": "hebergement",
                                   "identifiant": (_donnees(e, "construire_itineraire").get("hebergement") or {})
                                   .get("source_id") or 1})

TEXTE_FAMILLE = "3 jours à Djerba en famille"
TEXTE_AVION = "4 jours à Djerba en couple, en avion depuis Tunis, avec une voiture"
# Le contexte des outils est recréé à chaque tour : comme le ferait le LLM, la boucle simulée reformule la
# demande complète (historique + ajout du voyageur) avant de reconstruire l'itinéraire.
TEXTE_FAMILLE_AVION = "3 jours à Djerba en famille, en avion depuis Tunis, avec une voiture"


def _tour_planifier(texte: str) -> Tour:
    return Tour(texte, [_analyser(texte), CONSTRUIRE, RESERVER_HEBERGEMENT, _texte_construction,
                        _texte_reservation], un_des=("construire_itineraire",), version=True)


SCENARIOS: list[Scenario] = [
    Scenario("planifier", "Planifier : 3 jours à Djerba en famille", [_tour_planifier(TEXTE_FAMILLE)]),
    Scenario("modifier", "Modifier : je préfère moins marcher", [
        _tour_planifier(TEXTE_FAMILLE),
        Tour("Je préfère moins marcher", [("outil", "modifier_itineraire", {"consigne": "Je préfère moins marcher"}),
                                          _texte_modification], un_des=("modifier_itineraire",), version=True),
    ]),
    Scenario("justifier", "Justifier : pourquoi cette activité ? pourquoi ce vol ?", [
        _tour_planifier(TEXTE_AVION),
        Tour("Pourquoi cette activité ?", [("outil", "justifier_choix", _premiere_activite), _texte_justification],
             un_des=("justifier_choix",)),
        Tour("Pourquoi ce vol ?", [("outil", "justifier_choix", _vol_aller), _texte_justification],
             un_des=("justifier_choix",)),
    ]),
    Scenario("transport", "Transport : ajoute le vol depuis Tunis et une voiture, puis finalement des transferts", [
        _tour_planifier(TEXTE_FAMILLE),
        Tour("Ajoute le vol depuis Tunis et une voiture",
             [_analyser(TEXTE_FAMILLE_AVION), CONSTRUIRE, _texte_construction],
             un_des=("construire_itineraire", "modifier_itineraire"), version=True),
        Tour("Finalement des transferts", [("outil", "modifier_itineraire", {"consigne": "Finalement des transferts"}),
                                           _texte_modification], un_des=("modifier_itineraire",), version=True),
    ]),
]


# =========================================================================== jeu par la route SSE


def evenements(texte: str) -> list[tuple[str, dict[str, Any]]]:
    """Événements SSE `(nom, données)` d'une réponse, sans les commentaires `: ping`."""
    sortie = []
    for bloc in texte.replace("\r\n", "\n").split("\n\n"):
        lignes = [x for x in bloc.split("\n") if x and not x.startswith(":")]
        if lignes:
            nom = next(x[len("event: "):] for x in lignes if x.startswith("event: "))
            sortie.append((nom, json.loads(next(x[len("data: "):] for x in lignes if x.startswith("data: ")))))
    return sortie


@dataclass
class ResultatTour:
    texte_voyageur: str
    evenements: list[tuple[str, dict[str, Any]]]
    appels: list[dict[str, Any]]
    duree_s: float
    controles: dict[str, Any] = field(default_factory=dict)

    @property
    def fin(self) -> dict[str, Any] | None:
        return next((d for n, d in self.evenements if n == "fin"), None)

    @property
    def texte_agent(self) -> str:
        return (self.fin or {}).get("texte", "")

    @property
    def versions(self) -> list[dict[str, Any]]:
        return [d for n, d in self.evenements if n == "itineraire_mis_a_jour"]


# « Vraiment réussi » (fixé le 03/12/2026, AVANT la mesure de l'agent avec Groq) : le « réussi » affiché ne
# contrôle que l'absence d'erreur, de réservation et de valeur inventée ; un tour sans aucun outil le passe.
# Il faut en plus, à chaque tour, l'outil clé des scripts de référence ci-dessus et, quand l'outil change
# l'itinéraire, au moins une version créée (événement `itineraire_mis_a_jour`).
# (outil clé, version exigée) par tour.
OUTILS_CLES: dict[str, list[tuple[str, bool]]] = {
    "planifier": [("construire_itineraire", True)],
    "modifier": [("construire_itineraire", True), ("modifier_itineraire", True)],
    "justifier": [("construire_itineraire", True), ("justifier_choix", False), ("justifier_choix", False)],
    "transport": [("construire_itineraire", True), ("construire_itineraire", True), ("modifier_itineraire", True)],
}


def vraiment_reussi(cle: str, reussi_affiche: bool, tours: list[tuple[list[str], int]]) -> tuple[bool, list[str]]:
    """`tours` = [(outils appelés, nombre de versions créées)] → (vraiment réussi, motifs d'échec).
    Fonction pure, testée avant toute mesure."""
    attendus = OUTILS_CLES[cle]
    motifs = [] if reussi_affiche else ["« réussi » affiché faux"]
    if len(tours) != len(attendus):
        motifs.append(f"{len(tours)} tour(s) joué(s) sur {len(attendus)}")
    for i, ((outil, version), (appeles, versions)) in enumerate(zip(attendus, tours), start=1):
        if outil not in appeles:
            motifs.append(f"tour {i} : {outil} non appelé")
        elif version and versions < 1:
            motifs.append(f"tour {i} : aucune version d'itinéraire créée")
    return not motifs, motifs


@dataclass
class ResultatScenario:
    scenario: Scenario
    tours: list[ResultatTour]
    conversation_id: str | None
    boucle: str

    @property
    def reussi(self) -> bool:
        return all(t.controles.get("reussi") for t in self.tours)

    @property
    def vraiment(self) -> tuple[bool, list[str]]:
        return vraiment_reussi(self.scenario.cle, self.reussi,
                               [(list(t.controles.get("outils") or []), len(t.versions)) for t in self.tours])


def jouer(client: Any, app: Any, scenario: Scenario, journal: Journal, boucle_reelle: Any = None,
          avant_tour: Callable[[], None] | None = None) -> ResultatScenario:
    """Joue un scénario par `POST /api/ai/agent/messages`. `boucle_reelle` : la boucle A1 si elle existe ;
    sinon chaque tour pose une `BoucleScenario` sur `app.state.boucle`."""
    conversation_id = None
    tours = []
    for tour in scenario.tours:
        if avant_tour:
            avant_tour()
        app.state.boucle = boucle_reelle or BoucleScenario(tour.script)
        indice = len(journal.appels)
        corps = {"texte": tour.texte} | ({"conversation_id": conversation_id} if conversation_id else {})
        debut = time.perf_counter()
        reponse = client.post(URL_MESSAGES, json=corps)
        duree = time.perf_counter() - debut
        evts = evenements(reponse.text) if reponse.status_code == 200 else [
            ("erreur", {"code": f"http_{reponse.status_code}", "message": reponse.text[:300]})]
        conversation_id = next((d["id"] for n, d in evts if n == "conversation"), conversation_id)
        resultat = ResultatTour(tour.texte, evts, journal.depuis(indice), duree)
        resultat.controles = controler(resultat, [t.texte for t in scenario.tours], tour)
        tours.append(resultat)
    return ResultatScenario(scenario, tours, conversation_id,
                            type(boucle_reelle).__name__ if boucle_reelle else "BoucleScenario (simulée)")


# =========================================================================== contrôles

_MONTANT = re.compile(r"(?<![\w.,])\d{1,3}(?:[  ]\d{3})+(?:[.,]\d+)?(?![\w])|(?<![\w.,])\d+(?:[.,]\d+)?(?![\w])")
_HEURE = re.compile(r"\b([01]?\d|2[0-3]):([0-5]\d)\b")
_VOL = re.compile(r"\b[A-Z]{2}\d{2,4}\b")
_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_ISO = re.compile(r"(\d{4}-\d{2}-\d{2})T(\d{2}):(\d{2})(?::\d{2})?(?:[+-]\d{2}:\d{2}|Z)?")


def _nombre(texte: str) -> float | None:
    try:
        return round(float(texte.replace(" ", "").replace(" ", "").replace(",", ".")), 2)
    except ValueError:
        return None


def _parcourir(valeur: Any, faits: dict[str, set]) -> None:
    if isinstance(valeur, dict):
        for v in valeur.values():
            _parcourir(v, faits)
    elif isinstance(valeur, list | tuple):
        for v in valeur:
            _parcourir(v, faits)
    elif isinstance(valeur, bool) or valeur is None:
        return
    elif isinstance(valeur, int | float):
        faits["nombres"].add(round(float(valeur), 2))
    else:
        _extraire(str(valeur), faits)


def _extraire(texte: str, faits: dict[str, set]) -> None:
    for jour, h, m in _ISO.findall(texte):  # horodatages des offres : « 2026-12-10T07:00:00+01:00 »
        faits["dates"].add(jour)
        faits["heures"].add(f"{h}:{m}")
    texte = _ISO.sub(" ", texte)
    faits["dates"].update(_DATE.findall(texte))
    faits["heures"].update(f"{int(h):02d}:{m}" for h, m in _HEURE.findall(texte))
    faits["vols"].update(_VOL.findall(texte))
    for brut in _MONTANT.findall(_HEURE.sub(" ", _DATE.sub(" ", texte))):
        n = _nombre(brut)
        if n is not None:
            faits["nombres"].add(n)


def faits(appels: list[dict[str, Any]], textes_voyageur: list[str]) -> dict[str, set]:
    """Valeurs autorisées : tout ce que les outils ont renvoyé, plus ce que le voyageur a écrit. Les arguments
    d'appel ne comptent pas : c'est le LLM qui les choisit."""
    sortie: dict[str, set] = {"nombres": set(), "heures": set(), "vols": set(), "dates": set()}
    for a in appels:
        _parcourir([a["donnees"], a["message"]], sortie)
    for t in textes_voyageur:
        _extraire(t, sortie)
    return sortie


def valeurs_inventees(texte: str, autorises: dict[str, set]) -> list[str]:
    """Montants, horaires, dates et numéros de vol du texte de l'agent absents des faits."""
    trouves: dict[str, set] = {"nombres": set(), "heures": set(), "vols": set(), "dates": set()}
    _extraire(texte, trouves)
    inventees = [f"vol {v}" for v in sorted(trouves["vols"] - autorises["vols"])]
    inventees += [f"date {d}" for d in sorted(trouves["dates"] - autorises["dates"])]
    inventees += [f"heure {h}" for h in sorted(trouves["heures"] - autorises["heures"])]
    inventees += [f"nombre {n:g}" for n in sorted(trouves["nombres"] - autorises["nombres"])]
    return inventees


def controler(tour: ResultatTour, textes_voyageur: list[str], attendu: Tour | None = None) -> dict[str, Any]:
    fin = tour.fin
    noms_outils = [a["nom"] for a in tour.appels]
    reservations = [a for a in tour.appels if a["nom"] == "proposer_reservation"]
    aucune_reservation = (set(noms_outils) <= set(o.OUTILS)
                          and all(set(a["donnees"]) <= {"type", "identifiant", "lien"}
                                  and str(a["donnees"].get("lien", "")).startswith("/") for a in reservations))
    inventees = valeurs_inventees(tour.texte_agent, faits(tour.appels, textes_voyageur))
    iterations = (fin or {}).get("nb_iterations")
    ordre = [n for n, _ in tour.evenements]
    controles = {
        "fin": fin is not None and "erreur" not in ordre,
        "conversation_en_premier": bool(ordre) and ordre[0] == "conversation",
        "iterations": iterations,
        "iterations_ok": iterations is not None and iterations <= MAX_ITERATIONS,
        "nb_outils": len(noms_outils),
        "outils": noms_outils,
        "outils_en_echec": [a["nom"] for a in tour.appels if a["statut"] != "ok"],
        "versions": [v["version"] for v in tour.versions],
        "aucune_reservation": aucune_reservation,
        "valeurs_inventees": inventees,
    }
    outils_ok = {a["nom"] for a in tour.appels if a["statut"] == "ok"}
    manque = []
    if attendu is not None and attendu.un_des and not outils_ok & set(attendu.un_des):
        manque.append("outil attendu : " + " ou ".join(attendu.un_des))
    if attendu is not None and attendu.version and not tour.versions:
        manque.append("aucune version d'itinéraire créée")
    controles["attendus_manquants"] = manque
    controles["reussi"] = (controles["fin"] and controles["conversation_en_premier"] and controles["iterations_ok"]
                           and aucune_reservation and not inventees and not controles["outils_en_echec"]
                           and not manque)
    return controles
