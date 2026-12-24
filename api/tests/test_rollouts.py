import asyncio
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update

from app.models.device import Device
from app.models.enums import (
    ArtifactState,
    CommandStatus,
    DeviceRolloutStatus,
    PairingState,
    UserRole,
)
from app.models.pending_command import PendingCommand
from app.models.update import UpdateArtifact, UpdateRollout, UpdateRolloutDevice
from app.schemas.rollout import Stage
from app.services.rollouts import assign_stages
from app.workers.rollouts import advance, advance_all
from tests.factories import login_as, make_tenant, make_user

ALL = [{"percent": 100}]


class Fleet:
    """One tenant with a ready artifact; plays agent-gateway's part."""

    def __init__(self, client, db):
        self.client, self.db = client, db

    async def setup(self, count, *, role=UserRole.admin, groups=None, **device):
        tenant = await make_tenant(self.db)
        login_as(self.client, await make_user(self.db, tenant, role))
        self.tenant_id = tenant.id
        artifact = UpdateArtifact(
            tenant_id=tenant.id,
            version="2.0",
            target_board_rev="kv260",
            storage_url="artifact/x.swu",
            checksum_sha256="ab" * 32,
            size_bytes=123,
            state=ArtifactState.ready,
        )
        self.db.add(artifact)
        values = {
            "pairing_state": PairingState.authorized,
            "online": True,
            "board": "kv260",
            "os_version": "1.0",
            **device,
        }
        for i in range(count):
            self.db.add(
                Device(
                    tenant_id=tenant.id,
                    name=f"d{i:02}",
                    fleet_group=(groups or {}).get(i),
                    **values,
                )
            )
        await self.db.commit()
        self.artifact_id = str(artifact.id)
        return self

    async def create(self, stages, start=True, **extra):
        body = {"artifact_id": self.artifact_id, "stages": stages, **extra}
        resp = await self.client.post("/rollouts", json=body)
        assert resp.status_code == 201, resp.text
        self.id = resp.json()["id"]
        if start:
            await self.act("start")
        return resp.json()

    async def act(self, verb, expect=200):
        resp = await self.client.post(f"/rollouts/{self.id}/{verb}")
        assert resp.status_code == expect, resp.text
        return resp.json()

    async def get(self):
        return (await self.client.get(f"/rollouts/{self.id}")).json()

    async def rows(self, *status) -> list[UpdateRolloutDevice]:
        self.db.expire_all()
        rows = (
            await self.db.scalars(
                select(UpdateRolloutDevice)
                .where(UpdateRolloutDevice.rollout_id == uuid.UUID(self.id))
                .order_by(UpdateRolloutDevice.stage, UpdateRolloutDevice.device_id)
            )
        ).all()
        return [r for r in rows if not status or r.status.value in status]

    async def commands(self) -> list[PendingCommand]:
        self.db.expire_all()
        return (await self.db.scalars(select(PendingCommand))).all()

    async def deliver(self):
        await self.db.execute(
            update(PendingCommand)
            .where(PendingCommand.status == CommandStatus.pending)
            .values(status=CommandStatus.sent, attempts=1)
        )
        await self.db.commit()

    async def report(self, status, rows=None):
        await self.deliver()
        for row in rows if rows is not None else await self.rows("applying"):
            row.status = DeviceRolloutStatus(status)
            row.phase = {"succeeded": "confirmed", "failed": "rolled_back"}[status]
        await self.db.commit()

    async def set_devices(self, *ids, **values):
        stmt = update(Device).where(Device.tenant_id == self.tenant_id).values(**values)
        await self.db.execute(stmt.where(Device.id.in_(ids)) if ids else stmt)
        await self.db.commit()

    async def age(self, **delta):
        """Let time pass for everything the rollout has started."""
        ago = timedelta(**delta)
        await self.db.execute(
            update(UpdateRolloutDevice).values(
                dispatched_at=UpdateRolloutDevice.dispatched_at - ago
            )
        )
        await self.db.execute(
            update(UpdateRollout).values(started_at=UpdateRollout.started_at - ago)
        )
        await self.db.commit()


