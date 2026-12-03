import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.database import Base
from app.recherche.sql import preparer_base

# Aucun appel LLM réel dans les tests : le lifespan (`with TestClient(app)`) ne préchauffe pas Ollama.
settings.NLU_PRECHAUFFAGE = False
# Ni appel à Groq : la clé du .env (niveau gratuit, quota partagé) est retirée pour toute la suite.
settings.GROQ_API_KEY = None
# Ni chargement d'e5 (≈ 1 min, 0,6 Go) : les tests de recherche injectent un faux encodeur.
settings.RECHERCHE_PRECHAUFFAGE = False

# ============================================================================
# BASE DE TEST — `voyara_ai` réelle (conteneur postgres-ai), isolation par
# transaction : chaque test s'exécute dans une transaction annulée à la fin.
# Aucun appel réseau réel : Overpass et Open-Meteo sont simulés par
# httpx.MockTransport dans chaque test.
# ============================================================================


@pytest.fixture(scope="session")
def test_engine():
    engine = create_engine(settings.DATABASE_URL, echo=False, future=True)
    with engine.begin() as connexion:
        preparer_base(connexion)  # extensions et configuration plein texte (étape 5)
    Base.metadata.create_all(bind=engine)
    yield engine
    engine.dispose()


@pytest.fixture
def db(test_engine):
    connection = test_engine.connect()
    transaction = connection.begin()
    # Les commit() du code testé deviennent des points de sauvegarde
    session = sessionmaker(bind=connection, expire_on_commit=False,
                           join_transaction_mode="create_savepoint")()

    yield session

    session.close()
    transaction.rollback()
    connection.close()


@pytest.fixture
def anyio_backend():
    """Tests asynchrones (couche LLM, client catalog) via le plugin anyio, sur asyncio."""
    return "asyncio"
