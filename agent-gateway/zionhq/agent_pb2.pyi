from google.protobuf.internal import containers as _containers
from google.protobuf.internal import enum_type_wrapper as _enum_type_wrapper
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Iterable as _Iterable, Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class AgentFrame(_message.Message):
    __slots__ = ("pairing_handshake", "heartbeat", "telemetry_batch", "fault_event", "log_upload_request", "command_ack", "identity", "event_batch", "alarm_event", "health", "config_report", "update_progress", "seq", "spool_epoch")
    PAIRING_HANDSHAKE_FIELD_NUMBER: _ClassVar[int]
    HEARTBEAT_FIELD_NUMBER: _ClassVar[int]
    TELEMETRY_BATCH_FIELD_NUMBER: _ClassVar[int]
    FAULT_EVENT_FIELD_NUMBER: _ClassVar[int]
    LOG_UPLOAD_REQUEST_FIELD_NUMBER: _ClassVar[int]
    COMMAND_ACK_FIELD_NUMBER: _ClassVar[int]
    IDENTITY_FIELD_NUMBER: _ClassVar[int]
    EVENT_BATCH_FIELD_NUMBER: _ClassVar[int]
    ALARM_EVENT_FIELD_NUMBER: _ClassVar[int]
    HEALTH_FIELD_NUMBER: _ClassVar[int]
    CONFIG_REPORT_FIELD_NUMBER: _ClassVar[int]
    UPDATE_PROGRESS_FIELD_NUMBER: _ClassVar[int]
    SEQ_FIELD_NUMBER: _ClassVar[int]
    SPOOL_EPOCH_FIELD_NUMBER: _ClassVar[int]
    pairing_handshake: PairingHandshake
    heartbeat: Heartbeat
    telemetry_batch: TelemetryBatch
    fault_event: FaultEvent
    log_upload_request: LogUploadRequest
    command_ack: CommandAck
    identity: DeviceIdentity
    event_batch: EventBatch
    alarm_event: AlarmEvent
    health: HealthReport
    config_report: ConfigReport
    update_progress: UpdateProgress
    seq: int
    spool_epoch: str
    def __init__(self, pairing_handshake: _Optional[_Union[PairingHandshake, _Mapping]] = ..., heartbeat: _Optional[_Union[Heartbeat, _Mapping]] = ..., telemetry_batch: _Optional[_Union[TelemetryBatch, _Mapping]] = ..., fault_event: _Optional[_Union[FaultEvent, _Mapping]] = ..., log_upload_request: _Optional[_Union[LogUploadRequest, _Mapping]] = ..., command_ack: _Optional[_Union[CommandAck, _Mapping]] = ..., identity: _Optional[_Union[DeviceIdentity, _Mapping]] = ..., event_batch: _Optional[_Union[EventBatch, _Mapping]] = ..., alarm_event: _Optional[_Union[AlarmEvent, _Mapping]] = ..., health: _Optional[_Union[HealthReport, _Mapping]] = ..., config_report: _Optional[_Union[ConfigReport, _Mapping]] = ..., update_progress: _Optional[_Union[UpdateProgress, _Mapping]] = ..., seq: _Optional[int] = ..., spool_epoch: _Optional[str] = ...) -> None: ...