@pytest.fixture
def fleet(client, db_session):
    return Fleet(client, db_session)


async def test_nothing_is_sent_before_start(fleet):
    await (await fleet.setup(3)).create(ALL, start=False)
    await advance_all()
    assert await fleet.commands() == []


async def test_stages_open_one_after_the_other(fleet):
    await fleet.setup(10, groups={3: "canary"})
    await fleet.create([{"group": "canary"}, {"percent": 50}, {"percent": 100}])
    for size, stage in ((1, 0), (4, 1), (5, 2)):
        await advance_all()
        await advance_all()  # no news, no change
        applying = await fleet.rows("applying")
        assert len(applying) == size
        assert {r.stage for r in applying} == {stage}
        await fleet.report("succeeded")
    await advance_all()
    rollout = await fleet.get()
    assert rollout["status"] == "completed"
    assert rollout["counts"] == {"succeeded": 10}
    assert len(await fleet.commands()) == 10


async def test_command_carries_the_artifact(fleet):
    await (await fleet.setup(1)).create(ALL)
    await advance_all()
    (cmd,) = await fleet.commands()
    assert cmd.command_id.startswith(f"update:{fleet.id}:")
    assert cmd.payload == {
        "artifact_id": fleet.artifact_id,
        "storage_key": "artifact/x.swu",
        "checksum_sha256": "ab" * 32,
        "rollout_id": fleet.id,
        "version": "2.0",
        "size_bytes": 123,
    }
    assert timedelta(minutes=110) < cmd.expires_at - datetime.now(UTC) <= timedelta(minutes=120)


async def test_failing_update_stops_after_the_first_group(fleet):
    await fleet.setup(10)
    await fleet.create([{"percent": 20}, {"percent": 100}])
    await advance_all()
    first, _ = await fleet.rows("applying")
    await fleet.report("failed", [first])
    await advance_all()
    rollout = await fleet.get()
    assert rollout["status"] == "halted"
    assert rollout["halt_reason"] == "1 of 10 devices failed"
    await fleet.report("succeeded")
    await advance_all()
    assert len(await fleet.commands()) == 2  # the other eight never got it


async def test_halt_recalls_commands_not_yet_sent(fleet):
    await (await fleet.setup(3)).create(ALL)
    await advance_all()
    victim = (await fleet.rows("applying"))[0].command_id
    command = next(c for c in await fleet.commands() if c.command_id == victim)
    command.status, command.error = CommandStatus.failed, "no space left"
    await fleet.db.commit()
    await advance_all()
    assert (await fleet.get())["counts"] == {"failed": 1, "pending": 2}
    assert (await fleet.rows("failed"))[0].error == "no space left"
    assert sorted(c.status.value for c in await fleet.commands()) == [
        "cancelled", "cancelled", "failed",
    ]  # fmt: skip


async def test_an_ack_alone_is_not_a_success(fleet, db_session):
    await (await fleet.setup(1)).create(ALL)
    await advance_all()
    await fleet.deliver()
    (row,) = await fleet.rows()
    row.status, row.phase = DeviceRolloutStatus.succeeded, "installing"
    await db_session.execute(update(UpdateRollout).values(status="completed"))
    await db_session.commit()
    await advance_all()
    rollout = await fleet.get()
    assert (rollout["status"], rollout["counts"]) == ("in_progress", {"applying": 1})
    await fleet.report("succeeded")
    await advance_all()
    assert (await fleet.get())["status"] == "completed"


async def test_failure_threshold(fleet):
    await (await fleet.setup(6)).create([{"percent": 50}, {"percent": 100}], max_failures=2)
    await advance_all()
    rows = await fleet.rows("applying")
    await fleet.report("failed", rows[:1])
    await fleet.report("succeeded", (await fleet.rows("applying")))
    await advance_all()
    assert (await fleet.get())["current_stage"] == 1
    await fleet.report("failed", (await fleet.rows("applying"))[:1])
    await advance_all()
    assert (await fleet.get())["status"] == "halted"


