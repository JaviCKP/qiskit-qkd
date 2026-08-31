import { useId, useState } from 'react'
import { BrainCircuit, Download, FlaskConical, LockKeyhole, ShieldCheck } from 'lucide-react'

import type { AdaptiveEveStudyResult } from '@/api/client'
import { Badge, Button } from '@/components/panel'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Table, TableBody, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { downloadJson } from '@/lib/download'
import { CurvePlot } from '@/lib/plot'

import {
  comparisonMetricModel,
  policyLabel,
  type StudyMetricKey,
  studyMetricDefinition,
  trainingMetricTrace,
} from './adaptiveEveStudyResult'
import { StudyComparisonPlot } from './StudyComparisonPlot'

type StudyTab = 'comparison' | 'training' | 'policy' | 'method'

const tabs: Array<{ id: StudyTab; label: string }> = [
  { id: 'comparison', label: 'Comparativa' },
  { id: 'training', label: 'Entrenamiento' },
  { id: 'policy', label: 'Política' },
  { id: 'method', label: 'Método' },
]

const metrics: StudyMetricKey[] = [
  'mean_reward_per_block',
  'eve_information_fraction',
  'public_abort_fraction',
]

export function AdaptiveEveStudyResultView({ value }: { value: AdaptiveEveStudyResult }) {
  const [activeTab, setActiveTab] = useState<StudyTab>('comparison')
  const [metricKey, setMetricKey] = useState<StudyMetricKey>('mean_reward_per_block')
  const id = useId().replace(/:/g, '')
  const comparison = comparisonMetricModel(value, metricKey)

  return (
    <section aria-labelledby={`${id}-title`} className="space-y-4">
      <header className="overflow-hidden rounded-panel border border-violet-400/25 bg-gradient-to-br from-violet-500/[0.09] via-surface to-cyan/[0.04] p-4 sm:p-5">
        <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
          <div className="flex min-w-0 gap-3">
            <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-control border border-violet-400/30 bg-violet-400/10 text-violet-200">
              <BrainCircuit aria-hidden="true" size={20} />
            </span>
            <div className="min-w-0">
              <p className="text-2xs font-semibold uppercase tracking-[0.12em] text-violet-300">Entrenamiento y evaluación separados</p>
              <h3 className="mt-1 text-base font-semibold text-white" id={`${id}-title`}>Estudio comparativo de EVE</h3>
              <p className="mt-1 max-w-3xl text-sm leading-6 text-slate-400">
                Primero se entrena la política; después se evalúa congelada contra controles con las mismas semillas.
              </p>
              <div className="mt-3 flex flex-wrap gap-2">
                <Badge className="border-success/35 bg-success/10 font-semibold text-success" variant="outline">POLÍTICA CONGELADA</Badge>
                <Badge className="border-warning/35 bg-warning/10 font-semibold text-warning" variant="outline">DIAGNÓSTICO DEL SIMULADOR</Badge>
              </div>
            </div>
          </div>
          <dl className="grid shrink-0 grid-cols-1 gap-2 text-center sm:grid-cols-3">
            <SummaryFact label="Entrenamiento" value={`${value.training.config.episodes} episodios`} />
            <SummaryFact label="Evaluación" value={`${value.evaluation.config.episodes} episodios`} />
            <SummaryFact label="Políticas" value={String(value.evaluation.policy_ids.length)} />
          </dl>
        </div>
      </header>

      <Tabs
        className="gap-0 overflow-hidden rounded-panel border border-border bg-surface"
        onValueChange={(next) => setActiveTab(next as StudyTab)}
        value={activeTab}
      >
        {/* Two columns on phones so all four tabs stay inside the viewport;
            a single row once there is width for it. */}
        <TabsList
          aria-label="Resultados del estudio adaptativo"
          className="grid h-auto w-full grid-cols-2 gap-1 rounded-none border-b border-border bg-transparent px-2 pt-2 pb-0 group-data-horizontal/tabs:h-auto sm:flex sm:justify-start"
          variant="line"
        >
          {tabs.map((tab) => (
            <TabsTrigger
              className="min-w-0 rounded-none border-b-2 border-transparent! px-2 pb-2 text-xs font-medium text-slate-400 after:hidden hover:text-white data-active:border-cyan! data-active:bg-transparent data-active:text-cyan sm:flex-none sm:shrink-0 sm:px-3 sm:text-sm"
              key={tab.id}
              value={tab.id}
            >
              {tab.label}
            </TabsTrigger>
          ))}
        </TabsList>

        <TabsContent className="p-4 sm:p-5" value="comparison">
          <ComparisonPanel comparison={comparison} metricKey={metricKey} onMetricChange={setMetricKey} />
        </TabsContent>
        <TabsContent className="p-4 sm:p-5" value="training">
          <TrainingPanel metricKey={metricKey} onMetricChange={setMetricKey} result={value} />
        </TabsContent>
        <TabsContent className="p-4 sm:p-5" value="policy">
          <PolicyPanel result={value} />
        </TabsContent>
        <TabsContent className="p-4 sm:p-5" value="method">
          <MethodPanel result={value} />
        </TabsContent>
      </Tabs>
    </section>
  )
}

