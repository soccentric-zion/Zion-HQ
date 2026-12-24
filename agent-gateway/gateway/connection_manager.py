"""The device streams this gateway process holds.

Other replicas hold their own. Which stream is a device's newest is decided by
``device.connection_id`` in Postgres, not here (see delivery.py).
"""

import asyncio
import uuid
from dataclasses import dataclass, field

import grpc

from zionhq.agent_pb2 import ServerFrame


@dataclass(eq=False)
class Connection:
    device_id: uuid.UUID
    credential_id: uuid.UUID
    token_hash: str
    id: uuid.UUID = field(default_factory=uuid.uuid4)
    # Frames for the device. Bounded: a device that stops reading also stops
    # being read from.
    outbound: asyncio.Queue[ServerFrame] = field(default_factory=lambda: asyncio.Queue(256))
    # Set when DeviceIdentity arrives, so config is not sent on stale data.
    identified: bool = False
    opened_at: float = field(default_factory=lambda: asyncio.get_running_loop().time())
    # Set once, to end the stream with a status the device can act on.
    closed: asyncio.Future[tuple[grpc.StatusCode, str]] = field(
        default_factory=lambda: asyncio.get_running_loop().create_future()
    )

    def close(self, code: grpc.StatusCode, reason: str) -> None:
        if not self.closed.done():
            self.closed.set_result((code, reason))

    def supersede(self) -> None:
        self.close(grpc.StatusCode.ABORTED, "replaced by a newer connection from this device")


class ConnectionManager:
    def __init__(self) -> None:
        self._connections: dict[uuid.UUID, Connection] = {}

    def register(self, connection: Connection) -> None:
        previous = self._connections.get(connection.device_id)
        self._connections[connection.device_id] = connection
        if previous is not None:
            previous.supersede()

    def unregister(self, connection: Connection) -> None:
        # The device may already be connected again.
        if self._connections.get(connection.device_id) is connection:
            del self._connections[connection.device_id]

    def all(self) -> list[Connection]:
        return list(self._connections.values())
