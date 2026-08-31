import { useState } from 'react'
import { Plus, Trash2 } from 'lucide-react'

import type { CatalogField, JsonObject } from '@/api/client'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { isRecord } from '@/features/shared/scenarioPaths'
import { formatInputValue, parseInputValue } from '@/lib/format'

export function FieldControl({
  field,
  value,
  id,
  disabled = false,
  onChange,
}: {
  field: CatalogField
  value: unknown
  id: string
  disabled?: boolean
  onChange: (target: string, value: unknown) => void
}) {
  if (field.type === 'boolean') {
    return (
      <input
        checked={Boolean(value)}
        className="mt-2 h-4 w-4 accent-cyan"
        disabled={disabled}
        id={id}
        onChange={(event) => onChange(field.key, event.target.checked)}
        type="checkbox"
      />
    )
  }
  if (field.type === 'select' && field.options?.length) {
    return (
      <select
        className={controlClass}
        disabled={disabled}
        id={id}
        onChange={(event) => onChange(field.key, event.target.value)}
        value={formatInputValue(value)}
      >
        {field.options.map((option) => <option key={option} value={option}>{option}</option>)}
      </select>
    )
  }
  if (field.type === 'table') {
    return <DecoyTable disabled={disabled} id={id} onChange={(next) => onChange(field.key, next)} value={value} />
  }
  if (field.type === 'number_list' || field.type === 'string_list') {
    return (
      <ListInput
        disabled={disabled}
        id={id}
        numeric={field.type === 'number_list'}
        onChange={(next) => onChange(field.key, next)}
        value={value}
      />
    )
  }
  if (field.type === 'json' || field.type === 'schedule_list') {
    return <JsonEditor disabled={disabled} id={id} key={JSON.stringify(value)} onChange={(next) => onChange(field.key, next)} value={value} />
  }
  return (
    <NumberOrTextInput
      disabled={disabled}
      field={field}
      id={id}
      onChange={(next) => onChange(field.key, next)}
      value={value}
    />
  )
}

const controlClass = 'h-9 min-w-0 flex-1 rounded-control border border-border bg-background px-3 text-sm text-white outline-none transition-[color,border-color,box-shadow] hover:border-border-strong focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/25 disabled:cursor-not-allowed disabled:opacity-50'

const decoyCellClass = 'h-8 w-full rounded-control border border-border bg-background px-2 text-white outline-none transition-[color,border-color,box-shadow] hover:border-border-strong focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/25 disabled:cursor-not-allowed disabled:opacity-50'

function NumberOrTextInput({
  field,
  value,
  id,
  disabled,
  onChange,
}: {
  field: CatalogField
  value: unknown
  id: string
  disabled: boolean
  onChange: (value: unknown) => void
}) {
  const isNumber = field.type === 'number' || field.type === 'integer'
  const numericValue = typeof value === 'number' ? value : Number(value)
  const canSlide = isNumber && typeof field.min === 'number' && typeof field.max === 'number' && field.max > field.min && (field.scale !== 'log' || field.min > 0)

  return (
    <div className="min-w-0 flex-1 space-y-2">
      <input
        className={`${controlClass} w-full font-mono tabular-nums`}
        disabled={disabled}
        id={id}
        max={field.max ?? undefined}
        min={field.min ?? undefined}
        onChange={(event) => onChange(parseInputValue(event.target.value, field.type))}
        step={field.step ?? (field.type === 'integer' ? 1 : 'any')}
        type={isNumber ? 'number' : 'text'}
        value={formatInputValue(value)}
      />
      {canSlide ? (
        <div className="space-y-1">
          <input
            aria-label={`${field.label_es}: ajuste deslizante`}
            className="w-full cursor-pointer accent-cyan disabled:cursor-not-allowed disabled:opacity-50"
            disabled={disabled}
            max={sliderMax(field)}
            min={sliderMin(field)}
            onChange={(event) => onChange(valueFromSlider(Number(event.target.value), field))}
            step={field.scale === 'log' ? 0.01 : (field.step ?? 0.01)}
            type="range"
            value={valueToSlider(numericValue, field)}
          />
          {/* The bounds frame the slider's travel and the middle readout keeps
              the live value legible while dragging, when the number input above
              is often covered by the cursor. */}
          <div aria-hidden="true" className="flex items-baseline justify-between gap-2 font-mono text-2xs text-slate-600">
            <span>{compactNumber(field.min)}</span>
            <span className="text-cyan">{compactNumber(numericValue)}</span>
            <span>{compactNumber(field.max)}</span>
          </div>
        </div>
      ) : null}
    </div>
  )
}

/** Slider bounds and readouts need to fit three to a row inside a card column. */
function compactNumber(value: number | null | undefined): string {
  if (typeof value !== 'number' || !Number.isFinite(value)) return '—'
  if (value === 0) return '0'
  const absolute = Math.abs(value)
  if (absolute < 1e-3 || absolute >= 1e5) return value.toExponential(1)
  return String(Number(value.toPrecision(4)))
}

function ListInput({
  numeric,
  value,
  id,
  disabled,
  onChange,
}: {
  numeric: boolean
  value: unknown
  id: string
  disabled: boolean
  onChange: (value: Array<number | string>) => void
}) {
  const items = Array.isArray(value) ? value : []
  return (
    <input
      className={`${controlClass} font-mono`}
      disabled={disabled}
      id={id}
      onChange={(event) => {
        const parts = event.target.value.split(',').map((part) => part.trim()).filter(Boolean)
        onChange(numeric ? parts.map(Number) : parts)
      }}
      value={items.join(', ')}
    />
  )
}

