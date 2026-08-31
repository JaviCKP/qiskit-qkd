import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'

import {
  cancelRun,
  createAdaptiveEveStudy,
  createRun,
  estimateAdaptiveEveStudy,
  estimateRun,
  fetchAdaptiveEveStudyResult,
  fetchAdaptiveEveStudyStatus,
  fetchRunResult,
  fetchRunStatus,
  type AdaptiveEveStudyResult,
  type JobStatus,
} from '@/api/client'
import { defaultScenario } from '@/features/designer/defaultScenario'
import { useDesignerStore } from '@/features/designer/scenarioStore'

import { ExecutionView } from './ExecutionView'
import { quickAdaptiveEveStudyConfig } from './adaptiveEveStudyConfigModel'

vi.mock('@/api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/client')>()
  return {
    ...actual,
    cancelAdaptiveEveStudy: vi.fn(),
    cancelRun: vi.fn(),
    createAdaptiveEveStudy: vi.fn(),
    createRun: vi.fn(),
    estimateAdaptiveEveStudy: vi.fn(),
    estimateRun: vi.fn(),
    fetchAdaptiveEveStudyResult: vi.fn(),
    fetchAdaptiveEveStudyStatus: vi.fn(),
    fetchRunResult: vi.fn(),
    fetchRunStatus: vi.fn(),
  }
})

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
})

beforeEach(() => {
  localStorage.clear()
  useDesignerStore.setState(useDesignerStore.getInitialState(), true)
})

test('aborts an in-flight status request when the view unmounts', async () => {
  vi.mocked(estimateRun).mockResolvedValue(createdRun().cost_estimate)
  vi.mocked(createRun).mockResolvedValue(createdRun())
  let observedSignal: AbortSignal | undefined
  vi.mocked(fetchRunStatus).mockImplementation(
    async (_jobId, signal) =>
      new Promise<JobStatus>((_resolve, reject) => {
        observedSignal = signal
        signal?.addEventListener('abort', () => reject(signal.reason), { once: true })
      }),
  )
  const view = renderExecution()

  fireEvent.click(screen.getByRole('button', { name: 'Ejecutar experimento' }))
  await waitFor(() => expect(fetchRunStatus).toHaveBeenCalledTimes(1))

  view.unmount()

  expect(observedSignal?.aborted).toBe(true)
})

test('continues monitoring after cancellation_requested and unlocks execution when cancelled', async () => {
  vi.mocked(estimateRun).mockResolvedValue(createdRun().cost_estimate)
  vi.mocked(createRun).mockResolvedValue(createdRun())
  vi.mocked(fetchRunStatus)
    .mockResolvedValueOnce(status('running'))
    .mockResolvedValueOnce(status('cancelled'))
  vi.mocked(cancelRun).mockResolvedValue({
    cancelled: false,
    cancellation_requested: true,
    status: 'cancellation_requested',
  })
  renderExecution()

  fireEvent.click(screen.getByRole('button', { name: 'Ejecutar experimento' }))
  await screen.findByText(/En ejecución/)
  fireEvent.click(screen.getByRole('button', { name: 'Cancelar' }))

  await screen.findByText(/Cancelación solicitada/)
  expect(cancelRun).toHaveBeenCalledWith('r_test')
  await waitFor(() => expect(fetchRunStatus).toHaveBeenCalledTimes(2))
  await waitFor(() => expect((screen.getByRole('button', { name: 'Ejecutar experimento' }) as HTMLButtonElement).disabled).toBe(false))
})

