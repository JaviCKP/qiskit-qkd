import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vitest'

import type { AdaptiveEveStudyResult } from '@/api/client'

import { AdaptiveEveStudyResultView } from './AdaptiveEveStudyResultView'

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

test('defaults to an honest comparison with raw seeds, means and missing evidence', () => {
  render(<AdaptiveEveStudyResultView value={studyResult()} />)

  expect(screen.getByRole('heading', { name: 'Estudio comparativo de EVE' })).toBeTruthy()
  expect(screen.getByText('POLÍTICA CONGELADA')).toBeTruthy()
  expect(screen.getByText('DIAGNÓSTICO DEL SIMULADOR')).toBeTruthy()
  expect(screen.getByRole('tab', { name: 'Comparativa' }).getAttribute('aria-selected')).toBe('true')
  expect(screen.getByRole('img', { name: /Comparación de recompensa media por bloque/i })).toBeTruthy()
  expect(screen.getByLabelText(/Política aprendida, episodio 1, primera semilla de bloque 101/i)).toBeTruthy()
  expect(screen.getByRole('columnheader', { name: 'Política' })).toBeTruthy()
  expect(screen.getByRole('row', { name: /Política aprendida.*0,2000.*2/ })).toBeTruthy()

  fireEvent.click(screen.getByRole('button', { name: 'Información de EVE' }))
  expect(screen.getByRole('row', { name: /Sin ataque.*—.*0/ })).toBeTruthy()
  expect(screen.getByText(/Sin bits sifted no se estima información/)).toBeTruthy()
})

test('shows chronological training, policy download and the public observation boundary', async () => {
  const createObjectURL = vi.fn(() => 'blob:qkd-policy')
  Object.defineProperty(URL, 'createObjectURL', { configurable: true, value: createObjectURL })
  Object.defineProperty(URL, 'revokeObjectURL', { configurable: true, value: vi.fn() })
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined)
  // Radix activates a tab on the pointer sequence rather than the bare click
  // event, so these go through user-event to mimic a real pointer.
  const user = userEvent.setup({ delay: null })
  render(<AdaptiveEveStudyResultView value={studyResult()} />)

  await user.click(screen.getByRole('tab', { name: 'Entrenamiento' }))
  expect(screen.getByRole('img', { name: /Evolución del entrenamiento/i })).toBeTruthy()
  expect(screen.getAllByText(/Episodio de entrenamiento/).length).toBeGreaterThan(0)

  await user.click(screen.getByRole('tab', { name: 'Política' }))
  expect(screen.getByText('policy-digest')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: /Descargar política/ }))
  expect(createObjectURL).toHaveBeenCalledTimes(1)

  await user.click(screen.getByRole('tab', { name: 'Método' }))
  expect(screen.getByText(/QBER revelado públicamente/)).toBeTruthy()
  expect(screen.getByText(/no se usa como observación online/)).toBeTruthy()
})

test('supports arrow-key tab navigation', async () => {
  render(<AdaptiveEveStudyResultView value={studyResult()} />)
  const comparison = screen.getByRole('tab', { name: 'Comparativa' })
  comparison.focus()
  fireEvent.keyDown(comparison, { key: 'ArrowRight' })

  // Roving focus moves the caret on a later task, and selection follows focus.
  const training = screen.getByRole('tab', { name: 'Entrenamiento' })
  await waitFor(() => expect(document.activeElement).toBe(training))
  expect(training.getAttribute('aria-selected')).toBe('true')
})

function studyResult(): AdaptiveEveStudyResult {
  const aggregate = (mean: number | null, nValid: number) => ({ n_total: 2, n_valid: nValid, n_missing: 2 - nValid, mean, minimum: mean, maximum: mean })
  const evaluationRow = (policyId: string, episode: number, value: number | null) => ({
    policy_id: policyId,
    episode_index: episode,
    block_seeds: [101 + episode * 2, 102 + episode * 2],
    mean_reward_per_block: policyId === 'adaptive_frozen' ? 0.2 : 0,
    eve_information_fraction: value,
    public_abort_fraction: policyId === 'adaptive_frozen' ? 0 : null,
    undecidable_block_count: policyId === 'adaptive_frozen' ? 0 : 2,
    block_count: 2,
    sifted_total: value === null ? 0 : 8,
    action_counts: {},
  })
  return {
    schema_version: 1,
    kind: 'adaptive_eve_study',
    analysis_scope: 'simulator_diagnostic',
    requested_scenario_digest: 'requested',
    effective_scenario_digest: 'effective',
    progress_plan: { unit: 'bb84_block', total: 16, phases: [] },
    training: {
      phase: 'training',
      base_scenario_digest: 'effective',
      config: { episodes: 2, blocks_per_episode: 2, seed: 90, retain_block_traces: false },
      episode_metrics: [0, 1].map((episode) => ({ episode_index: episode, block_seeds: [90 + episode * 2, 91 + episode * 2], first_global_step: episode * 2, last_global_step: episode * 2 + 1, mean_reward_per_block: 0.1 + episode * 0.1, eve_information_fraction: 0.2 + episode * 0.1, public_abort_fraction: 0, undecidable_block_count: 0, block_count: 2, sifted_total: 8, exploration_count: 1, exploitation_count: 1, action_counts: {} })),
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
      episode_metrics: [evaluationRow('adaptive_frozen', 0, 0.4), evaluationRow('adaptive_frozen', 1, 0.6), evaluationRow('fixed:no_attack', 0, null), evaluationRow('fixed:no_attack', 1, null)],
      policy_summaries: [
        { policy_id: 'adaptive_frozen', episode_count: 2, mean_reward_per_block: aggregate(0.2, 2), eve_information_fraction: aggregate(0.5, 2), public_abort_fraction: aggregate(0, 2), action_counts: {} },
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
      q_table: { 'qber:safe': { no_attack: 0.1 } },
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