function JsonEditor({
  value,
  id,
  disabled,
  onChange,
}: {
  value: unknown
  id: string
  disabled: boolean
  onChange: (value: unknown) => void
}) {
  const [text, setText] = useState(() => JSON.stringify(value, null, 2))
  const [error, setError] = useState<string | null>(null)

  return (
    <div className="min-w-0 flex-1">
      <textarea
        className="min-h-28 w-full rounded-control border border-border bg-background px-3 py-2 font-mono text-xs text-white outline-none transition-[color,border-color,box-shadow] hover:border-border-strong focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/25 disabled:opacity-50"
        disabled={disabled}
        id={id}
        onBlur={() => {
          try {
            onChange(JSON.parse(text))
            setError(null)
          } catch {
            setError('JSON inválido: revisa comas, comillas y llaves.')
          }
        }}
        onChange={(event) => setText(event.target.value)}
        value={text}
      />
      {error ? <p className="mt-1 text-xs text-danger">{error}</p> : null}
    </div>
  )
}

function DecoyTable({
  value,
  id,
  disabled,
  onChange,
}: {
  value: unknown
  id: string
  disabled: boolean
  onChange: (value: JsonObject[]) => void
}) {
  const rows = Array.isArray(value) ? value.filter(isRecord) : []
  const probabilitySum = rows.reduce((total, row) => total + Number(row.selection_probability ?? 0), 0)
  const updateRow = (index: number, key: string, nextValue: string | number) => {
    onChange(rows.map((row, rowIndex) => rowIndex === index ? { ...row, [key]: nextValue } : row))
  }

  return (
    <div aria-label="Intensidades decoy" className="min-w-0 flex-1 space-y-3" id={id}>
      <Table className="min-w-[500px] text-xs">
        <caption className="sr-only">Intensidades y probabilidades de selección decoy</caption>
        <TableHeader>
          <TableRow className="border-border hover:bg-transparent">
            <TableHead className="h-auto pb-2 text-2xs uppercase tracking-[0.08em] text-slate-500" scope="col">Nombre</TableHead>
            <TableHead className="h-auto pb-2 text-2xs uppercase tracking-[0.08em] text-slate-500" scope="col">μ</TableHead>
            <TableHead className="h-auto pb-2 text-2xs uppercase tracking-[0.08em] text-slate-500" scope="col">p</TableHead>
            <TableHead className="h-auto w-10 pb-2" scope="col"><span className="sr-only">Acciones</span></TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map((row, index) => (
            <TableRow className="border-border hover:bg-transparent" key={`${String(row.name)}-${index}`}>
              <TableCell className="py-2 pr-2 pl-0"><input aria-label={`Nombre intensidad ${index + 1}`} className={decoyCellClass} disabled={disabled} onChange={(event) => updateRow(index, 'name', event.target.value)} value={formatInputValue(row.name)} /></TableCell>
              <TableCell className="py-2 pr-2 pl-0"><input aria-label={`Fotones medios intensidad ${index + 1}`} className={`${decoyCellClass} font-mono`} disabled={disabled} min={0} onChange={(event) => updateRow(index, 'mean_photon_number', Number(event.target.value))} step="any" type="number" value={formatInputValue(row.mean_photon_number)} /></TableCell>
              <TableCell className="py-2 pr-2 pl-0"><input aria-label={`Probabilidad intensidad ${index + 1}`} className={`${decoyCellClass} font-mono`} disabled={disabled} max={1} min={0} onChange={(event) => updateRow(index, 'selection_probability', Number(event.target.value))} step={0.01} type="number" value={formatInputValue(row.selection_probability)} /></TableCell>
              <TableCell className="py-2 pl-0"><button aria-label={`Eliminar intensidad ${index + 1}`} className="flex h-8 w-8 items-center justify-center rounded-control border border-border text-slate-400 outline-none transition-colors hover:border-danger hover:text-danger focus-visible:ring-3 focus-visible:ring-ring/25 disabled:opacity-40" disabled={disabled} onClick={() => onChange(rows.filter((_, rowIndex) => rowIndex !== index))} type="button"><Trash2 aria-hidden="true" size={15} /></button></TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className={`font-mono text-xs ${Math.abs(probabilitySum - 1) < 1e-9 ? 'text-success' : 'text-warning'}`}>Suma p = {probabilitySum.toFixed(3)}</span>
        <button aria-label="Añadir intensidad decoy" className="flex h-8 items-center gap-2 rounded-control border border-border px-2 text-xs text-cyan hover:bg-cyan/10 disabled:opacity-40" disabled={disabled} onClick={() => onChange([...rows, { name: `decoy_${rows.length + 1}`, mean_photon_number: 0, selection_probability: 0 }])} type="button"><Plus aria-hidden="true" size={14} /> Añadir</button>
      </div>
    </div>
  )
}

function sliderMin(field: CatalogField): number {
  const minimum = field.min ?? 0
  return field.scale === 'log' ? Math.log10(minimum) : minimum
}

function sliderMax(field: CatalogField): number {
  const maximum = field.max ?? 1
  return field.scale === 'log' ? Math.log10(maximum) : maximum
}

function valueToSlider(value: number, field: CatalogField): number {
  const minimum = field.min ?? 0
  if (field.scale === 'log') return Math.log10(Math.max(value, minimum))
  return Number.isFinite(value) ? value : minimum
}

function valueFromSlider(value: number, field: CatalogField): number {
  const rawValue = field.scale === 'log' ? 10 ** value : value
  return field.type === 'integer' ? Math.round(rawValue) : rawValue
}
