"""Run a local socket-capacity, bid-latency and restart drill with fictional data."""

import argparse
import asyncio
import json
import math
import os
import socket
import subprocess
import sys
from collections import Counter
from contextlib import ExitStack
from datetime import UTC, datetime
from time import monotonic
from uuid import uuid4

import httpx
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool
from websockets.asyncio.client import connect
from websockets.exceptions import InvalidStatus

STEADY_RATE = 5
BURST_RATE = 10
ROOM_SIZE = 10
SOCKETS = 20
COMMAND_TIMEOUT = 5
EXPECTED_REJECTIONS = {
    "ALREADY_LEADING",
    "BID_TOO_LOW",
    "INVALID_INCREMENT",
    "BID_CLOSED",
    "LOT_MISMATCH",
    "ROSTER_LIMIT",
    "INSUFFICIENT_BUDGET",
    "OVERSEAS_LIMIT",
    "ROLE_LIMIT",
}


def wall_time(timestamp):
    return datetime.fromisoformat(timestamp).timestamp()


def summary(values):
    if not values:
        return {"samples": 0}
    ordered = sorted(values)

    def percentile(fraction):
        return round(ordered[math.ceil(len(ordered) * fraction) - 1], 2)

    return {
        "samples": len(values),
        "p95_ms": percentile(0.95),
        "p99_ms": percentile(0.99),
    }


class Metrics:
    def __init__(self):
        self.ack = []
        self.delivery = []
        self.close = []
        self.statuses = Counter()
        self.phases = {}
        self.close_ids = set()
        self.recording = False


