"""Connecteur Duffel (lot 2) : offres de vols par l'API officielle, en mode test (jeton `duffel_test_`).

Une recherche (`POST /air/offer_requests?return_offers=true`) par ligne × date × classe déclarée dans
`source.configuration`, avec un passager adulte : le prix trouvé est donc le prix **par passager**, comme
`flights.prix`. Au plus une requête par `pause_s` secondes (≥ 1 s ; limite Duffel : 60 requêtes par minute) et
au plus `max_requetes` recherches par collecte.

Exemple de configuration (aucun secret : seulement le nom de la variable qui porte le jeton) :

    {"cle_env": "DUFFEL_TOKEN", "lignes": [["TUN", "DJE"], ["DJE", "TUN"]], "jours": [7, 14],
     "classes": ["economy"], "max_connexions": 1, "max_requetes": 12, "frequence_h": 6,
     "taux_change": {"date": "2026-12-01", "source": "BCT", "taux": {"EUR": …, "GBP": …, "USD": …}}}

Conversion d'une offre Duffel en `OffreNormalisee` (type `vol`) :
- `ref_externe` **stable** : l'`id` Duffel change à chaque recherche et expire en 15 à 30 min ; la référence
  est faite des segments (`ZZ1234|TUN|DJE|2026-12-10T08:00`, joints par `+`) et de la classe. Deux collectes du
  même vol donnent la même référence : le pipeline met à jour au lieu de créer un doublon ;
- plusieurs tarifs du même vol dans une collecte : seul le moins cher est gardé ;
- `valide_jusqu_au` = collecte + 2 × `frequence_h`, sans dépasser le départ (décision d'équipe : l'expiration
  Duffel, trop courte, est gardée dans `details.offre_expire_le`) ;
- `details` reprend les colonnes de `flights` (horaires en heure locale de l'aéroport, sans fuseau, comme
  `flights.depart_le`). Duffel ne donne pas le nombre de places : `places_disponibles` vaut
  `places_par_defaut` de la configuration (9 pour la source de test), avec `details.places_estimees = true`
  pour dire que ce nombre est une estimation Voyara et non une donnée de Duffel ; sans `places_par_defaut`,
  il vaut `None` (le pipeline du lot 1 en fait 0 et le vol est masqué) ;
- un vol avec plus de `max_connexions` correspondances est écarté (`Rejet`) : `flights` n'a pas de colonne
  d'escales, un vol avec correspondance y paraîtrait direct ;
- prix converti en DT avec les taux datés de la configuration, recopiés dans `details.taux_change`.

Une offre illisible ou dans une devise sans taux est écartée (`Rejet`) ; une recherche en échec fait échouer
toute la collecte (`ErreurCollecte`), de même qu'une collecte dont toutes les offres reçues sont invalides.
"""

import logging
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo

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
from app.collecte.contrat import OffreNormalisee, SourceDonnees
from app.collecte.erreurs import ConfigurationInvalide, ReponseInvalide
from app.lieux import AEROPORTS_REFERENCE

logger = logging.getLogger(__name__)

URL_OFFER_REQUESTS = "https://api.duffel.com/air/offer_requests"
VERSION_API = "v2"
PREFIXE_TEST = "duffel_test_"
NOM = "Duffel"


