"""A simulated Zion device for exercising HQ without hardware.

It pairs, keeps a durable spool with FrameAck, and carries out every command
and config push the way a device should: once per command_id, refusing expired
commands and badly signed config. Updates and restores are downloaded and
checked but nothing is installed.

    python -m test_client.client pair HOST:PORT TOKEN --state dev.json --ca ca.crt
    python -m test_client.client run HOST:PORT --state dev.json --ca ca.crt

Without --ca the system's trusted CAs are used; --insecure means plaintext,
for a gateway in dev without a certificate. The state file holds the device's
credential. `run` options add faults, failing updates and lost links.
"""

import argparse
import asyncio
import hashlib
import json
import logging
import os
import random
import ssl
import sys
import time
import uuid
from http.client import HTTPConnection, HTTPSConnection
from pathlib import Path
from urllib.parse import urlsplit

import grpc
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from zionhq import agent_pb2 as pb
from zionhq.agent_pb2_grpc import AgentLinkStub

logger = logging.getLogger("simulated-device")


class PairingFailed(Exception):
    pass


def now_ms() -> int:
    return int(time.time() * 1000)


class State:
    """What a real device keeps in /pst, as one JSON file (mode 0600)."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self.data = json.loads(path.read_text()) if path.exists() else {}
        self.data.setdefault("epoch", uuid.uuid4().hex)
        for key, empty in {
            "seq": 0, "spool": [], "commands": {}, "config": {}, "config_revision": 0,
            "boot_count": 0, "version": "1.0.0",
        }.items():
            self.data.setdefault(key, empty)

    def save(self) -> None:
        tmp = self._path.with_name(self._path.name + ".new")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as file:
            json.dump(self.data, file)
        tmp.replace(self._path)

    def wipe(self) -> None:
        self._path.unlink(missing_ok=True)
        self.__init__(self._path)

    def add_frame(self, **body) -> None:
        """Queue a durable frame."""
        self.data["seq"] += 1
        frame = pb.AgentFrame(seq=self.data["seq"], spool_epoch=self.data["epoch"], **body)
        self.data["spool"].append([frame.seq, frame.SerializeToString().hex()])
        self.save()

    def frames_after(self, seq: int) -> list[pb.AgentFrame]:
        return [
            pb.AgentFrame.FromString(bytes.fromhex(raw))
            for number, raw in self.data["spool"]
            if number > seq
        ]

    def acked(self, ack: pb.FrameAck) -> None:
        if ack.spool_epoch == self.data["epoch"]:
            self.data["spool"] = [f for f in self.data["spool"] if f[0] > ack.up_to_seq]
            self.save()


class SimulatedDevice:
    def __init__(
        self,
        target: str,
        state_file: str | Path,
        *,
        ca_file: str | None = None,
        insecure: bool = False,
        serial: str = "SIM-0001",
        board: str = "kv260",
        telemetry_interval_s: float = 5,
        fail_updates: bool = False,
        drop_link_every_s: float = 0,
    ) -> None:
        self.target = target
        self.state = State(Path(state_file))
        self._ca = Path(ca_file).read_bytes() if ca_file else None
        self._insecure = insecure
        self._serial = serial
        self._board = board
        self._telemetry_interval_s = telemetry_interval_s
        self._fail_updates = fail_updates
        self._drop_link_every_s = drop_link_every_s
        self._wake = asyncio.Event()  # something new to send
        self._reset = asyncio.Event()
        self._outbox: list[pb.AgentFrame] = []  # frames that are not durable
        self._uploads: dict[str, asyncio.Future[str]] = {}
        self._jobs: set[asyncio.Task] = set()

    # ---- connection ----

    def _channel(self) -> grpc.aio.Channel:
        if self._insecure:
            return grpc.aio.insecure_channel(self.target)
        return grpc.aio.secure_channel(self.target, grpc.ssl_channel_credentials(self._ca))

    async def pair(self, token: str) -> str:
        """Returns the device id. Raises PairingFailed with HQ's reason."""
        async with self._channel() as channel:
            call = AgentLinkStub(channel).Connect()
            await call.write(
                pb.AgentFrame(pairing_handshake=pb.PairingHandshake(pairing_token=token))
            )
            answer = await call.read()
        if answer is grpc.aio.EOF:
            raise PairingFailed("HQ closed the connection")
        result = answer.pairing_result
        if not result.success:
            raise PairingFailed(result.error)
        self.state.data.update(
            device_id=result.device_id,
            credential=result.credential_token,
            signing_key=result.config_signing_public_key.hex(),
        )
        self.state.save()
        return result.device_id

    async def run(self) -> None:
        """Stay connected until cancelled, unpaired or refused by HQ."""
        self._reset.clear()
        self.state.data["boot_count"] += 1
        self.state.save()
        self.event("boot")
        for command_id, entry in self.state.data["commands"].items():
            if not entry["done"]:  # interrupted by a restart
                self._start(pb.Command.FromString(bytes.fromhex(entry["command"])), command_id)
        delay = 1.0
        try:
            while "credential" in self.state.data:
                started = time.monotonic()
                try:
                    await self._session()
                except grpc.aio.AioRpcError as exc:
                    logger.warning("link ended: %s %s", exc.code().name, exc.details())
                    if exc.code() == grpc.StatusCode.UNAUTHENTICATED:
                        raise
                if "credential" not in self.state.data:
                    return
                delay = 1.0 if time.monotonic() - started > 30 else min(delay * 2, 60)
                await asyncio.sleep(delay * random.uniform(0.5, 1))
        finally:
            for job in list(self._jobs):
                job.cancel()

    def _heartbeat(self) -> pb.AgentFrame:
        return pb.AgentFrame(
            heartbeat=pb.Heartbeat(
                device_id=self.state.data["device_id"],
                credential_token=self.state.data["credential"],
                sent_at_unix_ms=now_ms(),
                agent_version="simulated-device",
            )
        )

    async def _session(self) -> None:
        async with self._channel() as channel:
            call = AgentLinkStub(channel).Connect()
            await call.write(self._heartbeat())
            first = await call.read()
            if first is grpc.aio.EOF:
                return
            logger.info("connected")
            interval = first.heartbeat_ack.next_heartbeat_interval_s
            tasks = [
                asyncio.create_task(self._send(call)),
                asyncio.create_task(self._receive(call)),
                asyncio.create_task(self._reset.wait()),
                asyncio.create_task(self._every(interval, self._queue_heartbeat)),
                asyncio.create_task(self._every(self._telemetry_interval_s, self.telemetry)),
            ]
            if self._drop_link_every_s:
                tasks.append(asyncio.create_task(asyncio.sleep(self._drop_link_every_s)))
            try:
                done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                for task in done:
                    task.result()
            finally:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
                call.cancel()

    async def _every(self, seconds: float, action) -> None:
        while True:
            await asyncio.sleep(seconds)
            action()

    def _queue_heartbeat(self) -> None:
        self._post(self._heartbeat())

    def _post(self, frame: pb.AgentFrame) -> None:
        self._outbox.append(frame)
        self._wake.set()

    def _durable(self, **body) -> None:
        self.state.add_frame(**body)
        self._wake.set()

    async def _send(self, call) -> None:
        await call.write(
            pb.AgentFrame(
                identity=pb.DeviceIdentity(
                    serial=self._serial,
                    board=self._board,
                    hw_revision="1",
                    hostname=self._serial.lower(),
                    os_version=self.state.data["version"],
                    suite_version=self.state.data["version"],
                    config_revision=self.state.data["config_revision"],
                    boot_id=str(uuid.uuid4()),
                    boot_count=self.state.data["boot_count"],
                )
            )
        )
        sent = 0  # everything not acked is sent again on a new stream
        while True:
            self._wake.clear()
            while self._outbox:
                await call.write(self._outbox.pop(0))
            for frame in self.state.frames_after(sent):
                await call.write(frame)
                sent = frame.seq
            if not self._outbox and not self.state.frames_after(sent):
                await self._wake.wait()

    async def _receive(self, call) -> None:
        while (frame := await call.read()) is not grpc.aio.EOF:
            body = frame.WhichOneof("body")
            if body == "frame_ack":
                self.state.acked(frame.frame_ack)
            elif body == "command":
                self._command(frame.command)
            elif body == "config_push":
                self._config(frame.config_push)
            elif body == "signed_upload_url":
                waiting = self._uploads.pop(frame.signed_upload_url.request_ref, None)
                if waiting and not waiting.done():
                    waiting.set_result(frame.signed_upload_url.upload_url)

    # ---- reports ----

    def telemetry(self) -> None:
        value = 45 + random.uniform(-3, 3)
        sample = pb.TelemetrySample(
            metric="cpu_temp_c", value=value, recorded_at_unix_ms=now_ms()
        )
        self._durable(telemetry_batch=pb.TelemetryBatch(samples=[sample]))

    def event(self, kind: str, **detail) -> None:
        event = pb.DeviceEvent(
            kind=kind, actor="simulated", detail_json=json.dumps(detail), at_unix_ms=now_ms()
        )
        self._durable(event_batch=pb.EventBatch(events=[event]))

    def fault(self, code: str, *, cleared: bool = False) -> None:
        kind = pb.FaultEvent.CLEARED if cleared else pb.FaultEvent.RAISED
        self._durable(
            fault_event=pb.FaultEvent(
                code=code, severity=pb.FaultEvent.WARN, message="simulated", kind=kind,
                at_unix_ms=now_ms(), fault_code_ref=code if cleared else "",
            )
        )

    def alarm(self, alarm_id: int, name: str, *, active: bool = True) -> None:
        self._durable(
            alarm_event=pb.AlarmEvent(
                alarm_id=alarm_id, name=name, owner="simulated", active=active,
                severity="major" if active else "cleared", at_unix_ms=now_ms(),
            )
        )

    def health(self, score: float) -> None:
        self._durable(health=pb.HealthReport(score=score, at_unix_ms=now_ms()))

    # ---- config ----

    def _config(self, push: pb.ConfigPush) -> None:
        R = pb.ConfigReport
        payload = pb.ConfigPayload()
        try:
            key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(self.state.data["signing_key"]))
            key.verify(push.signature, push.payload)
        except (InvalidSignature, ValueError):
            # Not trusted, but the revision tells HQ which push this was.
            try:
                payload.ParseFromString(push.payload)
            except ValueError:
                pass
            report = R(revision=payload.revision, result=R.REJECTED_SIGNATURE, error="signature")
            self._durable(config_report=report)
            return
        payload.ParseFromString(push.payload)
        if payload.device_id != self.state.data["device_id"]:
            report = R(revision=payload.revision, result=R.REJECTED_INVALID, error="other device")
        elif payload.revision <= self.state.data["config_revision"]:
            return  # a copy of one that was already applied and reported
        else:
            self.state.data["config"].update(payload.daemon_yaml)
            self.state.data["config_revision"] = payload.revision
            report = R(revision=payload.revision, result=R.APPLIED)
        logger.info("config revision %d: %s", payload.revision, R.Result.Name(report.result))
        self._durable(config_report=report)

    # ---- commands ----

    def _command(self, command: pb.Command) -> None:
        known = self.state.data["commands"].get(command.command_id)
        if known:
            if known["done"]:
                self._ack(command.command_id, known["error"])
            return
        if 0 < command.expires_at_unix_ms < now_ms():
            self._finish(command.command_id, "expired")
            return
        self.state.data["commands"][command.command_id] = {
            "done": False, "command": command.SerializeToString().hex(),
        }
        self.state.save()
        self._start(command, command.command_id)

    def _start(self, command: pb.Command, command_id: str) -> None:
        async def job():
            kind = command.WhichOneof("kind")
            logger.info("command %s: %s", command_id, kind)
            try:
                await getattr(self, f"_do_{kind}")(command)
            except Exception as exc:  # noqa: BLE001 -- reported to HQ
                logger.warning("command %s failed: %r", command_id, exc)
                self._finish(command_id, str(exc) or repr(exc))
            else:
                self._finish(command_id, None)
                if kind == "factory_reset":
                    await self._until_sent()
                    self.state.wipe()
                    self._reset.set()

        task = asyncio.create_task(job())
        self._jobs.add(task)
        task.add_done_callback(self._jobs.discard)

    def _finish(self, command_id: str, error: str | None) -> None:
        self.state.data["commands"][command_id] = {"done": True, "error": error}
        self._ack(command_id, error)

    def _ack(self, command_id: str, error: str | None) -> None:
        self._durable(
            command_ack=pb.CommandAck(
                command_id=command_id, success=error is None, error=error or ""
            )
        )

    async def _until_sent(self) -> None:
        while self.state.data["spool"]:
            await asyncio.sleep(0.05)

    async def _http(self, url: str, body: bytes | None = None) -> bytes:
        def transfer() -> bytes:
            parts = urlsplit(url)
            if parts.scheme == "https":
                context = ssl.create_default_context()
                if self._ca:
                    context.load_verify_locations(cadata=self._ca.decode())
                http = HTTPSConnection(parts.netloc, timeout=60, context=context)
            else:
                http = HTTPConnection(parts.netloc, timeout=60)
            # No Content-Type: it is part of what some signed URLs sign.
            http.request("GET" if body is None else "PUT", f"{parts.path}?{parts.query}", body)
            response = http.getresponse()
            answer = response.read()
            http.close()
            if response.status != 200:
                raise OSError(f"storage answered {response.status}")
            return answer

        if not self._insecure and not url.startswith("https://"):
            raise ValueError("refusing a transfer that is not https")
        return await asyncio.to_thread(transfer)

    async def _do_take_backup_now(self, command: pb.Command) -> None:
        blob = json.dumps(self.state.data["config"]).encode()
        ref = command.command_id
        url = self._uploads[ref] = asyncio.get_running_loop().create_future()
        while not url.done():  # asked again if the link drops before the answer
            self._post(
                pb.AgentFrame(
                    log_upload_request=pb.LogUploadRequest(
                        kind=pb.LogUploadRequest.BACKUP, size_bytes_estimate=len(blob),
                        request_ref=ref, command_id=command.command_id,
                    )
                )
            )
            await asyncio.wait([url], timeout=10)
        await self._http(url.result(), blob)

    async def _do_restore(self, command: pb.Command) -> None:
        blob = await self._http(command.restore.backup_download_url)
        self.state.data["config"] = json.loads(blob)
        self.state.save()

    async def _do_factory_reset(self, command: pb.Command) -> None:
        self.event("audit", action="factory_reset")

    async def _do_apply_update(self, command: pb.Command) -> None:
        update = command.apply_update
        P = pb.UpdateProgress

        def progress(phase, percent, detail="") -> None:
            self._durable(
                update_progress=P(
                    rollout_id=update.rollout_id, artifact_id=update.artifact_id, phase=phase,
                    percent=percent, detail=detail, running_version=self.state.data["version"],
                )
            )

        progress(P.DOWNLOADING, 0)
        try:
            image = await self._http(update.artifact_download_url)
            if hashlib.sha256(image).hexdigest() != update.checksum_sha256.lower():
                raise ValueError("checksum does not match")
        except Exception as exc:
            progress(P.FAILED, 0, str(exc))
            raise
        for phase in (P.INSTALLING, P.REBOOTING, P.TRIAL):
            progress(phase, 100 if phase == P.TRIAL else 50)
            await asyncio.sleep(0.1)
        if self._fail_updates:
            progress(P.ROLLED_BACK, 100, "simulated failure in trial")
            raise RuntimeError("rolled back: simulated failure in trial")
        self.state.data["version"] = update.version
        progress(P.CONFIRMED, 100)