function ComparisonPanel({ comparison, metricKey, onMetricChange }: {
  comparison: ReturnType<typeof comparisonMetricModel>
  metricKey: StudyMetricKey
  onMetricChange: (metric: StudyMetricKey) => void
}) {
  const missingInformation = metricKey === 'eve_information_fraction'
    && comparison.policies.some((policy) => policy.nValid === 0)
  return (
    <div className="space-y-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <h4 className="text-sm font-semibold text-white">Comparación con semillas comunes</h4>
          <p className="mt-1 text-xs leading-5 text-slate-500">Cada punto es un episodio independiente; el rombo usa sólo episodios válidos para todas las políticas.</p>
        </div>
        <MetricSelector active={metricKey} onChange={onMetricChange} />
      </div>
      <StudyComparisonPlot model={comparison} />
      {missingInformation ? (
        <p className="rounded-control border border-warning/25 bg-warning/5 px-3 py-2 text-xs text-warning">
          Sin bits sifted no se estima información de EVE; esos episodios se conservan como ausentes y no se convierten en cero.
        </p>
      ) : null}
      <div
        aria-label="Tabla comparativa desplazable"
        className="overflow-x-auto rounded-control border border-border outline-none focus-visible:ring-3 focus-visible:ring-ring/25"
        tabIndex={0}
      >
        <Table className="min-w-[620px] text-xs">
          <caption className="sr-only">Resumen accesible de la comparación entre políticas</caption>
          <TableHeader className="bg-raised">
            <TableRow className="border-border hover:bg-transparent">
              <TableHead className="h-9 px-3 text-2xs uppercase tracking-[0.08em] text-slate-500" scope="col">Política</TableHead>
              {['Media', 'n válido', 'Episodios', 'Bloques sin decisión'].map((column) => (
                <TableHead className="h-9 px-3 text-right text-2xs uppercase tracking-[0.08em] text-slate-500" key={column} scope="col">
                  {column}
                </TableHead>
              ))}
            </TableRow>
          </TableHeader>
          <TableBody>
            {comparison.policies.map((policy) => (
              <TableRow className="border-border hover:bg-white/[0.02]" key={policy.id}>
                <TableHead className="h-auto px-3 py-2 font-medium text-slate-200" scope="row">{policy.label}</TableHead>
                {[
                  comparison.metric.format(policy.mean),
                  String(policy.nValid),
                  String(policy.nTotal),
                  String(policy.undecidableBlocks),
                ].map((cell, index) => (
                  <td className={`px-3 py-2 text-right font-mono tabular-nums ${index === 0 ? 'text-white' : 'text-slate-300'}`} key={index}>
                    {cell}
                  </td>
                ))}
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
    </div>
  )
}

function TrainingPanel({ result, metricKey, onMetricChange }: {
  result: AdaptiveEveStudyResult
  metricKey: StudyMetricKey
  onMetricChange: (metric: StudyMetricKey) => void
}) {
  const definition = studyMetricDefinition(metricKey)
  const trace = trainingMetricTrace(result, metricKey)
  return (
    <div className="space-y-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <h4 className="text-sm font-semibold text-white">Evolución durante el entrenamiento</h4>
          <p className="mt-1 text-xs leading-5 text-slate-500">Los episodios sí están ordenados: la política conserva Q y epsilon entre ellos.</p>
        </div>
        <MetricSelector active={metricKey} onChange={onMetricChange} />
      </div>
      <div className="h-[300px] min-w-0 sm:h-[380px]">
        <CurvePlot
          title={`Evolución del entrenamiento · ${definition.label}`}
          traces={[{ x: trace.x, y: trace.y, name: definition.shortLabel, mode: 'lines+markers' }]}
          xLabel="Episodio de entrenamiento"
          yLabel={definition.label}
        />
      </div>
      <p className="text-xs leading-5 text-slate-500">Los valores ausentes permanecen como huecos; no se imputan ni se dibujan como cero.</p>
    </div>
  )
}

function PolicyPanel({ result }: { result: AdaptiveEveStudyResult }) {
  const policy = result.policy
  return (
    <div className="space-y-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div className="flex items-start gap-3">
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-control border border-success/30 bg-success/10 text-success"><LockKeyhole aria-hidden="true" size={17} /></span>
          <div>
            <h4 className="text-sm font-semibold text-white">Artefacto de política reutilizable</h4>
            <p className="mt-1 text-xs leading-5 text-slate-500">Incluye Q-table, codificador de estados, catálogo de acciones y firma del entorno.</p>
          </div>
        </div>
        <Button onClick={() => downloadJson(`eve-policy-${policy.policy_digest.slice(0, 12)}.json`, policy)} size="sm" tone="neutral" type="button">
          <Download aria-hidden="true" size={14} /> Descargar política
        </Button>
      </div>
      <dl className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
        <PolicyFact label="Digest" value={policy.policy_digest} />
        <PolicyFact label="Episodios" value={String(policy.training_episodes)} />
        <PolicyFact label="Pasos" value={String(policy.completed_steps)} />
        <PolicyFact label="Estados Q" value={String(Object.keys(policy.q_table).length)} />
        <PolicyFact label="Acciones" value={String(policy.actions.length)} />
        <PolicyFact label="Fallback" value={policyLabel(`fixed:${policy.fallback_action}`)} />
        <PolicyFact label="Semilla" value={String(policy.policy_seed)} />
        <PolicyFact label="Versión" value={policy.library_version} />
      </dl>
    </div>
  )
}

function MethodPanel({ result }: { result: AdaptiveEveStudyResult }) {
  return (
    <div className="grid gap-3 lg:grid-cols-2">
      <article className="rounded-control border border-cyan/25 bg-cyan/[0.04] p-4">
        <div className="flex items-center gap-2 text-cyan"><ShieldCheck aria-hidden="true" size={16} /><h4 className="text-sm font-semibold text-white">Observación pública</h4></div>
        <p className="mt-2 text-sm leading-6 text-slate-300">EVE observa el QBER revelado públicamente, su decisión de umbral y la tendencia de ganancia únicamente después de cerrar cada bloque BB84.</p>
      </article>
      <article className="rounded-control border border-warning/25 bg-warning/[0.04] p-4">
        <div className="flex items-center gap-2 text-warning"><FlaskConical aria-hidden="true" size={16} /><h4 className="text-sm font-semibold text-white">Diagnóstico privilegiado</h4></div>
        <p className="mt-2 text-sm leading-6 text-slate-300">La información estimada de EVE alimenta la recompensa del simulador y el análisis científico, pero no se usa como observación online para elegir el siguiente ataque.</p>
      </article>
      <article className="rounded-control border border-border bg-background/45 p-4 text-sm leading-6 text-slate-400 lg:col-span-2">
        <p>La evaluación usa aprendizaje desactivado y semillas comunes: <strong className="font-medium text-slate-200">{result.evaluation.learning_applied ? 'condición incumplida' : 'política congelada confirmada'}</strong>. Los abortos se calculan sólo sobre decisiones públicas disponibles; hay {result.evaluation.episode_metrics.reduce((total, row) => total + row.undecidable_block_count, 0)} bloques sin decisión pública, mostrados por separado.</p>
      </article>
    </div>
  )
}

function MetricSelector({ active, onChange }: { active: StudyMetricKey; onChange: (metric: StudyMetricKey) => void }) {
  return (
    <div aria-label="Métrica del estudio" className="grid w-full grid-cols-3 rounded-control border border-border bg-background/60 p-1 sm:flex sm:w-auto" role="group">
      {metrics.map((metric) => {
        const definition = studyMetricDefinition(metric)
        return (
          <button
            aria-pressed={active === metric}
            className={`min-w-0 rounded-[6px] px-1.5 py-1.5 text-center text-2xs leading-4 outline-none transition-colors focus-visible:ring-3 focus-visible:ring-ring/25 sm:shrink-0 sm:px-2.5 sm:text-xs ${active === metric ? 'bg-raised text-white shadow-sm' : 'text-slate-500 hover:text-slate-200'}`}
            key={metric}
            onClick={() => onChange(metric)}
            type="button"
          >
            {definition.shortLabel}
          </button>
        )
      })}
    </div>
  )
}

function SummaryFact({ label, value }: { label: string; value: string }) {
  return <div className="min-w-0 rounded-control border border-white/10 bg-background/45 px-3 py-2"><dt className="text-2xs text-slate-500">{label}</dt><dd className="mt-0.5 break-words font-mono text-xs font-medium text-white">{value}</dd></div>
}

function PolicyFact({ label, value }: { label: string; value: string }) {
  return <div className="min-w-0 rounded-control border border-border bg-background/45 p-3"><dt className="text-2xs text-slate-500">{label}</dt><dd className="mt-1 break-all font-mono text-xs text-slate-200">{value}</dd></div>
}
