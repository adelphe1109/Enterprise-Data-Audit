import pytest
from fastapi.testclient import TestClient

from app.infrastructure.db.session import SessionLocal, engine
from app.main import app


@pytest.fixture
def db_session():
    """
    Session isolée par transaction + savepoint.

    `join_transaction_mode="create_savepoint"` garantit que tout
    session.commit() dans un test devient un release de savepoint
    (pas un commit de la transaction externe).

    Sans ce mode, un session.commit() dans un test (via ImportService
    ou PostgresSourceService) commite réellement la transaction externe
    et fait fuiter des données dans les tests suivants — c'est ce qui
    causait `test_repository_list_active` à trouver 3 items au lieu de 2.
    """
    connection = engine.connect()
    trans = connection.begin()
    session = SessionLocal(
        bind=connection,
        join_transaction_mode="create_savepoint",
    )
    try:
        yield session
    finally:
        session.close()
        if trans.is_active:
            trans.rollback()
        connection.close()


@pytest.fixture
def client(db_session):
    from app.infrastructure.db.session import get_db

    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()