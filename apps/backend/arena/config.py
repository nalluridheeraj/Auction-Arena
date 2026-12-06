import asyncio
import os
from dataclasses import dataclass
from urllib.parse import urlsplit


def selector_loop_factory() -> asyncio.AbstractEventLoop:
    """Use a Psycopg-compatible event loop for native Windows development."""
    return asyncio.SelectorEventLoop()


@dataclass(frozen=True)
class Settings:
    database_url: str
    origin: str = "http://localhost:8000"
    local_login: bool = False
    github_client_id: str = ""
    github_client_secret: str = ""
    github_ids: frozenset[str] = frozenset()
    guest_access: bool = False

    def __post_init__(self) -> None:
        origin = urlsplit(self.origin)
        if (
            origin.scheme not in {"http", "https"}
            or origin.hostname is None
            or origin.username is not None
            or origin.password is not None
            or origin.path
            or origin.query
            or origin.fragment
        ):
            raise ValueError(
                "ARENA_ORIGIN must contain only a scheme, hostname and optional port"
            )
        loopback = origin.hostname in {"localhost", "127.0.0.1"}
        if not loopback and (self.local_login or origin.scheme != "https"):
            raise ValueError("Non-local origins require HTTPS and disabled local login")
        if bool(self.github_client_id) != bool(self.github_client_secret):
            raise ValueError("Set both GitHub OAuth credentials")
        if self.github_client_id and not self.github_ids:
            raise ValueError("A GitHub user ID allowlist is required for the preview")
        if not self.database_url.startswith("postgresql+psycopg://"):
            raise ValueError("ARENA_DATABASE_URL must use postgresql+psycopg://")

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            database_url=os.environ.get(
                "ARENA_DATABASE_URL",
                "postgresql+psycopg://arena:arena@localhost:5432/arena",
            ),
            origin=os.environ.get("ARENA_ORIGIN", cls.origin).rstrip("/"),
            local_login=os.environ.get("ARENA_LOCAL_LOGIN") == "1",
            guest_access=os.environ.get("ARENA_GUEST_ACCESS") == "1",
            github_client_id=os.environ.get("ARENA_GITHUB_CLIENT_ID", ""),
            github_client_secret=os.environ.get("ARENA_GITHUB_CLIENT_SECRET", ""),
            github_ids=frozenset(
                value.strip()
                for value in os.environ.get("ARENA_GITHUB_IDS", "").split(",")
                if value.strip()
            ),
        )

    @property
    def secure_cookies(self) -> bool:
        return self.origin.startswith("https://")
