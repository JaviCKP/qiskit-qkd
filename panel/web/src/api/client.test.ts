import { afterEach, expect, test, vi } from 'vitest'

import { defaultScenario } from '@/features/designer/defaultScenario'
import {
  ApiError,
  cancelAdaptiveEveStudy,
  createAdaptiveEveStudy,
  createRun,
  createSweep,
  DOMAIN_METADATA_VERSION,
  estimateAdaptiveEveStudy,
  estimateSweep,
  fetchAdaptiveEveStudyResult,
  fetchAdaptiveEveStudyStatus,
  fetchCatalog,
  fetchRunResult,
  inspectScenario,
  listExperiments,
  type AdaptiveEveStudyRequest,
} from './client'

afterEach(() => {
  vi.unstubAllGlobals()
})

test('forwards AbortSignal through GET and POST requests', async () => {
  const fetchMock = vi.fn(async (url: string) => url === '/api/catalog'
    ? jsonResponse({ sections: [], metrics: [] })
    : jsonResponse({ valid: true, digest: 'digest', scenario, effective_digest: 'digest', effective_scenario: scenario, resolution_time_s: 0, warnings: [], characterizations: {}, cost_estimate: costEstimate() }))
  vi.stubGlobal('fetch', fetchMock)
  const controller = new AbortController()

  await fetchCatalog(controller.signal)
  const scenario = { ...structuredClone(defaultScenario), pulses: 8 }
  await inspectScenario(scenario, controller.signal)

  expect(fetchMock).toHaveBeenNthCalledWith(1, '/api/catalog', {
    signal: controller.signal,
  })
  expect(fetchMock).toHaveBeenNthCalledWith(2, '/api/scenarios/inspect', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ scenario }),
    signal: controller.signal,
  })
})

test('uses generated pagination query and validates lightweight summaries', async () => {
  const fetchMock = vi.fn(async () => jsonResponse({
    experiments: [{ id: 'exp-1', origin: 'user', name: 'Demo', schema_version: 2, digest: 'abc', tags: ['bb84', 'fiber'], created_at: '2026-01-01T00:00:00Z', updated_at: '2026-01-01T00:00:00Z', runs_count: 2, curves_count: 1 }],
    pagination: { offset: 50, limit: 50, total: 51, has_more: false },
  }))
  vi.stubGlobal('fetch', fetchMock)

  const response = await listExperiments(undefined, { limit: 50, offset: 50 })
  expect(response.experiments[0]?.id).toBe('exp-1')
  expect(fetchMock).toHaveBeenCalledWith('/api/experiments?limit=50&offset=50', { signal: undefined })
})

test('rejects malformed or future domain metadata instead of silently using it', async () => {
  const fetchMock = vi.fn().mockResolvedValue(jsonResponse({
    sections: [],
    metrics: [],
    metadata_version: DOMAIN_METADATA_VERSION + 1,
    default_scenario: {},
    field_defaults: {},
    fields: [],
    media: [],
  }))
  vi.stubGlobal('fetch', fetchMock)
  await expect(fetchCatalog()).rejects.toBeInstanceOf(ApiError)

  fetchMock.mockResolvedValue(jsonResponse({
    sections: [],
    metrics: [],
    metadata_version: DOMAIN_METADATA_VERSION,
    default_scenario: {},
    field_defaults: {},
    fields: [{ key: 'channel.distance_km' }],
    media: [],
  }))
  await expect(fetchCatalog()).rejects.toBeInstanceOf(ApiError)
})

test('retries idempotent GET on 5xx but never retries a 4xx', async () => {
  const response500 = { ok: false, status: 503, json: async () => ({ message: 'busy' }) } as Response
  const response200 = jsonResponse({ sections: [], metrics: [] })
  const fetchMock = vi.fn().mockResolvedValueOnce(response500).mockResolvedValueOnce(response200)
  vi.stubGlobal('fetch', fetchMock)
  await fetchCatalog()
  expect(fetchMock).toHaveBeenCalledTimes(2)

  const response400 = { ok: false, status: 400, json: async () => ({ message: 'bad request' }) } as Response
  fetchMock.mockReset().mockResolvedValue(response400)
  await expect(fetchCatalog()).rejects.toBeInstanceOf(ApiError)
  expect(fetchMock).toHaveBeenCalledTimes(1)
})

