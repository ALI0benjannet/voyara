from functools import lru_cache
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", case_sensitive=True, extra="ignore"
    )

    SERVICE_NAME: str = "gateway"
    PROJECT_NAME: str = "Voyara API Gateway"
    ENVIRONMENT: str = "development"

    AUTH_SERVICE_URL: str = "http://127.0.0.1:8001"
    CATALOG_SERVICE_URL: str = "http://127.0.0.1:8002"
    BOOKING_SERVICE_URL: str = "http://127.0.0.1:8003"
    PAYMENT_SERVICE_URL: str = "http://127.0.0.1:8004"
    REVIEW_SERVICE_URL: str = "http://127.0.0.1:8005"
    NOTIFICATION_SERVICE_URL: str = "http://127.0.0.1:8006"
    ADMIN_SERVICE_URL: str = "http://127.0.0.1:8007"
    AI_SERVICE_URL: str = "http://127.0.0.1:8008"  # moteur IA (ADR-007)

    CORS_ORIGINS: List[str] = ["http://localhost:5173"]

    PROXY_TIMEOUT_SECONDS: float = 30.0

    # Routes relayées EN FLUX (Server-Sent Events) au lieu d'être mises en tampon : la réponse de
    # l'agent (étape 8, lot A3) arrive morceau par morceau et peut durer plus de 30 s.
    PROXY_PREFIXES_FLUX: List[str] = ["/api/ai/agent/messages"]
    # Délai maximal entre deux morceaux (le service ai envoie un « : ping » toutes les 15 s).
    PROXY_FLUX_DELAI_LECTURE_S: float = 60.0
    # Durée maximale d'un flux complet (au-delà, le gateway coupe) ; le service ai s'arrête à 170 s.
    PROXY_FLUX_DUREE_MAX_S: float = 180.0


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