async def test_stage_without_a_success_does_not_open_the_next(fleet):
    await (await fleet.setup(4)).create([{"percent": 25}, {"percent": 100}], max_failures=3)
    await advance_all()
    await fleet.report("failed")
    await advance_all()
    rollout = await fleet.get()
    assert (rollout["status"], rollout["current_stage"]) == ("halted", 0)
    # Resuming is a decision to go on anyway.
    await fleet.act("resume")
    await advance_all()
    assert len(await fleet.rows("applying")) == 3


async def test_timeout_counts_as_failure(fleet):
    await (await fleet.setup(4)).create([{"percent": 25}, {"percent": 100}])
    await advance_all()
    await fleet.deliver()
    await fleet.age(minutes=119)
    await advance_all()
    assert (await fleet.get())["status"] == "in_progress"
    await fleet.age(minutes=2)
    await advance_all()
    assert (await fleet.get())["status"] == "halted"
    (row,) = await fleet.rows("failed")
    assert "not confirmed within 120 minutes" in row.error


async def test_undelivered_command_is_not_a_failure(fleet):
    await (await fleet.setup(1)).create(ALL)
    await advance_all()
    await fleet.set_devices(online=False)
    await fleet.age(minutes=121)
    await advance_all()
    assert (await fleet.get())["counts"] == {"pending": 1}
    await fleet.set_devices(online=True)
    await advance_all()
    assert (await fleet.get())["counts"] == {"applying": 1}
    assert sorted(c.status.value for c in await fleet.commands()) == ["expired", "pending"]


async def test_offline_devices_do_not_hold_up_others_and_are_caught_up(fleet):
    await fleet.setup(4)
    await fleet.create([{"percent": 50}, {"percent": 100}])
    late = (await fleet.rows())[0].device_id
    await fleet.set_devices(late, online=False)
    await advance_all()
    await fleet.report("succeeded")
    await advance_all()
    assert (await fleet.get())["current_stage"] == 1
    await fleet.report("succeeded")
    await advance_all()
    rollout = await fleet.get()
    assert (rollout["status"], rollout["counts"]) == (
        "in_progress", {"succeeded": 3, "pending": 1},
    )  # fmt: skip
    await fleet.set_devices(late, online=True)
    await advance_all()
    await fleet.report("succeeded")
    await advance_all()
    assert (await fleet.get())["status"] == "completed"


async def test_stage_that_is_all_offline_waits_then_halts(fleet):
    await fleet.setup(4)
    await fleet.create([{"percent": 25}, {"percent": 100}], offline_timeout_h=2)
    first = (await fleet.rows())[0].device_id
    await fleet.set_devices(first, online=False)
    await advance_all()
    assert (await fleet.get())["counts"] == {"pending": 4}
    await fleet.age(hours=3)
    await advance_all()
    rollout = await fleet.get()
    assert rollout["status"] == "halted"
    assert rollout["counts"] == {"pending": 3, "skipped": 1}


async def test_devices_on_the_version_or_revoked_are_skipped(fleet):
    await fleet.setup(3)
    await fleet.create(ALL)
    a, b, _ = [r.device_id for r in await fleet.rows()]
    await fleet.set_devices(a, os_version="2.0")
    await fleet.set_devices(b, pairing_state=PairingState.revoked)
    await advance_all()
    assert (await fleet.get())["counts"] == {"applying": 1, "skipped": 2}


async def test_concurrent_replicas_send_once(fleet):
    await (await fleet.setup(8)).create(ALL)
    await asyncio.gather(*(advance(uuid.UUID(fleet.id)) for _ in range(6)))
    assert len(await fleet.commands()) == 8


async def test_device_in_two_rollouts_gets_one_update_at_a_time(fleet):
    await (await fleet.setup(1)).create(ALL)
    first = fleet.id
    await fleet.create(ALL)
    await asyncio.gather(advance(uuid.UUID(first)), advance(uuid.UUID(fleet.id)))
    await advance_all()
    assert len(await fleet.commands()) == 1


