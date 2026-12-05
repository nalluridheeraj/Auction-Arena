import asyncio
import base64
import hashlib
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from starlette.websockets import WebSocketDisconnect

from arena.identity import SESSION_COOKIE
from arena.main import create_app

ORIGIN = "http://localhost:8000"
PROTOCOL = "auctionarena.v1"


def app_client(settings):
    return TestClient(
        create_app(settings),
        base_url=ORIGIN,
        backend_options={"loop_factory": asyncio.SelectorEventLoop},
    )


def sign_in(client, name):
    client.cookies.clear()
    response = client.post(
        "/auth/local", headers={"Origin": ORIGIN}, json={"player": name}
    )
    assert response.status_code == 200
    token = response.cookies[SESSION_COOKIE]
    session = client.get("/api/v1/session").json()
    return {
        "Cookie": f"{SESSION_COOKIE}={token}",
        "Origin": ORIGIN,
        "X-CSRF-Token": session["csrfToken"],
    }


def write(client, path, auth, json=None, command_id=None):
    return client.post(
        path, json=json, headers={**auth, "Idempotency-Key": command_id or str(uuid4())}
    )


def connect(client, room_id, auth):
    return client.websocket_connect(
        f"ws://localhost:8000/ws/v1/rooms/{room_id}",
        headers=auth,
        subprotocols=[PROTOCOL],
    )


def read_until(ws, frame_type):
    for _ in range(10):
        frame = ws.receive_json()
        if frame["type"] == frame_type:
            return frame
    pytest.fail(f"Expected {frame_type} within ten frames")


def room_fixture(client):
    amber = sign_in(client, "amber")
    first_id = str(uuid4())
    response = write(
        client, "/api/v1/rooms", amber, {"editionId": "practice-v1"}, first_id
    )
    assert response.status_code == 201
    room_id = response.json()["roomId"]
    assert (
        write(
            client, "/api/v1/rooms", amber, {"editionId": "practice-v1"}, first_id
        ).json()["roomId"]
        == room_id
    )
    indigo = sign_in(client, "indigo")
    assert client.get(f"/api/v1/rooms/{room_id}", headers=indigo).status_code == 404
    assert write(client, f"/api/v1/rooms/{room_id}/join", indigo).json()["seat"] == 2
    assert write(client, f"/api/v1/rooms/{room_id}/start", indigo).status_code == 403
    started = write(client, f"/api/v1/rooms/{room_id}/start", amber)
    assert started.status_code == 200
    return room_id, started.json()["lotId"], amber, indigo


def test_concurrent_bids_replay_and_idempotency(settings):
    with app_client(settings) as client:
        room_id, lot_id, amber, indigo = room_fixture(client)
        with (
            connect(client, room_id, amber) as first,
            connect(client, room_id, indigo) as second,
        ):
            baseline = client.get(f"/api/v1/rooms/{room_id}", headers=indigo).json()[
                "asOfSeq"
            ]
            for ws in first, second:
                ws.send_json({"type": "room.resume", "lastAppliedSeq": None})
                assert read_until(ws, "room.snapshot")["state"]["status"] == "ACTIVE"
                assert read_until(ws, "sync.complete")["asOfSeq"] == baseline

            def bid(ws, command):
                ws.send_json(command)
                return read_until(ws, "command.result")

            bids = [
                {
                    "type": "bid.place",
                    "commandId": str(uuid4()),
                    "lotId": lot_id,
                    "amountMinor": "120",
                }
                for _ in (first, second)
            ]
            with ThreadPoolExecutor(max_workers=2) as executor:
                results = [
                    executor.submit(bid, ws, cmd)
                    for ws, cmd in zip((first, second), bids)
                ]
                results = [item.result(timeout=10) for item in results]
            winner = next(
                index
                for index, result in enumerate(results)
                if result["status"] == "accepted"
            )
            assert results[1 - winner]["code"] == "BID_TOO_LOW"
            assert results[winner]["eventSeq"] == str(int(baseline) + 1)

        with connect(client, room_id, (amber, indigo)[winner]) as reconnect:
            reconnect.send_json({"type": "room.resume", "lastAppliedSeq": baseline})
            recovered = read_until(reconnect, "room.event")
            assert recovered["eventType"] == "bid.accepted"
            assert recovered["seq"] == results[winner]["eventSeq"]
            assert read_until(reconnect, "sync.complete")["asOfSeq"] == recovered["seq"]
            reconnect.send_json(bids[winner])
            assert read_until(reconnect, "command.result") == results[winner]
            reconnect.send_json({**bids[winner], "amountMinor": "140"})
            assert (
                read_until(reconnect, "command.result")["code"]
                == "IDEMPOTENCY_CONFLICT"
            )
        assert (
            client.get(f"/api/v1/rooms/{room_id}", headers=indigo).json()["asOfSeq"]
            == recovered["seq"]
        )