test('creates runs and sweeps with one non-retried POST each', async () => {
  const fetchMock = vi.fn()
    .mockResolvedValueOnce(jsonResponse({ job_id: 'run-1', status: 'queued', digest: 'digest', cost_estimate: costEstimate() }))
    .mockResolvedValueOnce(jsonResponse({ job_id: 'sweep-1', status: 'queued', cost_estimate: sweepCostEstimate() }))
  vi.stubGlobal('fetch', fetchMock)

  await createRun(defaultScenario, 'run')
  await createSweep({ scenario: defaultScenario, axis: { target: 'channel.distance_km', values: [0, 10] }, repeats: 1 })

  expect(fetchMock).toHaveBeenCalledTimes(2)
  expect(fetchMock.mock.calls.map(([url]) => url)).toEqual(['/api/runs', '/api/sweeps'])
  expect(fetchMock.mock.calls.every(([, init]) => (init as RequestInit).method === 'POST')).toBe(true)
})

test('submits adaptive EVE configuration and explicitly opts into its diagnostics', async () => {
  const fetchMock = vi.fn()
    .mockResolvedValueOnce(jsonResponse({ job_id: 'run-adaptive', status: 'queued', digest: 'digest', cost_estimate: costEstimate() }))
    .mockResolvedValueOnce(jsonResponse({ observed: { mode: 'adaptive_eve' }, diagnostics: { algorithm: 'tabular_q_learning', blocks: [] } }))
  vi.stubGlobal('fetch', fetchMock)
  const adaptive = { blocks: 8, policy_seed: 9, initial_exploration_rate: 0.65 }

  await createRun(defaultScenario, 'EVE aprende', undefined, adaptive)
  await fetchRunResult('run-adaptive', undefined, true)

  expect(fetchMock).toHaveBeenNthCalledWith(1, '/api/runs', expect.objectContaining({
    body: JSON.stringify({ scenario: defaultScenario, label: 'EVE aprende', adaptive_eve: adaptive }),
  }))
  expect(fetchMock).toHaveBeenNthCalledWith(2, '/api/runs/run-adaptive/result?include_diagnostics=true', {
    signal: undefined,
  })
})

test('uses the strict adaptive EVE study endpoints and preserves AbortSignal', async () => {
  const request = adaptiveStudyRequest()
  const controller = new AbortController()
  const fetchMock = vi.fn()
    .mockResolvedValueOnce(jsonResponse(studyEstimate()))
    .mockResolvedValueOnce(jsonResponse(studyCreated()))
    .mockResolvedValueOnce(jsonResponse(studyStatus()))
    .mockResolvedValueOnce(jsonResponse(studyResult()))
    .mockResolvedValueOnce(jsonResponse({ cancelled: true, status: 'cancelled' }))
  vi.stubGlobal('fetch', fetchMock)

  await estimateAdaptiveEveStudy(request, controller.signal)
  await createAdaptiveEveStudy(request, controller.signal)
  await fetchAdaptiveEveStudyStatus('study-1', controller.signal)
  await fetchAdaptiveEveStudyResult('study-1', controller.signal)
  await cancelAdaptiveEveStudy('study-1', controller.signal)

  expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([
    '/api/adaptive-eve/studies/estimate',
    '/api/adaptive-eve/studies',
    '/api/adaptive-eve/studies/study-1',
    '/api/adaptive-eve/studies/study-1/result',
    '/api/adaptive-eve/studies/study-1',
  ])
  expect(fetchMock).toHaveBeenNthCalledWith(1, expect.any(String), expect.objectContaining({
    body: JSON.stringify(request),
    method: 'POST',
    signal: controller.signal,
  }))
  expect(fetchMock).toHaveBeenNthCalledWith(2, expect.any(String), expect.objectContaining({
    body: JSON.stringify(request),
    method: 'POST',
    signal: controller.signal,
  }))
})