class Peer:
    def __init__(self, origin, metrics):
        self.origin = origin
        self.metrics = metrics
        self.http = httpx.AsyncClient(
            base_url=origin, headers={"Origin": origin}, trust_env=False
        )
        self.room_id = None
        self.seat = None
        self.seq = None
        self.lot = None
        self.socket = None
        self.reader = None
        self.synced = None
        self.pending = {}
        self.replay_events = 0

    async def sign_in(self):
        response = await self.http.post("/auth/local", json={"player": "guest"})
        response.raise_for_status()
        session = await self.http.get("/api/v1/session")
        session.raise_for_status()
        self.http.headers["X-CSRF-Token"] = session.json()["csrfToken"]

    async def write(self, route, body=None):
        response = await self.http.post(
            route, json=body, headers={"Idempotency-Key": str(uuid4())}
        )
        response.raise_for_status()
        return response.json()

    async def open(self):
        cursor = str(self.seq) if self.seq is not None else None
        self.synced = asyncio.Event()
        self.socket = await connect(
            self.origin.replace("http://", "ws://") + f"/ws/v1/rooms/{self.room_id}",
            origin=self.origin,
            subprotocols=["auctionarena.v1"],
            additional_headers={
                "Cookie": "; ".join(f"{k}={v}" for k, v in self.http.cookies.items())
            },
            open_timeout=COMMAND_TIMEOUT,
        )
        self.reader = asyncio.create_task(self.receive())
        await self.socket.send(
            json.dumps({"type": "room.resume", "lastAppliedSeq": cursor})
        )
        await asyncio.wait_for(self.synced.wait(), COMMAND_TIMEOUT)

    async def receive(self):
        async for message in self.socket:
            frame = json.loads(message)
            kind = frame["type"]
            if kind == "room.snapshot":
                self.seq = int(frame["asOfSeq"])
                self.lot = frame["state"]["lot"]
            elif kind == "sync.complete":
                assert self.seq == int(frame["asOfSeq"])
                self.synced.set()
            elif kind == "room.event":
                assert int(frame["seq"]) == self.seq + 1
                self.seq += 1
                if not self.synced.is_set():
                    self.replay_events += 1
                self.apply(frame)
            elif kind == "command.result":
                pending = self.pending.get(frame["commandId"])
                if pending is not None and not pending.done():
                    pending.set_result(frame)

    def apply(self, frame):
        event, data = frame["eventType"], frame["data"]
        now = datetime.now(UTC).timestamp()
        occurred = wall_time(frame["occurredAt"])
        if event in {"room.started", "lot.opened"}:
            self.lot = data["lot"]
        elif event == "bid.accepted":
            assert (
                self.lot and self.lot["id"] == data["lotId"] and not self.lot["closed"]
            )
            self.lot.update(
                leaderSeat=data["leaderSeat"],
                leaderMinor=data["amountMinor"],
                nextBidMinor=data["nextBidMinor"],
                deadlineAt=data["deadlineAt"],
            )
            if self.metrics.recording:
                self.metrics.delivery.append(max(0, 1000 * (now - occurred)))
        elif event == "lot.closed":
            assert (
                self.lot and self.lot["id"] == data["lotId"] and not self.lot["closed"]
            )
            self.lot["closed"] = True
            if self.metrics.recording and data["lotId"] not in self.metrics.close_ids:
                self.metrics.close_ids.add(data["lotId"])
                self.metrics.close.append(
                    1000 * (occurred - wall_time(self.lot["deadlineAt"]))
                )

    def command(self):
        return {
            "type": "bid.place",
            "commandId": str(uuid4()),
            "lotId": self.lot["id"],
            "amountMinor": self.lot["nextBidMinor"],
        }

    async def send(self, command, measure=False):
        key = command["commandId"]
        assert key not in self.pending
        sent = monotonic()
        waiter = asyncio.get_running_loop().create_future()
        self.pending[key] = waiter
        try:
            await self.socket.send(json.dumps(command))
            result = await asyncio.wait_for(waiter, COMMAND_TIMEOUT)
        finally:
            self.pending.pop(key, None)
        if measure:
            self.metrics.ack.append(1000 * (monotonic() - sent))
            status = result["status"]
            code = result.get("code")
            assert status == "accepted" or code in EXPECTED_REJECTIONS, result
            self.metrics.statuses[code or status] += 1
        return result

    async def close(self, allow_disconnect=False):
        if self.socket:
            await self.socket.close()
        reader, self.reader = self.reader, None
        self.socket = None
        if reader:
            outcome = (await asyncio.gather(reader, return_exceptions=True))[0]
            if isinstance(outcome, Exception) and (
                not allow_disconnect or isinstance(outcome, AssertionError)
            ):
                raise outcome


def fixture(engine):
    teams = [
        {"code": f"T{i}", "name": f"Fictional Club {i}", "purse": 12000, "squad": []}
        for i in range(ROOM_SIZE)
    ]
    players = [
        {
            "name": f"Fictional Player {n}",
            "role": ["Batter", "Bowler", "All-Rounder"][n % 3],
            "reserve": 30,
            "rating": 0,
            "overseas": n % 4 == 0,
            "info": {
                "form": None,
                "overseas": n % 4 == 0,
                "country": "Fixture",
                "setCode": "TEST",
            },
        }
        for n in range(1, 401)
    ]
    season = {
        "teams": teams,
        "players": players,
        "unit": "INR_LAKH",
        "asOf": "2026-12-07",
        "rules": {
            "accelerated_after": 400,
            "overseas_limit": 8,
            "extension_seconds": 3,
            "steps": [[100, 10], [200, 20]],
            "spread_bot_purse": True,
        },
    }
    with engine.begin() as db:
        db.execute(
            text("""
          INSERT INTO editions(id, label, athlete, role, budget, reserve, increment,
             duration_seconds, capacity, mode, ruleset_id, dataset_id,
             min_roster, max_roster, role_limit, season)
          VALUES ('pilot-fixture', 'Fictional pilot', 'Fictional Player 1', 'Bowler',
             12000, 30, 5, 10, 10, 'solo', 'pilot-v1', 'season-pilot-v1',
             18, 25, 25, CAST(:season AS jsonb))
        """),
            {"season": json.dumps(season)},
        )


