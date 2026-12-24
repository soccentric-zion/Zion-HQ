"""The least role for every route. A new route fails here until it is listed."""

import re
import uuid

import pytest
from sqlalchemy import delete

from app.main import create_app
from app.models.enums import UserRole
from app.models.user import User
from tests.factories import login_as, make_tenant, make_user

PUBLIC = {"GET /healthz", "GET /auth/login", "POST /auth/callback"}
ANY_USER = {"POST /auth/logout", "GET /auth/me"}

ROLES = {
    UserRole.viewer: {
        "GET /alarm-rules",
        "GET /alarms",
        "GET /artifacts",
        "GET /config-signing-key",
        "GET /devices",
        "GET /devices/{device_id}",
        "GET /devices/{device_id}/alarms",
        "GET /devices/{device_id}/backups",
        "GET /devices/{device_id}/commands",
        "GET /devices/{device_id}/config",
        "GET /devices/{device_id}/events",
        "GET /devices/{device_id}/faults",
        "GET /devices/{device_id}/health",
        "GET /devices/{device_id}/logs",
        "GET /devices/{device_id}/logs/{bundle_id}/download",
        "GET /devices/{device_id}/reported-alarms",
        "GET /devices/{device_id}/telemetry",
        "GET /devices/{device_id}/telemetry/{sample_id}",
        "GET /rollouts",
        "GET /rollouts/{rollout_id}",
        "GET /rollouts/{rollout_id}/devices",
    },
    UserRole.operator: {
        "PATCH /devices/{device_id}",
        "POST /alarm-rules",
        "POST /alarms/{alarm_id}/acknowledge",
        "POST /alarms/{alarm_id}/resolve",
        "POST /devices",
        "POST /devices/{device_id}/alarms",
        "POST /devices/{device_id}/alarms/{alarm_id}/clear",
        "POST /devices/{device_id}/backups",
        "POST /devices/{device_id}/commands/{command_id}/cancel",
        "POST /devices/{device_id}/telemetry",
        "POST /rollouts/{rollout_id}/pause",
    },
    UserRole.admin: {
        "DELETE /artifacts/{artifact_id}",
        "GET /audit-log",
        "GET /devices/{device_id}/config/documents",
        "GET /users",
        "POST /artifacts",
        "POST /artifacts/{artifact_id}/complete",
        "POST /devices/{device_id}/backups/{backup_id}/restore",
        "POST /devices/{device_id}/config",
        "POST /devices/{device_id}/credential/revoke",
        "POST /devices/{device_id}/credential/rotate",
        "POST /devices/{device_id}/disable",
        "POST /devices/{device_id}/enable",
        "POST /devices/{device_id}/factory-reset",
        "POST /rollouts",
        "POST /rollouts/{rollout_id}/cancel",
        "POST /rollouts/{rollout_id}/resume",
        "POST /rollouts/{rollout_id}/start",
        "POST /users/invite",
    },
}
_RANK = list(UserRole)


def test_every_route_is_listed():
    actual = {
        f"{method.upper()} {path}"
        for path, item in create_app().openapi()["paths"].items()
        for method in item
    }
    assert actual == PUBLIC.union(ANY_USER, *ROLES.values())


async def _call(client, route: str):
    method, path = route.split(" ")
    path = re.sub(r"\{\w+\}", str(uuid.uuid4()), path)
    return await client.request(method, path)


async def test_nothing_works_without_a_session(client):
    for route in ANY_USER.union(*ROLES.values()):
        assert (await _call(client, route)).status_code == 401, route


@pytest.mark.parametrize("role", _RANK)
async def test_role_is_enforced(client, db_session, role):
    login_as(client, await make_user(db_session, await make_tenant(db_session), role))
    await db_session.commit()
    for minimum, routes in ROLES.items():
        for route in routes:
            code = (await _call(client, route)).status_code
            # 404, 422 and 503 (no signing key here) mean the request got past the role check.
            if _RANK.index(role) < _RANK.index(minimum):
                assert code == 403, route
            else:
                assert code in (200, 404, 422, 503), route


async def test_role_change_and_removal_take_effect_at_once(client, db_session):
    user = await make_user(db_session, await make_tenant(db_session), UserRole.admin)
    await db_session.commit()
    login_as(client, user)
    assert (await client.get("/users")).status_code == 200
    user.role = UserRole.viewer
    await db_session.commit()
    assert (await client.get("/users")).status_code == 403
    await db_session.execute(delete(User).where(User.id == user.id))
    await db_session.commit()
    assert (await client.get("/devices")).status_code == 401
