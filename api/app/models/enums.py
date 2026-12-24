import enum


class UserRole(str, enum.Enum):
    viewer = "viewer"
    operator = "operator"
    admin = "admin"


class PairingState(str, enum.Enum):
    pending = "pending"
    authorized = "authorized"
    disabled = "disabled"
    revoked = "revoked"


class CredentialKind(str, enum.Enum):
    pairing = "pairing"
    long_lived = "long_lived"


class FaultSeverity(str, enum.Enum):
    info = "info"
    warn = "warn"
    critical = "critical"


class AlarmState(str, enum.Enum):
    active = "active"
    acknowledged = "acknowledged"
    resolved = "resolved"


class RolloutTarget(str, enum.Enum):
    all = "all"
    device_group = "device_group"
    specific_devices = "specific_devices"


class RolloutStatus(str, enum.Enum):
    pending = "pending"
    in_progress = "in_progress"
    completed = "completed"
    failed = "failed"
    paused = "paused"  # by an operator; devices already updating carry on
    halted = "halted"  # by HQ, after too many failures; see halt_reason
    cancelled = "cancelled"


class DeviceRolloutStatus(str, enum.Enum):
    pending = "pending"
    applying = "applying"
    succeeded = "succeeded"
    failed = "failed"
    skipped = "skipped"  # never sent; the reason is in `error`
    cancelled = "cancelled"


class ArtifactState(str, enum.Enum):
    uploading = "uploading"
    verifying = "verifying"
    ready = "ready"
    rejected = "rejected"


class LogUploadKind(str, enum.Enum):
    log_bundle = "log_bundle"
    backup = "backup"


class CommandKind(str, enum.Enum):
    take_backup_now = "take_backup_now"
    restore = "restore"
    factory_reset = "factory_reset"
    apply_update = "apply_update"


class CommandStatus(str, enum.Enum):
    pending = "pending"  # not sent yet
    sent = "sent"  # sent at least once, no CommandAck yet
    succeeded = "succeeded"
    failed = "failed"
    expired = "expired"  # expires_at passed without an ack
    cancelled = "cancelled"  # set by the API; the gateway never sends it


class ConfigPushStatus(str, enum.Enum):
    pending = "pending"
    sent = "sent"
    applied = "applied"
    partial = "partial"  # applied except for keys edited on the device
    rejected = "rejected"
    rolled_back = "rolled_back"
    superseded = "superseded"  # a newer revision replaced it before a result