class ConfigDuffel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cle_env: str = Field("DUFFEL_TOKEN", min_length=1)
    lignes: list[tuple[str, str]] = Field(..., min_length=1)  # [origine, destination] en codes IATA
    jours: list[int] = Field(..., min_length=1)  # dates de départ : aujourd'hui + n jours
    classes: list[Literal["economy", "business"]] = Field(default_factory=lambda: ["economy"], min_length=1)
    max_connexions: int = Field(1, ge=0, le=1)  # 0 : vols directs ; 1 : une correspondance au plus
    max_requetes: int = Field(12, ge=1, le=60)
    pause_s: float = Field(1.0, ge=1.0)
    frequence_h: float = Field(6.0, gt=0)  # fréquence de la source (§3.2 : toutes les 6 h)
    supplier_timeout_ms: int = Field(10_000, ge=2_000, le=60_000)
    delai_s: float = Field(20.0, gt=0)
    taux_change: TauxChange
    places_par_defaut: int | None = Field(None, ge=1, le=500)  # Duffel ne donne pas les places : estimation
    autoriser_production: bool = False

    @field_validator("lignes")
    @classmethod
    def _lignes_iata(cls, lignes: list[tuple[str, str]]) -> list[tuple[str, str]]:
        sortie = []
        for origine, destination in lignes:
            o, d = origine.strip().upper(), destination.strip().upper()
            if not (len(o) == len(d) == 3 and o.isalpha() and d.isalpha()):
                raise ValueError(f"ligne {origine} → {destination} : codes IATA à 3 lettres attendus")
            if o == d:
                raise ValueError(f"ligne {o} → {d} : origine et destination identiques")
            sortie.append((o, d))
        return sortie

    @field_validator("jours")
    @classmethod
    def _jours_futurs(cls, jours: list[int]) -> list[int]:
        if any(not 1 <= j <= 330 for j in jours):
            raise ValueError("chaque jour doit être entre 1 et 330 (aujourd'hui + n jours)")
        return jours

    @model_validator(mode="after")
    def _bornes(self) -> "ConfigDuffel":
        nb = len(self.lignes) * len(self.jours) * len(self.classes)
        if nb > self.max_requetes:
            raise ValueError(f"{nb} recherches demandées (lignes × jours × classes) pour max_requetes = "
                             f"{self.max_requetes}")
        if self.delai_s * 1000 <= self.supplier_timeout_ms:
            raise ValueError("delai_s doit dépasser supplier_timeout_ms (le délai Duffel doit expirer avant le nôtre)")
        return self


@dataclass(frozen=True)
class _Segment:
    numero: str
    origine: str
    destination: str
    depart: datetime  # heure locale de l'aéroport, sans fuseau
    arrivee: datetime
    fuseau_origine: str
    compagnie_operante: str | None
    classe_duffel: str | None


