import { useMemo, useState } from 'react'
import { Clock3, Trash2 } from 'lucide-react'

import type { ScenarioPayload } from '@/api/client'
import { Button } from '@/components/panel'
import { readTarget } from '@/features/shared/scenarioPaths'

import {
  buildTemporalSchedule,
  describeTemporalSchedule,
  temporalPatternOptions,
  type TemporalDirection,
  type TemporalDuration,
  type TemporalPatternId,
  type TemporalPhenomenon,
  type TemporalSeverity,
} from './temporalPatterns'

type TemporalPatternBuilderProps = {
  scenario: ScenarioPayload
  onChange: (target: string, value: unknown) => void
}

const phenomenonTargets: Record<TemporalPhenomenon, string> = {
  alignment: 'channel.polarization_rotation_y_rad',
  background: 'channel.background_count_rate_hz',
  error: 'channel.depolarizing_probability',
  eve: 'eavesdropper.intercept_probability',
  loss: 'channel.fixed_loss_db',
  timing: 'timing.clock_offset_s',
}

const patternLabels: Record<TemporalPatternId, string> = {
  burst: 'Pulso de ruido',
  degradation: 'Degradación gradual',
  drift: 'Deriva',
  recovery: 'Recuperación',
  stable: 'Estable',
}

const phenomenonOptions: Array<{ id: TemporalPhenomenon; label: string }> = [
  { id: 'loss', label: 'Pérdida' },
  { id: 'error', label: 'Error' },
  { id: 'alignment', label: 'Alineación' },
  { id: 'background', label: 'Fondo' },
  { id: 'timing', label: 'Timing' },
  { id: 'eve', label: 'Eve' },
]

const severityOptions: Array<{ id: TemporalSeverity; label: string }> = [
  { id: 'mild', label: 'Suave' },
  { id: 'moderate', label: 'Media' },
  { id: 'severe', label: 'Severa' },
]

const durationOptions: Array<{ id: TemporalDuration; label: string }> = [
  { id: 'short', label: 'Corta' },
  { id: 'medium', label: 'Media' },
  { id: 'long', label: 'Larga' },
]

const directionLabels: Record<TemporalDirection, string> = {
  decreasing: 'Bajando',
  increasing: 'Subiendo',
  spike: 'Pico',
}

export function TemporalPatternBuilder({ scenario, onChange }: TemporalPatternBuilderProps) {
  const [pattern, setPattern] = useState<TemporalPatternId>('stable')
  const [phenomenon, setPhenomenon] = useState<TemporalPhenomenon>('loss')
  const [severity, setSeverity] = useState<TemporalSeverity>('mild')
  const [duration, setDuration] = useState<TemporalDuration>('short')
  const [direction, setDirection] = useState<TemporalDirection>('increasing')
  const allowedDirections = useMemo<TemporalDirection[]>(
    () => (pattern === 'burst' ? ['spike'] : ['increasing', 'decreasing']),
    [pattern],
  )

  const safeDirection = allowedDirections.includes(direction) ? direction : allowedDirections[0]
  const currentValue = Number(readTarget(scenario, phenomenonTargets[phenomenon]) ?? 0)
  const schedule = useMemo(
    () =>
      buildTemporalSchedule({
        currentValue,
        direction: safeDirection,
        duration,
        pattern,
        phenomenon,
        severity,
      }),
    [currentValue, duration, pattern, phenomenon, safeDirection, severity],
  )
  const technicalDescription = describeTemporalSchedule(schedule)
  const activeScheduleCount = scenario.dynamic.parameter_schedules.length

  return (
    <section className="space-y-4">
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-5">
        <SelectControl
          label="Modo"
          onChange={(value) => setPattern(value as TemporalPatternId)}
          options={temporalPatternOptions.map((option) => ({
            id: option.id,
            label: patternLabels[option.id],
          }))}
          value={pattern}
        />
        <SelectControl
          label="Fenómeno"
          onChange={(value) => setPhenomenon(value as TemporalPhenomenon)}
          options={phenomenonOptions}
          value={phenomenon}
        />
        <SelectControl
          label="Severidad"
          onChange={(value) => setSeverity(value as TemporalSeverity)}
          options={severityOptions}
          value={severity}
        />
        <SelectControl
          label="Duración"
          onChange={(value) => setDuration(value as TemporalDuration)}
          options={durationOptions}
          value={duration}
        />
        <SelectControl
          label="Dirección"
          onChange={(value) => setDirection(value as TemporalDirection)}
          options={allowedDirections.map((item) => ({ id: item, label: directionLabels[item] }))}
          value={safeDirection}
        />
      </div>

      <div className="rounded-control border border-cyan/20 bg-cyan/5 p-3 text-sm text-slate-200" title={technicalDescription}>
        Varía <b className="font-medium text-white">{scheduleLabel(schedule.target)}</b> con perfil{' '}
        <span className="text-cyan">{profileLabel(schedule.profile.kind)}</span>.
      </div>

      <div className="flex flex-wrap justify-end gap-2">
        {activeScheduleCount > 0 ? (
          <Button onClick={() => onChange('dynamic.parameter_schedules', [])} tone="danger" type="button">
            <Trash2 aria-hidden="true" size={15} />
            Quitar variación
          </Button>
        ) : null}
        <Button onClick={() => onChange('dynamic.parameter_schedules', [schedule])} tone="primary" type="button">
          <Clock3 aria-hidden="true" size={15} />
          Aplicar patrón
        </Button>
      </div>
    </section>
  )
}

function SelectControl({
  label,
  options,
  value,
  onChange,
}: {
  label: string
  options: Array<{ id: string; label: string }>
  value: string
  onChange: (value: string) => void
}) {
  return (
    <label className="block">
      <span className="text-xs font-medium text-slate-400">{label}</span>
      <select
        className="mt-1.5 h-9 w-full rounded-control border border-border bg-background px-3 text-sm text-white outline-none transition-[color,border-color,box-shadow] hover:border-border-strong focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/25"
        onChange={(event) => onChange(event.target.value)}
        value={value}
      >
        {options.map((option) => (
          <option key={option.id} value={option.id}>
            {option.label}
          </option>
        ))}
      </select>
    </label>
  )
}

/** The backend profile kinds are English identifiers; the panel speaks Spanish. */
function profileLabel(kind: string): string {
  return ({ constant: 'constante', linear: 'lineal' } as Record<string, string>)[kind] ?? kind
}

function scheduleLabel(target: string): string {
  const labels: Record<string, string> = {
    'channel.background_count_rate_hz': 'fondo del canal',
    'channel.depolarizing_probability': 'error de canal',
    'channel.fixed_loss_db': 'pérdida fija',
    'channel.polarization_rotation_y_rad': 'alineación',
    'eavesdropper.intercept_probability': 'interceptación',
    'timing.clock_offset_s': 'offset de reloj',
  }
  return labels[target] ?? 'parámetro seleccionado'
}
