"""A device stream that tests drive frame by frame."""

import asyncio
import time

import grpc

from zionhq import agent_pb2 as pb
from zionhq.agent_pb2_grpc import AgentLinkStub


def now_ms() -> int:
    return int(time.time() * 1000)


class Link:
    def __init__(self, port: int, device_id, credential: str) -> None:
        self._channel = grpc.aio.insecure_channel(
            f"127.0.0.1:{port}", options=[("grpc.use_local_subchannel_pool", 1)]
        )
        self._hello = pb.AgentFrame(
            heartbeat=pb.Heartbeat(device_id=str(device_id), credential_token=credential)
        )

    async def __aenter__(self) -> "Link":
        self.call = AgentLinkStub(self._channel).Connect()
        await self.call.write(self._hello)
        assert (await self.recv()).HasField("heartbeat_ack")
        return self

    async def __aexit__(self, *_exc) -> None:
        self.call.cancel()
        await self._channel.close()

    async def send(self, seq: int = 0, epoch: str = "epoch-1", **body) -> None:
        durable = {"seq": seq, "spool_epoch": epoch} if seq else {}
        await self.call.write(pb.AgentFrame(**durable, **body))

    async def recv(self, timeout: float = 5) -> pb.ServerFrame:
        frame = await asyncio.wait_for(self.call.read(), timeout)
        if frame is grpc.aio.EOF:
            raise EOFError
        return frame

    async def store(self, seq: int, epoch: str = "epoch-1", **body) -> None:
        """Send a durable frame and wait for exactly its ack."""
        await self.send(seq, epoch, **body)
        frame = await self.recv()
        assert frame.frame_ack == pb.FrameAck(spool_epoch=epoch, up_to_seq=seq), frame

    async def silent(self, seconds: float = 0.4) -> bool:
        """True if the gateway sends nothing for that long. Ends the stream."""
        try:
            await self.recv(seconds)
        except TimeoutError:
            return True
        return False

    async def ended(self) -> grpc.StatusCode:
        """The status the gateway ends the stream with."""
        while True:
            try:
                await self.recv()
            except EOFError:
                return grpc.StatusCode.OK
            except grpc.aio.AioRpcError as exc:
                return exc.code()


def fault(code: str = "OVERTEMP", **kw) -> pb.FaultEvent:
    return pb.FaultEvent(code=code, severity=pb.FaultEvent.WARN, at_unix_ms=now_ms(), **kw)
