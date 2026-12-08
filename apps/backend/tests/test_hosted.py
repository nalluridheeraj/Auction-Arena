"""Check the hosted configuration and two distinct preview sessions without cloud credentials."""

import asyncio
from dataclasses import replace
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from arena.cricsheet_fresh import install as install_cricsheet
from arena.ipl_mini_release import approved_season as mini_season, install as install_mini
from arena.hosted import check_research, read_settings
from arena.identity import SESSION_COOKIE
from arena.main import create_app

ORIGIN = "https://auctionarena-test.onrender.com"


def test_render_settings_require_github_and_verified_database_tls(monkeypatch):
    monkeypatch.delenv("ARENA_ORIGIN", raising=False)
    monkeypatch.setenv("RENDER_EXTERNAL_URL", ORIGIN)
    monkeypatch.setenv("ARENA_LOCAL_LOGIN", "0")
    monkeypatch.setenv("ARENA_GITHUB_CLIENT_ID", "mock-client")
    monkeypatch.setenv("ARENA_GITHUB_CLIENT_SECRET", "mock-server-secret")
    monkeypatch.setenv("ARENA_GITHUB_IDS", "42, 43")
    db = "postgresql+psycopg://sample:example@db.example.net/preview"
    monkeypatch.setenv(
        "ARENA_DATABASE_URL", db + "?sslmode=verify-full&sslrootcert=system"
    )

    settings = read_settings()
    assert settings.origin == ORIGIN and settings.secure_cookies
    assert not settings.local_login and settings.github_ids == {"42", "43"}
    monkeypatch.setenv("ARENA_DATABASE_URL", db + "?sslmode=require")
    with pytest.raises(ValueError, match="verified TLS"):
        read_settings()
    monkeypatch.setenv("ARENA_DATABASE_URL", db + "?sslmode=verify-full")
    monkeypatch.setenv("ARENA_GITHUB_IDS", "42, handle")
    with pytest.raises(ValueError, match="numeric preview"):
        read_settings()


def test_migration_preflight_preserves_ipl_publication_gate(settings):
    engine = create_engine(settings.database_url)
    try:
        with Session(engine) as db, db.begin():
            edition = install_cricsheet(db)
        with Session(engine) as db, db.begin():
            assert install_cricsheet(db) == edition
        with engine.begin() as db:
            check_research(db)
            db.execute(
                text(
                    "UPDATE editions SET season = '{}'::jsonb WHERE id = 'practice-v1'"
                )
            )
            with pytest.raises(ValueError, match="fictional data"):
                check_research(db)
    finally:
        engine.dispose()


def test_cricsheet_auction_opens_with_real_players_and_empty_squads(settings):
    engine = create_engine(settings.database_url)
    try:
        with Session(engine) as db, db.begin():
            edition = install_cricsheet(db)
    finally:
        engine.dispose()
    settings = replace(settings, origin=ORIGIN, local_login=False, guest_access=True)
    with TestClient(
        create_app(settings),
        base_url=ORIGIN,
        backend_options={"loop_factory": asyncio.SelectorEventLoop},
    ) as client:
        assert client.post("/auth/guest", headers={"Origin": ORIGIN}).status_code == 200
        session = client.get("/api/v1/session").json()
        editions = client.get("/api/v1/editions").json()["editions"]
        fresh = next(row for row in editions if row["id"] == edition)
        assert fresh["poolSize"] == 202 and fresh["source"] == "cricsheet-2026"
        assert fresh["overseasLimit"] == 8
        assert len(fresh["teams"]) == 10
        assert all(row["size"] == 0 and row["purse"] == "12000" for row in fresh["teams"])
        players = client.get(f"/api/v1/editions/{edition}/players").json()["players"]
        assert len(players) == 202
        assert all(row["reserveSource"].startswith("Simulated base price") for row in players)
        created = client.post(
            "/api/v1/rooms",
            json={"editionId": edition, "teamCode": "MI", "private": True},
            headers={
                "Origin": ORIGIN,
                "X-CSRF-Token": session["csrfToken"],
                "Idempotency-Key": str(uuid4()),
            },
        )
        assert created.status_code == 201
        room = client.get(f"/api/v1/rooms/{created.json()['roomId']}").json()["state"]
        assert room["source"] == "cricsheet-2026"
        assert room["seats"][0]["remainingMinor"] == "12000"
        assert room["seats"][0]["squad"] == []


def test_mini_snapshot_opens_with_retained_squads_and_purses(settings):
    engine = create_engine(settings.database_url)
    try:
        with Session(engine) as db, db.begin():
            edition = install_mini(db)
        with engine.begin() as db:
            check_research(db)
    finally:
        engine.dispose()
    settings = replace(settings, origin=ORIGIN, local_login=False, guest_access=True)
    with TestClient(create_app(settings), base_url=ORIGIN,
                    backend_options={"loop_factory": asyncio.SelectorEventLoop}) as client:
        assert client.post("/auth/guest", headers={"Origin": ORIGIN}).status_code == 200
        session = client.get("/api/v1/session").json()
        editions = client.get("/api/v1/editions").json()["editions"]
        mini = next(row for row in editions if row["id"] == edition)
        assert mini["poolSize"] == 282 and mini["overseasLimit"] == 8
        assert sum(t["size"] for t in mini["teams"]) == 184
        assert sum(int(t["purse"]) for t in mini["teams"]) == 29560
        players = client.get(f"/api/v1/editions/{edition}/players").json()["players"]
        assert len(players) == 282
        created = client.post("/api/v1/rooms",
            json={"editionId": edition, "teamCode": "MI", "private": True},
            headers={"Origin": ORIGIN, "X-CSRF-Token": session["csrfToken"],
                     "Idempotency-Key": str(uuid4())})
        assert created.status_code == 201
        room = client.get(f"/api/v1/rooms/{created.json()['roomId']}").json()["state"]
        expected = next(t for t in mini_season()["teams"] if t["code"] == "MI")
        assert room["seats"][0]["remainingMinor"] == "3025"
        assert len(room["seats"][0]["squad"]) == len(expected["squad"])


