from functools import lru_cache

from voyara_common.config import CommonSettings
from voyara_common.database import build_postgres_url


class Settings(CommonSettings):
    SERVICE_NAME: str = "ai-service"
    PROJECT_NAME: str = "Voyara AI Service"
    # Préfixe public routé par le gateway (ADR-007) — distinct de /api/v1 des autres services.
    API_AI_PREFIX: str = "/api/ai"

    # Base dédiée `voyara_ai` dans le conteneur `postgres-ai` (pgvector, port hôte 5435)
    POSTGRES_USER: str
    POSTGRES_PASSWORD: str
    POSTGRES_HOST: str = "localhost"
    POSTGRES_PORT: int = 5435
    POSTGRES_DB: str = "voyara_ai"

    # Crée l'extension `vector` et les tables au démarrage (dev). En production : migrations.
    AUTO_CREATE_TABLES: bool = True

    # Sources de données ouvertes (sans clé)
    OVERPASS_URL: str = "https://overpass-api.de/api/interpreter"
    OPEN_METEO_URL: str = "https://api.open-meteo.com/v1/forecast"

    # Durée de validité du cache météo
    METEO_CACHE_HEURES: int = 6

    # Catalogue (routes /internal/* de l'étape 2-bis). 127.0.0.1 et non localhost :
    # sous Windows, localhost tente d'abord IPv6 (~2 s par appel, architecture.md §12 n° 13).
    CATALOG_SERVICE_URL: str = "http://127.0.0.1:8002"
    CATALOG_TIMEOUT_S: float = 5.0

    # --- Couche LLM hybride (étape 3) --------------------------------------
    # claude | ollama | auto (Claude, puis Ollama en cas de panne ou de clé absente)
    LLM_PROVIDER: str = "auto"
    # Secret : uniquement dans .env, jamais dans le code ni les rapports.
    ANTHROPIC_API_KEY: str | None = None
    CLAUDE_MODEL: str = "claude-sonnet-5-5"
    CLAUDE_EFFORT: str = "medium"  # low | medium | high | xhigh | max
    CLAUDE_TIMEOUT_S: float = 60.0
    # Peu de nouvelles tentatives : en mode auto, mieux vaut basculer vite sur Ollama.
    CLAUDE_MAX_RETRIES: int = 1
    # Repli côté serveur quand un classifieur de sécurité refuse (bêta, Claude API).
    CLAUDE_FALLBACKS: bool = True
    OLLAMA_URL: str = "http://127.0.0.1:11434"
    OLLAMA_MODEL: str = "qwen2.5:3b"  # 7b : ~4,4 Go de RAM, trop pour un poste 8 Go
    OLLAMA_TIMEOUT_S: float = 180.0  # un 7B sur CPU peut prendre plusieurs dizaines de secondes
    # Modèle gardé en mémoire après chaque appel (défaut d'Ollama : 5 min). Vide : défaut d'Ollama.
    OLLAMA_KEEP_ALIVE: str | None = "30m"
    # Options envoyées à chaque appel (banc LLM, 02/12/2026). Vide = défaut d'Ollama. Une seule valeur
    # pour tous les usages : changer num_ctx ou num_thread d'un appel à l'autre recharge le modèle.
    # num_ctx 3072 = règle « 1,1 × (plus gros prompt + sortie) » : « Ollama seul » 1 955 + 700 tokens.
    OLLAMA_NUM_CTX: int | None = 3072
    # Défaut d'Ollama gardé : 4 threads ne gagnent que 4,8 % (< 5 %) sur 10 demandes de validation.
    OLLAMA_NUM_THREAD: int | None = None

    # --- Module 1, compréhension (étape 4) ---------------------------------
    # Délai du LLM pour POST /api/ai/comprendre, au-delà : réponse des règles seules. Inférieur au
    # délai du gateway (PROXY_TIMEOUT_SECONDS = 30 s) pour ne jamais finir en 504.
    NLU_DELAI_LLM_S: float = 25.0
    # Variante B (pistes NLU) : type de voyage et niveau de marche par les règles seules. Retenue le
    # 28/11/2026 sur le jeu de validation (critère fixé avant la mesure) : F1 macro 0,837 contre 0,831,
    # type_voyage 0,773 contre 0,667. false = comportement d'origine (variante A).
    NLU_PRIORITE_REGLES: bool = True
    # Schéma de sortie minimal (banc LLM) : sans type_voyage ni niveau_marche_max, que la variante B
    # n'utilise pas. Sans effet si NLU_PRIORITE_REGLES=false. Retenu le 02/12/2026 sur la validation
    # (règle fixée avant la mesure) : F1 macro 0,851 contre 0,837, p50 10,2 s contre 14,3 s.
    NLU_SCHEMA_MINIMAL: bool = True
    # Préchauffage d'Ollama au démarrage du service : un appel hybride neutre, en arrière-plan, qui
    # charge le modèle et construit le cache de prompt de la route. Jamais vers Claude (payant).
    NLU_PRECHAUFFAGE: bool = True
    NLU_DELAI_PRECHAUFFAGE_S: float = 300.0

    # --- Module 2, recherche hybride (étape 5) --------------------------------
    # Chargement d'e5 en arrière-plan au démarrage (≈ 0,6 Go en bf16) : sinon la 1re recherche
    # répond en BM25 seul le temps du chargement. false sur un poste à court de mémoire.
    RECHERCHE_PRECHAUFFAGE: bool = True
    # Constante de la fusion RRF, fixée avant toute mesure (valeur de l'article d'origine).
    RECHERCHE_RRF_K: int = 60
    # Candidats retenus par chaque moteur (BM25, vecteur) avant la fusion.
    RECHERCHE_NB_CANDIDATS: int = 50

    # --- Module 2, transport en direct (étape 5) -----------------------------
    TRANSPORT_CACHE_S: float = 300.0  # cache court : prix et places changent
    TRANSPORT_DELAI_S: float = 8.0  # par recherche, en plus du timeout client catalog

    # --- Module 3, recommandation (étape 6) ----------------------------------
    # Poids et paramètres figés avant toute mesure ; vide = app/recommandation/parametres.toml.
    RECO_PARAMETRES_FICHIER: str | None = None
    # Notes des voyageurs (review, route interne groupée). Délai court : sinon critère « note » ignoré.
    REVIEW_SERVICE_URL: str = "http://127.0.0.1:8005"
    REVIEW_TIMEOUT_S: float = 2.0
    # Reformulation facultative des raisons par le LLM, sous les 30 s du gateway.
    RECO_DELAI_REFORMULATION_S: float = 25.0

    # --- Page temporaire « LLM test » (calculs en arrière-plan, hors délai du gateway) -----
    LLM_TEST_DELAI_HYBRIDE_S: float = 90.0
    LLM_TEST_DELAI_OLLAMA_S: float = 240.0
    LLM_TEST_DELAI_PRECHAUFFAGE_S: float = 300.0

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
