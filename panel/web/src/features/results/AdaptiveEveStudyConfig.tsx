import { FlaskConical, Gauge, Info } from 'lucide-react'

import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from '@/components/ui/accordion'

import type { AdaptiveEveStudyConfigValue } from './adaptiveEveStudyConfigModel'

export function AdaptiveEveStudyConfig({ value, onChange, disabled = false }: {
  value: AdaptiveEveStudyConfigValue
  onChange: (value: AdaptiveEveStudyConfigValue) => void
  disabled?: boolean
}) {
  const updateTraining = (field: 'episodes' | 'blocks_per_episode', raw: string) => onChange({
    ...value,
    training: { ...value.training, [field]: boundedInteger(raw, 1, field === 'episodes' ? 256 : 128) },
  })
  const updateEvaluation = (field: 'episodes' | 'blocks_per_episode', raw: string) => onChange({
    ...value,
    evaluation: { ...value.evaluation, [field]: boundedInteger(raw, 1, field === 'episodes' ? 128 : 128) },
  })
  const baselines = value.evaluation.baselines ?? {
    fixed_actions: 'all_compatible' as const,
    include_random_uniform: true,
    include_public_heuristic: true,
  }
  const updateBaselines = (next: typeof baselines) => onChange({
    ...value,
    evaluation: { ...value.evaluation, baselines: next },
  })

  return (
    <div className="mt-3 rounded-panel border border-violet-400/20 bg-violet-400/[0.04] p-3 sm:p-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div className="flex items-start gap-3">
          <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-control border border-violet-400/25 bg-violet-400/10 text-violet-200"><FlaskConical aria-hidden="true" size={16} /></span>
          <div>
            <p className="text-sm font-medium text-white">Entrenar, congelar y comparar</p>
            <p className="mt-1 text-xs leading-5 text-slate-400">La evaluación reutiliza las mismas semillas para todas las políticas y no actualiza la tabla Q.</p>
          </div>
        </div>
        <span className="inline-flex w-fit items-center gap-1.5 rounded-full border border-cyan/25 bg-cyan/[0.07] px-2.5 py-1 text-2xs font-semibold text-cyan">
          <Gauge aria-hidden="true" size={12} /> PREVISUALIZACIÓN RÁPIDA
        </span>
      </div>

      <p className="mt-3 flex items-start gap-2 rounded-control border border-border bg-background/45 px-3 py-2 text-2xs leading-5 text-slate-500">
        <Info aria-hidden="true" className="mt-0.5 shrink-0" size={13} />
        Estos valores rápidos son menores que los defaults científicos de la API (40×16 para entrenar y 30×16 para evaluar). Aumenta episodios para un estudio final.
      </p>

      <div className="mt-3 grid gap-3 lg:grid-cols-[0.7fr_1fr_1fr]">
        <fieldset className="rounded-control border border-border bg-background/35 p-3">
          <legend className="px-1 text-xs font-medium text-slate-300">Reproducibilidad</legend>
          <NumberField disabled={disabled} label="Semilla del estudio" max={2_147_483_647} min={0} onChange={(raw) => onChange({ ...value, experiment_seed: boundedInteger(raw, 0, 2_147_483_647) })} value={value.experiment_seed} />
        </fieldset>
        <fieldset className="rounded-control border border-border bg-background/35 p-3">
          <legend className="px-1 text-xs font-medium text-slate-300">Entrenamiento</legend>
          <div className="grid grid-cols-2 gap-2">
            <NumberField disabled={disabled} label="Episodios" max={256} min={1} onChange={(raw) => updateTraining('episodes', raw)} value={value.training.episodes} />
            <NumberField disabled={disabled} label="Bloques / episodio" max={128} min={1} onChange={(raw) => updateTraining('blocks_per_episode', raw)} value={value.training.blocks_per_episode} />
          </div>
        </fieldset>
        <fieldset className="rounded-control border border-border bg-background/35 p-3">
          <legend className="px-1 text-xs font-medium text-slate-300">Evaluación congelada</legend>
          <div className="grid grid-cols-2 gap-2">
            <NumberField disabled={disabled} label="Episodios" max={128} min={1} onChange={(raw) => updateEvaluation('episodes', raw)} value={value.evaluation.episodes} />
            <NumberField disabled={disabled} label="Bloques / episodio" max={128} min={1} onChange={(raw) => updateEvaluation('blocks_per_episode', raw)} value={value.evaluation.blocks_per_episode} />
          </div>
        </fieldset>
      </div>

      <Accordion className="mt-3 rounded-control border-border bg-background/35" collapsible type="single">
        <AccordionItem className="border-none" value="baselines">
          <AccordionTrigger className="px-3 py-2 text-xs text-slate-300 hover:no-underline">Comparadores incluidos</AccordionTrigger>
          <AccordionContent className="grid gap-3 border-t border-border px-3 py-3 sm:grid-cols-3">
            <label className="block text-xs text-slate-400">
              Estrategias fijas
              <select
                aria-label="Estrategias fijas de comparación"
                className="mt-1.5 h-9 w-full rounded-control border border-border bg-background px-2 text-xs text-white outline-none transition-[color,border-color,box-shadow] hover:border-border-strong focus-visible:border-violet-400 focus-visible:ring-3 focus-visible:ring-violet-400/25"
                disabled={disabled}
                onChange={(event) => updateBaselines({ ...baselines, fixed_actions: event.target.value === 'no_attack' ? ['no_attack'] : 'all_compatible' })}
                value={Array.isArray(baselines.fixed_actions) ? 'no_attack' : 'all'}
              >
                <option value="all">Todas las compatibles</option>
                <option value="no_attack">Solo sin ataque</option>
              </select>
            </label>
            <CheckField checked={baselines.include_random_uniform} disabled={disabled} label="Aleatoria uniforme" onChange={(checked) => updateBaselines({ ...baselines, include_random_uniform: checked })} />
            <CheckField checked={baselines.include_public_heuristic} disabled={disabled} label="Heurística pública" onChange={(checked) => updateBaselines({ ...baselines, include_public_heuristic: checked })} />
          </AccordionContent>
        </AccordionItem>
      </Accordion>
    </div>
  )
}

function NumberField({ label, value, min, max, disabled, onChange }: { label: string; value: number; min: number; max: number; disabled: boolean; onChange: (raw: string) => void }) {
  return <label className="block min-w-0"><span className="block truncate text-2xs text-slate-500" title={label}>{label}</span><input aria-label={label} className="mt-1.5 h-9 w-full min-w-0 rounded-control border border-border bg-background px-2 font-mono text-sm text-white focus:border-violet-400" disabled={disabled} max={max} min={min} onChange={(event) => onChange(event.target.value)} step={1} type="number" value={value} /></label>
}

function CheckField({ label, checked, disabled, onChange }: { label: string; checked: boolean; disabled: boolean; onChange: (checked: boolean) => void }) {
  return <label className="flex cursor-pointer items-center gap-2 rounded-control border border-border bg-background/45 px-3 py-2 text-xs text-slate-300"><input checked={checked} className="h-4 w-4 accent-violet-400" disabled={disabled} onChange={(event) => onChange(event.target.checked)} type="checkbox" />{label}</label>
}

function boundedInteger(raw: string, minimum: number, maximum: number): number {
  const value = Math.trunc(Number(raw))
  return Math.max(minimum, Math.min(maximum, Number.isFinite(value) ? value : minimum))
}
