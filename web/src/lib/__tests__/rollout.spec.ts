import { describe, expect, it } from 'vitest'
import { parseStages } from '../rollout'

describe('parseStages', () => {
  it('reads groups and percentages in order', () => {
    expect(parseStages('canary, 25%, 100 %')).toEqual([
      { group: 'canary' },
      { percent: 25 },
      { percent: 100 },
    ])
  })

  it('does not guess: a bare number is a group name, which the API checks', () => {
    expect(parseStages('10,,')).toEqual([{ group: '10' }])
  })
})
