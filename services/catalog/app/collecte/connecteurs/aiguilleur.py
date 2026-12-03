"""Aiguilleur du canal « api » (lot 2) : un seul connecteur enregistré pour le canal, plusieurs API derrière.

Le planificateur du lot 1 enregistre **un connecteur par canal** (`enregistrer_connecteur`). Duffel et l'API
partenaire générique sont tous deux du canal `api` : `ConnecteurApi` est enregistré pour ce canal et choisit le
bon connecteur d'après la clé `connecteur` de `source.configuration` :

    {"connecteur": "duffel", "cle_env": "DUFFEL_TOKEN", "lignes": [["TUN", "DJE"]], …}
    {"connecteur": "api_partenaire", "url": "https://…", "type_offre": "sejour", …}

La clé `connecteur` est retirée avant de passer la source au connecteur choisi (leurs configurations refusent
tout champ inconnu). Clé absente ou valeur inconnue → `ConfigurationInvalide` : la collecte se termine en
`erreur` avec ce message, rien n'est publié.

Contrôle en plus pour Duffel : si la source porte `frequence_min` (registre `sources_donnees`), elle doit
valoir `frequence_h × 60` (la validité des offres est calculée sur `frequence_h`).
"""

from typing import Literal

from pydantic import BaseModel

from app.collecte.connecteurs.api_partenaire import (
    ConfigApiPartenaire,
    ConnecteurApiPartenaire,
)
from app.collecte.connecteurs.commun import ResultatConnecteur, lire_configuration
from app.collecte.connecteurs.duffel import ConfigDuffel, ConnecteurDuffel
from app.collecte.contrat import OffreNormalisee, SourceDonnees, SourceDonneesSimple
from app.collecte.erreurs import ConfigurationInvalide

CLE_CONNECTEUR = "connecteur"
MODELES_CONFIGURATION: dict[str, type[BaseModel]] = {"duffel": ConfigDuffel, "api_partenaire": ConfigApiPartenaire}


def nom_connecteur(source: SourceDonnees) -> str:
    """Valeur de la clé `connecteur` ; `ConfigurationInvalide` si elle est absente ou inconnue."""
    nom = (source.configuration or {}).get(CLE_CONNECTEUR)
    attendus = ", ".join(f"« {n} »" for n in MODELES_CONFIGURATION)
    if not nom:
        raise ConfigurationInvalide(f"source « {source.nom} » (canal api) : clé « {CLE_CONNECTEUR} » absente de "
                                    f"la configuration (attendu : {attendus})")
    if nom not in MODELES_CONFIGURATION:
        raise ConfigurationInvalide(f"source « {source.nom} » (canal api) : connecteur « {nom} » inconnu "
                                    f"(attendu : {attendus})")
    return nom


def source_pour_connecteur(source: SourceDonnees) -> SourceDonneesSimple:
    """Copie de la source sans la clé `connecteur` (mêmes id, nom et canal)."""
    configuration = {k: v for k, v in (source.configuration or {}).items() if k != CLE_CONNECTEUR}
    return SourceDonneesSimple(id=source.id, nom=source.nom, canal=source.canal, configuration=configuration)


def verifier_source(source: SourceDonnees, frequence_min: float | None = None) -> str:
    """Valide la configuration d'une source API sans rien appeler ; renvoie le nom du connecteur.
    Utilisé avant chaque collecte et par `scripts/sources_api.py` à l'enregistrement. `frequence_min` : celle
    du registre (par défaut, l'attribut de la source s'il existe)."""
    nom = nom_connecteur(source)
    cfg = lire_configuration(MODELES_CONFIGURATION[nom], source_pour_connecteur(source))
    if frequence_min is None:
        frequence_min = getattr(source, "frequence_min", None)
    if nom == "duffel" and frequence_min is not None and abs(cfg.frequence_h * 60 - frequence_min) > 1e-6:
        raise ConfigurationInvalide(f"source « {source.nom} » : frequence_min = {frequence_min} alors que "
                                    f"frequence_h = {cfg.frequence_h:g} (attendu : {cfg.frequence_h * 60:g} min)")
    return nom


class ConnecteurApi:
    """Connecteur du canal `api` enregistré auprès du planificateur : aiguille vers Duffel ou l'API partenaire."""

    canal: Literal["api"] = "api"

    def __init__(self, duffel: ConnecteurDuffel | None = None,
                 api_partenaire: ConnecteurApiPartenaire | None = None):
        self.connecteurs = {"duffel": duffel or ConnecteurDuffel(),
                            "api_partenaire": api_partenaire or ConnecteurApiPartenaire()}

    def collecter(self, source: SourceDonnees) -> list[OffreNormalisee]:
        return self.collecter_detaille(source).offres

    def collecter_detaille(self, source: SourceDonnees) -> ResultatConnecteur:
        nom = verifier_source(source)
        return self.connecteurs[nom].collecter_detaille(source_pour_connecteur(source))
