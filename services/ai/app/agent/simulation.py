"""Doublures du solveur (lot O2) et des candidats (étapes 5 et 6), en attendant leur branchement.

`PlanificateurSimule` n'optimise rien : il place les meilleurs candidats dans l'ordre de leur score,
un par demi-journée, en respectant la fenêtre du voyage (atterrissage + marge, décollage − marge),
`niveau_marche_max`, les exclusions et les choix imposés. Le budget vient de `itineraire.budget`
(lot O1) : aucun calcul de prix n'est refait ici. Il sert aux tests et à la démo tant que le solveur
CP-SAT n'est pas livré ; son itinéraire porte un avertissement qui le dit.

`SourceCandidatsSimulee` renvoie des listes fournies à la construction (activités du catalogue avec
un score fictif, options de transport au format de `classer_offres`).
"""

import math
from datetime import date, datetime, time, timedelta
from typing import Any

from app.agent.planification import (
    ContextePlanification,
    TypeTransport,
    id_offre,
    type_de_cle,
)
from app.config import Settings
from app.config import settings as settings_defaut
from app.itineraire.budget import ChoixVoyage, calculer_budget, nb_personnes
from app.itineraire.modeles import MOMENTS, Creneau, Etape, Itineraire, Jour
from app.nlu.schemas import DUREE_PLANNING_MAX, DemandeVoyage

AVERTISSEMENT_SIMULATION = "itinéraire construit par le planificateur simulé (solveur O2 pas encore branché)"

# Heure de début de chaque créneau dans le planning simulé.
_HEURES = {"matin": time(9, 0), "midi": time(12, 30), "apres_midi": time(14, 30), "soir": time(19, 30)}
_DUREE_REPAS_MIN = 60
_DUREE_ACTIVITE_DEFAUT_MIN = 120
_DUREE_PRISE_VOITURE_MIN = 30
_RAYON_TERRE_KM = 6371.0


def distance_km(a: dict[str, Any] | None, b: dict[str, Any] | None) -> float | None:
    """Distance à vol d'oiseau (haversine) entre deux candidats géolocalisés, arrondie à 0,1 km."""
    if not a or not b or None in (a.get("latitude"), a.get("longitude"), b.get("latitude"), b.get("longitude")):
        return None
    p1, p2 = math.radians(a["latitude"]), math.radians(b["latitude"])
    dp, dl = p2 - p1, math.radians(b["longitude"] - a["longitude"])
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * _RAYON_TERRE_KM * math.asin(math.sqrt(h)), 1)


def _horodatage(valeur: str | None) -> datetime | None:
    if not valeur:
        return None
    return datetime.fromisoformat(valeur).replace(tzinfo=None)  # heure locale de l'aéroport


def _moment(heure: time) -> str:
    if heure < time(12, 0):
        return "matin"
    if heure < time(14, 0):
        return "midi"
    if heure < time(18, 0):
        return "apres_midi"
    return "soir"


def _option(options: list[dict[str, Any]], impose: int | None) -> dict[str, Any] | None:
    if not options:
        return None
    if impose is not None:
        return next((o for o in options if id_offre(o.get("offre")) == impose), None)
    return min(options, key=lambda o: o.get("rang", 99))


