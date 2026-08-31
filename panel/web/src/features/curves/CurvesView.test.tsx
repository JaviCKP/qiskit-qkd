import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'

import {
  estimateSweep,
  fetchSweepResult,
  type CatalogField,
  type CatalogMetric,
  type JsonObject,
} from '@/api/client'
import { defaultScenario } from '@/features/designer/defaultScenario'
import { useDesignerStore } from '@/features/designer/scenarioStore'

import { AccessibleCurveTable, CurvesView } from './CurvesView'

vi.mock('@/api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/client')>()
  return {
    ...actual,
    estimateSweep: vi.fn(),
    fetchSweepResult: vi.fn(),
  }
})

beforeEach(() => {
  localStorage.clear()
  useDesignerStore.setState(useDesignerStore.getInitialState(), true)
  vi.mocked(estimateSweep).mockResolvedValue(costEstimate())
})

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
})

test('limits a 4096-row accessible table to 256 rows per page', () => {
  const rows = Array.from({ length: 4_096 }, (_, index) => ({ axis: index, metric: index / 10 })) as JsonObject[]
  render(<AccessibleCurveTable axisKey="axis" metricKey="metric" rows={rows} seriesKey="" />)

  fireEvent.click(screen.getByText(/4096 filas/))
  expect(screen.getAllByRole('row')).toHaveLength(257)
  expect(screen.getByText('Mostrando 1-256 de 4096')).toBeTruthy()

  fireEvent.click(screen.getByRole('button', { name: 'Siguiente' }))
  expect(screen.getByText('Mostrando 257-512 de 4096')).toBeTruthy()
  expect(screen.getAllByRole('row')).toHaveLength(257)
})

test('hydrates a compact persisted curve from its durable backend job reference', async () => {
  useDesignerStore.setState({
    curves: [{
      jobId: 's_persisted',
      baseDigest: 'digest-persisted',
      baseLabel: 'Curva persistida',
      scenario: structuredClone(defaultScenario),
      axis: { target: 'channel.distance_km', values: [0, 10] },
      series: null,
      metric: 'qber',
      repeats: 1,
      createdAt: '2026-08-29T10:00:00Z',
      result: {},
      costEstimate: costEstimate(),
    }],
  })
  const result = { rows: [{ 'channel.distance_km': 0, qber: 0.01 }], summary: [] }
  vi.mocked(fetchSweepResult).mockResolvedValue(result)
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })

  render(
    <QueryClientProvider client={queryClient}>
      <CurvesView
        metrics={metrics}
        onBackToExperiment={vi.fn()}
        scenario={structuredClone(defaultScenario)}
        sweepableFields={sweepableFields}
      />
    </QueryClientProvider>,
  )

  await waitFor(() => expect(fetchSweepResult).toHaveBeenCalledWith('s_persisted', expect.any(AbortSignal)))
  await waitFor(() => expect(useDesignerStore.getState().curves[0]?.result).toEqual(result))
})

test('blocks a series sweep until at least one series value is entered', async () => {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })
  render(
    <QueryClientProvider client={queryClient}>
      <CurvesView
        metrics={metrics}
        onBackToExperiment={vi.fn()}
        scenario={structuredClone(defaultScenario)}
        sweepableFields={sweepableFields}
      />
    </QueryClientProvider>,
  )
  fireEvent.click(screen.getByText('Añadir serie comparativa'))
  await waitFor(() => expect((screen.getByRole('button', { name: /Ejecutar análisis/ }) as HTMLButtonElement).disabled).toBe(false))

  fireEvent.change(screen.getByLabelText('Segundo parámetro'), { target: { value: 'scenario.pulses' } })

  expect(screen.getByText('Introduce al menos un valor para la serie.')).toBeTruthy()
  expect((screen.getByRole('button', { name: /Ejecutar análisis/ }) as HTMLButtonElement).disabled).toBe(true)
})

test('analyzes the configured dynamic experiment without applying a hidden scenario patch', async () => {
  const dynamicScenario = structuredClone(defaultScenario)
  dynamicScenario.dynamic.parameter_schedules = [{
    target: 'channel.fixed_loss_db',
    profile: {
      kind: 'linear',
      start_s: 2,
      end_s: 12,
      start_value: 0,
      end_value: 8,
    },
  }]
  const fields = [
    ...sweepableFields,
    { key: 'channel.fixed_loss_db', label_es: 'Pérdida fija', unit: 'dB', min: 0, max: null, scale: 'linear', sweepable: true },
  ] as CatalogField[]
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })

  render(
    <QueryClientProvider client={queryClient}>
      <CurvesView
        initialMode="temporal"
        metrics={metrics}
        onBackToExperiment={vi.fn()}
        scenario={dynamicScenario}
        sweepableFields={fields}
      />
    </QueryClientProvider>,
  )

  expect(screen.getByRole('button', { name: /Evolución/ }).getAttribute('aria-pressed')).toBe('true')
  expect((screen.getByLabelText('Inicio [s]') as HTMLInputElement).value).toBe('2')
  expect((screen.getByLabelText('Fin [s]') as HTMLInputElement).value).toBe('12')
  expect(screen.getByRole('option', { name: 'Perfil efectivo · Pérdida fija [dB]' })).toBeTruthy()

  await waitFor(() => expect(estimateSweep).toHaveBeenCalled())
  const request = vi.mocked(estimateSweep).mock.calls.at(-1)?.[0]
  expect(request?.axis.target).toBe('time_s')
  expect(request?.scenario).toEqual(dynamicScenario)
})

const metrics = [{ key: 'qber', label_es: 'QBER observado', unit: null }] as CatalogMetric[]
const sweepableFields = [
  { key: 'channel.distance_km', label_es: 'Distancia', unit: 'km', min: 0, max: null, scale: 'linear', sweepable: true },
  { key: 'scenario.pulses', label_es: 'Pulsos', unit: null, min: 1, max: null, scale: 'log', sweepable: true },
] as CatalogField[]

function costEstimate() {
  return {
    estimate_kind: 'upper_bound' as const,
    evaluations: 1,
    pulses_per_evaluation: 64,
    total_pulse_events: 64,
    estimated_max_circuits: 64,
    shots_per_circuit: 1,
    estimated_max_shots: 64,
    estimated_stored_events: 0,
    backend: 'statevector' as const,
    full_event_log: false,
    warnings: [],
    estimated_payload_bytes: 0,
    estimated_artifact_bytes: 0,
    estimated_total_bytes: 0,
    limits: {},
  }
}
