"""Moteur du dialogue guidé (étape 9) : une question à la fois, au plus 4, puis un récapitulatif.

Règles (demandées par l'équipe) :
- **alternance stricte** : chaque tour reçoit UNE réponse à la question posée et renvoie UNE question ou la
  fin ; une réponse à une autre question, ou un tour sans réponse alors qu'une question attend, est refusé ;
- **3 à 4 questions au plus** (`DIALOGUE_QUESTIONS_MAX`), **moins si la demande contient déjà
  l'information** : on ne demande que ce qui manque, par ordre d'importance (`questions.PRIORITE`) ;
- **formats alternés** : quiz (choix unique), suggestions (choix multiple), curseur, compteurs, champ de
  lieu, date, texte libre ; deux questions de suite n'ont pas la même forme quand c'est possible ;
- ce qui manque encore après la dernière question reçoit une **valeur par défaut annoncée** dans le
  récapitulatif (le voyageur peut la corriger) ;
- le LLM ne choisit pas les questions : il aide seulement à comprendre une **réponse libre**, par le module 1
  (`comprendre`, règles + LLM, repli sur les règles). Les réponses par clic sont lues sans LLM.

Le serveur ne garde aucun état : le site renvoie à chaque tour la demande et l'`EtatDialogue`.
"""

import re
import unicodedata
from datetime import date
from typing import Any

from app.config import settings
from app.dialogue import questions as q
from app.dialogue.schemas import (
    ErreurDialogue,
    EtatDialogue,
    LigneRecapitulatif,
    Question,
    ReponseClient,
    ReponseTour,
)
from app.nlu.extraction import comprendre
from app.nlu.schemas import DemandeVoyage
from scripts import jeu_nlu

DEFAUTS = {"duree": 3, "voyageurs": (2, 0), "budget": "sans_limite"}


