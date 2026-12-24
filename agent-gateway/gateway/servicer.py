"""gRPC glue: AgentLink.Connect bidi stream. Business logic per frame type
lives in handlers.py; this module owns connection lifecycle, auth, and
dispatch.

Auth model: only PairingHandshake and Heartbeat frames carry a credential
token (see proto/zionhq/agent.proto). The token is checked at connect and on
every later Heartbeat. For every frame the credential row and the device's
pairing state are read again, so a revoke, disable, rotate or delete takes
effect on an open connection; delivery.py does the same check every second
for a device that is silent.
"""

import asyncio
import hmac
import logging
from datetime import datetime, UTC

import grpc
from sqlalchemy import update
from sqlalchemy.exc import DataError

from app.config import get_settings
from app.db.base import get_session_factory
from app.models.frame_receipt import FrameReceipt
from app.services.credentials import hash_token
from zionhq.agent_pb2 import (
    AgentFrame,
    FrameAck,
    HeartbeatAck,
    PairingResult,
    ServerFrame,
    SignedUploadUrl,
)
from zionhq.agent_pb2_grpc import AgentLinkServicer as _AgentLinkServicer

from gateway import handlers, receipts
from gateway.auth import (
    PairingError,
    redeem_pairing_token,
    still_authorized,
    validate_long_lived_credential,
)
from gateway.config import GatewaySettings, get_gateway_settings
from gateway.connection_manager import Connection, ConnectionManager

logger = logging.getLogger("gateway.servicer")

PRUNE_INTERVAL_S = 3600


class StreamRefused(Exception):
    """Ends the stream with this status."""

    def __init__(self, code: grpc.StatusCode, reason: str) -> None:
        super().__init__(reason)
        self.code = code
        self.reason = reason


class RateLimiter:
    """Token bucket that makes the caller wait instead of refusing."""

    def __init__(self, per_s: float, burst: int) -> None:
        self._per_s = per_s
        self._burst = burst
        self._tokens = float(burst)
        self._at = asyncio.get_running_loop().time()

    async def acquire(self) -> None:
        now = asyncio.get_running_loop().time()
        self._tokens = min(self._burst, self._tokens + (now - self._at) * self._per_s)
        self._at = now
        self._tokens -= 1
        if self._tokens < 0:
            await asyncio.sleep(-self._tokens / self._per_s)


