"""Connecteurs de la collecte (un par canal) : lot 2 = API officielles (Duffel, API partenaire générique)."""

from app.collecte.connecteurs.api_partenaire import ConnecteurApiPartenaire
from app.collecte.connecteurs.commun import Rejet, ResultatConnecteur
from app.collecte.connecteurs.duffel import ConnecteurDuffel

__all__ = ["ConnecteurApiPartenaire", "ConnecteurDuffel", "Rejet", "ResultatConnecteur"]
