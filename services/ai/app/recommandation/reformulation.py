"""Reformulation FACULTATIVE des raisons par le LLM (route séparée, jamais sur le chemin de
`/recommander`, qui reste sous la seconde).

Le LLM ne reçoit que les phrases déjà générées par les modèles de phrases ; il ne peut que les
rendre plus naturelles. Garde-fous, sinon on revient aux phrases d'origine (`repli = true`) :
- délai (`RECO_DELAI_REFORMULATION_S`, sous les 30 s du gateway) ;
- même nombre de phrases ;
- mêmes nombres (prix, distances, niveaux, horaires) : aucun fait ajouté, retiré ou modifié ;
- aucune phrase vide ni démesurée.
Le métier n'appelle que `ClientLLM.generer` (LLM_PROVIDER=ollama sur ce poste : aucun appel payant).
"""

import asyncio
import re
import time
from collections import Counter
from typing import Any

from app.llm.base import ErreurLLM, Message

NOMS_LANGUES = {"fr": "français", "en": "anglais", "ar": "arabe"}
_NOMBRE = re.compile(r"\d+(?:[.,:]\d+)?")
MAX_TOKENS = 600


_CHIFFRES_ARABES = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫", "01234567890123456789.")


def nombres(texte: str) -> Counter:
    """Nombres d'un texte, virgule décimale ramenée au point (« 3,5 » = « 3.5 ») et chiffres
    arabo-indiens ramenés aux chiffres occidentaux (« ٢٠ » = « 20 »)."""
    return Counter(n.replace(",", ".") for n in _NOMBRE.findall(texte.translate(_CHIFFRES_ARABES)))


def verifier(origine: list[str], proposition: Any) -> str | None:
    """Motif de rejet, ou None si la reformulation est acceptable."""
    if not isinstance(proposition, list) or not all(isinstance(p, str) for p in proposition):
        return "sortie sans liste de phrases"
    if len(proposition) != len(origine):
        return "nombre de phrases différent"
    for avant, apres in zip(origine, proposition):
        if not apres.strip():
            return "phrase vide"
        if len(apres) > 2 * len(avant) + 60:
            return "phrase trop longue"
        if nombres(avant) != nombres(apres):
            return "un nombre a changé"
    return None


def schema(nb: int) -> dict[str, Any]:
    return {"type": "object", "properties": {"phrases": {"type": "array", "items": {"type": "string"},
                                                          "minItems": nb, "maxItems": nb}},
            "required": ["phrases"], "additionalProperties": False}


def messages(langue: str, phrases: list[str]) -> tuple[str, list[Message]]:
    systeme = (
        f"Tu reformules des raisons de recommandation touristique en {NOMS_LANGUES[langue]}, pour qu'elles "
        "sonnent naturelles et chaleureuses. Règles strictes : une phrase reformulée par phrase reçue, dans le "
        "même ordre ; garde exactement les mêmes nombres, prix, unités, horaires et noms propres ; n'ajoute "
        "aucune information ; réponds uniquement en JSON {\"phrases\": [...]}.")
    corps = "\n".join(f"{i}. {p}" for i, p in enumerate(phrases, 1))
    return systeme, [Message(role="user", contenu=corps)]


async def reformuler(client_llm: Any, langue: str, phrases: list[str], delai_s: float) -> dict[str, Any]:
    debut = time.perf_counter()

    def repli(motif: str, provider: str | None = None) -> dict[str, Any]:
        return {"langue": langue, "phrases": phrases, "repli": True, "motif": motif, "provider": provider,
                "latence_ms": round((time.perf_counter() - debut) * 1000)}

    if client_llm is None:
        return repli("LLM non configuré")
    systeme, msgs = messages(langue, phrases)
    try:
        reponse = await asyncio.wait_for(
            client_llm.generer(msgs, systeme=systeme, schema_sortie=schema(len(phrases)), max_tokens=MAX_TOKENS,
                               usage="reco_reformulation"), timeout=delai_s)
    except TimeoutError:
        return repli(f"délai de {delai_s:.0f} s dépassé")
    except ErreurLLM as exc:
        return repli(f"LLM indisponible ({type(exc).__name__})")
    donnees = reponse.donnees if isinstance(reponse.donnees, dict) else {}
    proposition = donnees.get("phrases")
    motif = verifier(phrases, proposition)
    if motif:
        return repli(motif, reponse.provider)
    return {"langue": langue, "phrases": [p.strip() for p in proposition], "repli": False, "motif": None,
            "provider": reponse.provider, "latence_ms": round((time.perf_counter() - debut) * 1000)}
