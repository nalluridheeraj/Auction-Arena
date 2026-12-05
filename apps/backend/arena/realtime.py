import asyncio
import json
import logging
import re
from collections import defaultdict, deque
from contextlib import suppress
from datetime import datetime, timezone
from time import monotonic
from uuid import UUID

from anyio import CancelScope
from fastapi import WebSocket, WebSocketDisconnect
from sqlalchemy.exc import SQLAlchemyError

from .errors import ArenaError
from .identity import SESSION_COOKIE, Identity
from .rooms import Rooms, timestamp

log = logging.getLogger(__name__)
PROTOCOL = "auctionarena.v1"
MAX_INT = 9_223_372_036_854_775_807
DECIMAL = re.compile(r"0|[1-9][0-9]{0,18}")


def integer_string(value: object) -> int:
    if not isinstance(value, str) or not DECIMAL.fullmatch(value):
        raise ValueError("Expected integer as a decimal string")
    result = int(value)
    if result > MAX_INT:
        raise ValueError("Integer exceeds the allowed range")
    return result


class Delivery:
    def __init__(self) -> None:
        self._connections = defaultdict(set)
        self._count = 0
        self.jobs_changed = asyncio.Event()

    def subscribe(self, room_id: UUID) -> asyncio.Queue | None:
        if self._count >= 20:
            return None
        pending = asyncio.Queue(maxsize=64)
        self._connections[str(room_id)].add(pending)
        self._count += 1
        return pending

    def unsubscribe(self, room_id: UUID, pending: asyncio.Queue) -> None:
        key = str(room_id)
        self._connections[key].remove(pending)
        if not self._connections[key]:
            del self._connections[key]
        self._count -= 1

    def publish(self, event: dict | None) -> None:
        if event is None:
            return
        for queue in self._connections.get(event["roomId"], ()):
            if queue.full():
                while not queue.empty():
                    queue.get_nowait()
                queue.put_nowait(None)
            else:
                queue.put_nowait(event)

    async def run_timers(self, rooms: Rooms) -> None:
        while True:
            self.jobs_changed.clear()
            try:
                for room_id in await rooms.due_rooms():
                    self.publish(await rooms.advance(room_id))
                delay = await rooms.next_deadline_delay()
                if delay is None:
                    await self.jobs_changed.wait()
                else:
                    with suppress(TimeoutError):
                        await asyncio.wait_for(
                            self.jobs_changed.wait(), timeout=max(delay, 0.02)
                        )
            except SQLAlchemyError:
                log.warning("Timer runner is waiting for PostgreSQL")
                await asyncio.sleep(5)


async def frame(socket: WebSocket) -> dict:
    message = await socket.receive()
    if message["type"] == "websocket.disconnect":
        raise WebSocketDisconnect()
    value = message.get("text")
    if not isinstance(value, str) or len(value.encode()) > 8192:
        raise ValueError("Expected a text frame under 8 KiB")
    data = json.loads(value)
    if not isinstance(data, dict) or not isinstance(data.get("type"), str):
        raise ValueError("Expected an object with a frame type")
    return data


