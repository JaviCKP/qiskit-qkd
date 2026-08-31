import type { AdaptiveEveStudyResult } from '@/api/client'

export type StudyMetricKey =
  | 'mean_reward_per_block'
  | 'eve_information_fraction'
  | 'public_abort_fraction'

export type ComparisonPoint = {
  episode: number
  firstBlockSeed: number | null
  value: number
}

export type ComparisonPolicy = {
  id: string
  label: string
  points: ComparisonPoint[]
  mean: number | null
  nValid: number
  nTotal: number
  undecidableBlocks: number
}

export type ComparisonMetricModel = {
  metric: ReturnType<typeof studyMetricDefinition>
  policies: ComparisonPolicy[]
}

export function comparisonMetricModel(
  result: AdaptiveEveStudyResult,
  metricKey: StudyMetricKey,
): ComparisonMetricModel {
  const summaries = new Map(
    result.evaluation.policy_summaries.map((summary) => [summary.policy_id, summary]),
  )
  return {
    metric: studyMetricDefinition(metricKey),
    policies: result.evaluation.policy_ids.map((policyId) => {
      const rows = result.evaluation.episode_metrics.filter((row) => row.policy_id === policyId)
      const points = rows.flatMap((row): ComparisonPoint[] => {
        const value = finiteNumber(row[metricKey])
        return value === null ? [] : [{
          episode: row.episode_index,
          firstBlockSeed: row.block_seeds[0] ?? null,
          value,
        }]
      })
      const aggregate = summaries.get(policyId)?.[metricKey]
      return {
        id: policyId,
        label: policyLabel(policyId),
        points,
        mean: finiteNumber(aggregate?.mean),
        nValid: aggregate?.n_valid ?? points.length,
        nTotal: aggregate?.n_total ?? rows.length,
        undecidableBlocks: rows.reduce((total, row) => total + row.undecidable_block_count, 0),
      }
    }),
  }
}

export function trainingMetricTrace(
  result: AdaptiveEveStudyResult,
  metricKey: StudyMetricKey,
): { x: number[]; y: Array<number | null> } {
  const rows = [...result.training.episode_metrics].sort(
    (left, right) => left.episode_index - right.episode_index,
  )
  return {
    x: rows.map((row) => row.episode_index + 1),
    y: rows.map((row) => finiteNumber(row[metricKey])),
  }
}

export function studyMetricDefinition(metricKey: StudyMetricKey) {
  const definitions = {
    mean_reward_per_block: {
      key: metricKey,
      label: 'Recompensa media por bloque',
      shortLabel: 'Recompensa',
      format: formatDecimal,
    },
    eve_information_fraction: {
      key: metricKey,
      label: 'Información estimada de EVE',
      shortLabel: 'Información de EVE',
      format: formatPercent,
    },
    public_abort_fraction: {
      key: metricKey,
      label: 'Bloques abortados públicamente',
      shortLabel: 'Abortos públicos',
      format: formatPercent,
    },
  }
  return definitions[metricKey]
}

export function policyLabel(policyId: string): string {
  if (policyId === 'adaptive_frozen') return 'Política aprendida'
  if (policyId === 'random_uniform') return 'Aleatoria uniforme'
  if (policyId === 'heuristic_safety') return 'Heurística pública'
  if (policyId === 'public_heuristic') return 'Heurística pública'
  if (policyId.startsWith('fixed:')) return actionLabel(policyId.slice('fixed:'.length))
  return policyId
}

function actionLabel(action: string): string {
  const labels: Record<string, string> = {
    no_attack: 'Sin ataque',
    intercept_probe: 'Intercepción de prueba',
    intercept_balanced: 'Intercepción equilibrada',
    intercept_aggressive: 'Intercepción agresiva',
    pns_probe: 'PNS de prueba',
    pns_full: 'PNS completo',
    pns_camouflage: 'PNS con camuflaje',
  }
  return labels[action] ?? action
}

function finiteNumber(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

function formatDecimal(value: number | null): string {
  return value === null ? '—' : value.toLocaleString('es-ES', { maximumFractionDigits: 4, minimumFractionDigits: 4 })
}

function formatPercent(value: number | null): string {
  return value === null ? '—' : `${(value * 100).toLocaleString('es-ES', { maximumFractionDigits: 1 })} %`
}
