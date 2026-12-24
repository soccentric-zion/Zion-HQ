export type UserRole = 'viewer' | 'operator' | 'admin'
export type PairingState = 'pending' | 'authorized' | 'disabled' | 'revoked'

export interface Page {
  total: number
  limit: number
  offset: number
}

export interface User {
  id: string
  email: string
  role: UserRole
  created_at: string
}

export interface Device {
  id: string
  name: string
  pairing_state: PairingState
  online: boolean
  last_seen_at: string | null
  serial: string | null
  board_rev: string | null
  board: string | null
  hostname: string | null
  os_version: string | null
  suite_version: string | null
  agent_version: string | null
  boot_count: number | null
  identity_at: string | null
  fleet_group: string | null
  health_score: number | null
  health_at: string | null
  created_at: string
}

export interface DeviceListResponse {
  items: Device[]
  page: Page
}

export interface DeviceCreateResponse {
  device: Device
  pairing_token: string | null
}

export interface AuditLogEntry {
  id: string
  actor_user_id: string | null
  action: string
  target_device_id: string | null
  payload: Record<string, unknown>
  created_at: string
}

export interface AuditLogListResponse {
  items: AuditLogEntry[]
  page: Page
}

export type FaultSeverity = 'info' | 'warn' | 'critical'

export interface Fault {
  id: string
  device_id: string
  code: string
  severity: FaultSeverity
  message: string
  raised_at: string
  cleared_at: string | null
}

export interface FaultListResponse {
  items: Fault[]
  page: Page
}

export type AlarmState = 'active' | 'acknowledged' | 'resolved'

export interface Alarm {
  id: string
  alarm_rule_id: string
  device_id: string
  state: AlarmState
  triggered_at: string
  acknowledged_at: string | null
  resolved_at: string | null
}

export interface AlarmListResponse {
  items: Alarm[]
  page: Page
}

// Device-reported 4-byte alarm from the `alarms` table (GET /devices/{id}/alarms).
// `alarm_code` is the packed big-endian uint32 (byte0=major_id, byte1=sub_section,
// byte2=fault_type, byte3=severity), e.g. 0x01020304 -> (1, 2, 3, 4).
export interface DeviceAlarm {
  id: string
  device_id: string
  major_id: number
  sub_section: number
  fault_type: number
  severity: number
  alarm_code: number
  state: AlarmState
  triggered_at: string
  resolved_at: string | null
}

export interface DeviceAlarmListResponse {
  items: DeviceAlarm[]
  page: Page
}

export interface AlarmRule {
  id: string
  name: string
  condition: Record<string, unknown>
  notify_channels: Record<string, unknown>
  enabled: boolean
}

export interface LogBundle {
  id: string
  device_id: string
  size_bytes: number
  uploaded_at: string
  time_range_start: string
  time_range_end: string
}

export interface LogBundleListResponse {
  items: LogBundle[]
  page: Page
}

export interface Backup {
  id: string
  device_id: string
  size_bytes: number
  created_at: string
  completed_at: string | null
  restored_at: string | null
}

export interface BackupListResponse {
  items: Backup[]
  page: Page
}

export interface CommandQueued {
  ok: boolean
  command_id: string
}

export type ConfigPushStatus =
  'pending' | 'sent' | 'applied' | 'partial' | 'rejected' | 'rolled_back' | 'superseded'

export interface ConfigPush {
  id: string
  revision: number
  daemons: string[]
  status: ConfigPushStatus
  created_by: string | null
  created_at: string
  last_sent_at: string | null
  reported_at: string | null
  error: string | null
  kept_local_paths: string[]
}

export interface ConfigPushListResponse {
  device_revision: number
  latest_revision: number
  daemons: string[]
  items: ConfigPush[]
  page: Page
}

export interface ConfigDocumentsResponse {
  latest_revision: number
  documents: Record<string, { revision: number; status: ConfigPushStatus; yaml: string }>
}

export interface DeviceEvent {
  id: string
  kind: string
  actor: string
  detail: Record<string, unknown>
  at: string
  received_at: string
}

export interface DeviceHealth {
  id: string
  score: number
  factors: Record<string, number>
  degraded_units: string[]
  at: string
}

export interface ReportedAlarm {
  id: string
  alarm_id: number
  name: string
  owner: string
  severity: string
  text: string
  state: AlarmState
  triggered_at: string
  updated_at: string
  resolved_at: string | null
}

// Raised by an alarm rule (GET /alarms).
export interface RuleAlarm extends Alarm {
  rule_name: string
  fault_code: string | null
}

export interface DeviceCommand {
  command_id: string
  kind: 'take_backup_now' | 'restore' | 'factory_reset' | 'apply_update'
  status: 'pending' | 'sent' | 'succeeded' | 'failed' | 'expired' | 'cancelled'
  error: string | null
  attempts: number
  created_at: string
  expires_at: string | null
  delivered_at: string | null
  acked_at: string | null
}

export interface Paged<T> {
  items: T[]
  page: Page
}

export type Board = 'kv260' | 'kr260'
export type ArtifactState = 'uploading' | 'verifying' | 'ready' | 'rejected'

export interface Artifact {
  id: string
  version: string
  board: string
  filename: string
  size_bytes: number
  sha256: string
  state: ArtifactState
  error: string | null
  created_at: string
  verified_at: string | null
}

export interface ArtifactCreate {
  version: string
  board: Board
  filename: string
  size_bytes: number
  sha256: string
}

export type RolloutStatus =
  'pending' | 'in_progress' | 'paused' | 'halted' | 'completed' | 'failed' | 'cancelled'
export type RolloutTarget = 'all' | 'device_group' | 'specific_devices'
export type DeviceRolloutStatus =
  'pending' | 'applying' | 'succeeded' | 'failed' | 'skipped' | 'cancelled'

export interface RolloutStage {
  group?: string | null
  percent?: number | null
}

export interface Rollout {
  id: string
  artifact_id: string
  version: string
  board: string
  target: RolloutTarget
  target_selector: { group?: string; device_ids?: string[] }
  status: RolloutStatus
  halt_reason: string | null
  stages: RolloutStage[]
  current_stage: number
  max_failures: number
  device_timeout_min: number
  offline_timeout_h: number
  created_at: string
  started_at: string | null
  completed_at: string | null
  counts: Partial<Record<DeviceRolloutStatus, number>>
}

export interface RolloutCreate {
  artifact_id: string
  target: RolloutTarget
  group?: string
  stages: RolloutStage[]
  max_failures: number
  device_timeout_min: number
}

export interface RolloutDevice {
  device_id: string
  device_name: string
  online: boolean
  stage: number
  status: DeviceRolloutStatus
  phase: string | null
  percent: number | null
  detail: string | null
  error: string | null
  running_version: string | null
  dispatched_at: string | null
  progress_at: string | null
}
