import type {
  Alarm,
  AlarmRule,
  Artifact,
  ArtifactCreate,
  AuditLogListResponse,
  BackupListResponse,
  CommandQueued,
  ConfigDocumentsResponse,
  ConfigPush,
  ConfigPushListResponse,
  Device,
  DeviceAlarm,
  DeviceAlarmListResponse,
  DeviceCommand,
  DeviceCreateResponse,
  DeviceEvent,
  DeviceHealth,
  DeviceListResponse,
  FaultListResponse,
  LogBundleListResponse,
  Paged,
  ReportedAlarm,
  Rollout,
  RolloutCreate,
  RolloutDevice,
  RuleAlarm,
  User,
  UserRole,
} from './types'

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message)
    this.name = 'ApiError'
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api${path}`, {
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    ...init,
  })
  if (!res.ok) {
    let detail = res.statusText
    try {
      const body = await res.json()
      // FastAPI sends a string, or a list of field errors for a 422.
      if (typeof body.detail === 'string') detail = body.detail
      else if (Array.isArray(body.detail))
        detail = body.detail.map((d: { msg: string }) => d.msg).join('; ')
    } catch {
      // response had no JSON body -- fall back to statusText
    }
    throw new ApiError(res.status, detail)
  }
  if (res.status === 204) return undefined as T
  return (await res.json()) as T
}

export const api = {
  auth: {
    loginUrl: () => request<{ authorization_url: string }>('/auth/login'),
    callback: (code: string, state: string) =>
      request<{ ok: boolean }>(`/auth/callback?code=${encodeURIComponent(code)}&state=${encodeURIComponent(state)}`, {
        method: 'POST',
      }),
    logout: () => request<{ ok: boolean }>('/auth/logout', { method: 'POST' }),
    me: () => request<User>('/auth/me'),
  },
  devices: {
    list: (params: { q?: string; limit?: number; offset?: number } = {}) => {
      const qs = new URLSearchParams()
      if (params.q) qs.set('q', params.q)
      if (params.limit) qs.set('limit', String(params.limit))
      if (params.offset) qs.set('offset', String(params.offset))
      const suffix = qs.toString() ? `?${qs}` : ''
      return request<DeviceListResponse>(`/devices${suffix}`)
    },
    get: (id: string) => request<Device>(`/devices/${id}`),
    create: (name: string) =>
      request<DeviceCreateResponse>('/devices', { method: 'POST', body: JSON.stringify({ name }) }),
    telemetry: (id: string) =>
      request<Record<string, { recorded_at: string; value: number }[]>>(`/devices/${id}/telemetry`),
    factoryReset: (id: string, confirmName: string) =>
      request<CommandQueued>(`/devices/${id}/factory-reset`, {
        method: 'POST',
        body: JSON.stringify({ confirm_name: confirmName }),
      }),
    disable: (id: string) => request<Device>(`/devices/${id}/disable`, { method: 'POST' }),
    setGroup: (id: string, group: string | null) =>
      request<Device>(`/devices/${id}`, {
        method: 'PATCH',
        body: JSON.stringify({ fleet_group: group }),
      }),
    rotateCredential: (id: string) =>
      request<DeviceCreateResponse>(`/devices/${id}/credential/rotate`, { method: 'POST' }),
    health: (id: string) => request<Paged<DeviceHealth>>(`/devices/${id}/health`),
    events: (id: string) => request<Paged<DeviceEvent>>(`/devices/${id}/events?limit=100`),
    commands: (id: string) => request<Paged<DeviceCommand>>(`/devices/${id}/commands`),
    cancelCommand: (id: string, commandId: string) =>
      request<DeviceCommand>(`/devices/${id}/commands/${encodeURIComponent(commandId)}/cancel`, {
        method: 'POST',
      }),
    enable: (id: string) => request<Device>(`/devices/${id}/enable`, { method: 'POST' }),
  },
  config: {
    list: (deviceId: string) => request<ConfigPushListResponse>(`/devices/${deviceId}/config`),
    documents: (deviceId: string) =>
      request<ConfigDocumentsResponse>(`/devices/${deviceId}/config/documents`),
    push: (deviceId: string, baseRevision: number, documents: Record<string, string>) =>
      request<ConfigPush>(`/devices/${deviceId}/config`, {
        method: 'POST',
        body: JSON.stringify({ base_revision: baseRevision, documents }),
      }),
  },
  artifacts: {
    list: () => request<Paged<Artifact>>('/artifacts?limit=200'),
    create: (body: ArtifactCreate) =>
      request<{ artifact: Artifact; upload_url: string }>('/artifacts', {
        method: 'POST',
        body: JSON.stringify(body),
      }),
    complete: (id: string) => request<Artifact>(`/artifacts/${id}/complete`, { method: 'POST' }),
    remove: (id: string) => request<void>(`/artifacts/${id}`, { method: 'DELETE' }),
  },
  rollouts: {
    list: () => request<Paged<Rollout>>('/rollouts'),
    get: (id: string) => request<Rollout>(`/rollouts/${id}`),
    devices: (id: string) => request<Paged<RolloutDevice>>(`/rollouts/${id}/devices?limit=500`),
    create: (body: RolloutCreate) =>
      request<Rollout>('/rollouts', { method: 'POST', body: JSON.stringify(body) }),
    start: (id: string) => request<Rollout>(`/rollouts/${id}/start`, { method: 'POST' }),
    pause: (id: string) => request<Rollout>(`/rollouts/${id}/pause`, { method: 'POST' }),
    resume: (id: string) => request<Rollout>(`/rollouts/${id}/resume`, { method: 'POST' }),
    cancel: (id: string) => request<Rollout>(`/rollouts/${id}/cancel`, { method: 'POST' }),
  },
  faults: {
    list: (deviceId: string) => request<FaultListResponse>(`/devices/${deviceId}/faults`),
  },
  alarms: {
    listForDevice: (deviceId: string) =>
      request<DeviceAlarmListResponse>(`/devices/${deviceId}/alarms`),
    listReported: (deviceId: string) =>
      request<Paged<ReportedAlarm>>(`/devices/${deviceId}/reported-alarms`),
    listFromRules: (deviceId: string) =>
      request<Paged<RuleAlarm>>(`/alarms?device_id=${deviceId}`),
    acknowledge: (id: string) => request<Alarm>(`/alarms/${id}/acknowledge`, { method: 'POST' }),
    resolve: (id: string) => request<Alarm>(`/alarms/${id}/resolve`, { method: 'POST' }),
    clear: (deviceId: string, alarmId: string) =>
      request<DeviceAlarm>(`/devices/${deviceId}/alarms/${alarmId}/clear`, { method: 'POST' }),
  },
  alarmRules: {
    list: () => request<AlarmRule[]>('/alarm-rules'),
    create: (name: string, condition: Record<string, unknown>) =>
      request<AlarmRule>('/alarm-rules', { method: 'POST', body: JSON.stringify({ name, condition }) }),
  },
  logs: {
    list: (deviceId: string) => request<LogBundleListResponse>(`/devices/${deviceId}/logs`),
    downloadUrl: (deviceId: string, bundleId: string) =>
      request<{ download_url: string }>(`/devices/${deviceId}/logs/${bundleId}/download`),
  },
  backups: {
    list: (deviceId: string) => request<BackupListResponse>(`/devices/${deviceId}/backups`),
    takeNow: (deviceId: string) => request<CommandQueued>(`/devices/${deviceId}/backups`, { method: 'POST' }),
    restore: (deviceId: string, backupId: string, confirmName: string) =>
      request<CommandQueued>(`/devices/${deviceId}/backups/${backupId}/restore`, {
        method: 'POST',
        body: JSON.stringify({ confirm_name: confirmName }),
      }),
  },
  users: {
    list: () => request<User[]>('/users'),
    invite: (email: string, role: UserRole) =>
      request<User>('/users/invite', { method: 'POST', body: JSON.stringify({ email, role }) }),
  },
  auditLog: {
    list: (params: { limit?: number; offset?: number } = {}) => {
      const qs = new URLSearchParams()
      if (params.limit) qs.set('limit', String(params.limit))
      if (params.offset) qs.set('offset', String(params.offset))
      const suffix = qs.toString() ? `?${qs}` : ''
      return request<AuditLogListResponse>(`/audit-log${suffix}`)
    },
  },
}
