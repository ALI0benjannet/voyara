"""Connecteur générique « API partenaire » (lot 2) : toute offre fournie en JSON par l'API d'un partenaire.

Aucune règle propre à un partenaire dans le code : tout est décrit par `source.configuration`, par exemple

    {"url": "https://api.partenaire.tn/v1/offres", "cle_env": "PARTENAIRE_X_CLE",
     "entete_cle": "X-Api-Key", "prefixe_cle": "", "type_offre": "sejour", "chemin_liste": "data.offres",
     "pagination": {"type": "page", "parametre": "page", "max_pages": 20},
     "devise": "TND",
     "correspondance": {"ref_externe": "id", "titre": "nom", "prix_dt": "tarif.montant", "ville": "lieu.ville",
                        "prix_promo_dt": "promo.prix", "promo_debut": "promo.debut", "promo_fin": "promo.fin",
                        "valide_jusqu_au": "fin_validite"},
     "details": {"capacite": "capacite", "etoiles": "classement"}}

- `correspondance` : champ de `OffreNormalisee` → chemin pointé dans un élément (`a.b.0.c`) ; `ref_externe`,
  `titre` et `prix_dt` sont obligatoires ;
- `details` : nom du détail → chemin (champs propres au type : capacité, étoiles, horaires…) ;
- `pagination` : par numéro de page (arrêt sur une page vide) ou par curseur (`chemin_suivant`), bornée par
  `max_pages` (avertissement si la borne coupe la lecture) ;
- prix dans `devise` (ou la devise lue à `champ_devise`), convertis en DT avec `taux_change` s'ils ne sont pas
  en TND ; une date de validité sans fuseau est lue en heure de Tunis.

**Erreurs (décision d'équipe).** Un élément invalide est écarté avec son indice et son motif (`Rejet`), les
autres sont publiés, et le nombre de rejets est renvoyé (indicateurs du lot 6). La collecte échoue
(`ErreurCollecte`) seulement si une requête échoue, si la structure de la réponse est invalide, ou si tous les
éléments reçus sont invalides.
"""

import logging
import time
from collections.abc import Callable
from datetime import date, datetime
from typing import Any, Literal

import httpx
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    ValidationError,
    field_validator,
    model_validator,
)

from app.collecte.cles import lire_cle as lire_cle_env
from app.collecte.connecteurs.commun import (
    FUSEAU_TUNIS,
    Attendre,
    Rejet,
    ResultatConnecteur,
    TauxChange,
    appeler,
    creer_client,
    lire_chemin,
    lire_configuration,
    maintenant_tunis,
    motif_validation,
    verifier_tous_rejetes,
)
from app.collecte.contrat import OffreNormalisee, SourceDonnees, TypeOffre
from app.collecte.erreurs import ReponseInvalide

logger = logging.getLogger(__name__)

CHAMPS_CORRESPONDANCE = ("ref_externe", "titre", "prix_dt", "ville", "source_url", "prix_promo_dt",
                         "promo_debut", "promo_fin", "valide_jusqu_au")
CHAMPS_OBLIGATOIRES = ("ref_externe", "titre", "prix_dt")


