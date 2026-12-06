"""Validate and migrate the dedicated hosted preview database before serving traffic."""

import os
import re
import sys
from urllib.parse import urlsplit

from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError, SQLAlchemyError
from sqlalchemy.pool import NullPool

from alembic import command

from .config import Settings

MIGRATION_LOCK = 817309019


def read_settings():
    origin = os.environ.get("ARENA_ORIGIN") or os.environ.get("RENDER_EXTERNAL_URL")
    hostname = urlsplit(origin or "").hostname
    if not origin or not hostname or hostname in {"localhost", "127.0.0.1", "::1"}:
        raise ValueError("Configure the hosted HTTPS origin.")
    os.environ["ARENA_ORIGIN"] = origin.rstrip("/")
    settings = Settings.from_env()
    if not settings.guest_access and (
        not settings.github_client_id
        or not all(
            identifier.isascii() and identifier.isdecimal() and int(identifier) > 0
            for identifier in settings.github_ids
        )
    ):
        raise ValueError("Configure GitHub OAuth and the numeric preview account IDs.")
    try:
        db = make_url(settings.database_url)
    except SQLAlchemyError:
        raise ValueError("Configure a valid hosted PostgreSQL URL.") from None
    if (
        not db.host
        or db.host in {"localhost", "127.0.0.1", "::1"}
        or not db.database
        or not db.username
        or not db.password
        or db.query.get("sslmode") != "verify-full"
    ):
        raise ValueError(
            "Configure a dedicated hosted PostgreSQL database with verified TLS."
        )
    return settings


def check_research(connection):
    has_season = connection.scalar(
        text("""
        SELECT EXISTS (SELECT 1 FROM pg_attribute
          WHERE attrelid=to_regclass('editions') AND attname='season' AND NOT attisdropped)
    """)
    )
    if has_season and connection.scalar(
        text("SELECT EXISTS (SELECT 1 FROM editions WHERE season IS NOT NULL)")
    ):
        raise ValueError(
            "The hosted preview must use a separate database with fictional data."
        )


def migrate(settings):
    engine = create_engine(
        settings.database_url, poolclass=NullPool, connect_args={"connect_timeout": 10}
    )
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT pg_advisory_lock(:key)"), {"key": MIGRATION_LOCK})
            try:
                check_research(conn)
                conn.commit()
                command.upgrade(Config("alembic.ini"), "head")
            finally:
                conn.rollback()
                conn.execute(
                    text("SELECT pg_advisory_unlock(:key)"), {"key": MIGRATION_LOCK}
                )
    finally:
        engine.dispose()


def database_startup_error(error):
    if isinstance(error, DBAPIError):
        state = getattr(error.orig, "sqlstate", None)
        if isinstance(state, str) and re.fullmatch(r"[0-9A-Z]{5}", state):
            return f"PostgreSQL rejected startup (SQLSTATE {state})."
        error_text = str(error.orig).lower()
        for candidates, description in (
            (("does not match host name", "hostname mismatch"), "TLS hostname verification"),
            (("root certificate file", "could not open certificate"), "TLS CA bundle loading"),
            (("certificate has expired", "certificate expired"), "TLS certificate expiration"),
            (("certificate is not yet valid",), "TLS certificate validity period"),
            (("self-signed certificate", "issuer certificate", "unable to verify the first certificate"), "TLS issuer verification"),
            (("certificate verify failed", "certificate verification failed"), "TLS certificate chain verification"),
            (("channel binding", "channel_binding"), "TLS channel binding"),
            (("certificate", "sslrootcert", "tls", "ssl error"), "TLS negotiation"),
            (("authentication", "password", "sasl"), "database authentication"),
            (("translate host", "name resolution", "name or service"), "database DNS lookup"),
            (("timeout", "timed out", "connection refused"), "database reachability"),
        ):
            if any(candidate in error_text for candidate in candidates):
                return f"Hosted PostgreSQL startup failed during {description}."
    return "Hosted database connection or migration failed. Check the database configuration."


def main():
    try:
        settings = read_settings()
        port = int(os.environ.get("PORT", "10000"))
        if not 1 <= port <= 65535:
            raise ValueError("Configure a valid listener port.")
        migrate(settings)
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    except SQLAlchemyError as exc:
        raise SystemExit(database_startup_error(exc)) from None
    os.execv(
        sys.executable,
        [
            sys.executable,
            "-m",
            "uvicorn",
            "arena.main:create_app",
            "--factory",
            "--host",
            "0.0.0.0",
            "--port",
            str(port),
            "--workers",
            "1",
            "--ws-max-size",
            "8192",
            "--no-access-log",
        ],
    )


if __name__ == "__main__":
    main()