test('does not retry a failed study POST and rejects a malformed study result', async () => {
  const unavailable = { ok: false, status: 503, json: async () => ({ message: 'busy' }) } as Response
  const fetchMock = vi.fn().mockResolvedValue(unavailable)
  vi.stubGlobal('fetch', fetchMock)

  await expect(createAdaptiveEveStudy(adaptiveStudyRequest())).rejects.toBeInstanceOf(ApiError)
  expect(fetchMock).toHaveBeenCalledTimes(1)

  fetchMock.mockReset().mockResolvedValue(jsonResponse({ schema_version: 2, kind: 'adaptive_eve_study' }))
  await expect(fetchAdaptiveEveStudyResult('study-1')).rejects.toBeInstanceOf(ApiError)

  const incomplete = structuredClone(studyResult())
  Reflect.deleteProperty(incomplete.training, 'config')
  fetchMock.mockReset().mockResolvedValue(jsonResponse(incomplete))
  await expect(fetchAdaptiveEveStudyResult('study-1')).rejects.toBeInstanceOf(ApiError)

  const mismatchedPolicy = structuredClone(studyResult())
  mismatchedPolicy.policy.policy_digest = 'different-policy'
  fetchMock.mockReset().mockResolvedValue(jsonResponse(mismatchedPolicy))
  await expect(fetchAdaptiveEveStudyResult('study-1')).rejects.toBeInstanceOf(ApiError)

  const inventedZero = structuredClone(studyResult())
  inventedZero.evaluation.policy_summaries[0]!.eve_information_fraction = {
    n_total: 1,
    n_valid: 0,
    n_missing: 1,
    mean: 0,
    minimum: 0,
    maximum: 0,
  }
  fetchMock.mockReset().mockResolvedValue(jsonResponse(inventedZero))
  await expect(fetchAdaptiveEveStudyResult('study-1')).rejects.toBeInstanceOf(ApiError)
})

test('requires byte admission fields in sweep estimates', async () => {
  const fetchMock = vi.fn()
    .mockResolvedValueOnce(jsonResponse(costEstimate()))
    .mockResolvedValueOnce(jsonResponse(sweepCostEstimate()))
  vi.stubGlobal('fetch', fetchMock)
  const request = { scenario: defaultScenario, axis: { target: 'channel.distance_km', values: [0, 10] }, repeats: 1 }

  await expect(estimateSweep(request)).rejects.toBeInstanceOf(ApiError)
  await expect(estimateSweep(request)).resolves.toMatchObject({
    estimated_payload_bytes: 1024,
    estimated_artifact_bytes: 2048,
    estimated_total_bytes: 3072,
  })
})

function jsonResponse(body: unknown): Response {
  return {
    ok: true,
    status: 200,
    json: async () => body,
  } as Response
}

function costEstimate() {
  return { estimate_kind: 'upper_bound', evaluations: 1, pulses_per_evaluation: 1, total_pulse_events: 1, estimated_max_circuits: 1, shots_per_circuit: 1, estimated_max_shots: 1, estimated_stored_events: 0, backend: 'statevector', full_event_log: false, warnings: [] }
}

function sweepCostEstimate() {
  return { ...costEstimate(), estimated_payload_bytes: 1024, estimated_artifact_bytes: 2048, estimated_total_bytes: 3072 }
}

function adaptiveStudyRequest(): AdaptiveEveStudyRequest {
  return {
    scenario: defaultScenario,
    label: 'Estudio corto',
    experiment_seed: 41,
    training: {
      episodes: 2,
      blocks_per_episode: 2,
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
      episodes: 2,
      blocks_per_episode: 2,
      baselines: {
        fixed_actions: ['no_attack'],
        include_random_uniform: true,
        include_public_heuristic: true,
      },
    },
  }
}

function progressPlan() {
  return {
    unit: 'bb84_block' as const,
    total: 16,
    phases: [
      { id: 'training' as const, start: 0, total: 4 },
      { id: 'evaluation' as const, start: 4, total: 12, policy_ids: ['adaptive_frozen', 'fixed:no_attack', 'random_uniform'] },
    ],
  }
}

function studyEstimate() {
  return {
    ...costEstimate(),
    evaluations: 16,
    total_pulse_events: 16,
    training_evaluations: 4,
    evaluation_evaluations: 12,
    policy_count: 3,
    policy_ids: ['adaptive_frozen', 'fixed:no_attack', 'random_uniform'],
    estimated_result_rows: 8,
    estimated_artifact_bytes: 4096,
    progress_plan: progressPlan(),
  }
}

