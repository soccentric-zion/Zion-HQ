"""Durable frames are stored once and acked only when stored (G22)."""

import asyncio
from datetime import datetime, timedelta, UTC

import grpc
import pytest
from sqlalchemy import func, select, text, update

from app.models.config_push import ConfigPush
from app.models.device_report import (
    DeviceConfigReport,
    DeviceEvent,
    DeviceHealth,
    DeviceUpdateProgress,
    ReportedAlarm,
)
from app.models.enums import (
    AlarmState,
    CommandKind,
    CommandStatus,
    ConfigPushStatus,
    DeviceRolloutStatus,
    RolloutStatus,
    RolloutTarget,
)
from app.models.fault import Fault
from app.models.frame_receipt import FrameReceipt
from app.models.pending_command import PendingCommand
from app.models.telemetry import TelemetrySample
from app.models.update import UpdateArtifact, UpdateRollout, UpdateRolloutDevice
from tests.link import Link, fault, now_ms
from zionhq import agent_pb2 as pb


async def _all(session, model):
    session.expire_all()
    return (await session.execute(select(model))).scalars().all()


async def _count(session, model) -> int:
    return (await session.execute(select(func.count()).select_from(model))).scalar_one()


async def test_every_durable_frame_type_is_stored_and_acked(gateway, device, db_session):
    at = now_ms()
    async with Link(gateway.port, device.id, device.credential) as link:
        await link.store(
            1,
            identity=pb.DeviceIdentity(
                serial="S1", board="kv260", hw_revision="B", hostname="zion", os_version="2.0",
                suite_version="1.4", config_revision=7, boot_id="b", boot_count=3,
            ),
        )
        await link.store(
            2,
            event_batch=pb.EventBatch(
                events=[
                    pb.DeviceEvent(kind="boot", detail_json='{"slot": "a"}', at_unix_ms=at),
                    pb.DeviceEvent(kind="audit", actor="zion", detail_json="not json"),
                    pb.DeviceEvent(kind="audit", detail_json='{"x": "\\u0000"}'),
                ]
            ),
        )
        await link.store(3, health=pb.HealthReport(score=80, factors={"cpu": 0.5}, at_unix_ms=at))
        await link.store(4, fault_event=fault())
        await link.store(
            5,
            telemetry_batch=pb.TelemetryBatch(
                samples=[
                    pb.TelemetrySample(metric="t", value=1, recorded_at_unix_ms=at),
                    pb.TelemetrySample(metric="t", value=float("nan"), recorded_at_unix_ms=at),
                ]
            ),
        )
        await link.store(
            6, config_report=pb.ConfigReport(revision=8, result=pb.ConfigReport.APPLIED)
        )
        await link.store(
            7, update_progress=pb.UpdateProgress(phase=pb.UpdateProgress.TRIAL, percent=90)
        )

    await db_session.refresh(device)
    assert (device.serial, device.board, device.board_rev) == ("S1", "kv260", "B")
    assert (device.os_version, device.boot_count) == ("2.0", 3)
    assert device.config_revision == 8
    assert device.health_score == 80
    details = [e.detail for e in await _all(db_session, DeviceEvent)]
    assert {"slot": "a"} in details and {"raw": "not json"} in details
    assert {"raw": '{"x": "\\u0000"}'} in details
    for model in (DeviceHealth, Fault, TelemetrySample, DeviceConfigReport, DeviceUpdateProgress):
        assert await _count(db_session, model) == 1, model


async def test_resent_frame_is_acked_again_but_stored_once(gateway, device, db_session):
    for _ in range(2):
        async with Link(gateway.port, device.id, device.credential) as link:
            await link.store(1, fault_event=fault("A"))
            await link.store(2, fault_event=fault("B"))
    async with Link(gateway.port, device.id, device.credential) as link:
        # A new spool counts from 1 again: not the same frame.
        await link.store(1, epoch="epoch-2", fault_event=fault("C"))
    assert sorted(f.code for f in await _all(db_session, Fault)) == ["A", "B", "C"]