class AgentLinkServicer(_AgentLinkServicer):
    def __init__(
        self,
        connections: ConnectionManager | None = None,
        settings: GatewaySettings | None = None,
    ) -> None:
        self.connections = connections or ConnectionManager()
        self._settings = settings or get_gateway_settings()

    async def Connect(self, request_iterator, context):
        try:
            first = await asyncio.wait_for(
                _anext_or_none(request_iterator), self._settings.first_frame_timeout_s
            )
        except TimeoutError:
            await context.abort(grpc.StatusCode.DEADLINE_EXCEEDED, "no first frame in time")
        if first is None:
            return

        if first.HasField("pairing_handshake"):
            yield await self._pair(first.pairing_handshake.pairing_token)
            return  # device reconnects with a Heartbeat using its new credential

        if not first.HasField("heartbeat"):
            await context.abort(
                grpc.StatusCode.INVALID_ARGUMENT,
                "first frame must be pairing_handshake or heartbeat",
            )

        connection = await self._open(first)
        if connection is None:
            await context.abort(
                grpc.StatusCode.UNAUTHENTICATED, "invalid credential or device disabled"
            )

        self.connections.register(connection)
        reader = asyncio.create_task(self._read(request_iterator, connection))
        try:
            yield _heartbeat_ack()
            async for frame in _outbound(connection, reader):
                yield frame
        finally:
            self.connections.unregister(connection)
            reader.cancel()
        if connection.closed.done():
            await context.abort(*connection.closed.result())

    async def _open(self, first: AgentFrame) -> Connection | None:
        heartbeat = first.heartbeat
        async with get_session_factory()() as session:
            found = await validate_long_lived_credential(
                session, heartbeat.device_id, heartbeat.credential_token
            )
            if found is None:
                return None
            device, credential = found
            connection = Connection(
                device_id=device.id,
                credential_id=credential.id,
                token_hash=credential.token_hash,
            )
            # From here on this is the device's stream, on every replica.
            device.connection_id = connection.id
            device.agent_version = handlers._text(heartbeat.agent_version) or device.agent_version
            _seen(device)
            await session.commit()
            return connection

    async def _read(self, request_iterator, connection: Connection) -> None:
        """Handles the device's frames one at a time, in order."""
        limiter = RateLimiter(self._settings.frames_per_s, self._settings.frame_burst)
        pruned_at = float("-inf")
        try:
            while (frame := await _anext_or_none(request_iterator)) is not None:
                await limiter.acquire()
                now = asyncio.get_running_loop().time()
                prune = frame.seq != 0 and now - pruned_at > PRUNE_INTERVAL_S
                if prune:
                    pruned_at = now
                for response in await self._handle(connection, frame, prune):
                    await connection.outbound.put(response)
        except StreamRefused as exc:
            connection.close(exc.code, exc.reason)
        except Exception:
            # Not acked, so the device keeps the frame and sends it again.
            logger.exception("device %s: frame could not be stored", connection.device_id)
            connection.close(grpc.StatusCode.UNAVAILABLE, "HQ could not store the frame; retry")

    async def _handle(
        self, connection: Connection, frame: AgentFrame, prune: bool
    ) -> list[ServerFrame]:
        durable = frame.seq != 0
        if durable and (problem := receipts.problem_with(frame.spool_epoch, frame.seq)):
            raise StreamRefused(grpc.StatusCode.INVALID_ARGUMENT, problem)

        async with get_session_factory()() as session:
            device = await still_authorized(
                session, connection.device_id, connection.credential_id
            )
            if device is None:
                raise StreamRefused(grpc.StatusCode.UNAUTHENTICATED, "credential no longer valid")

            responses: list[ServerFrame] = []
            is_new = not durable or await receipts.claim(
                session, device.id, frame.spool_epoch, frame.seq
            )
            # A repeated upload request still needs its answer: the URL.
            asks_again = frame.HasField("log_upload_request") and bool(
                frame.log_upload_request.request_ref
            )
            if is_new or asks_again:
                try:
                    # A savepoint, so that a refused frame's receipt remains.
                    async with session.begin_nested():
                        response = await self._dispatch(session, connection, device, frame)
                    if response is not None:
                        responses.append(response)
                except (handlers.FrameRejected, DataError) as exc:
                    await self._reject(session, connection, frame, exc)

            if device.connection_id == connection.id:
                _seen(device)
            if durable and prune:
                await receipts.prune(
                    session,
                    device.id,
                    frame.spool_epoch,
                    frame.seq,
                    self._settings.receipt_retention_days,
                )
            await session.commit()

        if durable:
            ack = FrameAck(spool_epoch=frame.spool_epoch, up_to_seq=frame.seq)
            responses.append(ServerFrame(frame_ack=ack))
        return responses

    async def _reject(self, session, connection: Connection, frame: AgentFrame, exc) -> None:
        """Retrying cannot help, so the frame is acked, and kept as received."""
        reason = str(getattr(exc, "orig", None) or exc)
        logger.error(
            "device %s: refused %s frame seq=%d: %s",
            connection.device_id, frame.WhichOneof("body"), frame.seq, reason,
        )
        if frame.seq:
            await session.execute(
                update(FrameReceipt)
                .where(
                    FrameReceipt.device_id == connection.device_id,
                    FrameReceipt.spool_epoch == frame.spool_epoch,
                    FrameReceipt.seq == frame.seq,
                )
                .values(
                    reject_reason=handlers._text(reason), raw_frame=frame.SerializeToString()
                )
            )

    async def _dispatch(
        self, session, connection: Connection, device, frame: AgentFrame
    ) -> ServerFrame | None:
        body = frame.WhichOneof("body")
        if body == "heartbeat":
            heartbeat = frame.heartbeat
            same_token = hmac.compare_digest(
                hash_token(heartbeat.credential_token), connection.token_hash
            )
            if not same_token or heartbeat.device_id.lower() != str(connection.device_id):
                raise StreamRefused(
                    grpc.StatusCode.UNAUTHENTICATED, "heartbeat is for another credential"
                )
            return _heartbeat_ack()
        if body == "log_upload_request":
            request_ref, url, expires_in = await handlers.handle_log_upload_request(
                session, device, frame.log_upload_request
            )
            return ServerFrame(
                signed_upload_url=SignedUploadUrl(
                    request_ref=request_ref,
                    upload_url=url,
                    expires_at_unix_ms=_now_ms() + expires_in * 1000,
                )
            )
        if body == "identity":
            await handlers.handle_identity(session, device, frame.identity)
            connection.identified = True
        elif body == "telemetry_batch":
            await handlers.handle_telemetry_batch(session, device, frame.telemetry_batch)
        elif body == "fault_event":
            await handlers.handle_fault_event(session, device, frame.fault_event)
        elif body == "event_batch":
            await handlers.handle_event_batch(session, device, frame.event_batch)
        elif body == "alarm_event":
            await handlers.handle_alarm_event(session, device, frame.alarm_event)
        elif body == "health":
            await handlers.handle_health(session, device, frame.health)
        elif body == "config_report":
            await handlers.handle_config_report(session, device, frame.config_report)
        elif body == "update_progress":
            await handlers.handle_update_progress(session, device, frame.update_progress)
        elif body == "command_ack":
            await handlers.handle_command_ack(session, device, frame.command_ack)
        else:
            # A pairing handshake mid-stream, or a frame type newer than this
            # gateway: kept as received, not dropped.
            raise handlers.FrameRejected(f"unexpected frame: {body or 'unknown type'}")
        return None

    async def _pair(self, raw_token: str) -> ServerFrame:
        async with get_session_factory()() as session:
            try:
                device, long_lived = await redeem_pairing_token(session, raw_token)
                await session.commit()
            except PairingError as exc:
                logger.info("pairing refused: %s", exc.code)
                return ServerFrame(pairing_result=PairingResult(success=False, error=str(exc)))
        logger.info("device %s paired", device.id)
        return ServerFrame(
            pairing_result=PairingResult(
                success=True,
                device_id=str(device.id),
                credential_token=long_lived,
                config_signing_public_key=self._settings.config_signing_public_key_bytes,
            )
        )


async def _outbound(connection: Connection, reader: asyncio.Task):
    """Frames for the device until its side ends or the stream is closed;
    what is already queued by then is still sent."""
    queue = connection.outbound
    while True:
        while not queue.empty():
            yield queue.get_nowait()
        if reader.done() or connection.closed.done():
            return
        waiting = asyncio.ensure_future(queue.get())
        try:
            await asyncio.wait(
                {waiting, reader, connection.closed}, return_when=asyncio.FIRST_COMPLETED
            )
        finally:
            # False if it already holds a frame.
            waiting.cancel()
        if waiting.done() and not waiting.cancelled():
            yield waiting.result()


def _seen(device) -> None:
    device.online = True
    device.last_seen_at = datetime.now(UTC)


def _heartbeat_ack() -> ServerFrame:
    return ServerFrame(
        heartbeat_ack=HeartbeatAck(
            server_time_unix_ms=_now_ms(),
            next_heartbeat_interval_s=get_settings().heartbeat_interval_s,
        )
    )


def _now_ms() -> int:
    return int(datetime.now(UTC).timestamp() * 1000)


async def _anext_or_none(iterator):
    try:
        return await iterator.__anext__()
    except StopAsyncIteration:
        return None