class RoomConnection:
    def __init__(
        self, socket: WebSocket, rooms: Rooms, identity: Identity, delivery: Delivery
    ) -> None:
        self.socket = socket
        self.rooms = rooms
        self.identity = identity
        self.delivery = delivery
        self.token = socket.cookies.get(SESSION_COOKIE)
        self.cursor = None
        self.recent_frames: deque[float] = deque()

    async def run(self, room_id: UUID) -> None:
        if (
            self.socket.headers.get("origin") != self.identity.settings.origin
            or PROTOCOL not in self.socket.scope["subprotocols"]
        ):
            await self.socket.close(code=1008)
            return

        actor = await self.identity.account(self.token)
        if actor is None or not await self.rooms.membership(room_id, actor.id):
            await self.socket.close(code=1008)
            return
        queue = self.delivery.subscribe(room_id)
        if queue is None:
            await self.socket.close(code=1013)
            return

        self.room_id = room_id
        self.actor_id = actor.id
        try:
            await self.socket.accept(subprotocol=PROTOCOL)
            resume = await asyncio.wait_for(frame(self.socket), timeout=6)
            if resume["type"] != "room.resume" or "lastAppliedSeq" not in resume:
                raise ValueError("Sync is required")
            last = resume["lastAppliedSeq"]
            await self.sync(None if last is None else integer_string(last))
            await self.loop(queue)
        except WebSocketDisconnect:
            pass
        except (ValueError, TimeoutError, ArenaError):
            await self.socket.close(code=1008)
        except SQLAlchemyError:
            await self.socket.close(code=1013)
        finally:
            self.delivery.unsubscribe(room_id, queue)

    async def loop(self, queue: asyncio.Queue) -> None:
        receive = asyncio.create_task(frame(self.socket))
        outgoing = asyncio.create_task(queue.get())
        check_at = monotonic() + 5
        try:
            while True:
                done, _ = await asyncio.wait(
                    (receive, outgoing),
                    timeout=max(0, check_at - monotonic()),
                    return_when=asyncio.FIRST_COMPLETED,
                )
                if receive in done:
                    await self.handle(receive.result())
                    receive = asyncio.create_task(frame(self.socket))
                if outgoing in done:
                    event = outgoing.result()
                    if event is None or int(event["seq"]) > self.cursor + 1:
                        await self.sync(self.cursor)
                    elif int(event["seq"]) == self.cursor + 1:
                        await self.socket.send_json(event)
                        self.cursor += 1
                    outgoing = asyncio.create_task(queue.get())
                if monotonic() >= check_at:
                    if await self.identity.account(self.token) is None:
                        raise ArenaError("SESSION_EXPIRED", "Sign in again.", 401)
                    await self.sync(self.cursor, announce=False)
                    check_at = monotonic() + 5
        finally:
            for task in (receive, outgoing):
                if not task.done():
                    task.cancel()
            with CancelScope(shield=True):
                await asyncio.gather(receive, outgoing, return_exceptions=True)

    async def sync(self, last: int | None, announce: bool = True) -> None:
        frames = await self.rooms.sync(self.room_id, self.actor_id, last)
        for data in frames:
            if data["type"] != "sync.complete" or announce:
                await self.socket.send_json(data)
        self.cursor = int(frames[-1]["asOfSeq"])

    async def handle(self, data: dict) -> None:
        now = monotonic()
        while self.recent_frames and now - self.recent_frames[0] >= 1:
            self.recent_frames.popleft()
        if len(self.recent_frames) >= 10:
            raise ArenaError("RATE_LIMITED", "Too many live commands.", 429)
        self.recent_frames.append(now)
        if data["type"] == "ping":
            await self.socket.send_json(
                {"type": "pong", "serverTime": timestamp(datetime.now(timezone.utc))}
            )
            return
        if data["type"] != "bid.place":
            raise ValueError("Unsupported frame")
        if set(data) != {"type", "commandId", "lotId", "amountMinor"}:
            raise ValueError("Invalid bid fields")
        try:
            command_id, lot_id = UUID(data["commandId"]), UUID(data["lotId"])
        except (TypeError, AttributeError) as exc:
            raise ValueError("Expected UUID values") from exc
        amount = integer_string(data["amountMinor"])
        if await self.identity.account(self.token) is None:
            raise ArenaError("SESSION_EXPIRED", "Sign in again.", 401)
        try:
            result, event = await self.rooms.bid(
                self.room_id, self.actor_id, command_id, lot_id, amount
            )
        except ArenaError as exc:
            result = {
                "type": "command.result",
                "commandId": str(command_id),
                "status": "rejected",
                "code": exc.code,
                "retryable": exc.retryable,
            }
        else:
            self.delivery.publish(event)
            if event is not None:
                self.delivery.jobs_changed.set()
        await self.socket.send_json(result)