def test_guest_access_keeps_two_browser_sessions_separate(settings):
    settings = replace(settings, origin=ORIGIN, local_login=False, guest_access=True)
    with TestClient(
        create_app(settings),
        base_url=ORIGIN,
        backend_options={"loop_factory": asyncio.SelectorEventLoop},
    ) as client:
        assert client.get("/api/v1/config").json() == {
            "guestAccess": True,
            "localSignIn": False,
            "githubSignIn": False,
        }
        assert client.get("/auth/login").status_code == 404
        assert client.post("/auth/guest").status_code == 403
        first = client.post("/auth/guest", headers={"Origin": ORIGIN})
        assert first.status_code == 200
        assert "Secure" in first.headers["set-cookie"]
        assert "HttpOnly" in first.headers["set-cookie"]
        session = client.get("/api/v1/session").json()
        repeated = client.post("/auth/guest", headers={"Origin": ORIGIN})
        assert "set-cookie" not in repeated.headers
        assert client.get("/api/v1/session").json() == session
        client.cookies.clear()
        assert client.post("/auth/guest", headers={"Origin": ORIGIN}).status_code == 200
        second_session = client.get("/api/v1/session").json()
        assert second_session["csrfToken"] != session["csrfToken"]
        assert second_session["account"]["name"].startswith("Guest ")


def test_https_cohort_two_accounts_join_and_bid(settings, monkeypatch):
    settings = replace(
        settings,
        origin=ORIGIN,
        local_login=False,
        github_client_id="mock-client",
        github_client_secret="mock-secret",
        github_ids=frozenset({"42", "43"}),
    )

    def github(request):
        if request.url.path == "/login/oauth/access_token":
            code = parse_qs(request.content.decode())["code"][0]
            return httpx.Response(200, json={"access_token": code})
        identity = int(request.headers["Authorization"].split()[-1])
        return httpx.Response(
            200, json={"id": identity, "login": f"preview-{identity}"}
        )

    async_client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kwargs: async_client(transport=httpx.MockTransport(github), **kwargs),
    )

    with TestClient(
        create_app(settings),
        base_url=ORIGIN,
        backend_options={"loop_factory": asyncio.SelectorEventLoop},
    ) as client:

        def sign_in(player):
            client.cookies.clear()
            result = client.get("/auth/login", follow_redirects=False)
            query = parse_qs(urlsplit(result.headers["location"]).query)
            assert query["redirect_uri"] == [ORIGIN + "/auth/callback"]
            return client.get(
                "/auth/callback",
                params={"code": player, "state": query["state"][0]},
                follow_redirects=False,
            )

        def user(player):
            result = sign_in(player)
            assert result.status_code == 303
            assert (
                "Secure" in result.headers["set-cookie"]
                and "HttpOnly" in result.headers["set-cookie"]
            )
            session = client.get("/api/v1/session").json()
            assert session["account"]["name"] == f"preview-{player}"
            token = result.cookies[SESSION_COOKIE]
            return {
                "Origin": ORIGIN,
                "Cookie": f"{SESSION_COOKIE}={token}",
                "X-CSRF-Token": session["csrfToken"],
            }

        def write(path, actor, body=None):
            return client.post(
                path, json=body, headers={**actor, "Idempotency-Key": str(uuid4())}
            )

        def sync(socket):
            socket.send_json({"type": "room.resume", "lastAppliedSeq": None})
            assert socket.receive_json()["type"] == "room.snapshot"
            assert socket.receive_json()["type"] == "sync.complete"

        assert sign_in("99").status_code == 403
        host = user("42")
        guest = user("43")
        created = write("/api/v1/rooms", host, {"editionId": "practice-v1"})
        assert created.status_code == 201
        path = f"/api/v1/rooms/{created.json()['roomId']}"
        assert write(path + "/join", guest).json()["seat"] == 2
        websocket_url = (
            "wss://" + urlsplit(ORIGIN).hostname + path.replace("/api/v1", "/ws/v1")
        )

        with (
            client.websocket_connect(
                websocket_url, headers=host, subprotocols=["auctionarena.v1"]
            ) as first,
            client.websocket_connect(
                websocket_url, headers=guest, subprotocols=["auctionarena.v1"]
            ) as second,
        ):
            sync(first)
            sync(second)
            assert write(path + "/start", host).status_code == 200
            started = first.receive_json()["data"]["lot"]
            assert second.receive_json()["data"]["lot"] == started
            second.send_json(
                {
                    "type": "bid.place",
                    "commandId": str(uuid4()),
                    "lotId": started["id"],
                    "amountMinor": started["nextBidMinor"],
                }
            )
            outcome = second.receive_json()
            assert (
                outcome["type"] == "command.result" and outcome["status"] == "accepted"
            )
            event = first.receive_json()
            assert (
                event["eventType"] == "bid.accepted"
                and event["data"]["leaderSeat"] == 2
            )