async def _main(args: argparse.Namespace) -> None:
    device = SimulatedDevice(
        args.target, args.state, ca_file=args.ca, insecure=args.insecure,
        **(
            {
                "serial": args.serial, "board": args.board, "fail_updates": args.fail_updates,
                "telemetry_interval_s": args.telemetry_interval,
                "drop_link_every_s": args.drop_link_every,
            }
            if args.command == "run"
            else {}
        ),
    )
    if args.command == "pair":
        try:
            print(f"paired as {await device.pair(args.token)}")
        except PairingFailed as exc:
            sys.exit(f"pairing failed: {exc}")
        return
    if "credential" not in device.state.data:
        sys.exit(f"{args.state} holds no credential: pair first")
    if args.fault:
        device.fault(args.fault)
    if args.health is not None:
        device.health(args.health)
    try:
        await asyncio.wait_for(device.run(), args.duration or None)
        print("factory reset: pair the device again")
    except TimeoutError:
        print(f"stopped after {args.duration:g} s; {len(device.state.data['spool'])} frames unsent")


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    commands = parser.add_subparsers(dest="command", required=True)
    pair, run = commands.add_parser("pair"), commands.add_parser("run")
    for sub in (pair, run):
        sub.add_argument("target", help="gateway HOST:PORT")
        sub.add_argument("--state", required=True, help="file for credential and spool")
        sub.add_argument("--ca", help="PEM file of the private CA to trust")
        sub.add_argument("--insecure", action="store_true", help="plaintext, dev only")
    pair.add_argument("token")
    run.add_argument("--duration", type=float, default=0, help="seconds; 0 runs until stopped")
    run.add_argument("--serial", default="SIM-0001")
    run.add_argument("--board", default="kv260")
    run.add_argument("--telemetry-interval", type=float, default=5)
    run.add_argument("--fault", help="raise this fault code at start")
    run.add_argument("--health", type=float, help="report this health score at start")
    run.add_argument("--fail-updates", action="store_true", help="roll back every update")
    run.add_argument("--drop-link-every", type=float, default=0, metavar="S")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    asyncio.run(_main(parser.parse_args()))


if __name__ == "__main__":
    main()
