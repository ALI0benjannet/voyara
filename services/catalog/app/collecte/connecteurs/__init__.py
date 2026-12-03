"""Connecteurs de la collecte (un par canal) : lot 2 = API officielles (Duffel, API partenaire générique),
réunies sous l'aiguilleur `ConnecteurApi` enregistré pour le canal « api »."""

from app.collecte.connecteurs.aiguilleur import ConnecteurApi
from app.collecte.connecteurs.api_partenaire import ConnecteurApiPartenaire
from app.collecte.connecteurs.commun import Rejet, ResultatConnecteur
from app.collecte.connecteurs.duffel import ConnecteurDuffel

__all__ = ["ConnecteurApi", "ConnecteurApiPartenaire", "ConnecteurDuffel", "Rejet", "ResultatConnecteur"]