class Instance:
    def __init__(self, env, port):
        self.env = env
        self.port = port
        self.origin = f"http://127.0.0.1:{port}"
        self.process = None

    async def start(self):
        start = monotonic()
        await asyncio.to_thread(self.require_unused_port)
        self.process = await asyncio.to_thread(
            subprocess.Popen,
            [
                sys.executable,
                "-m",
                "uvicorn",
                "arena.main:create_app",
                "--factory",
                "--loop",
                "arena.config:selector_loop_factory",
                "--host",
                "127.0.0.1",
                "--port",
                str(self.port),
                "--ws-max-size",
                "8192",
                "--no-access-log",
                "--log-level",
                "warning",
            ],
            env=self.env,
        )
        async with httpx.AsyncClient(trust_env=False, timeout=0.5) as client:
            while monotonic() - start < 15:
                if self.process.poll() is not None:
                    raise RuntimeError("Pilot instance exited before readiness")
                try:
                    reply = await client.get(self.origin + "/ready")
                    if reply.status_code == 200:
                        await asyncio.sleep(0.1)
                        if self.process.poll() is None:
                            return monotonic() - start
                except httpx.HTTPError:
                    pass
                await asyncio.sleep(0.1)
        raise TimeoutError("Pilot instance did not become ready")

    def require_unused_port(self):
        with socket.socket() as probe:
            probe.settimeout(0.3)
            if probe.connect_ex(("127.0.0.1", self.port)) == 0:
                raise RuntimeError("The pilot port already has a listener.")

    def stop(self):
        process, self.process = self.process, None
        if process and process.poll() is None:
            process.terminate()
            process.wait(timeout=10)


async def setup_rooms(peers):
    public, private, solo = peers[:10], peers[10:19], peers[19:]
    rooms = []
    for group, access in ((public, "public"), (private, "private"), (solo, "solo")):
        host = group[0]
        data = await host.write(
            "/api/v1/rooms",
            {
                "editionId": "pilot-fixture",
                "teamCode": "T0",
                "public": access == "public",
                "private": access == "private",
            },
        )
        rid = data["roomId"]
        host.room_id, host.seat = rid, 1
        rooms.append(rid)
        if access == "private":
            reply = await host.http.get(f"/api/v1/rooms/{rid}")
            reply.raise_for_status()
            code = reply.json()["state"]["joinCode"]
        for n, peer in enumerate(group[1:], 1):
            path = (
                f"/api/v1/public-auctions/{rid}/join"
                if access == "public"
                else "/api/v1/private-rooms/join"
            )
            body = {"teamCode": f"T{n}"}
            if access == "private":
                body["code"] = code
            joined = await peer.write(path, body)
            peer.room_id, peer.seat = rid, joined["seat"]
    return rooms


def active(peer):
    lot = peer.lot
    return (
        lot
        and not lot["closed"]
        and lot["leaderSeat"] != peer.seat
        and wall_time(lot["deadlineAt"]) - datetime.now(UTC).timestamp() > 0.15
    )


async def phase(peers, metrics, name, seconds, rate):
    start = monotonic()
    tasks = []
    count_before = len(metrics.ack)
    before = Counter(metrics.statuses)
    for i in range(seconds * rate):
        await asyncio.sleep(max(0, start + i / rate - monotonic()))
        choices = [peer for peer in peers if active(peer)] or [
            peer for peer in peers if peer.lot
        ]
        if choices:
            peer = choices[i % len(choices)]
            command = peer.command()
            tasks.append(asyncio.create_task(peer.send(command, measure=True)))
    await asyncio.gather(*tasks)
    metrics.phases[name] = {
        "seconds": seconds,
        "target_sends": seconds * rate,
        "acknowledgements": len(metrics.ack) - count_before,
        "result_counts": dict(metrics.statuses - before),
    }


