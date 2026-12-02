import pytest
from sqlalchemy.pool import StaticPool

from app.database.connection import create_database_engine, get_database_url


def test_default_database_url_and_sqlite_engine_are_preserved(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert get_database_url() == "sqlite:///./disaster_relief.db"

    engine = create_database_engine("sqlite://")
    try:
        assert engine.url.drivername == "sqlite"
        assert isinstance(engine.pool, StaticPool)
        with engine.connect() as connection:
            assert connection.exec_driver_sql("PRAGMA foreign_keys").scalar_one() == 1
    finally:
        engine.dispose()


def test_database_url_uses_psycopg_dialect_without_connecting(monkeypatch):
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql://test-user:test-password@localhost/test-db?sslmode=require",
    )

    engine = create_database_engine()
    try:
        assert engine.url.drivername == "postgresql+psycopg"
        assert engine.url.query["sslmode"] == "require"
        assert engine.pool._pre_ping is True
    finally:
        engine.dispose()


@pytest.mark.parametrize(
    "database_url",
    [
        "postgres://test-user:test-password@localhost/test-db",
        "postgresql+psycopg2://test-user:test-password@localhost/test-db",
    ],
)
def test_postgresql_url_variants_use_psycopg_dialect(database_url):
    engine = create_database_engine(database_url)
    try:
        assert engine.url.drivername == "postgresql+psycopg"
    finally:
        engine.dispose()