class DeviceIdentity(_message.Message):
    __slots__ = ("serial", "board", "hw_revision", "hostname", "os_version", "suite_version", "config_revision", "boot_id", "boot_count")
    SERIAL_FIELD_NUMBER: _ClassVar[int]
    BOARD_FIELD_NUMBER: _ClassVar[int]
    HW_REVISION_FIELD_NUMBER: _ClassVar[int]
    HOSTNAME_FIELD_NUMBER: _ClassVar[int]
    OS_VERSION_FIELD_NUMBER: _ClassVar[int]
    SUITE_VERSION_FIELD_NUMBER: _ClassVar[int]
    CONFIG_REVISION_FIELD_NUMBER: _ClassVar[int]
    BOOT_ID_FIELD_NUMBER: _ClassVar[int]
    BOOT_COUNT_FIELD_NUMBER: _ClassVar[int]
    serial: str
    board: str
    hw_revision: str
    hostname: str
    os_version: str
    suite_version: str
    config_revision: int
    boot_id: str
    boot_count: int
    def __init__(self, serial: _Optional[str] = ..., board: _Optional[str] = ..., hw_revision: _Optional[str] = ..., hostname: _Optional[str] = ..., os_version: _Optional[str] = ..., suite_version: _Optional[str] = ..., config_revision: _Optional[int] = ..., boot_id: _Optional[str] = ..., boot_count: _Optional[int] = ...) -> None: ...

class DeviceEvent(_message.Message):
    __slots__ = ("kind", "actor", "detail_json", "at_unix_ms")
    KIND_FIELD_NUMBER: _ClassVar[int]
    ACTOR_FIELD_NUMBER: _ClassVar[int]
    DETAIL_JSON_FIELD_NUMBER: _ClassVar[int]
    AT_UNIX_MS_FIELD_NUMBER: _ClassVar[int]
    kind: str
    actor: str
    detail_json: str
    at_unix_ms: int
    def __init__(self, kind: _Optional[str] = ..., actor: _Optional[str] = ..., detail_json: _Optional[str] = ..., at_unix_ms: _Optional[int] = ...) -> None: ...

class EventBatch(_message.Message):
    __slots__ = ("events",)
    EVENTS_FIELD_NUMBER: _ClassVar[int]
    events: _containers.RepeatedCompositeFieldContainer[DeviceEvent]
    def __init__(self, events: _Optional[_Iterable[_Union[DeviceEvent, _Mapping]]] = ...) -> None: ...

class AlarmEvent(_message.Message):
    __slots__ = ("alarm_id", "name", "owner", "severity", "text", "active", "at_unix_ms")
    ALARM_ID_FIELD_NUMBER: _ClassVar[int]
    NAME_FIELD_NUMBER: _ClassVar[int]
    OWNER_FIELD_NUMBER: _ClassVar[int]
    SEVERITY_FIELD_NUMBER: _ClassVar[int]
    TEXT_FIELD_NUMBER: _ClassVar[int]
    ACTIVE_FIELD_NUMBER: _ClassVar[int]
    AT_UNIX_MS_FIELD_NUMBER: _ClassVar[int]
    alarm_id: int
    name: str
    owner: str
    severity: str
    text: str
    active: bool
    at_unix_ms: int
    def __init__(self, alarm_id: _Optional[int] = ..., name: _Optional[str] = ..., owner: _Optional[str] = ..., severity: _Optional[str] = ..., text: _Optional[str] = ..., active: _Optional[bool] = ..., at_unix_ms: _Optional[int] = ...) -> None: ...

class HealthReport(_message.Message):
    __slots__ = ("score", "factors", "degraded_units", "at_unix_ms")
    class FactorsEntry(_message.Message):
        __slots__ = ("key", "value")
        KEY_FIELD_NUMBER: _ClassVar[int]
        VALUE_FIELD_NUMBER: _ClassVar[int]
        key: str
        value: float
        def __init__(self, key: _Optional[str] = ..., value: _Optional[float] = ...) -> None: ...
    SCORE_FIELD_NUMBER: _ClassVar[int]
    FACTORS_FIELD_NUMBER: _ClassVar[int]
    DEGRADED_UNITS_FIELD_NUMBER: _ClassVar[int]
    AT_UNIX_MS_FIELD_NUMBER: _ClassVar[int]
    score: float
    factors: _containers.ScalarMap[str, float]
    degraded_units: _containers.RepeatedScalarFieldContainer[str]
    at_unix_ms: int
    def __init__(self, score: _Optional[float] = ..., factors: _Optional[_Mapping[str, float]] = ..., degraded_units: _Optional[_Iterable[str]] = ..., at_unix_ms: _Optional[int] = ...) -> None: ...