test('resumes monitoring when the cancellation request itself fails', async () => {
  vi.mocked(estimateRun).mockResolvedValue(createdRun().cost_estimate)
  vi.mocked(createRun).mockResolvedValue(createdRun())
  vi.mocked(fetchRunStatus)
    .mockResolvedValueOnce(status('running'))
    .mockResolvedValueOnce(status('cancelled'))
  vi.mocked(cancelRun).mockRejectedValue(new Error('No se pudo cancelar el run'))
  renderExecution()

  fireEvent.click(screen.getByRole('button', { name: 'Ejecutar experimento' }))
  await waitFor(() => expect(useDesignerStore.getState().activeRun?.status?.status).toBe('running'))
  const cancel = screen.getByRole('button', { name: 'Cancelar' }) as HTMLButtonElement
  await waitFor(() => expect(cancel.disabled).toBe(false))
  fireEvent.click(cancel)

  expect(await screen.findByText('No se pudo cancelar el run')).toBeTruthy()
  await waitFor(() => expect(fetchRunStatus).toHaveBeenCalledTimes(2))
  await waitFor(() => expect((screen.getByRole('button', { name: 'Ejecutar experimento' }) as HTMLButtonElement).disabled).toBe(false))
})

test('explains a validation block when the user asks to execute', async () => {
  renderExecution({ validationBlocked: true })

  expect(screen.queryByRole('alert')).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Ejecutar experimento' }))

  expect((await screen.findByRole('alert')).textContent).toMatch(/No se puede ejecutar/)
  expect(createRun).not.toHaveBeenCalled()
})

test('hydrates a compact persisted run from its durable backend job reference', async () => {
  const created = createdRun()
  useDesignerStore.setState({
    runs: [{
      jobId: created.job_id,
      label: 'Persistido',
      digest: created.digest,
      scenario: structuredClone(defaultScenario),
      seed: defaultScenario.seed,
      startedAt: '2026-08-12T10:00:00Z',
      completedAt: '2026-08-12T10:00:01Z',
      status: status('done'),
      result: {},
      costEstimate: created.cost_estimate,
    }],
  })
  vi.mocked(fetchRunResult).mockResolvedValue({ metrics: { qber: 0.01 } })

  renderExecution()

  await waitFor(() => expect(fetchRunResult).toHaveBeenCalledWith('r_test', expect.any(AbortSignal)))
  await waitFor(() => expect(useDesignerStore.getState().runs[0]?.result).toEqual({ metrics: { qber: 0.01 } }))
})

test('coalesces repeated global execution requests into one backend job', async () => {
  vi.mocked(createRun).mockResolvedValue(createdRun())
  vi.mocked(fetchRunStatus).mockImplementation(
    async () => new Promise<JobStatus>(() => undefined),
  )
  renderExecution()

  window.dispatchEvent(new Event('qkd:request-run'))
  window.dispatchEvent(new Event('qkd:request-run'))

  await waitFor(() => expect(createRun).toHaveBeenCalledTimes(1))
})

test('runs adaptive EVE with explicit diagnostics and stores its execution mode', async () => {
  const scenario = structuredClone(defaultScenario)
  scenario.post_processing.qber_sample_fraction = 0.25
  vi.mocked(createRun).mockResolvedValue(createdRun())
  vi.mocked(fetchRunStatus).mockResolvedValue({
    ...status('done'),
    progress: { done: 3, total: 3 },
    result_summary: {
      mode: 'adaptive_eve',
      algorithm: 'tabular_q_learning',
      block_count: 3,
      public_abort_count: 0,
    },
  })
  vi.mocked(fetchRunResult).mockResolvedValue({
    observed: { mode: 'adaptive_eve', public_blocks: [] },
    diagnostics: { algorithm: 'tabular_q_learning', blocks: [] },
  })
  renderExecution({ scenario })

  fireEvent.click(screen.getByRole('radio', { name: /EVE adaptativa/ }))
  fireEvent.change(screen.getByLabelText('Rondas de aprendizaje'), { target: { value: '3' } })
  fireEvent.change(screen.getByLabelText('Exploración inicial'), { target: { value: '0.8' } })
  fireEvent.click(screen.getByRole('button', { name: 'Ejecutar experimento' }))

  await waitFor(() => expect(createRun).toHaveBeenCalledWith(
    expect.objectContaining({ post_processing: expect.objectContaining({ qber_sample_fraction: 0.25 }) }),
    'Ejecución principal',
    expect.any(AbortSignal),
    { blocks: 3, policy_seed: scenario.seed, initial_exploration_rate: 0.8 },
  ))
  await waitFor(() => expect(fetchRunResult).toHaveBeenCalledWith('r_test', expect.any(AbortSignal), true))
  await waitFor(() => expect(useDesignerStore.getState().runs.at(-1)).toMatchObject({
    executionMode: 'adaptive_eve',
    adaptiveEve: { blocks: 3, policy_seed: scenario.seed, initial_exploration_rate: 0.8 },
  }))
  expect(await screen.findByText('Todavía no hay rondas adaptativas que mostrar.')).toBeTruthy()
})

