"""Fournisseur Groq (API compatible OpenAI), utilisé UNIQUEMENT au niveau gratuit.

- appels HTTP directs (`httpx`, comme Ollama) vers `/openai/v1/chat/completions` : aucune dépendance de
  plus, `httpx.MockTransport` dans les tests ;
- sortie structurée : `response_format = json_schema` (`strict: true` quand le schéma le permet : tous les
  champs requis et `additionalProperties: false` partout) ; Groq ne combine pas sortie structurée et outils,
  ce que le métier ne fait pas (la NLU n'a que le schéma, l'agent que les outils) ;
- outils au format « function », `tool_choice: auto` ; les arguments arrivent en chaîne JSON ;
- raisonnement : `reasoning_effort` au minimum du modèle (gpt-oss : `low`, qui ne se désactive pas ;
  qwen3 : `none`), raisonnement non renvoyé (`include_reasoning: false`). Les jetons de raisonnement de
  gpt-oss comptent dans la sortie : `max_completion_tokens` reçoit une marge pour eux ;
- 429 (quota du niveau gratuit) → `LLMLimiteDebit` après au plus UNE nouvelle tentative si `retry-after`
  est court ; la fabrique bascule alors sur Ollama (mode `auto`), jamais d'erreur 500 ;
- **garde-fou du niveau gratuit** : si les en-têtes de limite annoncent plus de `tpm_max_gratuit` jetons
  par minute (plan payant), le fournisseur se coupe pour la durée du processus ;
- la clé n'apparaît dans aucun message d'erreur, aucun log ni aucune représentation de l'objet ;
- coût journalisé : 0 (niveau gratuit).

Limites vérifiées le 03/12/2026 (en-têtes d'un appel réel, plan gratuit) : 1 000 requêtes par jour et
8 000 jetons par minute par modèle ; la documentation ajoute 30 requêtes par minute et 200 000 jetons par jour.
"""

import asyncio
import json
import logging
import re
import time
from collections.abc import Awaitable, Callable
from typing import Any

import httpx

from app.llm.base import (
    AppelOutil,
    LLMCleAbsente,
    LLMIndisponible,
    LLMLimiteDebit,
    LLMProvider,
    LLMRefus,
    LLMRequeteInvalide,
    LLMSortieInvalide,
    Message,
    Outil,
    ReponseLLM,
)

logger = logging.getLogger(__name__)

URL_GROQ = "https://api.groq.com/openai/v1"
LONGUEUR_MAX_MESSAGE = 200
# Codes d'erreur 400 qui signalent une sortie mal formée du MODÈLE (et non une requête fausse) : traités
# comme une sortie invalide, que la NLU remplace par les règles.
CODES_SORTIE_INVALIDE = ("tool_use_failed", "json_validate_failed", "output_parse_failed")


def outil_vers_groq(outil: Outil) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {"name": outil.nom, "description": outil.description, "parameters": outil.schema},
    }


def schema_strict_possible(schema: Any) -> bool:
    """Vrai si le mode strict de Groq accepte le schéma : chaque objet déclare `properties`, les rend
    toutes obligatoires et interdit les autres (`additionalProperties: false`)."""
    if isinstance(schema, list):
        return all(schema_strict_possible(s) for s in schema)
    if not isinstance(schema, dict):
        return True
    if schema.get("type") == "object" or "properties" in schema:
        proprietes = schema.get("properties") or {}
        if schema.get("additionalProperties") is not False or set(schema.get("required") or []) != set(proprietes):
            return False
    return all(schema_strict_possible(v) for k, v in schema.items() if k not in ("enum", "const", "required"))


def _secondes(valeur: str | None) -> float | None:
    """`retry-after` (« 7 », « 7.5 ») ou délai de remise à zéro (« 2m59.56s », « 7.66s », « 120ms »)."""
    if not valeur:
        return None
    try:
        return float(valeur)
    except ValueError:
        pass
    total, trouve = 0.0, False
    for nombre, unite in re.findall(r"([\d.]+)(ms|h|m|s)", valeur):
        trouve = True
        total += float(nombre) * {"ms": 0.001, "s": 1, "m": 60, "h": 3600}[unite]
    return total if trouve else None


def _entier(valeur: str | None) -> int | None:
    try:
        return int(valeur) if valeur is not None else None
    except ValueError:
        return None


