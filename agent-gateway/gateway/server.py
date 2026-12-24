import asyncio
import logging
import signal

import grpc

from zionhq.agent_pb2_grpc import add_AgentLinkServicer_to_server

from gateway.config import GatewaySettings, get_gateway_settings
from gateway.connection_manager import ConnectionManager
from gateway.delivery import Delivery
from gateway.servicer import AgentLinkServicer
from gateway.stale_sweep import run_forever
from gateway.tls import server_credentials

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("gateway.server")

SHUTDOWN_GRACE_S = 5


def _options(settings: GatewaySettings) -> list[tuple[str, int]]:
    return [
        ("grpc.max_receive_message_length", settings.max_frame_bytes),
        # A peer that connects but does not finish TLS, or opens no stream.
        ("grpc.server_handshake_timeout_ms", int(settings.first_frame_timeout_s * 1000)),
        ("grpc.max_connection_idle_ms", int(settings.first_frame_timeout_s * 1000)),
        # Notice a device that lost power, and let devices ping as often.
        ("grpc.keepalive_time_ms", 30_000),
        ("grpc.keepalive_timeout_ms", 10_000),
        ("grpc.http2.min_ping_interval_without_data_ms", 10_000),
        ("grpc.keepalive_permit_without_calls", 1),
        # Two gateways must not silently share a port.
        ("grpc.so_reuseport", 0),
    ]


class Gateway:
    """The device port, and the task that delivers commands and config."""

    def __init__(self, settings: GatewaySettings, address: str | None = None) -> None:
        self.connections = ConnectionManager()
        self.delivery = Delivery(self.connections, settings)
        self._server = grpc.aio.server(
            options=_options(settings), maximum_concurrent_rpcs=settings.max_streams
        )
        add_AgentLinkServicer_to_server(
            AgentLinkServicer(self.connections, settings), self._server
        )
        self.port = self._bind(settings, address or f"[::]:{settings.grpc_port}")
        self._delivery_task: asyncio.Task | None = None

    def _bind(self, settings: GatewaySettings, address: str) -> int:
        if settings.tls_cert_file and settings.tls_key_file:
            return self._server.add_secure_port(
                address, server_credentials(settings.tls_cert_file, settings.tls_key_file)
            )
        if settings.env == "dev":
            logger.warning("no TLS certificate set: serving plaintext, for development only")
            return self._server.add_insecure_port(address)
        raise RuntimeError(
            "refusing to start without TLS: set ZIONHQ_GATEWAY_TLS_CERT_FILE and "
            "ZIONHQ_GATEWAY_TLS_KEY_FILE"
        )

    async def start(self) -> None:
        await self._server.start()
        self._delivery_task = asyncio.create_task(self.delivery.run_forever())

    async def stop(self, grace: float | None = None) -> None:
        if self._delivery_task:
            self._delivery_task.cancel()
        await self._server.stop(grace)


async def serve() -> None:
    settings = get_gateway_settings()
    if not settings.config_signing_public_key_bytes:
        # A device paired without it can never accept config from HQ.
        problem = "ZIONHQ_GATEWAY_CONFIG_SIGNING_PUBLIC_KEY(_FILE) is not set"
        if settings.env != "dev":
            raise RuntimeError(f"refusing to start: {problem}")
        logger.warning("%s: devices paired now will refuse config pushes", problem)
    gateway = Gateway(settings)

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for signum in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(signum, stop_event.set)

    sweep_task = asyncio.create_task(run_forever(stop_event))
    await gateway.start()
    logger.info("agent-gateway listening on :%d", gateway.port)
    try:
        await stop_event.wait()
    finally:
        sweep_task.cancel()
        await gateway.stop(SHUTDOWN_GRACE_S)


if __name__ == "__main__":
    asyncio.run(serve())