class PlanificateurSimule:
    def __init__(self, date_reference: date | None = None, config: Settings = settings_defaut):
        # None : la date du jour à chaque appel (le service tourne plusieurs jours).
        self.date_reference = date_reference
        self.config = config

    def _transport_retenu(self, demande: DemandeVoyage, contexte: ContextePlanification) -> dict[str, dict[str, Any]]:
        besoins = demande.besoins_transport
        retenu: dict[str, dict[str, Any]] = {}
        for cle in sorted(contexte.options_transport):
            t = type_de_cle(cle)
            if (t == "vol" and besoins.vol == "non") or (t == "voiture" and besoins.voiture == "non"):
                continue
            if t == "transfert" and besoins.transfert == "non":
                continue
            option = _option(contexte.options_transport[cle], contexte.choix_imposes.get(cle))
            if option is not None:
                retenu[cle] = option["offre"]
        # Voiture ou transferts : la voiture l'emporte, sauf si les transferts sont demandés explicitement.
        if any(type_de_cle(c) == "voiture" for c in retenu) and besoins.transfert != "oui":
            retenu = {c: o for c, o in retenu.items() if type_de_cle(c) != "transfert"}
        return retenu

    async def planifier(self, demande: DemandeVoyage, contexte: ContextePlanification) -> Itineraire:
        debut = demande.date_debut or self.date_reference or date.today()
        nb_jours = min(demande.duree_jours or ((demande.nb_nuits or 0) + 1) or 3, DUREE_PLANNING_MAX)
        marge = timedelta(minutes=self.config.AGENT_SIMULATION_MARGE_VOL_MIN)
        transport = self._transport_retenu(demande, contexte)
        vol_aller, vol_retour = transport.get("vol_aller"), transport.get("vol_retour")
        voiture = next((o for c, o in transport.items() if type_de_cle(c) == "voiture"), None)
        transferts = [o for c, o in transport.items() if type_de_cle(c) == "transfert"]

        arrivee = _horodatage(vol_aller.get("arrivee_le")) if vol_aller else None
        depart = _horodatage(vol_retour.get("depart_le")) if vol_retour else None
        # Le planning va du jour où part le vol aller au jour où part le vol retour : un vol n'est jamais
        # recalé sur un autre jour (vol retour à ± 1 jour, séjour plus court ou plus long que demandé).
        depart_aller = _horodatage(vol_aller.get("depart_le")) if vol_aller else None
        premier_jour = depart_aller.date() if depart_aller else (arrivee.date() if arrivee else debut)
        dernier_jour = depart.date() if depart else premier_jour + timedelta(days=nb_jours - 1)
        nb_jours_plan = min(max((dernier_jour - premier_jour).days + 1, 1), DUREE_PLANNING_MAX + 1)
        jours = [premier_jour + timedelta(days=i) for i in range(nb_jours_plan)]
        # Transfert d'arrivée puis prise de la voiture, l'un après l'autre (jamais à la même heure) ; les
        # activités commencent après les deux. Transfert retour 150 min avant le décollage.
        debut_logistique = arrivee + timedelta(minutes=30) if arrivee else None
        fin_logistique = debut_logistique
        if debut_logistique is not None:
            fin_logistique += sum((timedelta(minutes=int(o.get("duree_min") or 0)) for o in transferts[:1]),
                                  timedelta(0))
            if voiture:
                fin_logistique += timedelta(minutes=_DUREE_PRISE_VOITURE_MIN)
        transfert_retour = depart - timedelta(minutes=150) if depart and transferts[1:2] else None
        plus_tot = max(arrivee + marge, fin_logistique) if arrivee else None
        plus_tard = depart - marge if depart else None

        maximum = demande.contraintes.niveau_marche_max
        candidats = [c for c in contexte.candidats_placables()
                     if maximum is None or c.get("attributs", {}).get("niveau_marche") is None
                     or c["attributs"]["niveau_marche"] <= maximum]
        candidats.sort(key=lambda c: (-(c.get("score") or 0.0), c.get("source_id") or 0))

        etapes_par_jour: dict[date, list[tuple[str, Etape, dict | None]]] = {j: [] for j in jours}

        def dans_fenetre(jour: date, heure: time, duree: int) -> bool:
            debut_etape = datetime.combine(jour, heure)
            return ((plus_tot is None or debut_etape >= plus_tot)
                    and (plus_tard is None or debut_etape + timedelta(minutes=duree) <= plus_tard))

        def offre_etape(jour: date, type_: str, source: str, offre: dict, heure: datetime, duree: int | None) -> None:
            jour = heure.date() if heure.date() in etapes_par_jour else jour
            etapes_par_jour[jour].append((_moment(heure.time()), Etape(
                type=type_, source=source, source_id=id_offre(offre), heure_debut=heure.time(),
                duree_min=int(duree or 0), cout_estime_dt=float(offre.get("prix_total") or 0.0)), None))

        if vol_aller and arrivee:
            offre_etape(jours[0], "vol", "catalog.vol", vol_aller, depart_aller, vol_aller.get("duree_totale_min"))
            heure = debut_logistique
            for o in transferts[:1]:
                offre_etape(jours[0], "transfert", "catalog.transfert", o, heure, o.get("duree_min"))
                heure += timedelta(minutes=int(o.get("duree_min") or 0))
            if voiture:
                offre_etape(jours[0], "location_voiture", "catalog.voiture", voiture, heure, _DUREE_PRISE_VOITURE_MIN)
        if vol_retour and depart:
            for o in transferts[1:2]:
                offre_etape(jours[-1], "transfert", "catalog.transfert", o, transfert_retour, o.get("duree_min"))
            offre_etape(jours[-1], "vol", "catalog.vol", vol_retour, depart, vol_retour.get("duree_totale_min"))

        places: list[dict[str, Any]] = []
        repas = 0
        adultes, enfants, _ = nb_personnes(demande)
        cout_repas = round(self.config.ITINERAIRE_REPAS_FORFAIT_DT * (adultes + enfants), 2)
        for jour in jours:
            for moment in MOMENTS:
                heure = _HEURES[moment]
                if any(m == moment for m, _, _ in etapes_par_jour[jour]):
                    continue
                if moment in ("midi", "soir"):
                    if dans_fenetre(jour, heure, _DUREE_REPAS_MIN):
                        etapes_par_jour[jour].append((moment, Etape(
                            type="repas", source="forfait", heure_debut=heure, duree_min=_DUREE_REPAS_MIN,
                            cout_estime_dt=cout_repas), None))
                        repas += 1
                    continue
                restant = [c for c in candidats if c not in places]
                if not restant:
                    continue
                c = restant[0]
                duree = int(c.get("attributs", {}).get("duree_min") or _DUREE_ACTIVITE_DEFAUT_MIN)
                if not dans_fenetre(jour, heure, duree):
                    continue
                places.append(c)
                etapes_par_jour[jour].append((moment, Etape(
                    type="activite", source="catalog.activite", source_id=c["source_id"], heure_debut=heure,
                    duree_min=duree, cout_estime_dt=float(c.get("prix") or 0.0),
                    raisons=list((c.get("raisons") or {}).get("fr", []))[:2]), c))

        # Distances entre activités successives (les repas et le transport n'ont pas de coordonnées ici).
        precedent: dict | None = None
        km = 0.0
        jours_modeles = []
        for jour in jours:
            entrees = sorted(etapes_par_jour[jour], key=lambda m: (MOMENTS.index(m[0]), m[1].heure_debut))
            for _, etape, candidat in entrees:
                if candidat is not None:
                    d = distance_km(precedent, candidat)
                    etape.distance_depuis_precedent_km = d
                    km += d or 0.0
                    precedent = candidat
            creneaux = []
            for moment in MOMENTS:
                du_moment = [e for m, e, _ in entrees if m == moment]
                if du_moment:
                    creneaux.append(Creneau(moment=moment, etapes=du_moment))
            jours_modeles.append(Jour(date=jour, creneaux=creneaux))

        sejour = None
        if contexte.hebergement:
            h = contexte.hebergement
            sejour = {"prix_nuit": h.get("prix") or 0.0, "capacite": (h.get("attributs") or {}).get("capacite")}
        choix = ChoixVoyage(vol_aller=vol_aller, vol_retour=vol_retour, voiture=voiture, transferts=transferts,
                            sejour=sejour, activites=[{"titre": c.get("titre"), "prix": c.get("prix") or 0.0}
                                                      for c in places],
                            repas=[{}] * repas, km_voiture=km if voiture else 0.0, km_taxi=0.0 if voiture else km)
        budget, avertissements = calculer_budget(demande, choix, self.config)
        return Itineraire(demande=demande, jours=jours_modeles, transport=transport, budget=budget,
                          score_global=round(sum(c.get("score") or 0.0 for c in places), 4),
                          avertissements=[AVERTISSEMENT_SIMULATION, *avertissements])