class Pagination(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["page", "curseur"]
    parametre: str = Field("page", min_length=1)  # paramètre de requête qui porte la page ou le curseur
    depart: int = Field(1, ge=0)  # première page (type « page »)
    chemin_suivant: str | None = None  # chemin du curseur suivant dans la réponse (type « curseur »)
    max_pages: int = Field(20, ge=1, le=200)

    @model_validator(mode="after")
    def _curseur(self) -> "Pagination":
        if self.type == "curseur" and not self.chemin_suivant:
            raise ValueError("pagination par curseur sans chemin_suivant")
        return self


class ConfigApiPartenaire(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str
    parametres: dict[str, str | int] = Field(default_factory=dict)  # paramètres de requête fixes
    cle_env: str | None = None  # None : API sans clé
    entete_cle: str = Field("Authorization", min_length=1)
    prefixe_cle: str = "Bearer "
    type_offre: TypeOffre
    chemin_liste: str = ""  # vide : la réponse est elle-même la liste
    pagination: Pagination | None = None
    devise: str = Field("TND", min_length=3, max_length=3)
    champ_devise: str | None = None
    taux_change: TauxChange | None = None
    correspondance: dict[str, str]
    details: dict[str, str] = Field(default_factory=dict)
    pause_s: float = Field(1.0, ge=0)
    delai_s: float = Field(20.0, gt=0)

    @field_validator("url")
    @classmethod
    def _url_http(cls, url: str) -> str:
        if not url.startswith(("https://", "http://")):
            raise ValueError("adresse http(s) attendue")
        return url

    @field_validator("devise")
    @classmethod
    def _devise_majuscules(cls, devise: str) -> str:
        return devise.upper()

    @model_validator(mode="after")
    def _coherence(self) -> "ConfigApiPartenaire":
        inconnus = sorted(set(self.correspondance) - set(CHAMPS_CORRESPONDANCE))
        if inconnus:
            raise ValueError(f"correspondance : champ(s) inconnu(s) {', '.join(inconnus)}")
        manquants = [c for c in CHAMPS_OBLIGATOIRES if not self.correspondance.get(c)]
        if manquants:
            raise ValueError(f"correspondance : champ(s) obligatoire(s) absent(s) {', '.join(manquants)}")
        if self.devise != "TND" and self.taux_change is None:
            raise ValueError(f"devise {self.devise} sans taux_change")
        return self


class ConnecteurApiPartenaire:
    """Connecteur du canal `api` pour l'API JSON d'un partenaire. Conforme au contrat `Connecteur` (lot 1)."""

    canal: Literal["api"] = "api"

    def __init__(
        self,
        transport: httpx.BaseTransport | None = None,
        lire_cle: Callable[[str], SecretStr] = lire_cle_env,
        maintenant: Callable[[], datetime] = maintenant_tunis,
        attendre: Attendre = time.sleep,
    ):
        self._transport = transport
        self._lire_cle = lire_cle
        self._maintenant = maintenant
        self._attendre = attendre

    def collecter(self, source: SourceDonnees) -> list[OffreNormalisee]:
        return self.collecter_detaille(source).offres

    def collecter_detaille(self, source: SourceDonnees) -> ResultatConnecteur:
        cfg = lire_configuration(ConfigApiPartenaire, source)
        nom = f"API partenaire « {source.nom} »"
        entetes = {"Accept": "application/json"}
        if cfg.cle_env:
            entetes[cfg.entete_cle] = f"{cfg.prefixe_cle}{self._lire_cle(cfg.cle_env).get_secret_value()}"
        collecte_le = self._maintenant()
        pagination = cfg.pagination

        resultat = ResultatConnecteur()
        refs_vues: set[str] = set()
        indice = 0
        page = pagination.depart if pagination else None
        curseur: str | None = None
        with creer_client(self._transport, cfg.delai_s, entetes) as client:
            for n in range(pagination.max_pages if pagination else 1):
                if n:
                    self._attendre(cfg.pause_s)
                params: dict[str, Any] = dict(cfg.parametres)
                if pagination and pagination.type == "page":
                    params[pagination.parametre] = page
                elif pagination and curseur:
                    params[pagination.parametre] = curseur
                corps = appeler(client, nom, "GET", cfg.url, params=params)
                resultat.requetes += 1
                elements = lire_chemin(corps, cfg.chemin_liste) if cfg.chemin_liste else corps
                if not isinstance(elements, list):
                    lieu = f"le champ {cfg.chemin_liste}" if cfg.chemin_liste else "la réponse"
                    raise ReponseInvalide(f"{nom} : {lieu} n'est pas une liste (requête n° {n + 1})")
                for element in elements:
                    try:
                        offre = self._convertir(element, source, cfg, collecte_le, refs_vues)
                    except ValidationError as exc:
                        resultat.rejets.append(Rejet(indice, _ref(element, cfg), motif_validation(exc)))
                    except (TypeError, ValueError) as exc:
                        resultat.rejets.append(Rejet(indice, _ref(element, cfg), str(exc)))
                    else:
                        refs_vues.add(offre.ref_externe)
                        resultat.offres.append(offre)
                    indice += 1

                if pagination is None:
                    break
                if pagination.type == "page":
                    if not elements:
                        break
                    page = (page or 0) + 1
                else:
                    suivant = lire_chemin(corps, pagination.chemin_suivant or "")
                    if not suivant:
                        break
                    curseur = str(suivant)
            else:
                resultat.avertissements.append(f"{nom} : lecture arrêtée à max_pages = {pagination.max_pages} "
                                               f"(d'autres pages existent peut-être)")

        verifier_tous_rejetes(resultat, nom)
        logger.info("Collecte %s (source %s) : %d requête(s), %d élément(s), %d offre(s), %d rejet(s)",
                    nom, source.id, resultat.requetes, indice, len(resultat.offres), resultat.nb_rejets)
        return resultat

    def _convertir(self, element: Any, source: SourceDonnees, cfg: ConfigApiPartenaire, collecte_le: datetime,
                   refs_vues: set[str]) -> OffreNormalisee:
        if not isinstance(element, dict):
            raise TypeError("élément qui n'est pas un objet JSON")
        valeurs = {champ: lire_chemin(element, chemin) for champ, chemin in cfg.correspondance.items()}
        for champ in CHAMPS_OBLIGATOIRES:
            if valeurs.get(champ) in (None, ""):
                raise ValueError(f"champ « {champ} » absent (chemin {cfg.correspondance[champ]})")
        ref = str(valeurs["ref_externe"]).strip()
        if ref in refs_vues:
            raise ValueError(f"ref_externe {ref} en double dans la réponse")

        devise = str((lire_chemin(element, cfg.champ_devise) if cfg.champ_devise else None) or cfg.devise).upper()
        if devise != "TND" and cfg.taux_change is None:
            raise ValueError(f"devise {devise} sans taux de change dans la configuration")
        taux = cfg.taux_change

        def en_dt(valeur: Any, champ: str) -> float:
            montant = _nombre(valeur, champ)
            return round(montant, 3) if devise == "TND" else taux.en_dt(montant, devise)  # type: ignore[union-attr]

        prix_dt = en_dt(valeurs["prix_dt"], "prix_dt")
        promo = valeurs.get("prix_promo_dt")
        details = {nom: lire_chemin(element, chemin) for nom, chemin in cfg.details.items()}
        if devise != "TND":
            details |= {"montant_origine": _nombre(valeurs["prix_dt"], "prix_dt"), "devise_origine": devise,
                        "taux_change": {"valeur": taux.taux.get(devise), "date": taux.date.isoformat(),  # type: ignore[union-attr]
                                        "source": taux.source}}  # type: ignore[union-attr]
        return OffreNormalisee(
            type_offre=cfg.type_offre, source_id=source.id, ref_externe=ref,
            source_url=_texte(valeurs.get("source_url")), titre=str(valeurs["titre"]).strip(),
            ville=_texte(valeurs.get("ville")), prix_dt=prix_dt,
            prix_promo_dt=None if promo in (None, "") else en_dt(promo, "prix_promo_dt"),
            promo_debut=_date(valeurs.get("promo_debut"), "promo_debut"),
            promo_fin=_date(valeurs.get("promo_fin"), "promo_fin"),
            valide_jusqu_au=_moment(valeurs.get("valide_jusqu_au")),
            details=details, collecte_le=collecte_le)


def _nombre(valeur: Any, champ: str) -> float:
    if isinstance(valeur, bool):
        raise TypeError(f"{champ} : nombre attendu, reçu un booléen")
    if isinstance(valeur, int | float):
        return float(valeur)
    if isinstance(valeur, str):
        try:
            return float(valeur.strip().replace(",", "."))
        except ValueError:
            pass
    raise ValueError(f"{champ} : nombre attendu, reçu {valeur!r}")


def _date(valeur: Any, champ: str) -> date | None:
    if valeur in (None, ""):
        return None
    try:
        return date.fromisoformat(str(valeur)[:10])
    except ValueError:
        raise ValueError(f"{champ} : date AAAA-MM-JJ attendue, reçu {valeur!r}") from None


def _moment(valeur: Any) -> datetime | None:
    if valeur in (None, ""):
        return None
    try:
        moment = datetime.fromisoformat(str(valeur))
    except ValueError:
        raise ValueError(f"valide_jusqu_au : date ISO 8601 attendue, reçu {valeur!r}") from None
    return moment if moment.tzinfo else moment.replace(tzinfo=FUSEAU_TUNIS)


def _texte(valeur: Any) -> str | None:
    return None if valeur in (None, "") else str(valeur).strip()


def _ref(element: Any, cfg: ConfigApiPartenaire) -> str | None:
    if not isinstance(element, dict):
        return None
    valeur = lire_chemin(element, cfg.correspondance.get("ref_externe", ""))
    return None if valeur in (None, "") else str(valeur)