def test_overdue_lot_closes_once_after_restart(settings):
    with app_client(settings) as client:
        room_id, lot_id, amber, _ = room_fixture(client)
        with connect(client, room_id, amber) as socket:
            socket.send_json({"type": "room.resume", "lastAppliedSeq": None})
            read_until(socket, "sync.complete")
            request = {
                "type": "bid.place",
                "commandId": str(uuid4()),
                "lotId": lot_id,
                "amountMinor": "120",
            }
            socket.send_json(request)
            for _ in range(30):
                snapshot = client.get(f"/api/v1/rooms/{room_id}", headers=amber).json()
                if snapshot["state"]["lot"]["leaderMinor"] == "120":
                    break
                time.sleep(0.02)
            else:
                pytest.fail("Bid never committed")
            result = {
                "type": "command.result",
                "commandId": request["commandId"],
                "status": "accepted",
                "eventSeq": snapshot["asOfSeq"],
            }
        engine = create_engine(settings.database_url)
        with engine.begin() as db:
            db.execute(
                text(
                    "UPDATE auction_lots SET deadline = clock_timestamp() - interval '1 second'"
                )
            )
        engine.dispose()

    with app_client(settings) as restarted:
        with connect(restarted, room_id, amber) as socket:
            socket.send_json(
                {"type": "room.resume", "lastAppliedSeq": result["eventSeq"]}
            )
            event = read_until(socket, "room.event")
            assert event["eventType"] == "lot.closed"
            assert event["data"]["winnerSeat"] == 1
            assert event["data"]["remainingMinor"] == "880"
        snapshot = restarted.get(f"/api/v1/rooms/{room_id}", headers=amber).json()
        assert snapshot["state"]["status"] == "COMPLETE"
        assert snapshot["asOfSeq"] == str(int(result["eventSeq"]) + 1)
        with connect(restarted, room_id, amber) as socket:
            socket.send_json(
                {"type": "room.resume", "lastAppliedSeq": snapshot["asOfSeq"]}
            )
            read_until(socket, "sync.complete")
            socket.send_json(request)
            assert read_until(socket, "command.result") == result
            socket.send_json({**request, "commandId": str(uuid4())})
            assert read_until(socket, "command.result")["code"] == "BID_CLOSED"


def test_auth_and_websocket_origin(settings):
    with app_client(settings) as client:
        assert client.get("/api/v1/rooms").status_code == 401
        assert client.post("/auth/local", json={"player": "amber"}).status_code == 403
        amber = sign_in(client, "amber")
        assert (
            write(
                client,
                "/api/v1/rooms",
                {**amber, "X-CSRF-Token": "bad"},
                {"editionId": "practice-v1"},
            ).status_code
            == 403
        )
        room_id = write(
            client, "/api/v1/rooms", amber, {"editionId": "practice-v1"}
        ).json()["roomId"]
        with pytest.raises(WebSocketDisconnect):
            with connect(client, room_id, {**amber, "Origin": "https://other.example"}):
                pytest.fail("Unexpected WebSocket upgrade")
        indigo = sign_in(client, "indigo")
        with pytest.raises(WebSocketDisconnect):
            with connect(client, room_id, indigo):
                pytest.fail("Unexpected WebSocket upgrade")


def test_github_pkce_and_single_use_state(settings, monkeypatch):
    settings = replace(
        settings,
        github_client_id="test-client",
        github_client_secret="test-secret",
        github_ids=frozenset({"42"}),
    )
    requests = []

    def github(request):
        requests.append(request)
        if request.url.path == "/login/oauth/access_token":
            return httpx.Response(200, json={"access_token": "temporary"})
        return httpx.Response(200, json={"id": 42, "login": "preview-player"})

    async_client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kwargs: async_client(transport=httpx.MockTransport(github), **kwargs),
    )
    with app_client(settings) as client:
        login = client.get("/auth/login", follow_redirects=False)
        params = parse_qs(urlsplit(login.headers["location"]).query)
        state = params["state"][0]
        assert params["code_challenge_method"] == ["S256"]
        assert "scope" not in params
        assert (
            client.get(
                "/auth/callback", params={"code": "one", "state": "wrong"}
            ).status_code
            == 400
        )
        callback = client.get(
            "/auth/callback",
            params={"code": "one", "state": state},
            follow_redirects=False,
        )
        assert callback.status_code == 303
        assert (
            client.get("/api/v1/session").json()["account"]["name"] == "preview-player"
        )
        assert len(requests) == 2
        verifier = parse_qs(requests[0].content.decode())["code_verifier"][0]
        challenge = (
            base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
            .decode()
            .rstrip("=")
        )
        assert params["code_challenge"] == [challenge]
        reused = client.get(
            "/auth/callback",
            params={"code": "two", "state": state},
            headers={"Cookie": f"arena_oauth_state={state}"},
        )
        assert reused.status_code == 400
        assert len(requests) == 2