class GroqProvider(LLMProvider):
    nom = "groq"

    def __init__(
        self,
        api_key: str | None,
        modele: str,
        timeout_s: float = 20.0,
        attente_429_max_s: float = 3.0,
        raisonnement: str | None = None,
        marge_raisonnement: int = 256,
        exiger_gratuit: bool = True,
        tpm_max_gratuit: int = 30000,
        url: str = URL_GROQ,
        transport: httpx.AsyncBaseTransport | None = None,
        dormir: Callable[[float], Awaitable[Any]] = asyncio.sleep,
    ):
        # Attribut « privé » (nom brouillé par Python) : jamais affiché par `repr` ni par `vars()` lisible.
        self.__cle = (api_key or "").strip() or None
        self._modele = modele
        self.timeout_s = timeout_s
        self.attente_429_max_s = attente_429_max_s
        self.raisonnement = raisonnement or None
        self.marge_raisonnement = marge_raisonnement
        self.exiger_gratuit = exiger_gratuit
        self.tpm_max_gratuit = tpm_max_gratuit
        self.url = url.rstrip("/")
        self.transport = transport  # httpx.MockTransport dans les tests
        self._dormir = dormir
        # Coupure du garde-fou (plan payant détecté) et dernières limites lues (pour les bancs et /health).
        self.hors_gratuit = False
        self.dernieres_limites: dict[str, Any] = {}
        # Compteurs du processus : 429 reçues, nouvelles tentatives après attente, attente cumulée (ms).
        self.nb_429 = 0
        self.nb_reprises_429 = 0
        self.attente_429_ms = 0

    def __repr__(self) -> str:
        return f"GroqProvider(modele={self._modele!r}, cle_presente={self.cle_presente})"

    @property
    def modele(self) -> str:
        return self._modele

    @property
    def cle_presente(self) -> bool:
        return self.__cle is not None

    # --- Requête -------------------------------------------------------------------------------------

    def _raisonneur(self) -> bool:
        """Modèles qui raisonnent toujours (jetons de raisonnement comptés dans la sortie)."""
        return self._modele.startswith("openai/gpt-oss")

    def effort_raisonnement(self) -> str | None:
        if self.raisonnement:
            return self.raisonnement
        if self._raisonneur():
            return "low"  # minimum de gpt-oss (le raisonnement ne se désactive pas)
        if self._modele.startswith("qwen/qwen3"):
            return "none"  # qwen3 sur Groq : raisonnement désactivé
        return None

    def construire_requete(
        self,
        messages: list[Message],
        systeme: str | None,
        outils: list[Outil] | None,
        schema_sortie: dict[str, Any] | None,
        max_tokens: int,
        temperature: float | None,
    ) -> dict[str, Any]:
        historique = [{"role": "system", "content": systeme}] if systeme else []
        historique += [{"role": m.role, "content": m.contenu} for m in messages]
        marge = self.marge_raisonnement if self._raisonneur() else 0
        requete: dict[str, Any] = {
            "model": self._modele,
            "messages": historique,
            "max_completion_tokens": max_tokens + marge,
            "stream": False,
        }
        if temperature is not None:
            requete["temperature"] = temperature
        effort = self.effort_raisonnement()
        if effort:
            requete["reasoning_effort"] = effort
            requete["include_reasoning"] = False
        if outils:
            requete["tools"] = [outil_vers_groq(o) for o in outils]
            requete["tool_choice"] = "auto"
        if schema_sortie:
            requete["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "sortie", "strict": schema_strict_possible(schema_sortie),
                                "schema": schema_sortie},
            }
        return requete

    # --- Appel ---------------------------------------------------------------------------------------

    def _lire_limites(self, entetes: httpx.Headers) -> None:
        limites = {
            "requetes_jour": _entier(entetes.get("x-ratelimit-limit-requests")),
            "requetes_restantes": _entier(entetes.get("x-ratelimit-remaining-requests")),
            "jetons_minute": _entier(entetes.get("x-ratelimit-limit-tokens")),
            "jetons_restants": _entier(entetes.get("x-ratelimit-remaining-tokens")),
            "remise_jetons_s": _secondes(entetes.get("x-ratelimit-reset-tokens")),
        }
        if any(v is not None for v in limites.values()):
            self.dernieres_limites = limites
        tpm = limites["jetons_minute"]
        if self.exiger_gratuit and tpm is not None and tpm > self.tpm_max_gratuit and not self.hors_gratuit:
            self.hors_gratuit = True
            logger.error("Groq : limite annoncée de %d jetons/minute (> %d) : plan payant probable, "
                         "fournisseur coupé (GROQ_EXIGER_GRATUIT)", tpm, self.tpm_max_gratuit)

    @staticmethod
    def _erreur_api(reponse: httpx.Response) -> tuple[str, str]:
        """(code, message) de l'erreur renvoyée par Groq, message tronqué."""
        try:
            erreur = (reponse.json() or {}).get("error") or {}
        except ValueError:
            return "", ""
        return str(erreur.get("code") or ""), str(erreur.get("message") or "")[:LONGUEUR_MAX_MESSAGE]

    async def _poster(self, requete: dict[str, Any]) -> httpx.Response:
        try:
            async with httpx.AsyncClient(timeout=self.timeout_s, transport=self.transport) as client:
                return await client.post(f"{self.url}/chat/completions", json=requete,
                                         headers={"Authorization": f"Bearer {self.__cle}"})
        # `from None` : l'exception httpx porte la requête, donc l'en-tête Authorization ; on ne la chaîne pas.
        except httpx.TimeoutException:
            raise LLMIndisponible("délai dépassé", self.nom) from None
        except httpx.HTTPError as exc:
            raise LLMIndisponible(f"Groq injoignable ({type(exc).__name__})", self.nom) from None

    async def generer(
        self,
        messages: list[Message],
        systeme: str | None = None,
        outils: list[Outil] | None = None,
        schema_sortie: dict[str, Any] | None = None,
        max_tokens: int = 16000,
        temperature: float | None = None,
    ) -> ReponseLLM:
        if not self.cle_presente:
            raise LLMCleAbsente("GROQ_API_KEY absente de la configuration", self.nom)
        if self.hors_gratuit:
            raise LLMCleAbsente("clé Groq hors niveau gratuit : fournisseur coupé", self.nom)
        requete = self.construire_requete(messages, systeme, outils, schema_sortie, max_tokens, temperature)
        debut = time.perf_counter()
        attente_ms = 0
        for tentative in (1, 2):
            reponse = await self._poster(requete)
            self._lire_limites(reponse.headers)
            if reponse.status_code != 429:
                break
            self.nb_429 += 1
            attente = _secondes(reponse.headers.get("retry-after"))
            reprise = tentative == 1 and attente is not None and attente <= self.attente_429_max_s
            # Une reprise réussie est journalisée « succes » dans llm_appels : ce log rend la 429 visible.
            logger.warning("Groq : 429 (limite du niveau gratuit, %s), retry-after %s s, %s", self._modele,
                           attente, "reprise après attente" if reprise else "pas de reprise")
            if reprise:
                self.nb_reprises_429 += 1
                await self._dormir(attente)
                attente_ms += round(attente * 1000)
                self.attente_429_ms += round(attente * 1000)
                continue
            delai = f", réessayer dans {attente:g} s" if attente is not None else ""
            raise LLMLimiteDebit(f"limite du niveau gratuit atteinte (429){delai}", self.nom, attente_s=attente)
        statut = reponse.status_code
        if statut in (401, 403):
            raise LLMCleAbsente(f"clé refusée par l'API ({statut})", self.nom)
        if statut == 498 or statut >= 500:
            raise LLMIndisponible(f"erreur serveur ({statut})", self.nom)
        if statut != 200:
            code, message = self._erreur_api(reponse)
            if statut == 400 and code in CODES_SORTIE_INVALIDE:
                raise LLMSortieInvalide(f"sortie du modèle refusée par Groq ({code})", self.nom)
            detail = f" : {code or message}" if code or message else ""
            raise LLMRequeteInvalide(f"requête refusée ({statut}){detail}", self.nom)
        latence_ms = round((time.perf_counter() - debut) * 1000)
        try:
            corps = reponse.json()
        except ValueError as exc:
            raise LLMIndisponible("réponse illisible", self.nom) from exc
        return self._normaliser(corps, schema_sortie, latence_ms, attente_ms)

    def _normaliser(self, corps: dict, schema_sortie: dict | None, latence_ms: int, attente_ms: int = 0) -> ReponseLLM:
        choix = (corps.get("choices") or [{}])[0]
        message = choix.get("message") or {}
        fin = choix.get("finish_reason")
        if fin == "content_filter":
            # Seul signal de refus exposé par l'API compatible OpenAI : jamais contourné par une bascule.
            raise LLMRefus("réponse filtrée par le fournisseur", self.nom, categorie="content_filter")
        texte = message.get("content") or ""
        appels = []
        for i, appel in enumerate(message.get("tool_calls") or []):
            fonction = appel.get("function") or {}
            arguments = fonction.get("arguments") or {}
            if isinstance(arguments, str):
                try:
                    arguments = json.loads(arguments) if arguments.strip() else {}
                except json.JSONDecodeError as exc:
                    raise LLMSortieInvalide("arguments d'outil illisibles", self.nom) from exc
            appels.append(AppelOutil(id=appel.get("id") or f"groq-{i}", nom=fonction.get("name", ""),
                                     arguments=arguments if isinstance(arguments, dict) else {}))
        donnees = None
        if schema_sortie and not appels:
            if fin == "length":
                raise LLMSortieInvalide("sortie tronquée (max_completion_tokens atteint)", self.nom)
            try:
                donnees = json.loads(texte)
            except json.JSONDecodeError as exc:
                raise LLMSortieInvalide("JSON invalide", self.nom) from exc
        usage = corps.get("usage") or {}
        details = usage.get("completion_tokens_details") or {}
        durees = {cle: round(float(usage[source]) * 1000, 1)
                  for source, cle in (("queue_time", "file_ms"), ("prompt_time", "prompt_ms"),
                                      ("completion_time", "generation_ms"))
                  if isinstance(usage.get(source), (int, float))}
        if attente_ms:
            durees["attente_429_ms"] = float(attente_ms)
        if isinstance(details.get("reasoning_tokens"), int):
            durees["jetons_raisonnement"] = float(details["reasoning_tokens"])
        return ReponseLLM(
            texte=texte,
            provider=self.nom,
            modele=corps.get("model") or self._modele,
            appels_outils=appels,
            donnees=donnees,
            tokens_entree=int(usage.get("prompt_tokens") or 0),
            tokens_sortie=int(usage.get("completion_tokens") or 0),
            latence_ms=latence_ms,
            cout_estime=0.0,
            raison_arret="tool_use" if appels else fin,
            blocs_bruts=[message],
            durees=durees or None,
        )
