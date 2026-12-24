"""One connection cannot hold or flood the gateway."""

import asyncio
import time

import grpc

from tests.link import Link, fault
from zionhq import agent_pb2 as pb
from zionhq.agent_pb2_grpc import AgentLinkStub


async def test_stream_without_a_first_frame_is_ended(start_gateway):
    gateway = await start_gateway(first_frame_timeout_s=0.3)
    async with grpc.aio.insecure_channel(f"127.0.0.1:{gateway.port}") as channel:
        call = AgentLinkStub(channel).Connect()
        assert await asyncio.wait_for(call.code(), 5) == grpc.StatusCode.DEADLINE_EXCEEDED


async def test_connection_that_never_opens_a_stream_is_closed(start_gateway):
    gateway = await start_gateway(first_frame_timeout_s=1)
    reader, writer = await asyncio.open_connection("127.0.0.1", gateway.port)
    await asyncio.wait_for(reader.read(), 10)  # returns at end of file
    writer.close()


async def test_oversized_frame_is_refused(start_gateway, device):
    gateway = await start_gateway(max_frame_bytes=10_000)
    async with Link(gateway.port, device.id, device.credential) as link:
        await link.send(1, fault_event=pb.FaultEvent(message="x" * 20_000))
        assert await link.ended() == grpc.StatusCode.RESOURCE_EXHAUSTED


async def test_fast_sender_is_slowed_down_and_loses_nothing(start_gateway, device):
    gateway = await start_gateway(frames_per_s=20, frame_burst=5)
    async with Link(gateway.port, device.id, device.credential) as link:
        started = time.monotonic()
        for seq in range(1, 26):
            await link.send(seq, fault_event=fault())
        acks = [(await link.recv()).frame_ack.up_to_seq for _ in range(25)]
        assert acks == list(range(1, 26))
        assert time.monotonic() - started >= 0.9