async def test_row_held_by_the_gateway_does_not_block(fleet):
    await (await fleet.setup(2)).create(ALL)
    await advance_all()
    row = (await fleet.rows("applying"))[0]
    row.percent = 5
    await fleet.db.flush()  # as the gateway in the middle of a frame
    await asyncio.wait_for(advance_all(), 5)
    await fleet.db.rollback()


async def test_pause_resume_cancel(fleet):
    await (await fleet.setup(3)).create(ALL)
    await advance_all()
    sent = (await fleet.commands())[0]
    sent.status, sent.attempts = CommandStatus.sent, 1
    await fleet.db.commit()
    assert (await fleet.act("pause"))["counts"] == {"applying": 1, "pending": 2}
    await advance_all()
    assert (await fleet.get())["counts"] == {"applying": 1, "pending": 2}
    await fleet.act("pause", expect=409)
    await fleet.act("resume")
    await advance_all()
    assert (await fleet.get())["counts"] == {"applying": 3}
    assert (await fleet.act("cancel"))["counts"] == {"applying": 1, "cancelled": 2}
    # The one already sent still gets its result.
    await fleet.age(minutes=121)
    await advance_all()
    rollout = await fleet.get()
    assert (rollout["status"], rollout["counts"]) == ("cancelled", {"failed": 1, "cancelled": 2})
    for verb in ("start", "pause", "resume", "cancel"):
        await fleet.act(verb, expect=409)


async def test_only_paired_devices_of_the_board_are_targets(fleet, db_session):
    await fleet.setup(2)
    for values in (
        {"board": "kr260", "pairing_state": PairingState.authorized},
        {"board": None, "pairing_state": PairingState.authorized},
        {"board": "kv260", "pairing_state": PairingState.pending},
    ):
        db_session.add(Device(tenant_id=fleet.tenant_id, name=str(uuid.uuid4()), **values))
    await db_session.commit()
    assert (await fleet.create(ALL, start=False))["counts"] == {"pending": 2}


async def test_create_refusals(fleet, db_session):
    await fleet.setup(1)

    async def post(**body):
        payload = {"artifact_id": fleet.artifact_id, "stages": ALL, **body}
        return (await fleet.client.post("/rollouts", json=payload)).status_code

    assert await post(target="specific_devices", device_ids=[str(uuid.uuid4())]) == 422
    assert await post(target="device_group", group="nobody") == 422
    assert await post(target="device_group") == 422
    assert await post(stages=[{"percent": 50}]) == 422
    assert await post(stages=[{"percent": 50}, {"percent": 50}, {"percent": 100}]) == 422
    assert await post(stages=[{"group": "a", "percent": 100}]) == 422
    assert await post(max_failures=0) == 422
    assert await post(artifact_id=str(uuid.uuid4())) == 422
    await db_session.execute(update(UpdateArtifact).values(state=ArtifactState.verifying))
    await db_session.commit()
    assert await post() == 422


async def test_artifact_in_use_cannot_be_deleted(fleet):
    await (await fleet.setup(1)).create(ALL, start=False)
    assert (await fleet.client.delete(f"/artifacts/{fleet.artifact_id}")).status_code == 409


async def test_other_tenant_cannot_see_or_touch(fleet, client, db_session):
    await (await fleet.setup(1)).create(ALL, start=False)
    login_as(client, await make_user(db_session, await make_tenant(db_session), UserRole.admin))
    await db_session.commit()
    assert (await client.get("/rollouts")).json()["items"] == []
    assert (await client.get(f"/rollouts/{fleet.id}/devices")).status_code == 404
    await fleet.act("start", expect=404)


def test_assign_stages_covers_every_device_once():
    devices = [(uuid.uuid4(), "canary" if i < 3 else None) for i in range(103)]
    stages = [Stage(group="canary"), Stage(percent=1), Stage(percent=10), Stage(percent=100)]
    got = assign_stages(uuid.uuid4(), devices, stages)
    assert len(got) == 103
    # 1 percent (2 devices) is already covered by the three canaries.
    assert [sum(s == i for s in got.values()) for i in range(4)] == [3, 0, 8, 92]