function studyCreated() {
  return {
    job_id: 'study-1',
    status: 'queued' as const,
    digest: 'study-digest',
    policy_ids: ['adaptive_frozen', 'fixed:no_attack', 'random_uniform'],
    progress_plan: progressPlan(),
    cost_estimate: studyEstimate(),
  }
}

function studyStatus() {
  return {
    job_id: 'study-1',
    kind: 'adaptive_eve_study',
    status: 'done' as const,
    progress: { done: 16, total: 16 },
    elapsed_s: 0.2,
    timestamps: { created_at: '2026-08-29T00:00:00Z', updated_at: '2026-08-29T00:00:01Z' },
  }
}

function studyResult() {
  const metric = { n_total: 1, n_valid: 1, n_missing: 0, mean: 0.2, minimum: 0.2, maximum: 0.2 }
  return {
    schema_version: 1 as const,
    kind: 'adaptive_eve_study' as const,
    analysis_scope: 'simulator_diagnostic' as const,
    requested_scenario_digest: 'requested',
    effective_scenario_digest: 'effective',
    progress_plan: progressPlan(),
    training: {
      phase: 'training' as const,
      base_scenario_digest: 'effective',
      config: { episodes: 1, blocks_per_episode: 1, seed: 10, retain_block_traces: false as const },
      episode_metrics: [],
      total_steps: 1,
      policy_digest: 'policy-digest',
    },
    evaluation: {
      phase: 'evaluation' as const,
      config: { episodes: 1, blocks_per_episode: 1, seed: 11, retain_block_traces: false as const, fixed_action_names: ['no_attack'], include_random_uniform: true, include_public_heuristic: true },
      learning_applied: false as const,
      common_environment_seeds: true as const,
      policy_digest_before: 'policy-digest',
      policy_digest_after: 'policy-digest',
      policy_ids: ['adaptive_frozen'],
      episode_metrics: [],
      policy_summaries: [{ policy_id: 'adaptive_frozen', episode_count: 1, mean_reward_per_block: metric, eve_information_fraction: metric, public_abort_fraction: metric, action_counts: {} }],
    },
    policy: {
      schema_version: 1 as const,
      artifact_type: 'adaptive_eve_policy' as const,
      algorithm: 'tabular_q_learning' as const,
      state_encoder: { schema_version: 1 as const, name: 'public_qber_gain_source_v1' as const, safe_qber_ratio: 0.6, critical_qber_ratio: 0.9, gain_drop_tolerance: 0.1 },
      environment: { schema_version: 1 as const, semantic_scenario_digest: 'semantic', protocol_name: 'bb84' as const, source_mode: 'single_photon' as const, attack_position: 'before_channel' },
      actions: [{ name: 'no_attack', kind: 'none' as const, intercept_probability: 0, pns_split_probability: 1, pns_block_single_photon_probability: 0 }],
      action_catalog_digest: 'actions',
      q_table: { 'qber:unknown|gain:unknown|source:single_photon': { no_attack: 0 } },
      fallback_action: 'no_attack',
      learner_config: { blocks: 1, learning_rate: 0.35, discount_factor: 0.8, initial_exploration_rate: 0.65, minimum_exploration_rate: 0.05, exploration_decay: 0.92, safe_qber_ratio: 0.6, critical_qber_ratio: 0.9, gain_drop_tolerance: 0.1, information_reward_weight: 1, qber_risk_penalty_weight: 0.35, abort_penalty_weight: 1, gain_drop_penalty_weight: 0.2, policy_seed: 9 },
      policy_seed: 9,
      completed_steps: 1,
      training_episodes: 1,
      library_version: '0.1',
      parent_policy_digest: null,
      policy_digest: 'policy-digest',
    },
    provenance: { seed_derivation: 'sha256_labeled_v1' as const, training_seed: 10, evaluation_seed: 11, common_environment_seeds: true as const, training_reward_scope: 'simulator_diagnostic' as const, evaluation_learning_applied: false as const, warm_start_policy_digest: null },
  }
}