class ConnecteurDuffel:
    """Connecteur du canal `api` pour Duffel. Conforme au contrat `Connecteur` (lot 1)."""

    canal: Literal["api"] = "api"

    def __init__(
        self,
        transport: httpx.BaseTransport | None = None,
        lire_cle: Callable[[str], SecretStr] = lire_cle_env,
        maintenant: Callable[[], datetime] = maintenant_tunis,
        attendre: Attendre = time.sleep,
        aeroports: Iterable[dict[str, str]] = AEROPORTS_REFERENCE,
        observer_reponse: Callable[[dict[str, Any]], None] | None = None,
    ):
        self._transport = transport
        self._lire_cle = lire_cle
        self._maintenant = maintenant
        self._attendre = attendre
        self._aeroports = {a["code_iata"]: a for a in aeroports}
        self._observer = observer_reponse  # essai manuel : enregistrement d'une réponse (scripts/)

    def collecter(self, source: SourceDonnees) -> list[OffreNormalisee]:
        return self.collecter_detaille(source).offres

    def collecter_detaille(self, source: SourceDonnees) -> ResultatConnecteur:
        cfg = lire_configuration(ConfigDuffel, source)
        jeton = self._lire_cle(cfg.cle_env)
        mode_test = jeton.get_secret_value().startswith(PREFIXE_TEST)
        if not mode_test and not cfg.autoriser_production:
            raise ConfigurationInvalide(f"{NOM} : la variable {cfg.cle_env} ne porte pas un jeton de test "
                                        f"(préfixe {PREFIXE_TEST}) ; mode production non autorisé par la "
                                        f"configuration (autoriser_production)")
        collecte_le = self._maintenant()
        recherches = [(o, d, collecte_le.date() + timedelta(days=j), c)
                      for (o, d) in cfg.lignes for j in cfg.jours for c in cfg.classes]
        entetes = {"Authorization": f"Bearer {jeton.get_secret_value()}", "Duffel-Version": VERSION_API,
                   "Accept": "application/json", "Accept-Encoding": "gzip"}

        resultat = ResultatConnecteur()
        par_ref: dict[str, OffreNormalisee] = {}
        indice = 0
        with creer_client(self._transport, cfg.delai_s, entetes) as client:
            for n, (origine, destination, jour, classe) in enumerate(recherches):
                if n:
                    self._attendre(cfg.pause_s)
                corps = appeler(client, NOM, "POST", URL_OFFER_REQUESTS,
                                params={"return_offers": "true", "supplier_timeout": cfg.supplier_timeout_ms},
                                json={"data": {
                                    "slices": [{"origin": origine, "destination": destination,
                                                "departure_date": jour.isoformat()}],
                                    "passengers": [{"type": "adult"}],
                                    "cabin_class": classe,
                                    "max_connections": cfg.max_connexions}})
                resultat.requetes += 1
                if self._observer is not None:
                    self._observer(corps)
                offres = lire_chemin(corps, "data.offers")
                if not isinstance(offres, list):
                    raise ReponseInvalide(f"{NOM} : champ data.offers absent ou qui n'est pas une liste "
                                          f"(recherche {origine} → {destination} du {jour:%d/%m/%Y})")
                for brute in offres:
                    try:
                        offre = self._convertir(brute, source, cfg, classe, collecte_le, mode_test)
                    except ValidationError as exc:
                        resultat.rejets.append(Rejet(indice, _id_offre(brute), motif_validation(exc)))
                    except KeyError as exc:
                        resultat.rejets.append(Rejet(indice, _id_offre(brute), f"champ absent : {exc}"))
                    except (TypeError, ValueError, IndexError) as exc:
                        resultat.rejets.append(Rejet(indice, _id_offre(brute), str(exc) or type(exc).__name__))
                    else:
                        actuelle = par_ref.get(offre.ref_externe)
                        if actuelle is None or offre.prix_dt < actuelle.prix_dt:
                            par_ref[offre.ref_externe] = offre
                    indice += 1

        resultat.offres = list(par_ref.values())
        verifier_tous_rejetes(resultat, NOM)
        logger.info("Collecte %s (source %s) : %d requête(s), %d offre(s) reçue(s), %d vol(s) retenu(s), "
                    "%d rejet(s), mode %s", NOM, source.id, resultat.requetes, indice, len(resultat.offres),
                    resultat.nb_rejets, "test" if mode_test else "production")
        return resultat

    # ------------------------------------------------------------------ conversion d'une offre

    def _fuseau(self, code: str, fuseau_duffel: str | None) -> str:
        fuseau = self._aeroports.get(code, {}).get("fuseau") or fuseau_duffel
        if not fuseau:
            raise ValueError(f"fuseau horaire inconnu pour l'aéroport {code}")
        return fuseau

    def _ville(self, aeroport: dict[str, Any]) -> str:
        code = aeroport["iata_code"]
        return (self._aeroports.get(code, {}).get("ville") or aeroport.get("city_name")
                or lire_chemin(aeroport, "city.name") or code)

    def _segment(self, seg: dict[str, Any]) -> _Segment:
        origine, destination = seg["origin"], seg["destination"]
        fuseau_o = self._fuseau(origine["iata_code"], origine.get("time_zone"))
        fuseau_d = self._fuseau(destination["iata_code"], destination.get("time_zone"))
        numero = f"{seg['marketing_carrier']['iata_code']}{seg['marketing_carrier_flight_number']}"
        return _Segment(
            numero=numero, origine=origine["iata_code"], destination=destination["iata_code"],
            depart=_heure_locale(seg["departing_at"], fuseau_o), arrivee=_heure_locale(seg["arriving_at"], fuseau_d),
            fuseau_origine=fuseau_o, compagnie_operante=lire_chemin(seg, "operating_carrier.name"),
            classe_duffel=lire_chemin(seg, "passengers.0.cabin_class"))

    def _convertir(self, brute: dict[str, Any], source: SourceDonnees, cfg: ConfigDuffel, classe: str,
                   collecte_le: datetime, mode_test: bool) -> OffreNormalisee:
        segments_bruts = brute["slices"][0]["segments"]
        if not segments_bruts:
            raise ValueError("offre sans segment")
        if len(segments_bruts) - 1 > cfg.max_connexions:
            raise ValueError(f"vol avec {len(segments_bruts) - 1} correspondance(s) alors que max_connexions = "
                             f"{cfg.max_connexions}")
        segments = [self._segment(s) for s in segments_bruts]
        premier, dernier = segments[0], segments[-1]

        montant, devise = float(brute["total_amount"]), str(brute["total_currency"])
        prix_dt = cfg.taux_change.en_dt(montant, devise)
        depart_absolu = premier.depart.replace(tzinfo=ZoneInfo(premier.fuseau_origine))
        if depart_absolu <= collecte_le:
            raise ValueError(f"vol déjà parti ({premier.depart:%d/%m/%Y %H:%M})")
        valide = min(collecte_le + timedelta(hours=2 * cfg.frequence_h), depart_absolu).astimezone(FUSEAU_TUNIS)

        compagnie = lire_chemin(brute, "owner.name") or premier.numero[:2]
        numero_vol = " + ".join(s.numero for s in segments)
        ref = "+".join(f"{s.numero}|{s.origine}|{s.destination}|{s.depart:%Y-%m-%dT%H:%M}" for s in segments)
        origine_brute = segments_bruts[0]["origin"]
        destination_brute = segments_bruts[-1]["destination"]
        ville_depart, ville_arrivee = self._ville(origine_brute), self._ville(destination_brute)
        operantes = list(dict.fromkeys(s.compagnie_operante for s in segments if s.compagnie_operante))
        details = {
            # Colonnes de `flights` (JSON : dates en ISO 8601, heure locale de l'aéroport, sans fuseau)
            "compagnie": compagnie,
            "numero_vol": numero_vol,
            "aeroport_depart": premier.origine,
            "aeroport_arrivee": dernier.destination,
            "ville_depart": ville_depart,
            "ville_arrivee": ville_arrivee,
            "depart_le": premier.depart.isoformat(),
            "arrivee_le": dernier.arrivee.isoformat(),
            "classe": classe,
            "places_disponibles": cfg.places_par_defaut,  # Duffel ne la donne pas : estimation de la source
            "places_estimees": cfg.places_par_defaut is not None,
            # Propres à Duffel
            "escales": len(segments) - 1,
            "segments": [{"numero": s.numero, "origine": s.origine, "destination": s.destination,
                          "depart_le": s.depart.isoformat(), "arrivee_le": s.arrivee.isoformat()} for s in segments],
            "compagnie_operante": " + ".join(operantes) or None,
            "classe_duffel": premier.classe_duffel,
            "offre_duffel_id": brute.get("id"),
            "offre_expire_le": brute.get("expires_at"),
            "montant_origine": montant,
            "devise_origine": devise.upper(),
            "taux_change": {"valeur": None if devise.upper() == "TND" else cfg.taux_change.taux[devise.upper()],
                            "date": cfg.taux_change.date.isoformat(), "source": cfg.taux_change.source},
            "mode_test": mode_test,
        }
        return OffreNormalisee(
            type_offre="vol", source_id=source.id, ref_externe=f"{ref}|{classe}", source_url=None,
            titre=f"{compagnie} {numero_vol} · {premier.origine} → {dernier.destination} · "
                  f"{premier.depart:%d/%m %H:%M}",
            ville=ville_arrivee, prix_dt=prix_dt, valide_jusqu_au=valide, details=details,
            collecte_le=collecte_le)


def _heure_locale(valeur: str, fuseau: str) -> datetime:
    """Horaire Duffel (`2026-12-10T08:00:00`, sans fuseau = heure locale) ; avec fuseau, ramené en local."""
    moment = datetime.fromisoformat(valeur)
    if moment.tzinfo is not None:
        moment = moment.astimezone(ZoneInfo(fuseau)).replace(tzinfo=None)
    return moment


def _id_offre(brute: Any) -> str | None:
    return brute.get("id") if isinstance(brute, dict) else None