test('runs a comparative study through its dedicated lifecycle and persists the frozen policy', async () => {
  const scenario = structuredClone(defaultScenario)
  scenario.post_processing.qber_sample_fraction = 0.25
  vi.mocked(estimateAdaptiveEveStudy).mockResolvedValue(studyEstimate())
  vi.mocked(createAdaptiveEveStudy).mockResolvedValue(studyCreated())
  vi.mocked(fetchAdaptiveEveStudyStatus).mockResolvedValue({
    ...status('done'),
    job_id: 'study-test',
    progress: { done: 16, total: 16 },
  })
  vi.mocked(fetchAdaptiveEveStudyResult).mockResolvedValue(studyResult())
  renderExecution({ scenario })

  fireEvent.click(screen.getByRole('radio', { name: /EVE adaptativa/ }))
  fireEvent.click(screen.getByRole('radio', { name: /Estudio comparativo/ }))
  const training = screen.getByRole('group', { name: 'Entrenamiento' })
  const evaluation = screen.getByRole('group', { name: 'Evaluación congelada' })
  fireEvent.change(screen.getByLabelText('Semilla del estudio'), { target: { value: '42' } })
  fireEvent.change(within(training).getByLabelText('Episodios'), { target: { value: '2' } })
  fireEvent.change(within(training).getByLabelText('Bloques / episodio'), { target: { value: '2' } })
  fireEvent.change(within(evaluation).getByLabelText('Episodios'), { target: { value: '2' } })
  fireEvent.change(within(evaluation).getByLabelText('Bloques / episodio'), { target: { value: '2' } })

  await waitFor(() => expect(estimateAdaptiveEveStudy).toHaveBeenCalled())
  await waitFor(() => expect((screen.getByRole('button', { name: 'Ejecutar experimento' }) as HTMLButtonElement).disabled).toBe(false))
  fireEvent.click(screen.getByRole('button', { name: 'Ejecutar experimento' }))

  await waitFor(() => expect(createAdaptiveEveStudy).toHaveBeenCalledWith(
    expect.objectContaining({
      experiment_seed: 42,
      training: expect.objectContaining({ episodes: 2, blocks_per_episode: 2 }),
      evaluation: expect.objectContaining({ episodes: 2, blocks_per_episode: 2 }),
    }),
    expect.any(AbortSignal),
  ))
  await waitFor(() => expect(fetchAdaptiveEveStudyResult).toHaveBeenCalledWith('study-test', expect.any(AbortSignal)))
  await waitFor(() => expect(useDesignerStore.getState().runs.at(-1)).toMatchObject({
    executionMode: 'adaptive_eve_study',
    seed: 42,
    adaptiveEveStudy: { experiment_seed: 42 },
    studyProgressPlan: { unit: 'bb84_block', total: 16 },
    result: { kind: 'adaptive_eve_study', policy: { policy_digest: 'policy-digest' } },
  }))
  expect(await screen.findByRole('heading', { name: 'Estudio comparativo de EVE' })).toBeTruthy()
  expect(screen.getByText(/seed 42/)).toBeTruthy()
})