def validate_settlement(engine):
    with engine.connect() as db:
        assert (
            db.scalar(
                text("SELECT count(*) FROM room_seats WHERE remaining_budget < 0")
            )
            == 0
        )
        assert (
            db.scalar(
                text("""
           SELECT count(*) FROM (
              SELECT room_id, data->>'lotId' FROM room_events WHERE event_type='lot.closed'
                GROUP BY room_id, data->>'lotId' HAVING count(*) > 1
           ) duplicates
        """)
            )
            == 0
        )
        assert (
            db.scalar(
                text("""
           SELECT count(*) FROM room_seats s WHERE s.remaining_budget != 12000 -
               COALESCE((SELECT sum(leader_amount) FROM auction_lots l
                  WHERE l.room_id=s.room_id AND l.leader_seat_no=s.seat_no AND l.closed_at IS NOT NULL), 0)
        """)
            )
            == 0
        )


async def drill_restart(instance, peers, engine):
    chosen = None
    search_until = monotonic() + 15
    while chosen is None and monotonic() < search_until:
        for peer in peers:
            if not active(peer):
                continue
            command = peer.command()
            # No waiter is registered, so the client drops this acknowledgement.
            await peer.socket.send(json.dumps(command))
            until = monotonic() + COMMAND_TIMEOUT
            outcome = None
            while monotonic() < until:
                with engine.connect() as db:
                    outcome = db.scalar(
                        text(
                            "SELECT result FROM command_receipts WHERE command_id=:id"
                        ),
                        {"id": command["commandId"]},
                    )
                if outcome:
                    break
                await asyncio.sleep(0.04)
            assert outcome is not None, "Bid receipt did not commit"
            if outcome["status"] == "accepted":
                chosen = peer, command, outcome
                break
        if chosen is None:
            await asyncio.sleep(0.15)
    assert chosen is not None, "No bid was available for the restart drill"
    peer, command, accepted = chosen
    await asyncio.to_thread(instance.stop)
    await asyncio.gather(*(player.close(allow_disconnect=True) for player in peers))
    with engine.connect() as db:
        deadline = db.scalar(
            text("SELECT deadline FROM auction_lots WHERE id=:lot"),
            {"lot": command["lotId"]},
        )
    await asyncio.sleep(max(0, (deadline - datetime.now(UTC)).total_seconds()) + 0.15)
    cold = await instance.start()
    start = monotonic()
    await asyncio.gather(*(player.open() for player in peers))
    duration = monotonic() - start
    repeated = await peer.send(command)
    assert repeated == accepted, "Committed acknowledgement changed after restart"
    limit = monotonic() + COMMAND_TIMEOUT
    while monotonic() < limit:
        with engine.connect() as db:
            award = db.execute(
                text("""
              SELECT closed_at, leader_seat_no FROM auction_lots WHERE id=:lot
            """),
                {"lot": command["lotId"]},
            ).first()
        if award and award[0]:
            assert award[1] is not None
            break
        await asyncio.sleep(0.1)
    else:
        raise AssertionError("Overdue lot did not settle after restart")
    assert duration <= COMMAND_TIMEOUT
    validate_settlement(engine)
    return {
        "cold_start_ms": round(1000 * cold, 2),
        "all_20_resume_ms": round(1000 * duration, 2),
        "replayed_events": sum(p.replay_events for p in peers),
        "receipt_repeated": True,
        "overdue_lot_closed": True,
        "purse_reconciled": True,
    }


