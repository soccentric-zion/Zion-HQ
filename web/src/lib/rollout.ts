import type { Rollout, RolloutStage } from './types'

/** "canary, 10%, 50%, 100%" -> stages. A percentage is a running share of all
 * targets, anything else is the name of a device group. */
export function parseStages(text: string): RolloutStage[] {
  return text
    .split(',')
    .map((part) => part.trim())
    .filter(Boolean)
    .map((part) => {
      const percent = /^(\d+)\s*%$/.exec(part)
      return percent ? { percent: Number(percent[1]) } : { group: part }
    })
}

export function stageLabel(stage: RolloutStage): string {
  return stage.group ? `Group ${stage.group}` : `${stage.percent}%`
}

export function targetLabel(rollout: Rollout): string {
  if (rollout.target === 'device_group') return `Group ${rollout.target_selector.group}`
  if (rollout.target === 'specific_devices') return 'Chosen devices'
  return `All ${rollout.board} devices`
}

export function deviceTotal(rollout: Rollout): number {
  return Object.values(rollout.counts).reduce((sum, n) => sum + n, 0)
}
