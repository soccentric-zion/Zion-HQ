import os

import grpc
import pytest_asyncio

from app.db.base import Base, configure_for_tests, get_engine, get_session_factory
from zionhq.agent_pb2_grpc import AgentLinkStub
from gateway.config import GatewaySettings
from gateway.server import Gateway
from tests.factories import make_authorized_device_with_credential, make_tenant

TEST_DB_URL = os.environ.get(
    "ZIONHQ_TEST_DATABASE_URL",
    "postgresql+asyncpg://zionhq:zionhq@localhost:55432/zionhq_test",
)


@pytest_asyncio.fixture(autouse=True)
async def _db():
    configure_for_tests(TEST_DB_URL)
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield
    await engine.dispose()


@pytest_asyncio.fixture
async def db_session():
    async with get_session_factory()() as session:
        yield session


@pytest_asyncio.fixture
async def start_gateway():
    """Starts gateways that share the test database, as replicas do."""
    running = []

    async def start(**settings) -> Gateway:
        settings = {"poll_interval_s": 0.05} | settings
        gateway = Gateway(GatewaySettings(**settings), "127.0.0.1:0")
        await gateway.start()
        running.append(gateway)
        return gateway

    yield start
    for gateway in running:
        await gateway.stop()


@pytest_asyncio.fixture
async def gateway(start_gateway):
    return await start_gateway()


@pytest_asyncio.fixture
async def gateway_stub(gateway):
    async with grpc.aio.insecure_channel(f"127.0.0.1:{gateway.port}") as channel:
        yield AgentLinkStub(channel)


@pytest_asyncio.fixture
async def device(db_session):
    """A paired device; device.credential is its raw token."""
    tenant = await make_tenant(db_session)
    device, credential = await make_authorized_device_with_credential(db_session, tenant)
    device.credential = credential
    return device