test('restores the active study mode and controls after a reload', async () => {
  const scenario = structuredClone(defaultScenario)
  scenario.post_processing.qber_sample_fraction = 0.25
  const persistedStudy = quickAdaptiveEveStudyConfig(42)
  useDesignerStore.setState({
    activeRun: {
      jobId: 'study-test',
      label: 'Estudio activo',
      digest: 'study-digest',
      scenario,
      startedAt: '2026-08-12T10:00:00Z',
      costEstimate: studyEstimate(),
      status: { ...status('running'), job_id: 'study-test' },
      executionMode: 'adaptive_eve_study',
      adaptiveEve: null,
      adaptiveEveStudy: {
        ...persistedStudy,
        training: { ...persistedStudy.training, episodes: 3, blocks_per_episode: 2 },
        evaluation: {
          ...persistedStudy.evaluation,
          episodes: 4,
          blocks_per_episode: 2,
          baselines: { fixed_actions: ['no_attack'], include_random_uniform: false, include_public_heuristic: false },
        },
      },
      studyProgressPlan: studyProgressPlan(),
    },
  })
  vi.mocked(estimateAdaptiveEveStudy).mockResolvedValue(studyEstimate())
  vi.mocked(fetchAdaptiveEveStudyStatus).mockImplementation(
    async () => new Promise<JobStatus>(() => undefined),
  )

  renderExecution({ scenario })

  expect((screen.getByRole('radio', { name: /EVE adaptativa/ }) as HTMLElement).getAttribute('aria-checked')).toBe('true')
  expect((screen.getByRole('radio', { name: /Estudio comparativo/ }) as HTMLElement).getAttribute('aria-checked')).toBe('true')
  expect((screen.getByLabelText('Semilla del estudio') as HTMLInputElement).value).toBe('42')
})

test('hydrates a compact comparative study from the dedicated result endpoint', async () => {
  useDesignerStore.setState({
    runs: [{
      jobId: 'study-test',
      label: 'Estudio persistido',
      digest: 'study-digest',
      scenario: structuredClone(defaultScenario),
      seed: defaultScenario.seed,
      startedAt: '2026-08-12T10:00:00Z',
      completedAt: '2026-08-12T10:00:01Z',
      status: { ...status('done'), job_id: 'study-test' },
      result: {},
      costEstimate: studyEstimate(),
      executionMode: 'adaptive_eve_study',
      adaptiveEveStudy: { experiment_seed: 42 },
      studyProgressPlan: studyProgressPlan(),
    }],
  })
  vi.mocked(fetchAdaptiveEveStudyResult).mockResolvedValue(studyResult())

  renderExecution()

  await waitFor(() => expect(fetchAdaptiveEveStudyResult).toHaveBeenCalledWith('study-test', expect.any(AbortSignal)))
  expect(fetchRunResult).not.toHaveBeenCalled()
  await waitFor(() => expect(useDesignerStore.getState().runs[0]?.result).toMatchObject({ kind: 'adaptive_eve_study' }))
})

function renderExecution({
  validationBlocked = false,
  scenario = { ...structuredClone(defaultScenario), pulses: 8 },
}: {
  validationBlocked?: boolean
  scenario?: typeof defaultScenario
} = {}) {
  const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <ExecutionView scenario={scenario} validationBlocked={validationBlocked} />
    </QueryClientProvider>,
  )
}

function createdRun() {
  return {
    job_id: 'r_test',
    status: 'queued' as const,
    digest: 'digest-test',
    cost_estimate: {
      estimate_kind: 'upper_bound' as const,
      evaluations: 1,
      pulses_per_evaluation: 8,
      total_pulse_events: 8,
      estimated_max_circuits: 8,
      shots_per_circuit: 1,
      estimated_max_shots: 8,
      estimated_stored_events: 0,
      backend: 'statevector' as const,
      full_event_log: false,
      warnings: [],
    },
  }
}

