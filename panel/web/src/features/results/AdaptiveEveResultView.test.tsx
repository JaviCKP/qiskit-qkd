import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, expect, test } from 'vitest'

import type { JsonObject } from '@/api/client'

import { AdaptiveEveResultView } from './AdaptiveEveResultView'

afterEach(cleanup)

test('renders every adaptive EVE round with its decision and learning evidence', () => {
  render(<AdaptiveEveResultView value={adaptiveTrace()} />)

  expect(screen.getByRole('heading', { name: 'EVE adaptativa' })).toBeTruthy()
  expect(screen.getByText('2 rondas')).toBeTruthy()
  expect(screen.getByText('1 aborto público')).toBeTruthy()
  expect(screen.getByRole('heading', { name: 'Ronda 1' })).toBeTruthy()
  expect(screen.getByRole('heading', { name: 'Ronda 2' })).toBeTruthy()
  expect(screen.getByText('Intercepción equilibrada')).toBeTruthy()
  expect(screen.getAllByText('PNS completo').length).toBeGreaterThan(0)
  expect(screen.getByText('Exploración')).toBeTruthy()
  expect(screen.getByText('Explotación')).toBeTruthy()
  expect(screen.getByText('0.0400')).toBeTruthy()
  expect(screen.getByText('ABORTADA')).toBeTruthy()
  expect(screen.getByText(/Probó una alternativa para descubrir/)).toBeTruthy()
  expect(screen.getByText(/Eligió la estrategia con mejor valor aprendido/)).toBeTruthy()
  expect(screen.getAllByText('qber:safe · ganancia:stable').length).toBeGreaterThan(0)
})

test('renders a safe empty state for a missing or malformed trace', () => {
  render(<AdaptiveEveResultView value={{ algorithm: 'tabular_q_learning' }} />)

  expect(screen.getByText('Todavía no hay rondas adaptativas que mostrar.')).toBeTruthy()
})

function adaptiveTrace(): JsonObject {
  return {
    algorithm: 'tabular_q_learning',
    summary: { block_count: 2, abort_count: 1, total_reward: -0.3 },
    learned_policy: { 'qber:safe|gain:stable|source:weak_coherent': 'pns_full' },
    blocks: [
      adaptiveBlock(0, 'intercept_balanced', 'explore', 0.04, false, 0.2, 0.1),
      adaptiveBlock(1, 'pns_full', 'exploit', 0.14, true, -0.5, -0.2),
    ],
  }
}

function adaptiveBlock(
  index: number,
  action: string,
  mode: string,
  qber: number,
  aborted: boolean,
  reward: number,
  qAfter: number,
): JsonObject {
  return {
    block_index: index,
    seed: 90 + index,
    state_before: 'qber:safe|gain:stable|source:weak_coherent',
    state_after: aborted
      ? 'qber:aborted|gain:down|source:weak_coherent'
      : 'qber:safe|gain:stable|source:weak_coherent',
    decision: {
      action: { name: action, kind: action.startsWith('pns') ? 'photon_number_splitting' : 'intercept_resend' },
      mode,
      epsilon: mode === 'explore' ? 0.8 : 0.2,
      q_value: index === 0 ? 0 : 0.15,
      reason: 'raw diagnostic reason',
    },
    observation: {
      public_qber: qber,
      qber_method: 'revealed_sample',
      qber_sample_size: 10,
      threshold: 0.11,
      threshold_exceeded: aborted,
      aborted,
      qber_band: aborted ? 'aborted' : 'safe',
      gain: 0.2,
      gain_trend: aborted ? 'down' : 'stable',
    },
    reward: {
      information_reward: 0.25,
      qber_risk_penalty: aborted ? 0.35 : 0,
      abort_penalty: aborted ? 1 : 0,
      gain_drop_penalty: 0,
      total: reward,
      reason: 'raw reward reason',
    },
    q_value_before: index === 0 ? 0 : 0.15,
    q_value_after: qAfter,
  }
}
