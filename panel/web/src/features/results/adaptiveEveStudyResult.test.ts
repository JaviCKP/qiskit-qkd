import { expect, test } from 'vitest'

import type { AdaptiveEveStudyResult } from '@/api/client'

import {
  comparisonMetricModel,
  studyMetricDefinition,
  trainingMetricTrace,
} from './adaptiveEveStudyResult'

test('keeps evaluation episodes as independent points and excludes missing values from the mean', () => {
  const result = studyResult()
  const model = comparisonMetricModel(result, 'eve_information_fraction')

  expect(model.policies.map((policy) => policy.id)).toEqual(['adaptive_frozen', 'fixed:no_attack'])
  expect(model.policies[0]?.points).toEqual([
    { episode: 0, firstBlockSeed: 101, value: 0.4 },
    { episode: 1, firstBlockSeed: 102, value: 0.6 },
  ])
  expect(model.policies[0]?.mean).toBe(0.5)
  expect(model.policies[1]?.points).toEqual([])
  expect(model.policies[1]?.mean).toBeNull()
  expect(model.policies[1]?.nValid).toBe(0)
})

test('uses public threshold decisions for aborts and exposes undecidable blocks', () => {
  const result = studyResult()
  const model = comparisonMetricModel(result, 'public_abort_fraction')

  expect(model.policies[0]?.points[0]).toEqual({ episode: 0, firstBlockSeed: 101, value: 0.25 })
  expect(model.policies[1]?.undecidableBlocks).toBe(4)
  expect(studyMetricDefinition('public_abort_fraction').format(0.25)).toBe('25 %')
  expect(studyMetricDefinition('public_abort_fraction').format(null)).toBe('—')
})

test('builds a chronological training trace without inventing values for null episodes', () => {
  const trace = trainingMetricTrace(studyResult(), 'eve_information_fraction')

  expect(trace.x).toEqual([1, 2])
  expect(trace.y).toEqual([0.2, null])
})

function studyResult(): AdaptiveEveStudyResult {
  const rows = [
    evaluationRow('adaptive_frozen', 0, 101, 0.4, 0.25, 0),
    evaluationRow('adaptive_frozen', 1, 102, 0.6, 0, 0),
    evaluationRow('fixed:no_attack', 0, 101, null, null, 2),
    evaluationRow('fixed:no_attack', 1, 102, null, null, 2),
  ]
  const aggregate = (mean: number | null, nValid: number) => ({
    n_total: 2,
    n_valid: nValid,
    n_missing: 2 - nValid,
    mean,
    minimum: mean,
    maximum: mean,
  })
  return {
    schema_version: 1,
    kind: 'adaptive_eve_study',
    analysis_scope: 'simulator_diagnostic',
    requested_scenario_digest: 'requested',
    effective_scenario_digest: 'effective',
    progress_plan: { unit: 'bb84_block', total: 8, phases: [] },
    training: {
      phase: 'training',
      base_scenario_digest: 'effective',
      config: { episodes: 2, blocks_per_episode: 2, seed: 90, retain_block_traces: false },
      episode_metrics: [
        trainingRow(0, 91, 0.2),
        trainingRow(1, 92, null),
      ],
      total_steps: 4,
      policy_digest: 'policy-digest',
    },
    evaluation: {
      phase: 'evaluation',
      config: { episodes: 2, blocks_per_episode: 2, seed: 101, retain_block_traces: false, fixed_action_names: ['no_attack'], include_random_uniform: false, include_public_heuristic: false },
      learning_applied: false,
      common_environment_seeds: true,
      policy_digest_before: 'policy-digest',
      policy_digest_after: 'policy-digest',
      policy_ids: ['adaptive_frozen', 'fixed:no_attack'],
      episode_metrics: rows,
      policy_summaries: [
        { policy_id: 'adaptive_frozen', episode_count: 2, mean_reward_per_block: aggregate(0.2, 2), eve_information_fraction: aggregate(0.5, 2), public_abort_fraction: aggregate(0.125, 2), action_counts: {} },
        { policy_id: 'fixed:no_attack', episode_count: 2, mean_reward_per_block: aggregate(0, 2), eve_information_fraction: aggregate(null, 0), public_abort_fraction: aggregate(null, 0), action_counts: { no_attack: 4 } },
      ],
    },
    policy: {
      schema_version: 1,
      artifact_type: 'adaptive_eve_policy',
      algorithm: 'tabular_q_learning',
      state_encoder: { schema_version: 1, name: 'public_qber_gain_source_v1', safe_qber_ratio: 0.6, critical_qber_ratio: 0.9, gain_drop_tolerance: 0.1 },
      environment: { schema_version: 1, semantic_scenario_digest: 'semantic', protocol_name: 'bb84', source_mode: 'single_photon', attack_position: 'before_channel' },
      actions: [],
      action_catalog_digest: 'actions',
      q_table: {},
      fallback_action: 'no_attack',
      learner_config: {} as AdaptiveEveStudyResult['policy']['learner_config'],
      policy_seed: 9,
      completed_steps: 4,
      training_episodes: 2,
      library_version: '0.1',
      parent_policy_digest: null,
      policy_digest: 'policy-digest',
    },
    provenance: { seed_derivation: 'sha256_labeled_v1', training_seed: 90, evaluation_seed: 101, common_environment_seeds: true, training_reward_scope: 'simulator_diagnostic', evaluation_learning_applied: false, warm_start_policy_digest: null },
  }
}

function evaluationRow(policyId: string, episode: number, seed: number, information: number | null, abort: number | null, undecidable: number) {
  return {
    policy_id: policyId,
    episode_index: episode,
    block_seeds: [seed, seed + 1000],
    mean_reward_per_block: policyId === 'adaptive_frozen' ? 0.2 : 0,
    eve_information_fraction: information,
    public_abort_fraction: abort,
    undecidable_block_count: undecidable,
    block_count: 2,
    sifted_total: information === null ? 0 : 10,
    action_counts: {},
  }
}

function trainingRow(episode: number, seed: number, information: number | null) {
  return {
    episode_index: episode,
    block_seeds: [seed, seed + 1000],
    first_global_step: episode * 2,
    last_global_step: episode * 2 + 1,
    mean_reward_per_block: 0.1,
    eve_information_fraction: information,
    public_abort_fraction: 0,
    undecidable_block_count: 0,
    block_count: 2,
    sifted_total: 10,
    exploration_count: 1,
    exploitation_count: 1,
    action_counts: {},
  }
}
