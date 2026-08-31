import { ArrowRight, ChartNoAxesCombined, Clock3, SlidersHorizontal } from 'lucide-react'

import type { ScenarioPayload } from '@/api/client'
import { Button } from '@/components/panel'
import type { AnalysisMode } from '@/features/curves/CurvesView'
import type { RunSnapshot } from '@/features/designer/scenarioStore'

export function QuickAnalysis({
  latestRun,
  scenario,
  onOpen,
}: {
  latestRun: RunSnapshot | null
  scenario: ScenarioPayload
  onOpen: (mode?: AnalysisMode, baseRunId?: string) => void
}) {
  const baseScenario = latestRun?.scenario ?? scenario
  const schedules = baseScenario.dynamic?.parameter_schedules ?? []
  const baseLabel = latestRun
    ? `${latestRun.label} · ${latestRun.digest.slice(0, 10)}`
    : 'Borrador actual'

  return (
    <section className="overflow-hidden rounded-panel border border-border bg-gradient-to-br from-surface to-background">
      <div className="flex flex-col gap-4 border-b border-border px-4 py-4 sm:flex-row sm:items-end sm:justify-between sm:px-5">
        <div>
          <p className="flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.14em] text-violet">
            <ChartNoAxesCombined aria-hidden="true" size={14} /> Análisis del experimento
          </p>
          <h2 className="mt-1 text-lg font-semibold text-white">Convierte este resultado en una curva</h2>
          <p className="mt-1 max-w-3xl text-sm leading-6 text-slate-400">
            Parte de <span className="font-medium text-slate-200">{baseLabel}</span>. El analizador conserva el escenario completo y te deja decidir qué variable estudiar y qué resultado representar.
          </p>
        </div>
        <Button onClick={() => onOpen(undefined, latestRun?.jobId)} size="sm" tone="ghost" type="button">
          Abrir analizador <ArrowRight aria-hidden="true" size={14} />
        </Button>
      </div>
      <div className="grid gap-px bg-border sm:grid-cols-2">
        <button
          className="group bg-surface p-4 text-left transition-colors hover:bg-raised sm:p-5"
          onClick={() => onOpen('sensitivity', latestRun?.jobId)}
          type="button"
        >
          <span className="flex items-center justify-between text-cyan"><SlidersHorizontal aria-hidden="true" size={18} /><ArrowRight aria-hidden="true" className="transition-transform group-hover:translate-x-1" size={15} /></span>
          <span className="mt-3 block text-sm font-semibold text-white">Sensibilidad de parámetros</span>
          <span className="mt-1 block text-xs leading-5 text-slate-500">Varía un parámetro efectivo del escenario y mide cómo responde cualquier métrica compatible.</span>
        </button>
        <button
          className="group bg-surface p-4 text-left transition-colors hover:bg-raised disabled:cursor-not-allowed disabled:opacity-45 sm:p-5"
          disabled={schedules.length === 0}
          onClick={() => onOpen('temporal', latestRun?.jobId)}
          type="button"
        >
          <span className="flex items-center justify-between text-violet"><Clock3 aria-hidden="true" size={18} /><ArrowRight aria-hidden="true" className="transition-transform group-hover:translate-x-1" size={15} /></span>
          <span className="mt-3 block text-sm font-semibold text-white">Evolución temporal</span>
          <span className="mt-1 block text-xs leading-5 text-slate-500">
            {schedules.length
              ? `Analiza métricas y ${schedules.length === 1 ? 'el perfil dinámico configurado' : `los ${schedules.length} perfiles dinámicos configurados`} a lo largo del tiempo.`
              : 'Disponible cuando el experimento tenga al menos un perfil dinámico configurado.'}
          </span>
        </button>
      </div>
    </section>
  )
}
