from functools import lru_cache

from voyara_common.config import CommonSettings
from voyara_common.database import build_postgres_url


class Settings(CommonSettings):
    SERVICE_NAME: str = "catalog-service"
    PROJECT_NAME: str = "Voyara Catalog Service"

    POSTGRES_USER: str
    POSTGRES_PASSWORD: str
    POSTGRES_HOST: str = "localhost"
    POSTGRES_PORT: int = 5432
    POSTGRES_DB: str = "voyara_catalog"

    # Garde à la suppression d'activité : vérifie qu'aucune réservation n'existe
    BOOKING_SERVICE_URL: str = "http://127.0.0.1:8003"

    # Crée les tables au démarrage (dev). En production : Alembic.
    AUTO_CREATE_TABLES: bool = True

    # Collecte des offres (2e source de données, lot 1) : tâche de fond qui exécute les sources dont
    # l'heure est venue puis l'expiration. Désactivée par défaut en développement (lancement manuel
    # depuis l'admin). Scraping autorisé (lot 4) : délai entre deux requêtes vers un même site.
    COLLECTE_AUTO: bool = False
    COLLECTE_INTERVALLE_S: float = 60.0
    COLLECTE_DELAI_REQUETES_S: float = 5.0
    COLLECTE_DELAI_HTTP_S: float = 20.0
    # Robot identifié (nom + page de contact), envoyé à chaque requête de scraping.
    # ASCII uniquement : un en-tête HTTP n'accepte pas les accents.
    COLLECTE_USER_AGENT: str = "VoyaraBot/1.0 (+https://voyara.tn/robot; collecte d'offres pour Voyara)"

    @property
    def DATABASE_URL(self) -> str:
        return build_postgres_url(
            self.POSTGRES_USER,
            self.POSTGRES_PASSWORD,
            self.POSTGRES_HOST,
            self.POSTGRES_PORT,
            self.POSTGRES_DB,
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
