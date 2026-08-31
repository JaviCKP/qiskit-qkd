import { chartColor } from '@/lib/palette'

import type { ComparisonMetricModel } from './adaptiveEveStudyResult'

export function StudyComparisonPlot({ model }: { model: ComparisonMetricModel }) {
  const width = 960
  const height = 390
  const left = 72
  const right = 936
  const top = 30
  const bottom = 320
  const values = model.policies.flatMap((policy) => [
    ...policy.points.map((point) => point.value),
    ...(policy.mean === null ? [] : [policy.mean]),
  ])
  const rawMinimum = values.length ? Math.min(...values) : 0
  const rawMaximum = values.length ? Math.max(...values) : 1
  const boundedMetric = model.metric.key !== 'mean_reward_per_block'
  const minimum = boundedMetric ? 0 : Math.min(0, rawMinimum)
  const maximum = boundedMetric ? Math.max(1, rawMaximum) : Math.max(0.01, rawMaximum)
  const spread = Math.max(1e-9, maximum - minimum)
  const y = (value: number) => bottom - ((value - minimum) / spread) * (bottom - top)
  const categoryWidth = (right - left) / Math.max(1, model.policies.length)
  const x = (index: number) => left + categoryWidth * (index + 0.5)
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((fraction) => minimum + spread * fraction)

  return (
    <div className="w-full" data-testid="study-comparison-plot">
      <svg
        aria-label={`Comparación de ${model.metric.label.toLocaleLowerCase('es-ES')} por política y episodio`}
        className="h-auto w-full"
        role="img"
        viewBox={`0 0 ${width} ${height}`}
        xmlns="http://www.w3.org/2000/svg"
      >
        <title>{`Comparación de ${model.metric.label.toLocaleLowerCase('es-ES')}`}</title>
        <desc>Cada punto representa un episodio evaluado con la misma tupla de semillas de bloque para todas las políticas. El rombo usa sólo episodios con evidencia válida común. Los puntos no forman una serie temporal.</desc>
        <rect fill="#0b1119" height={height} rx="10" width={width} />
        <g aria-hidden="true" stroke="#243141" strokeWidth="1">
          {ticks.map((tick) => <line key={tick} x1={left} x2={right} y1={y(tick)} y2={y(tick)} />)}
        </g>
        <g aria-hidden="true" fill="#94a3b8" fontSize="12" textAnchor="end">
          {ticks.map((tick) => <text key={tick} x={left - 8} y={y(tick) + 4}>{model.metric.format(tick)}</text>)}
        </g>
        {model.policies.map((policy, policyIndex) => {
          const center = x(policyIndex)
          const color = chartColor(policyIndex)
          return (
            <g key={policy.id}>
              <line aria-hidden="true" stroke="#243141" strokeDasharray="2 6" x1={center} x2={center} y1={top} y2={bottom} />
              {policy.points.map((point, pointIndex) => {
                const jitter = ((pointIndex % 5) - 2) * 5
                const label = `${policy.label}, episodio ${point.episode + 1}, primera semilla de bloque ${point.firstBlockSeed ?? 'no disponible'}: ${model.metric.format(point.value)}`
                return (
                  <circle
                    aria-label={label}
                    cx={center + jitter}
                    cy={y(point.value)}
                    fill={color}
                    fillOpacity="0.65"
                    key={`${policy.id}-${point.episode}-${pointIndex}`}
                    r="5"
                    stroke="#0b1119"
                    strokeWidth="1.5"
                    tabIndex={0}
                  >
                    <title>{label}</title>
                  </circle>
                )
              })}
              {policy.mean !== null ? (
                <path
                  aria-label={`${policy.label}, media: ${model.metric.format(policy.mean)}`}
                  d={diamond(center, y(policy.mean), 8)}
                  fill={color}
                  role="img"
                  stroke="#f8fafc"
                  strokeWidth="2"
                >
                  <title>{`${policy.label}, media: ${model.metric.format(policy.mean)}`}</title>
                </path>
              ) : null}
              <text fill="#cbd5e1" fontSize="11" textAnchor="middle" x={center} y={bottom + 21}>
                {shorten(policy.label, 20)}
              </text>
              <text fill="#64748b" fontSize="10" textAnchor="middle" x={center} y={bottom + 37}>
                {`n=${policy.nValid}`}
              </text>
            </g>
          )
        })}
        <text fill="#94a3b8" fontSize="12" textAnchor="middle" x={(left + right) / 2} y={height - 14}>Política evaluada</text>
      </svg>
      <p className="mt-2 text-2xs leading-5 text-slate-500">
        Puntos: episodios con la misma tupla de semillas por política. Rombo: media sobre episodios válidos comunes para esta métrica. No se conectan porque son réplicas independientes.
      </p>
    </div>
  )
}

function diamond(x: number, y: number, radius: number): string {
  return `M ${x} ${y - radius} L ${x + radius} ${y} L ${x} ${y + radius} L ${x - radius} ${y} Z`
}

function shorten(value: string, maximum: number): string {
  return value.length <= maximum ? value : `${value.slice(0, maximum - 1)}…`
}
