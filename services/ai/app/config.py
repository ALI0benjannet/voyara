from functools import lru_cache
from typing import Literal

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

    # Suggestions de lieux (étape 9) : référentiel des 29 villes + Photon (OpenStreetMap, sans clé,
    # fait pour l'autocomplétion). User-Agent en ASCII (un en-tête HTTP refuse les accents).
    PHOTON_URL: str = "https://photon.komoot.io/api/"
    LIEUX_PHOTON_ACTIF: bool = True
    LIEUX_USER_AGENT: str = "VoyaraBot/1.0 (+https://voyara.tn/robot; suggestions de destinations)"
    LIEUX_DELAI_S: float = 3.0
    LIEUX_CACHE_S: float = 24 * 3600.0
    LIEUX_INTERVALLE_S: float = 0.5
    LIEUX_RAYON_MAX_KM: float = 80.0  # au-delà, le lieu n'est rattaché à aucune ville couverte

    # Dialogue guidé (étape 9) : nombre maximal de questions posées avant de construire l'itinéraire.
    DIALOGUE_QUESTIONS_MAX: int = 4

    # Catalogue (routes /internal/* de l'étape 2-bis). 127.0.0.1 et non localhost :
    # sous Windows, localhost tente d'abord IPv6 (~2 s par appel, architecture.md §12 n° 13).
    CATALOG_SERVICE_URL: str = "http://127.0.0.1:8002"
    CATALOG_TIMEOUT_S: float = 5.0

    # --- Couche LLM hybride (étape 3) --------------------------------------
    # claude | ollama | groq | auto (Claude, puis Groq, puis Ollama en cas de panne ou de clé absente).
    # Attention : en `auto`, une GROQ_API_KEY présente fait passer les appels par Groq avant Ollama.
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
    # Groq (sous-tâche du 03/12/2026), NIVEAU GRATUIT UNIQUEMENT. Secret : uniquement dans .env. Utilisé
    # seulement si LLM_PROVIDER = groq, ou auto avec la clé (voir docs/ia/rapports/etape-04-llm-groq.md).
    GROQ_API_KEY: str | None = None
    GROQ_MODEL: str = "openai/gpt-oss-20b"
    GROQ_TIMEOUT_S: float = 20.0
    # 429 (quota gratuit : 8 000 jetons/minute par modèle) : une seule nouvelle tentative si `retry-after`
    # est au plus de N s, sinon bascule (auto) ou erreur propre. Court : la route /comprendre a 25 s.
    GROQ_ATTENTE_429_MAX_S: float = 3.0
    # reasoning_effort ; vide = minimum du modèle (gpt-oss : low, qwen3 : none).
    GROQ_RAISONNEMENT: str | None = None
    # Jetons ajoutés à max_completion_tokens pour le raisonnement de gpt-oss (compté dans la sortie).
    GROQ_MARGE_RAISONNEMENT: int = 256
    # Garde-fou : au-delà de GROQ_TPM_MAX_GRATUIT jetons/minute annoncés, la clé est sur un plan payant
    # (Developer : 250 000) et le fournisseur se coupe pour la durée du processus.
    GROQ_EXIGER_GRATUIT: bool = True
    GROQ_TPM_MAX_GRATUIT: int = 30000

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
    # Exemples few-shot (sous-tâche few-shot, 02/12/2026) : `fixes` = les 5 exemples de
    # `prompt.IDS_EXEMPLES` ; `dynamiques` = les NLU_EXEMPLES_K demandes du dev les plus proches (e5 de
    # la recherche, repli sur les exemples fixes tant qu'il n'est pas prêt). Défaut inchangé : `fixes`
    # (la décision et la commande d'activation sont dans docs/ia/rapports/etape-04-llm-fewshot.md).
    NLU_EXEMPLES: Literal["fixes", "dynamiques"] = "fixes"
    NLU_EXEMPLES_K: int = 3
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

    # --- Modules 4 et 5, itinéraire et budget (étape 7) ---------------------
    # Valeurs indicatives en DT, à ajuster dans .env ; jamais en dur dans le calcul.
    # Repas sans prix_moyen connu sur le POI (cas le plus courant) : forfait par personne et par repas.
    ITINERAIRE_REPAS_FORFAIT_DT: float = 25.0
    # Carburant de la voiture de location : prix du litre × consommation moyenne.
    ITINERAIRE_CARBURANT_PRIX_LITRE_DT: float = 2.525
    ITINERAIRE_VOITURE_CONSO_L_100KM: float = 7.0
    # Déplacements sur place sans voiture : taxi au kilomètre, un véhicule par N voyageurs.
    ITINERAIRE_TAXI_DT_PAR_KM: float = 0.9
    ITINERAIRE_TAXI_PLACES: int = 4
    # Endpoint POST /api/ai/itineraire (lot O3) : délais sous les 30 s du gateway. Sources = étapes 5 et 6
    # (activités, transport, hébergement) ; planification = solveur O2 (limité à 2 s) ou simulation.
    ITINERAIRE_DELAI_SOURCES_S: float = 20.0
    ITINERAIRE_DELAI_PLANIFICATION_S: float = 5.0
    # Nombre maximal de passages « assouplir puis replanifier » quand le budget est dépassé.
    ITINERAIRE_TOURS_ASSOUPLISSEMENT: int = 3

    # --- Module 6, agent : mémoire et modifications (étape 8, lot A2) -------
    # « Je préfère moins marcher » : de combien baisse niveau_marche_max (échelle 1 à 3 du catalogue).
    AGENT_PAS_MARCHE: int = 1
    # Messages relus pour reprendre une conversation (les plus récents).
    AGENT_HISTORIQUE_MAX: int = 30
    # Candidats demandés à la recommandation quand une modification doit remplacer des activités.
    AGENT_CANDIDATS_REMPLACEMENT: int = 10
    # Planificateur simulé (en attendant le solveur O2) : marge entre l'atterrissage et la première
    # activité, et entre la dernière activité et le décollage.
    AGENT_SIMULATION_MARGE_VOL_MIN: int = 90

    # --- Module 6, agent : conversation en streaming (étape 8, lot A3) ------
    # Limites d'appels par IP (slowapi) : un tour d'agent coûte plusieurs appels LLM, d'où une limite
    # plus stricte que /comprendre (20/minute).
    AGENT_LIMITE_MESSAGES: str = "6/minute"
    AGENT_LIMITE_LECTURE: str = "30/minute"
    # Durée maximale d'un tour (boucle complète) ; au-delà, événement `erreur` et fin du flux. Inférieure
    # au plafond du gateway pour la route en flux (PROXY_FLUX_DUREE_MAX_S = 180 s).
    AGENT_DELAI_TOUR_S: float = 170.0
    # Commentaire SSE « : ping » envoyé si rien n'a été émis depuis N secondes (appel Ollama lent) :
    # aucun intermédiaire (gateway, nginx) ne coupe la connexion pour inactivité.
    AGENT_SSE_PING_S: float = 15.0

    # --- Module 6, agent : boucle agentique (étape 8, lot A1) ---------------
    # Garde-fous d'un tour : appels LLM au plus (guide : 8), jetons (entrée + sortie) au plus, appels
    # d'outils au plus par réponse du LLM, longueur d'un résultat d'outil renvoyé au LLM.
    AGENT_MAX_ITERATIONS: int = 8
    AGENT_BUDGET_TOKENS_TOUR: int = 60000
    AGENT_MAX_OUTILS_PAR_REPONSE: int = 4
    AGENT_RESULTAT_OUTIL_MAX_CAR: int = 6000
    AGENT_MAX_TOKENS_REPONSE: int = 2000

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
