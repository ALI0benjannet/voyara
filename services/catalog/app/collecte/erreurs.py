"""Erreurs d'une collecte (lot 2) : toute erreur qui empêche de lire une source entière.

Règle commune aux connecteurs : une `ErreurCollecte` levée par `collecter()` signifie que **rien** n'est
renvoyé. Le pipeline du lot 1 marque alors la collecte en échec (statut + message) et ne publie aucune offre :
jamais de collecte publiée à moitié. Un élément isolé invalide n'est pas une `ErreurCollecte` : il est écarté
avec son motif (`connecteurs.commun.Rejet`).

Les messages sont en français, destinés à l'admin (page « Collectes » du lot 5). Ils ne contiennent **jamais**
de secret : seulement le nom de la variable d'environnement qui porte la clé.
"""


class ErreurCollecte(Exception):
    """La source n'a pas pu être lue : collecte en échec, aucune offre publiée."""


class ConfigurationInvalide(ErreurCollecte):
    """`configuration` de la source incomplète ou incohérente (détectée avant tout appel réseau)."""


class CleAbsente(ErreurCollecte):
    """La variable d'environnement qui doit porter la clé n'est pas renseignée."""


class AuthentificationRefusee(ErreurCollecte):
    """La source refuse la clé (HTTP 401 ou 403)."""


class QuotaAtteint(ErreurCollecte):
    """Limite de requêtes atteinte (HTTP 429). `reprise` : heure de reprise annoncée par la source, si connue."""

    def __init__(self, message: str, reprise: str | None = None):
        super().__init__(message)
        self.reprise = reprise


class DelaiDepasse(ErreurCollecte):
    """La source n'a pas répondu dans le délai."""


class SourceIndisponible(ErreurCollecte):
    """Connexion impossible ou erreur du serveur de la source (HTTP 5xx)."""


class RequeteRefusee(ErreurCollecte):
    """La source refuse la requête (autre HTTP 4xx) : paramètres de recherche ou configuration à revoir."""


class ReponseInvalide(ErreurCollecte):
    """Réponse illisible : pas du JSON, structure inattendue, ou tous les éléments reçus sont invalides."""