async def test_overlapping_streams_on_two_replicas_store_each_frame_once(
    start_gateway, device, db_session
):
    one, two = await start_gateway(poll_interval_s=60), await start_gateway(poll_interval_s=60)
    frames = 40
    async with (
        Link(one.port, device.id, device.credential) as old,
        Link(two.port, device.id, device.credential) as new,
    ):

        async def run(link):
            for seq in range(1, frames + 1):
                await link.send(seq, fault_event=fault(f"F{seq}"))
            return [(await link.recv()).frame_ack.up_to_seq for _ in range(frames)]

        assert await asyncio.gather(run(old), run(new)) == [list(range(1, frames + 1))] * 2
    codes = [f.code for f in await _all(db_session, Fault)]
    assert sorted(codes) == sorted(f"F{n}" for n in range(1, frames + 1))


async def test_no_ack_when_the_frame_cannot_be_committed(gateway, device, db_session):
    await db_session.execute(text("ALTER TABLE fault ADD CONSTRAINT refuse CHECK (false)"))
    await db_session.commit()
    async with Link(gateway.port, device.id, device.credential) as link:
        await link.send(1, fault_event=fault())
        with pytest.raises(grpc.aio.AioRpcError) as end:  # and no ack before it
            await link.recv()
    assert end.value.code() == grpc.StatusCode.UNAVAILABLE
    assert await _count(db_session, FrameReceipt) == 0

    await db_session.execute(text("ALTER TABLE fault DROP CONSTRAINT refuse"))
    await db_session.commit()
    async with Link(gateway.port, device.id, device.credential) as link:
        await link.store(1, fault_event=fault())
    assert await _count(db_session, Fault) == 1


async def test_frame_that_can_never_be_stored_does_not_block_the_spool(
    gateway, device, db_session
):
    async with Link(gateway.port, device.id, device.credential) as link:
        await link.store(1, fault_event=pb.FaultEvent(code="X", at_unix_ms=2**62))
        await link.store(2, health=pb.HealthReport(score=float("inf")))
        await link.store(3, fault_event=fault("GOOD"))
    assert [f.code for f in await _all(db_session, Fault)] == ["GOOD"]
    refused = [r for r in await _all(db_session, FrameReceipt) if r.reject_reason]
    assert sorted(r.seq for r in refused) == [1, 2]
    raw = next(r for r in refused if r.seq == 1).raw_frame
    assert pb.AgentFrame.FromString(raw).fault_event.code == "X"


@pytest.mark.parametrize("durable", [{"seq": 1}, {"seq": 2**63, "spool_epoch": "e"}])
async def test_unusable_seq_or_epoch_ends_the_stream(gateway, device, durable):
    async with Link(gateway.port, device.id, device.credential) as link:
        await link.call.write(pb.AgentFrame(fault_event=fault(), **durable))
        assert await link.ended() == grpc.StatusCode.INVALID_ARGUMENT


async def test_old_receipts_are_pruned_only_behind_the_device(gateway, device, db_session):
    async with Link(gateway.port, device.id, device.credential) as link:
        for seq in range(1, 5):
            await link.store(seq, fault_event=fault(f"F{seq}"))
    await db_session.execute(
        update(FrameReceipt).values(received_at=func.now() - timedelta(days=30))
    )
    await db_session.commit()
    async with Link(gateway.port, device.id, device.credential) as link:
        await link.store(3, fault_event=fault("F3"))  # never got the ack for 3 and 4
        await link.store(4, fault_event=fault("F4"))
    assert await _count(db_session, Fault) == 4
    assert sorted(r.seq for r in await _all(db_session, FrameReceipt)) == [3, 4]


async def test_alarm_is_one_row_from_raise_to_clear(gateway, device, db_session):
    async with Link(gateway.port, device.id, device.credential) as link:
        alarm = {"alarm_id": 0xF1230001, "name": "fan", "active": True}
        await link.store(1, alarm_event=pb.AlarmEvent(severity="minor", **alarm))
        await link.store(2, alarm_event=pb.AlarmEvent(severity="critical", **alarm))
        [row] = await _all(db_session, ReportedAlarm)
        assert (row.severity, row.state) == ("critical", AlarmState.active)
        await link.store(3, alarm_event=pb.AlarmEvent(alarm_id=0xF1230001, severity="cleared"))
        [row] = await _all(db_session, ReportedAlarm)
        assert row.state == AlarmState.resolved and row.resolved_at
        await link.store(4, alarm_event=pb.AlarmEvent(severity="minor", **alarm))
    assert await _count(db_session, ReportedAlarm) == 2


