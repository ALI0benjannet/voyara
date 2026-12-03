"""Lecture des clés des sources (jeton Duffel, clés des API partenaires) : uniquement depuis l'environnement.

`sources_donnees.configuration` ne contient que **le nom** de la variable (ex. `"cle_env": "DUFFEL_TOKEN"`).
La valeur est cherchée dans l'environnement du processus, puis dans `services/catalog/.env` (pydantic-settings
lit ce fichier pour `Settings`, mais ne le copie pas dans `os.environ`). Elle est renvoyée en `SecretStr` :
`repr`, `str` et les journaux affichent `**********`.
"""

import os
from pathlib import Path

from dotenv import dotenv_values
from pydantic import SecretStr

from app.collecte.erreurs import CleAbsente

ENV_SERVICE = Path(__file__).resolve().parents[2] / ".env"


def lire_cle(nom_env: str, fichier_env: Path = ENV_SERVICE) -> SecretStr:
    """Valeur de la variable `nom_env`. Lève `CleAbsente` (message sans secret) si elle est vide ou absente."""
    valeur = os.environ.get(nom_env)
    if not (valeur and valeur.strip()) and fichier_env.is_file():
        valeur = dotenv_values(fichier_env).get(nom_env)
    if not (valeur and valeur.strip()):
        raise CleAbsente(f"clé absente : la variable {nom_env} n'est renseignée ni dans l'environnement "
                         f"ni dans services/catalog/.env")
    return SecretStr(valeur.strip())
