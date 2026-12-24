export type Tone = 'neutral' | 'accent' | 'success' | 'warning' | 'danger'

export function formatTime(value: string | null): string {
  return value ? new Date(value).toLocaleString() : '—'
}

export function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`
  return `${(n / 1024 / 1024).toFixed(1)} MB`
}

/** "rolled_back" -> "rolled back" */
export function words(value: string): string {
  return value.replace(/_/g, ' ')
}

const TONES: Record<string, Tone> = {
  applied: 'success',
  succeeded: 'success',
  completed: 'success',
  ready: 'success',
  sent: 'accent',
  applying: 'accent',
  in_progress: 'accent',
  verifying: 'accent',
  partial: 'warning',
  paused: 'warning',
  expired: 'warning',
  rolled_back: 'danger',
  rejected: 'danger',
  failed: 'danger',
  halted: 'danger',
}

/** Badge tone of a config push, command, artifact, rollout or rollout device. */
export function statusTone(status: string): Tone {
  return TONES[status] ?? 'neutral'
}
