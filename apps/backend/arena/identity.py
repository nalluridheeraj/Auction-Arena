import base64
import hashlib
import secrets
from datetime import timedelta
from urllib.parse import urlencode
from uuid import uuid4

import httpx
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert

from .config import Settings
from .database import Account, OAuthAttempt, UserSession
from .errors import ArenaError
from .rooms import db_time

SESSION_COOKIE = "arena_session"
STATE_COOKIE = "arena_oauth_state"


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def csrf_token(token: str) -> str:
    return digest("arena-csrf:" + token)


class Identity:
    def __init__(self, sessions, settings: Settings) -> None:
        self.sessions = sessions
        self.settings = settings

    async def account(self, token: str | None) -> Account | None:
        if not token:
            return None
        async with self.sessions() as db:
            return await db.scalar(
                select(Account)
                .join(UserSession, UserSession.account_id == Account.id)
                .where(
                    UserSession.token_digest == digest(token),
                    UserSession.expires_at > func.clock_timestamp(),
                )
            )

    async def login(
        self, provider: str, subject: str, display: str, old_token: str | None
    ) -> str:
        token = secrets.token_urlsafe(32)
        async with self.sessions.begin() as db:
            now = await db_time(db)
            await db.execute(delete(UserSession).where(UserSession.expires_at <= now))
            account_id = await db.scalar(
                insert(Account)
                .values(
                    id=uuid4(), provider=provider, subject=subject, display_name=display
                )
                .on_conflict_do_update(
                    index_elements=["provider", "subject"],
                    set_={"display_name": display},
                )
                .returning(Account.id)
            )
            if old_token:
                await db.execute(
                    delete(UserSession).where(
                        UserSession.token_digest == digest(old_token)
                    )
                )
            db.add(
                UserSession(
                    token_digest=digest(token),
                    account_id=account_id,
                    expires_at=now + timedelta(hours=12),
                )
            )
        return token

    async def logout(self, token: str) -> None:
        async with self.sessions.begin() as db:
            await db.execute(
                delete(UserSession).where(UserSession.token_digest == digest(token))
            )

    async def github_start(self) -> tuple[str, str]:
        if not self.settings.github_client_id:
            raise ArenaError("OAUTH_UNAVAILABLE", "GitHub sign-in is unavailable.", 503)
        state = secrets.token_urlsafe(32)
        verifier = secrets.token_urlsafe(48)
        challenge = (
            base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
            .decode()
            .rstrip("=")
        )
        async with self.sessions.begin() as db:
            now = await db_time(db)
            await db.execute(delete(OAuthAttempt).where(OAuthAttempt.expires_at <= now))
            db.add(
                OAuthAttempt(
                    state_digest=digest(state),
                    verifier=verifier,
                    expires_at=now + timedelta(minutes=10),
                )
            )
        query = urlencode(
            {
                "client_id": self.settings.github_client_id,
                "redirect_uri": self.settings.origin + "/auth/callback",
                "state": state,
                "code_challenge": challenge,
                "code_challenge_method": "S256",
            }
        )
        return state, "https://github.com/login/oauth/authorize?" + query

    async def github_finish(
        self, code: str, state: str, cookie: str | None, old_token: str | None
    ) -> str:
        if (
            not cookie
            or not secrets.compare_digest(cookie, state)
            or not self.settings.github_client_id
        ):
            raise ArenaError("OAUTH_STATE", "Sign-in expired. Start again.", 400)
        async with self.sessions.begin() as db:
            verifier = await db.scalar(
                delete(OAuthAttempt)
                .where(
                    OAuthAttempt.state_digest == digest(state),
                    OAuthAttempt.expires_at > func.clock_timestamp(),
                )
                .returning(OAuthAttempt.verifier)
            )
        if verifier is None:
            raise ArenaError("OAUTH_STATE", "Sign-in expired. Start again.", 400)

        try:
            async with httpx.AsyncClient(timeout=8) as client:
                response = await client.post(
                    "https://github.com/login/oauth/access_token",
                    headers={"Accept": "application/json"},
                    data={
                        "client_id": self.settings.github_client_id,
                        "client_secret": self.settings.github_client_secret,
                        "redirect_uri": self.settings.origin + "/auth/callback",
                        "code": code,
                        "code_verifier": verifier,
                    },
                )
                response.raise_for_status()
                access = response.json().get("access_token")
                if not isinstance(access, str):
                    raise ValueError("GitHub did not return an access token")
                response = await client.get(
                    "https://api.github.com/user",
                    headers={
                        "Authorization": "Bearer " + access,
                        "Accept": "application/vnd.github+json",
                    },
                )
                response.raise_for_status()
                profile = response.json()
                subject = str(profile["id"])
                display = profile["login"][:39]
        except (
            httpx.HTTPError,
            ValueError,
            KeyError,
            TypeError,
            AttributeError,
        ) as exc:
            raise ArenaError(
                "OAUTH_UNAVAILABLE", "GitHub sign-in failed. Start again.", 503
            ) from exc

        if subject not in self.settings.github_ids:
            raise ArenaError(
                "PREVIEW_ACCESS", "This account is outside the preview cohort.", 403
            )
        return await self.login("github", subject, display, old_token)
