import type { AdaptiveEveStudyRequest } from '@/api/client'

export type AdaptiveEveStudyConfigValue = {
  experiment_seed: number
  training: NonNullable<AdaptiveEveStudyRequest['training']>
  evaluation: NonNullable<AdaptiveEveStudyRequest['evaluation']>
}

export function quickAdaptiveEveStudyConfig(seed: number): AdaptiveEveStudyConfigValue {
  return {
    experiment_seed: Math.max(0, Math.trunc(seed)),
    training: {
      episodes: 8,
      blocks_per_episode: 4,
      learning_rate: 0.35,
      discount_factor: 0.8,
      initial_exploration_rate: 0.65,
      minimum_exploration_rate: 0.05,
      exploration_decay: 0.92,
      safe_qber_ratio: 0.6,
      critical_qber_ratio: 0.9,
      gain_drop_tolerance: 0.1,
      information_reward_weight: 1,
      qber_risk_penalty_weight: 0.35,
      abort_penalty_weight: 1,
      gain_drop_penalty_weight: 0.2,
      policy_seed: null,
    },
    evaluation: {
      episodes: 6,
      blocks_per_episode: 4,
      baselines: {
        fixed_actions: 'all_compatible',
        include_random_uniform: true,
        include_public_heuristic: true,
      },
    },
  }
}

export function hydrateAdaptiveEveStudyConfig(
  value: Pick<AdaptiveEveStudyRequest, 'experiment_seed' | 'training' | 'evaluation'> | null | undefined,
  fallbackSeed: number,
): AdaptiveEveStudyConfigValue {
  const fallback = quickAdaptiveEveStudyConfig(fallbackSeed)
  return {
    experiment_seed: value?.experiment_seed ?? fallback.experiment_seed,
    training: {
      ...fallback.training,
      ...value?.training,
    },
    evaluation: {
      ...fallback.evaluation,
      ...value?.evaluation,
      baselines: {
        ...fallback.evaluation.baselines,
        ...value?.evaluation?.baselines,
      },
    },
  }
}
