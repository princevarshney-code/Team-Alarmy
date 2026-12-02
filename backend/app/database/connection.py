import os
from collections.abc import Generator

from fastapi import Request
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool


def get_database_url() -> str:
    return os.getenv("DATABASE_URL", "sqlite:///./disaster_relief.db")


def _normalize_database_url(url: str) -> str:
    scheme, separator, remainder = url.partition("://")
    if separator and (
        scheme == "postgres"
        or scheme == "postgresql"
        or scheme.startswith("postgresql+")
    ):
        return f"postgresql+psycopg://{remainder}"
    return url


def create_database_engine(database_url: str | None = None) -> Engine:
    url = _normalize_database_url(database_url or get_database_url())
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    if url in {"sqlite://", "sqlite:///:memory:"}:
        engine = create_engine(
            url,
            connect_args=connect_args,
            poolclass=StaticPool,
        )
    else:
        engine_options = (
            {"pool_pre_ping": True}
            if url.startswith("postgresql+psycopg://")
            else {}
        )
        engine = create_engine(url, connect_args=connect_args, **engine_options)

    if url.startswith("sqlite"):
        @event.listens_for(engine, "connect")
        def enable_sqlite_foreign_keys(connection, _record) -> None:
            cursor = connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return engine


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db(request: Request) -> Generator[Session, None, None]:
    session_factory = request.app.state.session_factory
    with session_factory() as session:
        yield session
