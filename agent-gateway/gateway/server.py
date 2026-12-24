import asyncio
import logging
import signal

import grpc

from zionhq.agent_pb2_grpc import add_AgentLinkServicer_to_server

from gateway.config import GatewaySettings, get_gateway_settings
from gateway.servicer import AgentLinkServicer
from gateway.stale_sweep import run_forever
from gateway.tls import server_credentials

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("gateway.server")

SHUTDOWN_GRACE_S = 5


def build_server(
    settings: GatewaySettings, address: str | None = None
) -> tuple[grpc.aio.Server, int]:
    """Returns the server (not started) and the port it is bound to."""
    server = grpc.aio.server()
    add_AgentLinkServicer_to_server(AgentLinkServicer(), server)
    address = address or f"[::]:{settings.grpc_port}"
    if settings.tls_cert_file and settings.tls_key_file:
        credentials = server_credentials(settings.tls_cert_file, settings.tls_key_file)
        port = server.add_secure_port(address, credentials)
    elif settings.env == "dev":
        logger.warning("no TLS certificate set: serving plaintext, for development only")
        port = server.add_insecure_port(address)
    else:
        raise RuntimeError(
            "refusing to start without TLS: set ZIONHQ_GATEWAY_TLS_CERT_FILE and "
            "ZIONHQ_GATEWAY_TLS_KEY_FILE"
        )
    return server, port


async def serve() -> None:
    server, port = build_server(get_gateway_settings())

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for signum in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(signum, stop_event.set)

    sweep_task = asyncio.ensure_future(run_forever(stop_event))
    await server.start()
    logger.info("agent-gateway listening on :%d", port)
    try:
        await stop_event.wait()
    finally:
        sweep_task.cancel()
        await server.stop(SHUTDOWN_GRACE_S)


if __name__ == "__main__":
    asyncio.run(serve())
