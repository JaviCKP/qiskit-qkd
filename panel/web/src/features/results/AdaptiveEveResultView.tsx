import { useState } from 'react'
import {
  BrainCircuit,
  ChevronRight,
  Filter,
  LayoutGrid,
  List,
  ShieldAlert,
  Sparkles,
  TrendingUp,
  X,
} from 'lucide-react'

import type { JsonObject } from '@/api/client'
import { Badge, InfoTip } from '@/components/panel'
import { Progress } from '@/components/ui/progress'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group'

type RecordValue = Record<string, unknown>
type FilterMode = 'all' | 'rewarded' | 'aborts' | 'exploit'

export function AdaptiveEveResultView({ value }: { value: JsonObject }) {
  const [viewMode, setViewMode] = useState<'table' | 'cards'>('cards')
  const [filter, setFilter] = useState<FilterMode>('all')
  const [selectedRound, setSelectedRound] = useState<number | null>(null)

  const blocks: RecordValue[] = Array.isArray(value.blocks)
    ? value.blocks.filter((item): item is JsonObject => isRecord(item))
    : []
  const summary = isRecord(value.summary) ? value.summary : {}
  const learnedPolicy = isRecord(value.learned_policy) ? value.learned_policy : {}

  if (!blocks.length) {
    return (
      <section aria-labelledby="adaptive-eve-title" className="rounded-panel border border-border bg-background/35 p-4 sm:p-5">
        <h3 className="text-base font-semibold text-white" id="adaptive-eve-title">EVE adaptativa</h3>
        <p className="mt-2 text-sm text-slate-400">Todavía no hay rondas adaptativas que mostrar.</p>
      </section>
    )
  }

  const abortCount = integer(summary.abort_count) ?? blocks.filter(blockAborted).length
  const totalReward = finiteNumber(summary.total_reward)
    ?? blocks.reduce((total, block) => total + (finiteNumber(record(block.reward).total) ?? 0), 0)

  const filteredBlocks = blocks.filter((block, idx) => {
    if (selectedRound !== null && idx !== selectedRound) return false
    if (filter === 'aborts') return blockAborted(block)
    if (filter === 'rewarded') return (finiteNumber(record(block.reward).information_reward) ?? 0) > 0
    if (filter === 'exploit') return record(block.decision).mode === 'exploit'
    return true
  })

  return (
    <section aria-labelledby="adaptive-eve-title" className="space-y-4">
      {/* Header & Metrics */}
      <div className="overflow-hidden rounded-panel border border-violet-400/25 bg-gradient-to-br from-violet-500/[0.09] via-surface to-cyan/[0.04] p-4 sm:p-5">
        <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
          <div className="flex min-w-0 gap-3">
            <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-control border border-violet-400/30 bg-violet-400/10 text-violet-200">
              <BrainCircuit aria-hidden="true" size={20} />
            </span>
            <div className="min-w-0">
              <p className="text-2xs font-semibold uppercase tracking-[0.12em] text-violet-300">Q-learning tabular y reproducible</p>
              <div className="mt-1 flex items-center gap-1.5">
                <h3 className="text-base font-semibold text-white" id="adaptive-eve-title">EVE adaptativa</h3>
                <InfoTip
                  label="EVE adaptativa"
                  text="Cada bloque termina antes de que EVE observe el QBER público. La recompensa de información es un diagnóstico del simulador, no información disponible durante la transmisión."
                />
              </div>
              <p className="mt-1 max-w-3xl text-sm leading-6 text-slate-400">
                EVE sólo observa el QBER público al cerrar cada bloque.
              </p>
            </div>
          </div>
          <div className="grid shrink-0 grid-cols-1 gap-2 text-center sm:grid-cols-3">
            <SummaryPill label="Aprendizaje" value={`${blocks.length} rondas`} />
            <SummaryPill label="Abortos" value={`${abortCount} ${abortCount === 1 ? 'aborto público' : 'abortos públicos'}`} warning={abortCount > 0} />
            <SummaryPill label="Recompensa" value={signed(totalReward)} />
          </div>
        </div>

        {/* Visual Round Timeline Bar */}
        <div className="mt-4 border-t border-violet-400/15 pt-3">
          <div className="flex items-center justify-between gap-3 text-2xs text-slate-400">
            <span className="flex items-center gap-1">
              Línea temporal de decisiones ({blocks.length} rondas)
              <InfoTip
                label="Línea temporal de decisiones"
                text="Verde: la ronda obtuvo información. Rojo: aborto público. Violeta: exploración. Cian: explotación. Pulsa una ronda para aislarla."
              />
            </span>
            <span className="text-slate-500">Haz clic en una ronda para filtrarla</span>
          </div>
          <div className="mt-2 flex flex-wrap gap-1">
            {blocks.map((block, idx) => {
              const aborted = blockAborted(block)
              const info = (finiteNumber(record(block.reward).information_reward) ?? 0) > 0
              const mode = record(block.decision).mode === 'explore' ? 'explore' : 'exploit'
              const isSelected = selectedRound === idx

              let bgClass = 'bg-cyan/40 text-cyan'
              if (aborted) bgClass = 'bg-danger/80 font-bold text-white'
              else if (info) bgClass = 'bg-emerald-500 font-bold text-slate-950'
              else if (mode === 'explore') bgClass = 'bg-violet-500/40 text-violet-200'

              return (
                <button
                  aria-label={`Ronda ${idx + 1}: ${actionLabel(String(record(record(block.decision).action).name))} (${mode})${aborted ? ', abortada' : info ? ', con información' : ''}`}
                  aria-pressed={isSelected}
                  className={`flex h-6 min-w-6 items-center justify-center rounded-[6px] px-1 text-2xs outline-none transition focus-visible:ring-3 focus-visible:ring-ring/40 ${bgClass} ${isSelected ? 'scale-110 ring-2 ring-white' : 'hover:opacity-80'}`}
                  key={idx}
                  onClick={() => setSelectedRound(selectedRound === idx ? null : idx)}
                  type="button"
                >
                  {idx + 1}
                </button>
              )
            })}
          </div>
        </div>
      </div>

      {/* Controls: View Mode & Filters */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-panel border border-border bg-surface/80 px-3 py-2.5 text-xs">
        <div className="flex flex-wrap items-center gap-2">
          <span className="flex items-center gap-1.5 pl-1 font-medium text-slate-500">
            <Filter aria-hidden="true" size={14} /> Filtrar
          </span>
          <ToggleGroup
            aria-label="Filtrar rondas"
            className="flex-wrap"
            onValueChange={(next) => { if (next) { setFilter(next as FilterMode); setSelectedRound(null) } }}
            type="single"
            value={filter}
          >
            <FilterPill activeClass="data-[state=on]:bg-cyan/15 data-[state=on]:text-cyan" label={`Todas (${blocks.length})`} value="all" />
            <FilterPill activeClass="data-[state=on]:bg-emerald-500/15 data-[state=on]:text-emerald-300" label="Con información" value="rewarded" />
            <FilterPill activeClass="data-[state=on]:bg-danger/15 data-[state=on]:text-danger" label={`Abortadas (${abortCount})`} value="aborts" />
            <FilterPill activeClass="data-[state=on]:bg-violet-400/15 data-[state=on]:text-violet-300" label="Solo explotación" value="exploit" />
          </ToggleGroup>
          {selectedRound === null ? null : (
            <Badge className="gap-1 border-cyan/40 bg-cyan/10 pr-1 text-cyan" variant="outline">
              Ronda {selectedRound + 1}
              <button
                aria-label={`Quitar el filtro de la ronda ${selectedRound + 1}`}
                className="rounded-full p-0.5 outline-none transition-colors hover:bg-cyan/20 focus-visible:ring-3 focus-visible:ring-ring/30"
                onClick={() => setSelectedRound(null)}
                type="button"
              >
                <X aria-hidden="true" size={11} />
              </button>
            </Badge>
          )}
        </div>

        <ToggleGroup
          aria-label="Presentación de las rondas"
          onValueChange={(next) => { if (next) setViewMode(next as 'table' | 'cards') }}
          type="single"
          value={viewMode}
        >
          <ToggleGroupItem className="h-7 gap-1.5 rounded-control px-2.5 text-xs text-slate-400 data-[state=on]:bg-raised data-[state=on]:font-medium data-[state=on]:text-white" value="table">
            <List aria-hidden="true" size={13} /> Tabla compacta
          </ToggleGroupItem>
          <ToggleGroupItem className="h-7 gap-1.5 rounded-control px-2.5 text-xs text-slate-400 data-[state=on]:bg-raised data-[state=on]:font-medium data-[state=on]:text-white" value="cards">
            <LayoutGrid aria-hidden="true" size={13} /> Tarjetas detalladas
          </ToggleGroupItem>
        </ToggleGroup>
      </div>

      {/* Main Content: Table or Cards */}
      {viewMode === 'table' ? (
        <div className="overflow-hidden rounded-panel border border-border bg-surface">
          <Table className="min-w-[700px] text-xs">
            <TableHeader className="bg-raised">
              <TableRow className="border-border hover:bg-transparent">
                {['Ronda', 'Modo', 'Estrategia elegida', 'Estado'].map((column) => (
                  <TableHead className="h-9 px-3 text-2xs uppercase tracking-[0.08em] text-slate-500" key={column} scope="col">{column}</TableHead>
                ))}
                {['QBER', 'Info EVE', 'Recompensa', 'Actualización Q'].map((column) => (
                  <TableHead className="h-9 px-3 text-right text-2xs uppercase tracking-[0.08em] text-slate-500" key={column} scope="col">{column}</TableHead>
                ))}
              </TableRow>
            </TableHeader>
            <TableBody className="font-mono text-xs">
              {filteredBlocks.map((block, idx) => {
                const position = blocks.indexOf(block)
                const decision = record(block.decision)
                const action = record(decision.action)
                const observation = record(block.observation)
                const reward = record(block.reward)
                const blockIndex = integer(block.block_index) ?? position
                const mode = decision.mode === 'explore' ? 'explore' : 'exploit'
                const qber = finiteNumber(observation.public_qber)
                const aborted = observation.aborted === true
                const info = finiteNumber(reward.information_reward) ?? 0
                const total = finiteNumber(reward.total) ?? 0
                const qBefore = finiteNumber(block.q_value_before)
                const qAfter = finiteNumber(block.q_value_after)
                const actionName = typeof action.name === 'string' ? action.name : 'unknown'

                return (
                  <TableRow
                    className={`border-border hover:bg-white/[0.02] ${aborted ? 'bg-danger/[0.04]' : info > 0 ? 'bg-emerald-500/[0.04]' : ''}`}
                    key={idx}
                  >
                    <TableCell className="px-3 py-2 font-sans font-medium text-white">
                      Ronda {blockIndex + 1}
                      {aborted ? <span className="ml-1.5 font-bold text-danger">⚠️</span> : null}
                    </TableCell>
                    <TableCell className="px-3 py-2 font-sans">
                      <Badge className={`text-2xs font-semibold uppercase ${mode === 'explore' ? 'bg-violet-400/10 text-violet-300' : 'bg-cyan/10 text-cyan'}`} variant="secondary">
                        {mode === 'explore' ? 'Exploración' : 'Explotación'}
                      </Badge>
                    </TableCell>
                    <TableCell className="px-3 py-2 font-sans font-medium text-slate-200">
                      {actionLabel(actionName)}
                    </TableCell>
                    <TableCell className="px-3 py-2 text-2xs text-slate-400">
                      {formatState(String(block.state_before ?? 'unknown'))}
                    </TableCell>
                    <TableCell className={`px-3 py-2 text-right ${aborted ? 'font-bold text-danger' : 'text-slate-300'}`}>
                      {qber === null ? 'sin muestra' : qber.toFixed(4)}
                    </TableCell>
                    <TableCell className={`px-3 py-2 text-right ${info > 0 ? 'font-bold text-emerald-400' : 'text-slate-500'}`}>
                      {info > 0 ? info.toFixed(4) : '0.0000'}
                    </TableCell>
                    <TableCell className={`px-3 py-2 text-right ${total > 0 ? 'text-emerald-400' : total < 0 ? 'text-danger' : 'text-slate-400'}`}>
                      {signed(total)}
                    </TableCell>
                    <TableCell className="px-3 py-2 text-right text-slate-300">
                      {decimal(qBefore)} → <span className={qAfter !== null && qBefore !== null && qAfter > qBefore ? 'text-emerald-400' : qAfter !== null && qBefore !== null && qAfter < qBefore ? 'text-danger' : ''}>{decimal(qAfter)}</span>
                    </TableCell>
                  </TableRow>
                )
              })}
            </TableBody>
          </Table>
        </div>
      ) : (
        <div aria-label="Evolución de estrategias de EVE" className="space-y-3">
          {filteredBlocks.map((block, position) => (
            <AdaptiveRound block={block} key={`${String(block.block_index ?? position)}-${position}`} position={position} />
          ))}
        </div>
      )}

      {/* Learned Policy by State */}
      {Object.keys(learnedPolicy).length ? (
        <section aria-labelledby="learned-policy-title" className="rounded-panel border border-border bg-background/35 p-4">
          <div className="flex items-center gap-2">
            <TrendingUp aria-hidden="true" className="text-cyan" size={16} />
            <h4 className="text-sm font-semibold text-white" id="learned-policy-title">Política aprendida por estado</h4>
          </div>
          <ul className="mt-3 grid gap-2 lg:grid-cols-2">
            {Object.entries(learnedPolicy).map(([state, action]) => (
              <li className="flex min-w-0 items-center gap-2 rounded-control border border-border bg-surface/70 px-3 py-2 text-xs" key={state}>
                <span className="min-w-0 flex-1 break-words font-mono text-slate-400">{formatState(state)}</span>
                <ChevronRight aria-hidden="true" className="shrink-0 text-slate-600" size={14} />
                <span className="shrink-0 font-medium text-cyan">{actionLabel(String(action))}</span>
              </li>
            ))}
          </ul>
        </section>
      ) : null}
    </section>
  )
}

function AdaptiveRound({ block, position }: { block: RecordValue; position: number }) {
  const decision = record(block.decision)
  const action = record(decision.action)
  const observation = record(block.observation)
  const reward = record(block.reward)
  const blockIndex = integer(block.block_index) ?? position
  const mode = decision.mode === 'explore' ? 'explore' : 'exploit'
  const qber = finiteNumber(observation.public_qber)
  const threshold = finiteNumber(observation.threshold)
  const aborted = observation.aborted === true
  const qberWidth = qber === null || threshold === null || threshold <= 0
    ? 0
    : Math.min(100, (qber / threshold) * 100)
  const qBefore = finiteNumber(block.q_value_before)
  const qAfter = finiteNumber(block.q_value_after)
  const information = finiteNumber(reward.information_reward)
  const total = finiteNumber(reward.total)
  const seed = integer(block.seed)
  const actionName = typeof action.name === 'string' ? action.name : 'unknown'

  return (
    <article className={`overflow-hidden rounded-panel border bg-surface transition-colors ${aborted ? 'border-danger/45' : 'border-border hover:border-border-strong'}`}>
      <div className="grid gap-4 p-4 lg:grid-cols-[minmax(0,1.15fr)_minmax(0,0.85fr)] lg:p-5">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h4 className="text-sm font-semibold text-white">Ronda {blockIndex + 1}</h4>
            <Badge className={`text-2xs font-semibold uppercase tracking-[0.08em] ${mode === 'explore' ? 'border-violet-400/35 bg-violet-400/10 text-violet-200' : 'border-cyan/35 bg-cyan/10 text-cyan'}`} variant="outline">
              {mode === 'explore' ? 'Exploración' : 'Explotación'}
            </Badge>
            {aborted ? <Badge className="border-danger/40 bg-danger/10 text-2xs font-semibold text-danger" variant="outline">ABORTADA</Badge> : null}
            {seed !== null ? <span className="font-mono text-2xs text-slate-600">seed {seed}</span> : null}
          </div>
          <div className="mt-3 flex items-start gap-3">
            <span className={`mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-control border ${aborted ? 'border-danger/30 bg-danger/10 text-danger' : 'border-cyan/25 bg-cyan/[0.07] text-cyan'}`}>
              {aborted ? <ShieldAlert aria-hidden="true" size={16} /> : <Sparkles aria-hidden="true" size={16} />}
            </span>
            <div className="min-w-0">
              <p className="text-sm font-medium text-white">{actionLabel(actionName)}</p>
              <p className="mt-1 text-xs leading-5 text-slate-400">{decisionExplanation(mode, decision, actionName)}</p>
            </div>
          </div>
          <div className="mt-3 flex flex-wrap items-center gap-2 text-2xs text-slate-500">
            <span className="rounded bg-background/70 px-2 py-1 font-mono">{formatState(String(block.state_before ?? 'unknown'))}</span>
            <ChevronRight aria-hidden="true" size={13} />
            <span className="rounded bg-background/70 px-2 py-1 font-mono">{formatState(String(block.state_after ?? 'unknown'))}</span>
          </div>
        </div>

        <div className="grid min-w-0 grid-cols-2 gap-2 sm:grid-cols-4 lg:grid-cols-2 xl:grid-cols-4">
          <RoundMetric label="QBER público" value={qber === null ? 'sin muestra' : qber.toFixed(4)} danger={aborted} />
          <RoundMetric label="Información EVE" value={decimal(information)} />
          <RoundMetric label="Recompensa" value={signed(total)} danger={(total ?? 0) < 0} />
          <RoundMetric label="Actualización Q" value={`${decimal(qBefore)} → ${decimal(qAfter)}`} />
          <div className="col-span-2 sm:col-span-4 lg:col-span-2 xl:col-span-4">
            <div className="flex items-center justify-between gap-3 text-2xs text-slate-500">
              <span>Uso del umbral QBER</span>
              <span className="font-mono">{threshold === null ? 'sin umbral' : threshold.toFixed(3)}</span>
            </div>
            <Progress
              aria-label="Uso del umbral QBER"
              className={`mt-1.5 h-1.5 bg-background ${thresholdBarClass(aborted, qberWidth)}`}
              value={qberWidth}
            />
          </div>
        </div>
      </div>
      <div className="border-t border-border bg-background/30 px-4 py-3 text-xs leading-5 text-slate-400 lg:px-5">
        {rewardExplanation(reward)}
      </div>
    </article>
  )
}

/**
 * Tailwind only emits classes it can see verbatim in the source, so the three
 * indicator colours are spelled out rather than interpolated.
 */
function thresholdBarClass(aborted: boolean, usage: number): string {
  if (aborted) return '*:data-[slot=progress-indicator]:bg-danger'
  if (usage >= 80) return '*:data-[slot=progress-indicator]:bg-warning'
  return '*:data-[slot=progress-indicator]:bg-cyan'
}

/** Single-choice pill used by the round filters. */
function FilterPill({ value, label, activeClass }: { value: FilterMode; label: string; activeClass: string }) {
  return (
    <ToggleGroupItem
      className={`h-7 rounded-control px-2.5 text-xs text-slate-400 hover:text-white data-[state=on]:font-medium ${activeClass}`}
      value={value}
    >
      {label}
    </ToggleGroupItem>
  )
}

function SummaryPill({ label, value, warning = false }: { label: string; value: string; warning?: boolean }) {
  return (
    <div className="min-w-0 rounded-control border border-white/10 bg-background/45 px-2.5 py-2">
      <p className="text-2xs text-slate-500">{label}</p>
      <p className={`mt-0.5 break-words font-mono text-xs font-medium ${warning ? 'text-warning' : 'text-white'}`}>{value}</p>
    </div>
  )
}

function RoundMetric({ label, value, danger = false }: { label: string; value: string; danger?: boolean }) {
  return (
    <div className="min-w-0 rounded-control border border-border bg-background/45 px-2.5 py-2">
      <p className="truncate text-2xs text-slate-500" title={label}>{label}</p>
      <p className={`mt-1 break-words font-mono text-xs font-medium tabular-nums ${danger ? 'text-danger' : 'text-white'}`}>{value}</p>
    </div>
  )
}

function decisionExplanation(mode: 'explore' | 'exploit', decision: RecordValue, action: string): string {
  const epsilon = finiteNumber(decision.epsilon)
  const qValue = finiteNumber(decision.q_value)
  if (mode === 'explore') {
    return `Probó una alternativa para descubrir si ${actionLabel(action)} mejora la política${epsilon === null ? '.' : ` (ε=${epsilon.toFixed(3)}).`}`
  }
  return `Eligió la estrategia con mejor valor aprendido${qValue === null ? '.' : ` (Q=${qValue.toFixed(4)}).`}`
}

function rewardExplanation(reward: RecordValue): string {
  const information = finiteNumber(reward.information_reward)
  const qberPenalty = finiteNumber(reward.qber_risk_penalty)
  const abortPenalty = finiteNumber(reward.abort_penalty)
  const gainPenalty = finiteNumber(reward.gain_drop_penalty)
  if (information === null || qberPenalty === null || abortPenalty === null || gainPenalty === null) {
    return 'El desglose de recompensa no está disponible en este resultado.'
  }
  return `Aprendizaje: +${information.toFixed(4)} por información; −${qberPenalty.toFixed(4)} por riesgo QBER; −${abortPenalty.toFixed(4)} por aborto; −${gainPenalty.toFixed(4)} por caída de ganancia.`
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

function formatState(value: string): string {
  const translated = value.split('|').map((part) => part.startsWith('gain:') ? part.replace('gain:', 'ganancia:') : part)
  return translated.filter((part) => part.startsWith('qber:') || part.startsWith('ganancia:')).join(' · ') || value
}

function blockAborted(block: RecordValue): boolean {
  return record(block.observation).aborted === true
}

function record(value: unknown): RecordValue {
  return isRecord(value) ? value : {}
}

function isRecord(value: unknown): value is RecordValue {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function finiteNumber(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

function integer(value: unknown): number | null {
  return typeof value === 'number' && Number.isInteger(value) ? value : null
}

function decimal(value: number | null): string {
  return value === null ? '—' : value.toFixed(4)
}

function signed(value: number | null): string {
  return value === null ? '—' : `${value >= 0 ? '+' : ''}${value.toFixed(4)}`
}
