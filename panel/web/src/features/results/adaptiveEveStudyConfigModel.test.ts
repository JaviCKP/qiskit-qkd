import { describe, expect, it } from 'vitest'

import {
  hydrateAdaptiveEveStudyConfig,
  quickAdaptiveEveStudyConfig,
} from './adaptiveEveStudyConfigModel'

describe('hydrateAdaptiveEveStudyConfig', () => {
  it('fills an older partial persisted snapshot without discarding its seed', () => {
    const hydrated = hydrateAdaptiveEveStudyConfig({ experiment_seed: 42 }, 7)

    expect(hydrated.experiment_seed).toBe(42)
    expect(hydrated.training.episodes).toBeGreaterThan(0)
    expect(hydrated.evaluation.episodes).toBeGreaterThan(0)
    expect(hydrated.evaluation.baselines.include_public_heuristic).toBe(true)
  })

  it('uses the current quick-study defaults when no snapshot exists', () => {
    expect(hydrateAdaptiveEveStudyConfig(undefined, 11)).toEqual(
      quickAdaptiveEveStudyConfig(11),
    )
  })
})