class ConfigReport(_message.Message):
    __slots__ = ("revision", "result", "error", "kept_local_paths")
    class Result(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
        __slots__ = ()
        UNSPECIFIED: _ClassVar[ConfigReport.Result]
        APPLIED: _ClassVar[ConfigReport.Result]
        PARTIAL: _ClassVar[ConfigReport.Result]
        REJECTED_SIGNATURE: _ClassVar[ConfigReport.Result]
        REJECTED_INVALID: _ClassVar[ConfigReport.Result]
        ROLLED_BACK: _ClassVar[ConfigReport.Result]
    UNSPECIFIED: ConfigReport.Result
    APPLIED: ConfigReport.Result
    PARTIAL: ConfigReport.Result
    REJECTED_SIGNATURE: ConfigReport.Result
    REJECTED_INVALID: ConfigReport.Result
    ROLLED_BACK: ConfigReport.Result
    REVISION_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ERROR_FIELD_NUMBER: _ClassVar[int]
    KEPT_LOCAL_PATHS_FIELD_NUMBER: _ClassVar[int]
    revision: int
    result: ConfigReport.Result
    error: str
    kept_local_paths: _containers.RepeatedScalarFieldContainer[str]
    def __init__(self, revision: _Optional[int] = ..., result: _Optional[_Union[ConfigReport.Result, str]] = ..., error: _Optional[str] = ..., kept_local_paths: _Optional[_Iterable[str]] = ...) -> None: ...

class UpdateProgress(_message.Message):
    __slots__ = ("rollout_id", "artifact_id", "phase", "percent", "detail", "running_version")
    class Phase(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
        __slots__ = ()
        UNKNOWN: _ClassVar[UpdateProgress.Phase]
        DOWNLOADING: _ClassVar[UpdateProgress.Phase]
        INSTALLING: _ClassVar[UpdateProgress.Phase]
        REBOOTING: _ClassVar[UpdateProgress.Phase]
        TRIAL: _ClassVar[UpdateProgress.Phase]
        CONFIRMED: _ClassVar[UpdateProgress.Phase]
        FAILED: _ClassVar[UpdateProgress.Phase]
        ROLLED_BACK: _ClassVar[UpdateProgress.Phase]
    UNKNOWN: UpdateProgress.Phase
    DOWNLOADING: UpdateProgress.Phase
    INSTALLING: UpdateProgress.Phase
    REBOOTING: UpdateProgress.Phase
    TRIAL: UpdateProgress.Phase
    CONFIRMED: UpdateProgress.Phase
    FAILED: UpdateProgress.Phase
    ROLLED_BACK: UpdateProgress.Phase
    ROLLOUT_ID_FIELD_NUMBER: _ClassVar[int]
    ARTIFACT_ID_FIELD_NUMBER: _ClassVar[int]
    PHASE_FIELD_NUMBER: _ClassVar[int]
    PERCENT_FIELD_NUMBER: _ClassVar[int]
    DETAIL_FIELD_NUMBER: _ClassVar[int]
    RUNNING_VERSION_FIELD_NUMBER: _ClassVar[int]
    rollout_id: str
    artifact_id: str
    phase: UpdateProgress.Phase
    percent: int
    detail: str
    running_version: str
    def __init__(self, rollout_id: _Optional[str] = ..., artifact_id: _Optional[str] = ..., phase: _Optional[_Union[UpdateProgress.Phase, str]] = ..., percent: _Optional[int] = ..., detail: _Optional[str] = ..., running_version: _Optional[str] = ...) -> None: ...

class PairingHandshake(_message.Message):
    __slots__ = ("pairing_token",)
    PAIRING_TOKEN_FIELD_NUMBER: _ClassVar[int]
    pairing_token: str
    def __init__(self, pairing_token: _Optional[str] = ...) -> None: ...

class Heartbeat(_message.Message):
    __slots__ = ("device_id", "credential_token", "sent_at_unix_ms", "agent_version")
    DEVICE_ID_FIELD_NUMBER: _ClassVar[int]
    CREDENTIAL_TOKEN_FIELD_NUMBER: _ClassVar[int]
    SENT_AT_UNIX_MS_FIELD_NUMBER: _ClassVar[int]
    AGENT_VERSION_FIELD_NUMBER: _ClassVar[int]
    device_id: str
    credential_token: str
    sent_at_unix_ms: int
    agent_version: str
    def __init__(self, device_id: _Optional[str] = ..., credential_token: _Optional[str] = ..., sent_at_unix_ms: _Optional[int] = ..., agent_version: _Optional[str] = ...) -> None: ...

class TelemetryBatch(_message.Message):
    __slots__ = ("samples", "location")
    SAMPLES_FIELD_NUMBER: _ClassVar[int]
    LOCATION_FIELD_NUMBER: _ClassVar[int]
    samples: _containers.RepeatedCompositeFieldContainer[TelemetrySample]
    location: Location
    def __init__(self, samples: _Optional[_Iterable[_Union[TelemetrySample, _Mapping]]] = ..., location: _Optional[_Union[Location, _Mapping]] = ...) -> None: ...

class TelemetrySample(_message.Message):
    __slots__ = ("metric", "value", "recorded_at_unix_ms", "tags")
    class TagsEntry(_message.Message):
        __slots__ = ("key", "value")
        KEY_FIELD_NUMBER: _ClassVar[int]
        VALUE_FIELD_NUMBER: _ClassVar[int]
        key: str
        value: str
        def __init__(self, key: _Optional[str] = ..., value: _Optional[str] = ...) -> None: ...
    METRIC_FIELD_NUMBER: _ClassVar[int]
    VALUE_FIELD_NUMBER: _ClassVar[int]
    RECORDED_AT_UNIX_MS_FIELD_NUMBER: _ClassVar[int]
    TAGS_FIELD_NUMBER: _ClassVar[int]
    metric: str
    value: float
    recorded_at_unix_ms: int
    tags: _containers.ScalarMap[str, str]
    def __init__(self, metric: _Optional[str] = ..., value: _Optional[float] = ..., recorded_at_unix_ms: _Optional[int] = ..., tags: _Optional[_Mapping[str, str]] = ...) -> None: ...

class Location(_message.Message):
    __slots__ = ("lat", "lon", "accuracy_m", "source", "recorded_at_unix_ms")
    class Source(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
        __slots__ = ()
        UNKNOWN: _ClassVar[Location.Source]
        GNSS: _ClassVar[Location.Source]
        NETWORK: _ClassVar[Location.Source]
    UNKNOWN: Location.Source
    GNSS: Location.Source
    NETWORK: Location.Source
    LAT_FIELD_NUMBER: _ClassVar[int]
    LON_FIELD_NUMBER: _ClassVar[int]
    ACCURACY_M_FIELD_NUMBER: _ClassVar[int]
    SOURCE_FIELD_NUMBER: _ClassVar[int]
    RECORDED_AT_UNIX_MS_FIELD_NUMBER: _ClassVar[int]
    lat: float
    lon: float
    accuracy_m: float
    source: Location.Source
    recorded_at_unix_ms: int
    def __init__(self, lat: _Optional[float] = ..., lon: _Optional[float] = ..., accuracy_m: _Optional[float] = ..., source: _Optional[_Union[Location.Source, str]] = ..., recorded_at_unix_ms: _Optional[int] = ...) -> None: ...

class FaultEvent(_message.Message):
    __slots__ = ("code", "severity", "message", "kind", "at_unix_ms", "fault_code_ref")
    class Severity(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
        __slots__ = ()
        INFO: _ClassVar[FaultEvent.Severity]
        WARN: _ClassVar[FaultEvent.Severity]
        CRITICAL: _ClassVar[FaultEvent.Severity]
    INFO: FaultEvent.Severity
    WARN: FaultEvent.Severity
    CRITICAL: FaultEvent.Severity
    class Kind(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
        __slots__ = ()
        RAISED: _ClassVar[FaultEvent.Kind]
        CLEARED: _ClassVar[FaultEvent.Kind]
    RAISED: FaultEvent.Kind
    CLEARED: FaultEvent.Kind
    CODE_FIELD_NUMBER: _ClassVar[int]
    SEVERITY_FIELD_NUMBER: _ClassVar[int]
    MESSAGE_FIELD_NUMBER: _ClassVar[int]
    KIND_FIELD_NUMBER: _ClassVar[int]
    AT_UNIX_MS_FIELD_NUMBER: _ClassVar[int]
    FAULT_CODE_REF_FIELD_NUMBER: _ClassVar[int]
    code: str
    severity: FaultEvent.Severity
    message: str
    kind: FaultEvent.Kind
    at_unix_ms: int
    fault_code_ref: str
    def __init__(self, code: _Optional[str] = ..., severity: _Optional[_Union[FaultEvent.Severity, str]] = ..., message: _Optional[str] = ..., kind: _Optional[_Union[FaultEvent.Kind, str]] = ..., at_unix_ms: _Optional[int] = ..., fault_code_ref: _Optional[str] = ...) -> None: ...

class LogUploadRequest(_message.Message):
    __slots__ = ("kind", "time_range_start_unix_ms", "time_range_end_unix_ms", "size_bytes_estimate", "request_ref", "command_id")
    class Kind(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
        __slots__ = ()
        LOG_BUNDLE: _ClassVar[LogUploadRequest.Kind]
        BACKUP: _ClassVar[LogUploadRequest.Kind]
    LOG_BUNDLE: LogUploadRequest.Kind
    BACKUP: LogUploadRequest.Kind
    KIND_FIELD_NUMBER: _ClassVar[int]
    TIME_RANGE_START_UNIX_MS_FIELD_NUMBER: _ClassVar[int]
    TIME_RANGE_END_UNIX_MS_FIELD_NUMBER: _ClassVar[int]
    SIZE_BYTES_ESTIMATE_FIELD_NUMBER: _ClassVar[int]
    REQUEST_REF_FIELD_NUMBER: _ClassVar[int]
    COMMAND_ID_FIELD_NUMBER: _ClassVar[int]
    kind: LogUploadRequest.Kind
    time_range_start_unix_ms: int
    time_range_end_unix_ms: int
    size_bytes_estimate: int
    request_ref: str
    command_id: str
    def __init__(self, kind: _Optional[_Union[LogUploadRequest.Kind, str]] = ..., time_range_start_unix_ms: _Optional[int] = ..., time_range_end_unix_ms: _Optional[int] = ..., size_bytes_estimate: _Optional[int] = ..., request_ref: _Optional[str] = ..., command_id: _Optional[str] = ...) -> None: ...

class CommandAck(_message.Message):
    __slots__ = ("command_id", "success", "error")
    COMMAND_ID_FIELD_NUMBER: _ClassVar[int]
    SUCCESS_FIELD_NUMBER: _ClassVar[int]
    ERROR_FIELD_NUMBER: _ClassVar[int]
    command_id: str
    success: bool
    error: str
    def __init__(self, command_id: _Optional[str] = ..., success: _Optional[bool] = ..., error: _Optional[str] = ...) -> None: ...

class ServerFrame(_message.Message):
    __slots__ = ("pairing_result", "heartbeat_ack", "command", "signed_upload_url", "frame_ack", "config_push")
    PAIRING_RESULT_FIELD_NUMBER: _ClassVar[int]
    HEARTBEAT_ACK_FIELD_NUMBER: _ClassVar[int]
    COMMAND_FIELD_NUMBER: _ClassVar[int]
    SIGNED_UPLOAD_URL_FIELD_NUMBER: _ClassVar[int]
    FRAME_ACK_FIELD_NUMBER: _ClassVar[int]
    CONFIG_PUSH_FIELD_NUMBER: _ClassVar[int]
    pairing_result: PairingResult
    heartbeat_ack: HeartbeatAck
    command: Command
    signed_upload_url: SignedUploadUrl
    frame_ack: FrameAck
    config_push: ConfigPush
    def __init__(self, pairing_result: _Optional[_Union[PairingResult, _Mapping]] = ..., heartbeat_ack: _Optional[_Union[HeartbeatAck, _Mapping]] = ..., command: _Optional[_Union[Command, _Mapping]] = ..., signed_upload_url: _Optional[_Union[SignedUploadUrl, _Mapping]] = ..., frame_ack: _Optional[_Union[FrameAck, _Mapping]] = ..., config_push: _Optional[_Union[ConfigPush, _Mapping]] = ...) -> None: ...

class PairingResult(_message.Message):
    __slots__ = ("success", "error", "device_id", "credential_token", "config_signing_public_key")
    SUCCESS_FIELD_NUMBER: _ClassVar[int]
    ERROR_FIELD_NUMBER: _ClassVar[int]
    DEVICE_ID_FIELD_NUMBER: _ClassVar[int]
    CREDENTIAL_TOKEN_FIELD_NUMBER: _ClassVar[int]
    CONFIG_SIGNING_PUBLIC_KEY_FIELD_NUMBER: _ClassVar[int]
    success: bool
    error: str
    device_id: str
    credential_token: str
    config_signing_public_key: bytes
    def __init__(self, success: _Optional[bool] = ..., error: _Optional[str] = ..., device_id: _Optional[str] = ..., credential_token: _Optional[str] = ..., config_signing_public_key: _Optional[bytes] = ...) -> None: ...

class FrameAck(_message.Message):
    __slots__ = ("spool_epoch", "up_to_seq")
    SPOOL_EPOCH_FIELD_NUMBER: _ClassVar[int]
    UP_TO_SEQ_FIELD_NUMBER: _ClassVar[int]
    spool_epoch: str
    up_to_seq: int
    def __init__(self, spool_epoch: _Optional[str] = ..., up_to_seq: _Optional[int] = ...) -> None: ...

class ConfigPush(_message.Message):
    __slots__ = ("payload", "signature")
    PAYLOAD_FIELD_NUMBER: _ClassVar[int]
    SIGNATURE_FIELD_NUMBER: _ClassVar[int]
    payload: bytes
    signature: bytes
    def __init__(self, payload: _Optional[bytes] = ..., signature: _Optional[bytes] = ...) -> None: ...

class ConfigPayload(_message.Message):
    __slots__ = ("device_id", "revision", "daemon_yaml")
    class DaemonYamlEntry(_message.Message):
        __slots__ = ("key", "value")
        KEY_FIELD_NUMBER: _ClassVar[int]
        VALUE_FIELD_NUMBER: _ClassVar[int]
        key: str
        value: str
        def __init__(self, key: _Optional[str] = ..., value: _Optional[str] = ...) -> None: ...
    DEVICE_ID_FIELD_NUMBER: _ClassVar[int]
    REVISION_FIELD_NUMBER: _ClassVar[int]
    DAEMON_YAML_FIELD_NUMBER: _ClassVar[int]
    device_id: str
    revision: int
    daemon_yaml: _containers.ScalarMap[str, str]
    def __init__(self, device_id: _Optional[str] = ..., revision: _Optional[int] = ..., daemon_yaml: _Optional[_Mapping[str, str]] = ...) -> None: ...

class HeartbeatAck(_message.Message):
    __slots__ = ("server_time_unix_ms", "next_heartbeat_interval_s")
    SERVER_TIME_UNIX_MS_FIELD_NUMBER: _ClassVar[int]
    NEXT_HEARTBEAT_INTERVAL_S_FIELD_NUMBER: _ClassVar[int]
    server_time_unix_ms: int
    next_heartbeat_interval_s: int
    def __init__(self, server_time_unix_ms: _Optional[int] = ..., next_heartbeat_interval_s: _Optional[int] = ...) -> None: ...

class Command(_message.Message):
    __slots__ = ("command_id", "take_backup_now", "restore", "factory_reset", "apply_update", "expires_at_unix_ms")
    COMMAND_ID_FIELD_NUMBER: _ClassVar[int]
    TAKE_BACKUP_NOW_FIELD_NUMBER: _ClassVar[int]
    RESTORE_FIELD_NUMBER: _ClassVar[int]
    FACTORY_RESET_FIELD_NUMBER: _ClassVar[int]
    APPLY_UPDATE_FIELD_NUMBER: _ClassVar[int]
    EXPIRES_AT_UNIX_MS_FIELD_NUMBER: _ClassVar[int]
    command_id: str
    take_backup_now: TakeBackupNow
    restore: Restore
    factory_reset: FactoryReset
    apply_update: ApplyUpdate
    expires_at_unix_ms: int
    def __init__(self, command_id: _Optional[str] = ..., take_backup_now: _Optional[_Union[TakeBackupNow, _Mapping]] = ..., restore: _Optional[_Union[Restore, _Mapping]] = ..., factory_reset: _Optional[_Union[FactoryReset, _Mapping]] = ..., apply_update: _Optional[_Union[ApplyUpdate, _Mapping]] = ..., expires_at_unix_ms: _Optional[int] = ...) -> None: ...

class TakeBackupNow(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class Restore(_message.Message):
    __slots__ = ("backup_download_url",)
    BACKUP_DOWNLOAD_URL_FIELD_NUMBER: _ClassVar[int]
    backup_download_url: str
    def __init__(self, backup_download_url: _Optional[str] = ...) -> None: ...

class FactoryReset(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class ApplyUpdate(_message.Message):
    __slots__ = ("artifact_id", "artifact_download_url", "checksum_sha256", "rollout_id", "version", "size_bytes")
    ARTIFACT_ID_FIELD_NUMBER: _ClassVar[int]
    ARTIFACT_DOWNLOAD_URL_FIELD_NUMBER: _ClassVar[int]
    CHECKSUM_SHA256_FIELD_NUMBER: _ClassVar[int]
    ROLLOUT_ID_FIELD_NUMBER: _ClassVar[int]
    VERSION_FIELD_NUMBER: _ClassVar[int]
    SIZE_BYTES_FIELD_NUMBER: _ClassVar[int]
    artifact_id: str
    artifact_download_url: str
    checksum_sha256: str
    rollout_id: str
    version: str
    size_bytes: int
    def __init__(self, artifact_id: _Optional[str] = ..., artifact_download_url: _Optional[str] = ..., checksum_sha256: _Optional[str] = ..., rollout_id: _Optional[str] = ..., version: _Optional[str] = ..., size_bytes: _Optional[int] = ...) -> None: ...

class SignedUploadUrl(_message.Message):
    __slots__ = ("request_ref", "upload_url", "expires_at_unix_ms")
    REQUEST_REF_FIELD_NUMBER: _ClassVar[int]
    UPLOAD_URL_FIELD_NUMBER: _ClassVar[int]
    EXPIRES_AT_UNIX_MS_FIELD_NUMBER: _ClassVar[int]
    request_ref: str
    upload_url: str
    expires_at_unix_ms: int
    def __init__(self, request_ref: _Optional[str] = ..., upload_url: _Optional[str] = ..., expires_at_unix_ms: _Optional[int] = ...) -> None: ...
