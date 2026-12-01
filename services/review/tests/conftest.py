"""Base de test du service review : base réelle (`voyara_review`), isolation par transaction
(chaque test est annulé à la fin, comme pour auth)."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.database import Base, get_db
from app.main import app


@pytest.fixture(scope="session")
def moteur_test():
    engine = create_engine(settings.DATABASE_URL, future=True)
    Base.metadata.create_all(bind=engine)
    yield engine


@pytest.fixture
def session_test(moteur_test):
    connexion = moteur_test.connect()
    transaction = connexion.begin()
    session = sessionmaker(bind=connexion, expire_on_commit=False)()
    yield session
    session.close()
    transaction.rollback()
    connexion.close()


@pytest.fixture
def client(session_test):
    app.dependency_overrides[get_db] = lambda: session_test
    yield TestClient(app)
    app.dependency_overrides.clear()
