import os
from pathlib import Path
from uuid import uuid4

import pytest
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from alembic import command
from arena.config import Settings


@pytest.fixture
def settings(monkeypatch):
    dsn = os.environ.get("ARENA_TEST_DATABASE_URL")
    if not dsn:
        pytest.fail(
            "Set ARENA_TEST_DATABASE_URL to a disposable local PostgreSQL database."
        )
    url = make_url(dsn)
    if url.host not in {"localhost", "127.0.0.1", "::1"}:
        pytest.fail("Tests require a disposable loopback database.")
    schema = "test_arena_" + uuid4().hex
    engine = create_engine(url)
    with engine.begin() as db:
        db.execute(text(f'CREATE SCHEMA "{schema}"'))
    test_url = url.update_query_dict(
        {"options": "-csearch_path=" + schema}
    ).render_as_string(hide_password=False)
    monkeypatch.setenv("ARENA_DATABASE_URL", test_url)
    settings = Settings(database_url=test_url, local_login=True)
    try:
        command.upgrade(
            Config(str(Path(__file__).resolve().parents[1] / "alembic.ini")), "head"
        )
        yield settings
    finally:
        with engine.begin() as db:
            db.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        engine.dispose()