function status(value: JobStatus['status']): JobStatus {
  return {
    job_id: 'r_test',
    status: value,
    progress: { done: 1, total: 8 },
    elapsed_s: 0.1,
  }
}

function studyProgressPlan() {
  return {
    unit: 'bb84_block' as const,
    total: 16,
    phases: [
      { id: 'training' as const, start: 0, total: 4 },
      { id: 'evaluation' as const, start: 4, total: 12, policy_ids: ['adaptive_frozen', 'fixed:no_attack', 'public_heuristic'] },
    ],
  }
}

function studyEstimate() {
  return {
    ...createdRun().cost_estimate,
    evaluations: 16,
    total_pulse_events: 128,
    training_evaluations: 4,
    evaluation_evaluations: 12,
    policy_count: 3,
    policy_ids: ['adaptive_frozen', 'fixed:no_attack', 'public_heuristic'],
    estimated_result_rows: 8,
    estimated_artifact_bytes: 4096,
    progress_plan: studyProgressPlan(),
  }
}

function studyCreated() {
  return {
    job_id: 'study-test',
    status: 'queued' as const,
    digest: 'study-digest',
    policy_ids: ['adaptive_frozen', 'fixed:no_attack', 'public_heuristic'],
    progress_plan: studyProgressPlan(),
    cost_estimate: studyEstimate(),
  }
}

function studyResult() {
  const aggregate = { n_total: 1, n_valid: 1, n_missing: 0, mean: 0.2, minimum: 0.2, maximum: 0.2 }
  return {
    schema_version: 1 as const,
    kind: 'adaptive_eve_study' as const,
    analysis_scope: 'simulator_diagnostic' as const,
    requested_scenario_digest: 'requested',
    effective_scenario_digest: 'effective',
    progress_plan: studyProgressPlan(),
    training: { phase: 'training' as const, base_scenario_digest: 'effective', config: { episodes: 1, blocks_per_episode: 1, seed: 10, retain_block_traces: false as const }, episode_metrics: [], total_steps: 1, policy_digest: 'policy-digest' },
    evaluation: {
      phase: 'evaluation' as const,
      config: { episodes: 1, blocks_per_episode: 1, seed: 11, retain_block_traces: false as const, fixed_action_names: ['no_attack'], include_random_uniform: false, include_public_heuristic: true },
      learning_applied: false as const,
      common_environment_seeds: true as const,
      policy_digest_before: 'policy-digest',
      policy_digest_after: 'policy-digest',
      policy_ids: ['adaptive_frozen'],
      episode_metrics: [],
      policy_summaries: [{ policy_id: 'adaptive_frozen', episode_count: 1, mean_reward_per_block: aggregate, eve_information_fraction: aggregate, public_abort_fraction: aggregate, action_counts: {} }],
    },
    policy: {
      schema_version: 1 as const,
      artifact_type: 'adaptive_eve_policy' as const,
      algorithm: 'tabular_q_learning' as const,
      state_encoder: { schema_version: 1 as const, name: 'public_qber_gain_source_v1' as const, safe_qber_ratio: 0.6, critical_qber_ratio: 0.9, gain_drop_tolerance: 0.1 },
      environment: { schema_version: 1 as const, semantic_scenario_digest: 'semantic', protocol_name: 'bb84' as const, source_mode: 'single_photon' as const, attack_position: 'before_channel' },
      actions: [], action_catalog_digest: 'actions', q_table: {}, fallback_action: 'no_attack',
      learner_config: {} as AdaptiveEveStudyResult['policy']['learner_config'],
      policy_seed: 9, completed_steps: 1, training_episodes: 1, library_version: '0.1', parent_policy_digest: null, policy_digest: 'policy-digest',
    },
    provenance: { seed_derivation: 'sha256_labeled_v1' as const, training_seed: 10, evaluation_seed: 11, common_environment_seeds: true as const, training_reward_scope: 'simulator_diagnostic' as const, evaluation_learning_applied: false as const, warm_start_policy_digest: null },
  }
}