async def run(instance, engine, args):
    metrics = Metrics()
    peers = [Peer(instance.origin, metrics) for _ in range(SOCKETS)]
    extra = None
    try:
        await instance.start()
        # Login transactions prune expired sessions. Keep setup separate from measured load.
        for peer in peers:
            await peer.sign_in()
        room_ids = await setup_rooms(peers)
        await asyncio.gather(*(peer.open() for peer in peers))
        # Use an existing, authorized seat for the over-cap attempt.
        extra = Peer(instance.origin, metrics)
        extra.http.cookies.update(peers[0].http.cookies)
        extra.room_id, extra.seat = peers[0].room_id, peers[0].seat
        try:
            await extra.open()
        except InvalidStatus as error:
            assert error.response.status_code == 403
        else:
            raise AssertionError("A 21st socket was admitted")
        await asyncio.gather(
            *(
                next(peer for peer in peers if peer.room_id == room_id).write(
                    f"/api/v1/rooms/{room_id}/start"
                )
                for room_id in room_ids
            )
        )
        fourth = await peers[0].write(
            "/api/v1/rooms", {"editionId": "pilot-fixture", "teamCode": "T0"}
        )
        fourth_start = await peers[0].http.post(
            f"/api/v1/rooms/{fourth['roomId']}/start",
            headers={"Idempotency-Key": str(uuid4())},
        )
        assert (
            fourth_start.status_code == 503
            and fourth_start.json()["error"]["code"] == "PREVIEW_CAPACITY"
        )
        metrics.recording = True
        await phase(peers, metrics, "steady", args.steady_seconds, STEADY_RATE)
        await phase(peers, metrics, "burst", args.burst_seconds, BURST_RATE)
        metrics.recording = False
        recovery = await drill_restart(instance, peers, engine)
        report = {
            "phases": metrics.phases,
            "ack": summary(metrics.ack),
            "delivery": summary(metrics.delivery),
            "close": summary(metrics.close),
            "recovery": recovery,
            "socket_cap_enforced": True,
            "room_cap_enforced": True,
        }
        print(json.dumps(report, indent=2), flush=True)
        assert metrics.statuses["accepted"] > 0 and metrics.close
        assert all(
            item["acknowledgements"] == item["target_sends"]
            for item in metrics.phases.values()
        )
        assert report["ack"]["p95_ms"] <= 300 and report["ack"]["p99_ms"] <= 750
        assert report["delivery"]["p95_ms"] <= 350 and report["close"]["p95_ms"] <= 500
    finally:
        for peer in peers + ([extra] if extra else []):
            try:
                await peer.close(allow_disconnect=True)
            finally:
                await peer.http.aclose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8021)
    parser.add_argument("--steady-seconds", type=int, default=120)
    parser.add_argument("--burst-seconds", type=int, default=60)
    args = parser.parse_args()
    if args.steady_seconds < 15 or args.burst_seconds < 1:
        parser.error("Use at least 15 steady seconds and one burst second.")
    uri = make_url(os.environ["ARENA_TEST_DATABASE_URL"])
    if uri.host not in {"127.0.0.1", "localhost", "::1"}:
        parser.error("Use a disposable PostgreSQL database on loopback.")
    schema = "pilot_" + uuid4().hex
    control = create_engine(uri, poolclass=NullPool)

    def schema_sql(statement):
        with control.begin() as db:
            db.execute(text(statement))

    with ExitStack() as cleanup:
        cleanup.callback(control.dispose)
        schema_sql(f'CREATE SCHEMA "{schema}"')
        cleanup.callback(schema_sql, f'DROP SCHEMA "{schema}" CASCADE')
        isolated = uri.update_query_dict({"options": "-csearch_path=" + schema})
        engine = create_engine(isolated, poolclass=NullPool)
        cleanup.callback(engine.dispose)
        env = {
            **os.environ,
            "ARENA_DATABASE_URL": isolated.render_as_string(hide_password=False),
            "ARENA_ORIGIN": f"http://127.0.0.1:{args.port}",
            "ARENA_LOCAL_LOGIN": "1",
            "ARENA_GITHUB_CLIENT_ID": "",
            "ARENA_GITHUB_CLIENT_SECRET": "",
            "ARENA_GITHUB_IDS": "",
        }
        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"], env=env, check=True
        )
        fixture(engine)
        instance = Instance(env, args.port)
        cleanup.callback(instance.stop)
        with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
            runner.run(run(instance, engine, args))


if __name__ == "__main__":
    main()