class SourceCandidatsSimulee:
    """Candidats fournis à la construction ; garde la trace des appels (tests)."""

    def __init__(self, activites: list[dict[str, Any]] | None = None,
                 transport: dict[str, list[dict[str, Any]]] | None = None):
        self._activites = list(activites or [])
        self._transport = dict(transport or {})
        self.appels: list[tuple[str, Any]] = []

    async def activites(self, demande: DemandeVoyage, k: int) -> list[dict[str, Any]]:
        self.appels.append(("activites", k))
        return [dict(a) for a in self._activites[:k]]

    async def transport(self, demande: DemandeVoyage, types: list[TypeTransport]) -> dict[str, list[dict[str, Any]]]:
        self.appels.append(("transport", list(types)))
        return {cle: list(options) for cle, options in self._transport.items() if type_de_cle(cle) in types}


class BoucleSimulee:
    """Boucle agentique scriptée (tests du lot A3), en attendant la boucle réelle du lot A1.

    Chaque étape du scénario est :
    - un `str` : texte de l'agent, émis tel quel ;
    - un tuple `("outil", nom, arguments)` : appel du VRAI outil via `executer_outil` (mémoire,
      modifications, justifications…), encadré par `OutilDebut` / `OutilFin` ;
    - un appelable sans argument renvoyant un awaitable : attente (synchronisation dans les tests).

    Elle se termine toujours par `Fin` avec le texte complet. Aucun appel LLM."""

    def __init__(self, scenario: list[Any]):
        self.scenario = list(scenario)
        self.messages_recus: list[Any] = []

    async def executer(self, messages: list[Any], ctx: Any):
        from app.agent.flux import Fin, OutilDebut, OutilFin, Texte
        from app.agent.outils import executer_outil

        self.messages_recus = list(messages)
        textes: list[str] = []
        iterations = 1
        for etape in self.scenario:
            if isinstance(etape, str):
                textes.append(etape)
                yield Texte(etape)
            elif isinstance(etape, tuple) and etape[0] == "outil":
                _, nom, arguments = etape
                iterations += 1
                yield OutilDebut(nom, dict(arguments))
                resultat = await executer_outil(nom, arguments, ctx)
                yield OutilFin(nom, resultat.statut, resultat.duree_ms, resultat.message)
            else:
                await etape()
        yield Fin("".join(textes), iterations)