async def test_progress_and_ack_set_the_devices_part_of_a_rollout(gateway, device, db_session):
    artifact = UpdateArtifact(
        tenant_id=device.tenant_id, version="2", target_board_rev="B", storage_url="k",
        checksum_sha256="0",
    )
    db_session.add(artifact)
    await db_session.flush()
    rollout = UpdateRollout(
        artifact_id=artifact.id, target=RolloutTarget.all, status=RolloutStatus.in_progress
    )
    db_session.add(rollout)
    await db_session.flush()
    row = UpdateRolloutDevice(rollout_id=rollout.id, device_id=device.id)
    db_session.add(row)
    await db_session.commit()

    def progress(phase, **kw):
        return pb.UpdateProgress(rollout_id=str(rollout.id), phase=phase, **kw)

    async with Link(gateway.port, device.id, device.credential) as link:
        await link.store(1, update_progress=progress(pb.UpdateProgress.INSTALLING, percent=40))
        await db_session.refresh(row)
        assert (row.status, row.percent) == (DeviceRolloutStatus.applying, 40)
        await link.store(2, update_progress=progress(pb.UpdateProgress.ROLLED_BACK, detail="bad"))
    await db_session.refresh(row)
    await db_session.refresh(rollout)
    assert (row.status, row.error) == (DeviceRolloutStatus.failed, "bad")

    # Sent again as update:2; a late answer to update:1 says nothing about it.
    row.status, row.command_id = DeviceRolloutStatus.applying, "update:2"
    for command_id in ("update:1", "update:2"):
        db_session.add(
            PendingCommand(
                device_id=device.id, command_id=command_id, kind=CommandKind.apply_update,
                status=CommandStatus.sent,
                payload={"rollout_id": str(rollout.id), "artifact_id": str(artifact.id),
                         "storage_key": "k", "checksum_sha256": "0", "version": "2"},
                last_sent_at=datetime.now(UTC), attempts=1,
            )
        )
    await db_session.commit()
    async with Link(gateway.port, device.id, device.credential) as link:
        await link.call.write(
            pb.AgentFrame(
                seq=3, spool_epoch="epoch-1",
                command_ack=pb.CommandAck(command_id="update:1", error="late"),
            )
        )
        while not (await link.recv()).HasField("frame_ack"):
            pass  # both commands are sent again on this new stream
        await db_session.refresh(row)
        assert row.status == DeviceRolloutStatus.applying
        await link.send(4, command_ack=pb.CommandAck(command_id="update:2", success=True))
        while not (await link.recv()).HasField("frame_ack"):
            pass
    await db_session.refresh(row)
    assert row.status == DeviceRolloutStatus.succeeded
    # Halting or finishing the rollout is the API worker's decision.
    assert rollout.status == RolloutStatus.in_progress


async def test_config_report_sets_the_push_result(gateway, device, db_session):
    push = ConfigPush(
        device_id=device.id, revision=4, payload=b"p", signature=b"s",
        status=ConfigPushStatus.superseded,
    )
    db_session.add(push)
    await db_session.commit()
    R = pb.ConfigReport
    async with Link(gateway.port, device.id, device.credential) as link:
        await link.store(
            1,
            config_report=R(revision=4, result=R.PARTIAL, kept_local_paths=["wifi.ssid"]),
        )
        # The second copy of a push is refused by the device as not newer.
        await link.store(2, config_report=R(revision=4, result=R.REJECTED_INVALID))
        await db_session.refresh(push)
        assert (push.status, push.kept_local_paths) == (ConfigPushStatus.partial, ["wifi.ssid"])
        await link.store(3, config_report=R(revision=4, result=R.ROLLED_BACK, error="no link"))
    await db_session.refresh(push)
    assert (push.status, push.error) == (ConfigPushStatus.rolled_back, "no link")
