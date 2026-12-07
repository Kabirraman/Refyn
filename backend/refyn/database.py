"""Database configuration shared by the API, worker and Alembic."""

import os
from contextlib import contextmanager
from pathlib import Path
import sqlite3

from sqlalchemy import create_engine, event
from sqlalchemy.engine import make_url


def configured_engine(*, migrations=False):
    url = make_url(os.environ["DATABASE_URL"])
    if url.drivername in {"postgres", "postgresql"}:
        url = url.set(drivername="postgresql+psycopg")
    engine = create_engine(url, pool_pre_ping=True, hide_parameters=True)
    if engine.dialect.name == "sqlite" and not migrations:

        @event.listens_for(engine, "connect")
        def enable_foreign_keys(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")

    return engine


@contextmanager
def sqlite_worker_guard(engine):
    if engine.dialect.name != "sqlite":
        yield
        return
    database = engine.url.database
    if not database or database == ":memory:":
        raise ValueError("The SQLite worker requires a persistent database file")
    lock_path = Path(database).resolve().with_suffix(".worker-lock.sqlite3")
    connection = sqlite3.connect(lock_path, timeout=0)
    try:
        try:
            connection.execute("BEGIN EXCLUSIVE")
        except sqlite3.OperationalError as exc:
            raise RuntimeError(
                "Another SQLite worker holds the database worker lock"
            ) from exc
        yield
    finally:
        connection.close()
