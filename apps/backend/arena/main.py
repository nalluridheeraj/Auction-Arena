import asyncio
import secrets
from collections import OrderedDict, deque
from contextlib import asynccontextmanager
from pathlib import Path
from time import monotonic
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import FastAPI, Header, Request, WebSocket
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .config import Settings
from .errors import ArenaError
from .identity import SESSION_COOKIE, STATE_COOKIE, Identity, csrf_token
from .realtime import Delivery, RoomConnection
from .rooms import CODE_ALPHABET, Rooms

ROOT = Path(__file__).resolve().parents[3]
WEB = ROOT / "apps" / "web" / "dist"
CommandId = Annotated[UUID, Header(alias="Idempotency-Key")]


class RoomInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    editionId: Annotated[str, Field(min_length=1, max_length=80)]
    teamCode: Annotated[str, Field(min_length=1, max_length=12)] | None = None
    private: bool = False
    public: bool = False


class CodeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: Annotated[str, Field(pattern=f"^[{CODE_ALPHABET}]{{8}}$")]

    @field_validator("code", mode="before")
    @classmethod
    def normalize_code(cls, value):
        return value.strip().upper() if isinstance(value, str) else value


class PrivateJoin(CodeInput):
    teamCode: Annotated[str, Field(min_length=1, max_length=12)]


class InviteRateLimit:
    """Bound per-account invite attempts for the single-instance preview."""

    def __init__(self):
        self.attempts: OrderedDict[UUID, deque] = OrderedDict()

    def check(self, actor: UUID) -> None:
        now = monotonic()
        recent = self.attempts.setdefault(actor, deque())
        self.attempts.move_to_end(actor)
        if len(self.attempts) > 512:
            self.attempts.popitem(last=False)
        while recent and now - recent[0] >= 60:
            recent.popleft()
        if len(recent) >= 24:
            raise ArenaError(
                "RATE_LIMITED", "Wait a minute before trying more room codes.", 429
            )
        recent.append(now)


class PublicClaim(BaseModel):
    model_config = ConfigDict(extra="forbid")
    teamCode: Annotated[str, Field(min_length=1, max_length=12)]


class Nominations(BaseModel):
    model_config = ConfigDict(extra="forbid")
    stage: Literal["accelerated", "recall"]
    positions: list[Annotated[int, Field(strict=True, gt=0)]] = Field(max_length=1600)


class LocalInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    player: Literal["amber", "indigo", "guest"]


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    engine = create_async_engine(
        settings.database_url, pool_size=5, max_overflow=0, pool_pre_ping=True
    )
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    identity, rooms, delivery = (
        Identity(sessions, settings),
        Rooms(sessions),
        Delivery(),
    )

    invites = InviteRateLimit()
    guest_starts: deque[float] = deque()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if urlsplit(settings.origin).hostname not in {"127.0.0.1", "localhost"}:
            async with sessions() as db:
                if await db.scalar(
                    text(
                        "SELECT EXISTS (SELECT 1 FROM editions WHERE season IS NOT NULL)"
                    )
                ):
                    raise RuntimeError(
                        "Keep research imports in a separate local database."
                    )
        worker = asyncio.create_task(delivery.run_timers(rooms))
        try:
            yield
        finally:
            worker.cancel()
            await asyncio.gather(worker, return_exceptions=True)
            await engine.dispose()

    app = FastAPI(
        title="AuctionArena",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=[urlsplit(settings.origin).hostname]
    )

    @app.exception_handler(ArenaError)
    async def arena_error(_request: Request, exc: ArenaError):
        return JSONResponse(
            status_code=exc.status,
            content={
                "error": {
                    "code": exc.code,
                    "message": str(exc),
                    "retryable": exc.retryable,
                }
            },
        )

    @app.exception_handler(SQLAlchemyError)
    async def database_error(_request: Request, _exc: SQLAlchemyError):
        return JSONResponse(
            status_code=503,
            content={
                "error": {
                    "code": "TEMPORARY_UNAVAILABLE",
                    "message": "The auction is temporarily unavailable.",
                    "retryable": True,
                }
            },
        )

    async def authenticate(request: Request, mutate: bool = False):
        token = request.cookies.get(SESSION_COOKIE)
        account = await identity.account(token)
        if account is None:
            message = "Reload to reconnect." if settings.guest_access else "Sign in to continue."
            raise ArenaError("UNAUTHENTICATED", message, 401)
        if mutate:
            require_origin(request)
            if not secrets.compare_digest(
                request.headers.get("x-csrf-token", ""), csrf_token(token)
            ):
                raise ArenaError("CSRF_INVALID", "Reload and try again.", 403)
        return account, token

    def require_origin(request: Request) -> None:
        if request.headers.get("origin") != settings.origin:
            raise ArenaError("ORIGIN_INVALID", "Origin is not allowed.", 403)

    def session_cookie(response, token: str) -> None:
        response.set_cookie(
            SESSION_COOKIE,
            token,
            max_age=43200,
            httponly=True,
            secure=settings.secure_cookies,
            samesite="lax",
            path="/",
        )
        response.headers["Cache-Control"] = "no-store"

    @app.get("/health")
    async def health():
        return {"status": "ok"}

    @app.get("/ready")
    async def ready():
        async with sessions() as db:
            await db.execute(text("SELECT 1"))
        return {"status": "ok"}

    @app.get("/api/v1/config")
    async def configuration():
        return {
            "guestAccess": settings.guest_access,
            "localSignIn": settings.local_login and not settings.guest_access,
            "githubSignIn": bool(settings.github_client_id) and not settings.guest_access,
        }

    @app.get("/api/v1/session")
    async def session(request: Request):
        actor, token = await authenticate(request)
        return JSONResponse(
            {"account": {"name": actor.display_name}, "csrfToken": csrf_token(token)},
            headers={"Cache-Control": "no-store"},
        )

    @app.post("/auth/guest")
    async def guest_session(request: Request):
        if not settings.guest_access:
            raise ArenaError("NOT_FOUND", "Guest access is unavailable.", 404)
        require_origin(request)
        if await identity.account(request.cookies.get(SESSION_COOKIE)):
            return JSONResponse({"ready": True}, headers={"Cache-Control": "no-store"})
        now = monotonic()
        while guest_starts and now - guest_starts[0] >= 60:
            guest_starts.popleft()
        if len(guest_starts) >= 30:
            raise ArenaError("RATE_LIMITED", "Wait a minute and reload to enter the auction.", 429)
        guest_starts.append(now)
        subject = secrets.token_hex(16)
        token = await identity.login("guest", subject, "Guest " + subject[-6:].upper(), None)
        response = JSONResponse({"ready": True})
        session_cookie(response, token)
        return response

    @app.post("/auth/local")
    async def local_login(request: Request, body: LocalInput):
        if settings.guest_access or not settings.local_login:
            raise ArenaError("NOT_FOUND", "Sign-in route unavailable.", 404)
        require_origin(request)
        subject = (
            "guest-" + secrets.token_hex(12) if body.player == "guest" else body.player
        )
        display = (
            "Guest " + subject[-4:].upper()
            if body.player == "guest"
            else body.player.title()
        )
        token = await identity.login(
            "local",
            subject,
            display,
            request.cookies.get(SESSION_COOKIE),
        )
        response = JSONResponse({"signedIn": True})
        session_cookie(response, token)
        return response

    @app.get("/auth/login")
    async def github_login():
        if settings.guest_access:
            raise ArenaError("NOT_FOUND", "Sign-in route unavailable.", 404)
        state, url = await identity.github_start()
        response = RedirectResponse(url, status_code=303)
        response.set_cookie(
            STATE_COOKIE,
            state,
            max_age=600,
            httponly=True,
            secure=settings.secure_cookies,
            samesite="lax",
            path="/auth/callback",
        )
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/auth/callback")
    async def github_callback(request: Request, code: str = "", state: str = ""):
        if settings.guest_access:
            raise ArenaError("NOT_FOUND", "Sign-in route unavailable.", 404)
        token = await identity.github_finish(
            code,
            state,
            request.cookies.get(STATE_COOKIE),
            request.cookies.get(SESSION_COOKIE),
        )
        response = RedirectResponse("/", status_code=303)
        response.delete_cookie(STATE_COOKIE, path="/auth/callback")
        session_cookie(response, token)
        return response

    @app.post("/auth/logout")
    async def logout(request: Request):
        _, token = await authenticate(request, mutate=True)
        await identity.logout(token)
        response = JSONResponse(
            {"signedIn": False}, headers={"Cache-Control": "no-store"}
        )
        response.delete_cookie(SESSION_COOKIE, path="/")
        return response

    @app.get("/api/v1/editions")
    async def editions(request: Request):
        await authenticate(request)
        return {"editions": await rooms.editions()}

    @app.get("/api/v1/editions/{edition_id}/players")
    async def players(edition_id: str, request: Request):
        await authenticate(request)
        return {"players": await rooms.pool(edition_id)}

    @app.get("/api/v1/rooms")
    async def public_rooms(request: Request):
        await authenticate(request)
        return {"rooms": await rooms.discover()}

    @app.get("/api/v1/solo-rooms")
    async def solo_rooms(request: Request):
        actor, _ = await authenticate(request)
        return {"rooms": await rooms.owned_solo_rooms(actor.id)}

    @app.post("/api/v1/rooms", status_code=201)
    async def create_room(
        request: Request, body: RoomInput, idempotency_key: CommandId
    ):
        actor, _ = await authenticate(request, mutate=True)
        result, event = await rooms.create(
            actor.id,
            idempotency_key,
            body.editionId,
            body.teamCode,
            private=body.private,
            public=body.public,
        )
        delivery.publish(event)
        return result

    @app.get("/api/v1/public-auctions")
    async def public_auctions(request: Request):
        actor, _ = await authenticate(request)
        return JSONResponse(
            {
                "rooms": await rooms.public_lobbies(),
                "mine": await rooms.multiplayer_rooms(actor.id, public=True),
            },
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/api/v1/public-auctions/{room_id}")
    async def lookup_public(room_id: UUID, request: Request):
        actor, _ = await authenticate(request)
        return JSONResponse(
            await rooms.public_lookup(actor.id, room_id),
            headers={"Cache-Control": "no-store"},
        )

    @app.post("/api/v1/public-auctions/{room_id}/join")
    async def join_public(
        room_id: UUID, request: Request, body: PublicClaim, idempotency_key: CommandId
    ):
        actor, _ = await authenticate(request, mutate=True)
        result, event = await rooms.public_join(
            actor.id, idempotency_key, room_id, body.teamCode
        )
        delivery.publish(event)
        return JSONResponse(result, headers={"Cache-Control": "no-store"})

    @app.get("/api/v1/private-rooms")
    async def my_private_rooms(request: Request):
        actor, _ = await authenticate(request)
        return JSONResponse(
            {"rooms": await rooms.multiplayer_rooms(actor.id)},
            headers={"Cache-Control": "no-store"},
        )

    @app.post("/api/v1/private-rooms/lookup")
    async def lookup_private(request: Request, body: CodeInput):
        actor, _ = await authenticate(request, mutate=True)
        invites.check(actor.id)
        return JSONResponse(
            await rooms.private_lookup(actor.id, body.code),
            headers={"Cache-Control": "no-store"},
        )

    @app.post("/api/v1/private-rooms/join")
    async def join_private(
        request: Request, body: PrivateJoin, idempotency_key: CommandId
    ):
        actor, _ = await authenticate(request, mutate=True)
        invites.check(actor.id)
        result, event = await rooms.private_join(
            actor.id, idempotency_key, body.code, body.teamCode
        )
        delivery.publish(event)
        return JSONResponse(result, headers={"Cache-Control": "no-store"})

    @app.post("/api/v1/rooms/{room_id}/nominations")
    async def nominate(
        room_id: UUID, request: Request, body: Nominations, idempotency_key: CommandId
    ):
        actor, _ = await authenticate(request, mutate=True)
        result, event = await rooms.nominate(
            room_id, actor.id, idempotency_key, body.stage, body.positions
        )
        delivery.publish(event)
        delivery.jobs_changed.set()
        return result

    @app.post("/api/v1/rooms/{room_id}/join")
    async def join_room(request: Request, room_id: UUID, idempotency_key: CommandId):
        actor, _ = await authenticate(request, mutate=True)
        result, event = await rooms.lobby_command(
            room_id, actor.id, idempotency_key, "join"
        )
        delivery.publish(event)
        return result

    @app.post("/api/v1/rooms/{room_id}/start")
    async def start_room(request: Request, room_id: UUID, idempotency_key: CommandId):
        actor, _ = await authenticate(request, mutate=True)
        result, event = await rooms.lobby_command(
            room_id, actor.id, idempotency_key, "start"
        )
        delivery.publish(event)
        delivery.jobs_changed.set()
        return result

    @app.get("/api/v1/rooms/{room_id}")
    async def snapshot(request: Request, room_id: UUID):
        actor, _ = await authenticate(request)
        return (await rooms.sync(room_id, actor.id, None))[0]

    @app.websocket("/ws/v1/rooms/{room_id}")
    async def socket(ws: WebSocket, room_id: UUID):
        try:
            await RoomConnection(ws, rooms, identity, delivery).run(room_id)
        except SQLAlchemyError:
            await ws.close(code=1013)

    if (WEB / "index.html").is_file():
        app.mount("/assets", StaticFiles(directory=WEB / "assets"), name="assets")

        @app.get("/", include_in_schema=False)
        async def home():
            return FileResponse(
                WEB / "index.html", headers={"Cache-Control": "no-cache"}
            )

    return app