def norm(texte: str) -> str:
    """Minuscules sans accents latins, en gardant l'arabe ; espaces simples."""
    t = unicodedata.normalize("NFKD", texte.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^\w\s']", " ", t).split())


def mots_trouves(texte: str, table: dict[str, tuple[str, ...]]) -> list[str]:
    """Clés dont un mot (ou une expression) apparaît en entier dans le texte : « car » ne prend pas « Carthage »."""
    jetons = norm(texte).split()
    # Arabe : « الحوت » (avec l'article), « والسمك » (avec « و ») comptent comme « حوت », « سمك ».
    for prefixe in ("وال", "ال", "و"):
        jetons += [j[len(prefixe):] for j in jetons if j.startswith(prefixe) and len(j) > len(prefixe) + 1]
    t = f" {' '.join(jetons)} "
    return [cle for cle, mots in table.items() if any(f" {norm(m)} " in t for m in mots)]


def lire_gouts(d: DemandeVoyage, texte: str) -> DemandeVoyage:
    """Déplacement et cuisine dits dans la demande libre (« en voiture », « poisson ») : pas de question inutile."""
    deplacement = mots_trouves(texte, q.MOTS_DEPLACEMENT)
    if deplacement and d.besoins_transport.voiture == "indifferent" and d.contraintes.niveau_marche_max is None:
        d = _deplacement(d, deplacement[0])
    cuisines = [c for c in mots_trouves(texte, q.MOTS_CUISINE) if c != "aucune"]
    return _cuisine(d, cuisines) if cuisines else d


# --------------------------------------------------------------------------- présence des informations


def renseigne(champ: str, d: DemandeVoyage, etat: EtatDialogue) -> bool:
    """L'information est-elle déjà connue (dans la demande, ou répondue « sans préférence ») ?"""
    if champ in etat.repondus:
        return True
    cuisine = [a for a in d.activites_souhaitees if a in q.CUISINES.values()]
    return {
        "destination": d.destination is not None,
        "ville_depart": d.ville_depart is not None,
        "date_debut": d.date_debut is not None,
        "duree": d.duree_jours is not None,
        "voyageurs": d.nb_voyageurs is not None or d.nb_adultes is not None,
        "activites": bool([p for p in d.preferences if p != "gastronomie"])
                     or bool([a for a in d.activites_souhaitees if a not in q.CUISINES.values()]),
        "budget": d.budget_montant is not None or d.budget_illimite,
        "deplacement": d.besoins_transport.voiture != "indifferent" or d.besoins_transport.transfert != "indifferent"
                       or d.contraintes.niveau_marche_max is not None,
        "cuisine": "gastronomie" in d.preferences or bool(cuisine),
    }[champ]


def champs_utiles(d: DemandeVoyage) -> list[str]:
    vol = d.besoins_transport.vol == "oui"
    return [c for c in q.PRIORITE if vol or c not in q.CHAMPS_VOL]


def prochain_champ(d: DemandeVoyage, etat: EtatDialogue) -> str | None:
    if len(etat.poses) >= settings.DIALOGUE_QUESTIONS_MAX:
        return None
    incompris = etat.incompris[-1:] if etat.incompris else []
    # Une réponse non comprise : la même question est reposée une fois, sous une autre forme.
    if incompris and etat.poses.count(incompris[0]) < 2 and not renseigne(incompris[0], d, etat):
        return incompris[0]
    for champ in champs_utiles(d):
        if not renseigne(champ, d, etat) and champ not in etat.poses:
            return champ
    return None


def construire_question(champ: str, etat: EtatDialogue) -> Question:
    precedent = etat.formats[-1] if etat.formats else None
    deja = [f for c, f in zip(etat.poses, etat.formats) if c == champ]  # reposée : changer de forme
    formats = q.FORMATS[champ]
    candidats = [f for f in formats if f != precedent and f not in deja] or [f for f in formats if f not in deja] \
        or list(formats)
    fmt = candidats[0]
    numero = len(etat.poses) + 1
    variante = (numero + len(deja)) % 2
    return Question(champ=champ, format=fmt, variante=variante, texte=q.TEXTES_FR[champ][variante],
                    choix=list(q.CHOIX.get((champ, fmt), ())), bornes=dict(q.BORNES.get((champ, fmt), {})),
                    numero=numero, maximum=settings.DIALOGUE_QUESTIONS_MAX, reposee=bool(deja))


# --------------------------------------------------------------------------- application d'une réponse


def _avec(d: DemandeVoyage, **modifs: Any) -> DemandeVoyage:
    donnees = d.model_dump()
    for cle, valeur in modifs.items():
        if "." in cle:
            parent, enfant = cle.split(".")
            donnees[parent][enfant] = valeur
        else:
            donnees[cle] = valeur
    return DemandeVoyage.model_validate(donnees)


def _voyageurs(d: DemandeVoyage, adultes: int, enfants: int) -> DemandeVoyage:
    type_voyage = "famille" if enfants else ("solo" if adultes == 1 else d.type_voyage)
    return _avec(d, nb_adultes=adultes, nb_enfants=enfants, nb_voyageurs=adultes + enfants, type_voyage=type_voyage)


def _duree(d: DemandeVoyage, jours: int) -> DemandeVoyage:
    jours = max(1, min(int(jours), jeu_nlu.DUREE_MAX_JOURS))
    return _avec(d, duree_jours=jours, nb_nuits=jours - 1)  # convention d'équipe : N jours = N − 1 nuits


def _budget(d: DemandeVoyage, valeur: str | float) -> DemandeVoyage:
    if valeur == "sans_limite":
        return _avec(d, budget_illimite=True, budget_montant=None, budget_devise=None)
    return _avec(d, budget_montant=float(valeur), budget_devise="TND", budget_illimite=False)


def _deplacement(d: DemandeVoyage, choix: str) -> DemandeVoyage:
    if choix == "a_pied":
        return _avec(d, **{"besoins_transport.voiture": "non", "contraintes.niveau_marche_max": 3})
    if choix == "voiture":
        return _avec(d, **{"besoins_transport.voiture": "oui"})
    if choix == "taxi":
        return _avec(d, **{"besoins_transport.voiture": "non", "besoins_transport.transfert": "oui"})
    return _avec(d, **{"contraintes.niveau_marche_max": 1})  # peu_marcher


def _cuisine(d: DemandeVoyage, choix: list[str]) -> DemandeVoyage:
    retenus = [c for c in choix if c in q.CUISINES]
    if not retenus:
        return d
    activites = list(dict.fromkeys(d.activites_souhaitees + [q.CUISINES[c] for c in retenus]))
    preferences = list(dict.fromkeys(d.preferences + ["gastronomie"]))
    return _avec(d, activites_souhaitees=activites, preferences=preferences)


def _completer(d: DemandeVoyage, nouvelle: DemandeVoyage) -> DemandeVoyage:
    """Ajoute ce que la réponse libre a apporté en plus, sans écraser ce qui est déjà connu."""
    actuelle, apport = d.model_dump(), nouvelle.model_dump()
    for cle in ("destination", "date_debut", "duree_jours", "nb_nuits", "budget_montant", "budget_devise",
                "nb_voyageurs", "nb_adultes", "nb_enfants", "type_voyage", "ville_depart"):
        if actuelle.get(cle) is None and apport.get(cle) is not None:
            actuelle[cle] = apport[cle]
    if apport.get("budget_illimite") and actuelle.get("budget_montant") is None:
        actuelle["budget_illimite"] = True
    for cle in ("preferences", "activites_souhaitees", "autres_villes"):
        actuelle[cle] = list(dict.fromkeys(actuelle[cle] + apport[cle]))
    for cle in ("vol", "voiture", "transfert"):
        if actuelle["besoins_transport"][cle] == "indifferent":
            actuelle["besoins_transport"][cle] = apport["besoins_transport"][cle]
    if actuelle["contraintes"]["niveau_marche_max"] is None:
        actuelle["contraintes"]["niveau_marche_max"] = apport["contraintes"]["niveau_marche_max"]
    if actuelle.get("ville_depart") is not None and actuelle["ville_depart"] == actuelle.get("destination"):
        actuelle["ville_depart"] = None
    return DemandeVoyage.model_validate(actuelle)


async def appliquer(d: DemandeVoyage, champ: str, r: ReponseClient, etat: EtatDialogue, reference: date,
                    client_llm: Any) -> tuple[DemandeVoyage, str | None]:
    """→ (demande mise à jour, méthode utilisée pour une réponse libre ou None)."""
    methode = None
    choix = r.choix or []
    if champ in ("destination", "ville_depart") and r.ville:
        if champ == "destination" and r.ville not in jeu_nlu.VILLES_CATALOGUE:
            raise ErreurDialogue(f"destination hors catalogue : {r.ville}")
        d = _avec(d, **{champ: r.ville})
    elif champ == "date_debut" and r.date_choisie:
        d = _avec(d, date_debut=r.date_choisie)
    elif champ == "duree" and (r.nombre or choix):
        d = _duree(d, int(r.nombre or int(choix[0])))
    elif champ == "voyageurs" and (r.adultes or choix):
        adultes, enfants = (r.adultes or 0, r.enfants or 0) if r.adultes else (int(x) for x in choix[0].split("+"))
        d = _voyageurs(d, adultes, enfants)
    elif champ == "activites" and choix:
        themes = [c for c in choix if c in q.THEMES_ACTIVITES]
        d = _avec(d, preferences=list(dict.fromkeys(d.preferences + themes)))
    elif champ == "budget" and (r.sans_limite or r.nombre or choix):
        d = _budget(d, "sans_limite" if r.sans_limite else (r.nombre or choix[0]))
    elif champ == "deplacement" and choix:
        d = _deplacement(d, choix[0])
    elif champ == "cuisine" and choix:
        d = _cuisine(d, choix)
        if "aucune" in choix:
            etat.repondus.append("cuisine")
    if r.texte and r.texte.strip():
        texte = r.texte.strip()
        if champ == "cuisine":
            trouves = mots_trouves(texte, q.MOTS_CUISINE)
            d = _cuisine(d, trouves)
            if "aucune" in trouves:
                etat.repondus.append("cuisine")
        elif champ == "deplacement":
            trouves = mots_trouves(texte, q.MOTS_DEPLACEMENT)
            if trouves:
                d = _deplacement(d, trouves[0])
        comprise = await comprendre(texte, reference, client_llm=client_llm, methode="hybride",
                                    delai_s=settings.NLU_DELAI_LLM_S, priorite_regles=settings.NLU_PRIORITE_REGLES,
                                    schema_minimal=settings.NLU_SCHEMA_MINIMAL)
        methode = comprise.methode
        if not comprise.demande.hors_sujet:
            d = _completer(d, comprise.demande)
    return d, methode


# --------------------------------------------------------------------------- fin du dialogue


def valeurs_par_defaut(d: DemandeVoyage) -> tuple[DemandeVoyage, list[str]]:
    """Ce qu'il faut pour construire un itinéraire et qui manque encore : valeur par défaut annoncée."""
    poses = []
    if d.duree_jours is None:
        d, _ = _duree(d, DEFAUTS["duree"]), poses.append("duree")
    if d.nb_voyageurs is None and d.nb_adultes is None:
        d, _ = _voyageurs(d, *DEFAUTS["voyageurs"]), poses.append("voyageurs")
    if d.budget_montant is None and not d.budget_illimite:
        d, _ = _budget(d, DEFAUTS["budget"]), poses.append("budget")
    return d, poses


def recapitulatif(d: DemandeVoyage, par_defaut: list[str]) -> list[LigneRecapitulatif]:
    cuisine = [a for a in d.activites_souhaitees if a in q.CUISINES.values()]
    lignes = [
        ("destination", d.destination),
        ("ville_depart", d.ville_depart),
        ("date_debut", d.date_debut.isoformat() if d.date_debut else None),
        ("duree", d.duree_jours),
        ("voyageurs", {"adultes": d.nb_adultes, "enfants": d.nb_enfants or 0} if d.nb_adultes else d.nb_voyageurs),
        ("activites", [p for p in d.preferences if p != "gastronomie"]
         + [a for a in d.activites_souhaitees if a not in q.CUISINES.values()]),
        ("budget", "sans_limite" if d.budget_illimite else d.budget_montant),
        ("deplacement", {"voiture": d.besoins_transport.voiture, "transfert": d.besoins_transport.transfert,
                         "marche_max": d.contraintes.niveau_marche_max}),
        ("cuisine", cuisine),
    ]
    return [LigneRecapitulatif(champ=c, valeur=v, par_defaut=c in par_defaut) for c, v in lignes
            if v not in (None, [], "") or c in par_defaut]


async def tour(texte: str | None, destination_choisie: str | None, demande: DemandeVoyage | None,
               etat: EtatDialogue, reponse: ReponseClient | None, reference: date,
               client_llm: Any) -> ReponseTour:
    """Un tour de dialogue. Lève `ErreurDialogue` si l'alternance n'est pas respectée."""
    methodes: list[str] = []
    en_attente = etat.poses[-1] if etat.poses and not etat.termine else None
    if demande is None:  # premier tour : la demande libre du voyageur (et la destination choisie, s'il y en a une)
        if etat.poses or reponse is not None:
            raise ErreurDialogue("premier tour : pas de réponse attendue, seulement la demande")
        if not (texte and texte.strip()) and not destination_choisie:
            raise ErreurDialogue("premier tour : texte ou destination requis")
        demande = DemandeVoyage()
        if texte and texte.strip():
            comprise = await comprendre(texte, reference, client_llm=client_llm, methode="hybride",
                                        delai_s=settings.NLU_DELAI_LLM_S,
                                        priorite_regles=settings.NLU_PRIORITE_REGLES,
                                        schema_minimal=settings.NLU_SCHEMA_MINIMAL)
            methodes.append(comprise.methode)
            demande = comprise.demande if not comprise.demande.hors_sujet else DemandeVoyage(
                langue=comprise.demande.langue)
            demande = lire_gouts(demande, texte)
        if destination_choisie:
            if destination_choisie not in jeu_nlu.VILLES_CATALOGUE:
                raise ErreurDialogue(f"destination hors catalogue : {destination_choisie}")
            demande = _avec(demande, destination=destination_choisie)
    else:
        if etat.termine:
            raise ErreurDialogue("le dialogue est terminé : construire l'itinéraire")
        if en_attente is None or reponse is None:
            raise ErreurDialogue("une réponse à la question posée est attendue")
        if reponse.champ != en_attente:
            raise ErreurDialogue(f"réponse à « {reponse.champ} » alors que la question porte sur « {en_attente} »")
        avant = renseigne(en_attente, demande, etat)
        demande, methode = await appliquer(demande, en_attente, reponse, etat, reference, client_llm)
        if methode:
            methodes.append(methode)
        if not avant and not renseigne(en_attente, demande, etat):
            etat.incompris.append(en_attente)

    champ = prochain_champ(demande, etat)
    if champ is not None:
        question = construire_question(champ, etat)
        etat.poses.append(champ)
        etat.formats.append(question.format)
        return ReponseTour(demande=demande, etat=etat, question=question, termine=False, methodes=methodes)

    demande, par_defaut = valeurs_par_defaut(demande)
    etat.termine = True
    return ReponseTour(demande=demande, etat=etat, question=None, termine=True, methodes=methodes,
                       recapitulatif=recapitulatif(demande, par_defaut), par_defaut=par_defaut)
