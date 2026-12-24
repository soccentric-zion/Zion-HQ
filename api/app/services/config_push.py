"""Builds signed ConfigPush rows. agent-gateway sends the newest one."""

import yaml
from google.protobuf.message import DecodeError
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from zionhq.agent_pb2 import ConfigPayload

from app.models.config_push import ConfigPush
from app.models.device import Device
from app.models.enums import ConfigPushStatus
from app.services import config_signing

# Zion-Instrumentation daemons, by the name istate's SetConfig takes.
DAEMONS = (
    "alarms",
    "backup",
    "faults",
    "hardware",
    "istate",
    "logmanager",
    "monitord",
    "networkd",
    "ota",
    "telemetry",
)

MAX_DOCUMENT_BYTES = 128 * 1024
_MAX_REVISION = 2**63 - 1  # the column is a signed 64-bit integer

# No result yet, or never will be: the device may not have these documents.
_UNANSWERED = (ConfigPushStatus.pending, ConfigPushStatus.sent, ConfigPushStatus.superseded)


class InvalidDocument(Exception):
    pass


class RevisionConflict(Exception):
    pass


def check_document(daemon: str, text: str) -> None:
    """Refuse what no daemon could accept. The device checks the schema."""
    if daemon not in DAEMONS:
        raise InvalidDocument(f"unknown daemon {daemon!r}")
    if len(text.encode()) > MAX_DOCUMENT_BYTES:
        raise InvalidDocument(f"{daemon}: larger than {MAX_DOCUMENT_BYTES // 1024} KiB")
    try:
        # Aliases can expand to gigabytes in the device's parser.
        if any(isinstance(e, yaml.AliasEvent) for e in yaml.parse(text, Loader=yaml.SafeLoader)):
            raise InvalidDocument(f"{daemon}: YAML aliases are not allowed")
        document = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        where = f" at line {mark.line + 1}, column {mark.column + 1}" if mark else ""
        problem = getattr(exc, "problem", None) or "cannot be parsed"
        raise InvalidDocument(f"{daemon}: invalid YAML{where}: {problem}") from exc
    except (RecursionError, ValueError) as exc:
        raise InvalidDocument(f"{daemon}: invalid YAML") from exc
    if not isinstance(document, dict):
        raise InvalidDocument(f"{daemon}: the document must be a YAML mapping")


def documents_of(push: ConfigPush) -> dict[str, str]:
    try:
        return dict(ConfigPayload.FromString(push.payload).daemon_yaml)
    except DecodeError:
        return {}


async def latest_push(db: AsyncSession, device: Device) -> ConfigPush | None:
    return (
        await db.execute(
            select(ConfigPush)
            .where(ConfigPush.device_id == device.id)
            .order_by(ConfigPush.revision.desc())
            .limit(1)
        )
    ).scalar_one_or_none()


async def latest_documents(db: AsyncSession, device: Device) -> dict[str, tuple[ConfigPush, str]]:
    found: dict[str, tuple[ConfigPush, str]] = {}
    pushes = await db.stream_scalars(
        select(ConfigPush)
        .where(ConfigPush.device_id == device.id)
        .order_by(ConfigPush.revision.desc())
        .execution_options(yield_per=20)
    )
    async for push in pushes:
        for daemon, text in documents_of(push).items():
            found.setdefault(daemon, (push, text))
        if len(found) == len(DAEMONS):
            break
    await pushes.close()
    return found


async def create_push(
    db: AsyncSession, device: Device, user_id, base_revision: int, documents: dict[str, str]
) -> ConfigPush:
    for daemon, text in documents.items():
        check_document(daemon, text)

    # One push at a time per device, so revisions are unique and increasing.
    await db.execute(
        select(Device.id).where(Device.id == device.id).with_for_update(key_share=True)
    )
    await db.refresh(device, ["config_revision"])
    previous = await latest_push(db, device)
    newest = previous.revision if previous else 0
    if base_revision != newest:
        raise RevisionConflict(f"revision {newest} was sent since you opened this page")
    revision = max(newest, device.config_revision) + 1
    if revision > _MAX_REVISION:
        raise RevisionConflict("the device reports an impossible config revision")

    # Only the newest revision is ever delivered. If the one before it has no
    # result, its documents travel along, or they would be lost.
    carried = documents_of(previous) if previous and previous.status in _UNANSWERED else {}
    payload = ConfigPayload(
        device_id=str(device.id), revision=revision, daemon_yaml={**carried, **documents}
    ).SerializeToString(deterministic=True)

    await db.execute(
        update(ConfigPush)
        .where(
            ConfigPush.device_id == device.id,
            ConfigPush.status.in_((ConfigPushStatus.pending, ConfigPushStatus.sent)),
        )
        .values(status=ConfigPushStatus.superseded)
    )
    push = ConfigPush(
        device_id=device.id,
        revision=revision,
        payload=payload,
        signature=config_signing.sign(payload),
        created_by=user_id,
    )
    db.add(push)
    await db.flush()
    return push
