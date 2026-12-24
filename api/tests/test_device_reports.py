from datetime import UTC, datetime, timedelta

from app.models.alarm import Alarm, AlarmRule
from app.models.device import Device
from app.models.device_report import DeviceEvent, DeviceHealth, ReportedAlarm
from app.models.enums import AlarmState, UserRole
from tests.factories import login_as, make_tenant, make_user

NOW = datetime.now(UTC)


async def _device(db_session, client, **values):
    tenant = await make_tenant(db_session)
    login_as(client, await make_user(db_session, tenant, UserRole.viewer))
    device = Device(tenant_id=tenant.id, name="d", **values)
    db_session.add(device)
    await db_session.flush()
    return device


async def test_identity_and_health_are_what_the_device_reported(client, db_session):
    device = await _device(
        db_session, client, serial="S1", board="kr260", os_version="1.4", health_score=71.5
    )
    for score, minutes in ((90, 10), (71.5, 1)):
        db_session.add(
            DeviceHealth(
                device_id=device.id,
                score=score,
                factors={"memory": 0.4},
                degraded_units=["instr-telemetry.service"],
                at=NOW - timedelta(minutes=minutes),
            )
        )
    await db_session.commit()
    body = (await client.get(f"/devices/{device.id}")).json()
    assert (body["serial"], body["board"], body["os_version"]) == ("S1", "kr260", "1.4")
    assert body["health_score"] == 71.5
    assert body["hostname"] is None  # never reported, so not made up
    (latest,) = (await client.get(f"/devices/{device.id}/health")).json()["items"]
    assert latest["score"] == 71.5
    assert latest["degraded_units"] == ["instr-telemetry.service"]


async def test_events_newest_first_and_filtered(client, db_session):
    device = await _device(db_session, client)
    for i, kind in enumerate(("boot", "audit", "boot")):
        db_session.add(
            DeviceEvent(
                device_id=device.id, kind=kind, detail={"i": i}, at=NOW + timedelta(seconds=i)
            )
        )
    await db_session.commit()
    url = f"/devices/{device.id}/events"
    items = (await client.get(url)).json()["items"]
    assert [e["detail"]["i"] for e in items] == [2, 1, 0]
    assert (await client.get(url, params={"kind": "boot"})).json()["page"]["total"] == 2


async def test_open_alarms_come_before_cleared_ones(client, db_session):
    device = await _device(db_session, client)
    for name, age, resolved in (("old-open", 9, None), ("new-cleared", 1, NOW)):
        db_session.add(
            ReportedAlarm(
                device_id=device.id,
                alarm_id=2**32 - 1,
                name=name,
                severity="major",
                state=AlarmState.resolved if resolved else AlarmState.active,
                triggered_at=NOW - timedelta(minutes=age),
                updated_at=NOW,
                resolved_at=resolved,
            )
        )
    await db_session.commit()
    items = (await client.get(f"/devices/{device.id}/reported-alarms")).json()["items"]
    assert [a["name"] for a in items] == ["old-open", "new-cleared"]


async def test_rule_alarms_are_listed_per_tenant(client, db_session):
    device = await _device(db_session, client)
    rule = AlarmRule(tenant_id=device.tenant_id, name="crit", condition={"kind": "fault_code"})
    db_session.add(rule)
    await db_session.flush()
    db_session.add(Alarm(alarm_rule_id=rule.id, device_id=device.id, triggered_at=NOW))
    await db_session.commit()
    (item,) = (await client.get("/alarms", params={"device_id": str(device.id)})).json()["items"]
    assert (item["rule_name"], item["state"]) == ("crit", "active")
    await _device(db_session, client)
    await db_session.commit()
    assert (await client.get("/alarms")).json()["items"] == []


async def test_rule_kinds_nothing_evaluates_are_refused(client, db_session):
    tenant = await make_tenant(db_session)
    login_as(client, await make_user(db_session, tenant, UserRole.operator))
    await db_session.commit()
    for condition in (
        {"kind": "telemetry_threshold", "metric": "t", "op": ">", "value": 1},
        {"kind": "fault_code", "severity": "bad"},
        {},
    ):
        resp = await client.post("/alarm-rules", json={"name": "r", "condition": condition})
        assert resp.status_code == 422
