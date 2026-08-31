import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { ArrowLeft, Clock3, Download, FileJson, Play, SlidersHorizontal, Square } from 'lucide-react'

import {
  ApiError,
  cancelSweep,
  createSweep,
  estimateSweep,
  fetchSweepResult,
  fetchSweepStatus,
  type AxisRequest,
  type CatalogField,
  type CatalogMetric,
  type JobStatus,
  type JsonObject,
  type ScenarioPayload,
} from '@/api/client'
import { pollJobStatus } from '@/api/polling'
import { ApiErrorSummary, Badge, Button, EmptyState, InfoTip, Panel } from '@/components/panel'
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from '@/components/ui/accordion'
import { Progress } from '@/components/ui/progress'
import { Table, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import {
  type ActiveSweep,
  type CurveSnapshot,
  useDesignerStore,
} from '@/features/designer/scenarioStore'
import { cloneJson, isRecord, readTarget } from '@/features/shared/scenarioPaths'
import { isAbortError, useDebouncedValue } from '@/lib/async'
import { curveTraces, sweepSummaryRows } from '@/lib/curveData'
import {
  downloadCsv,
  downloadCurveSvg,
  downloadJson,
  safeFileName,
} from '@/lib/download'
import { formatNumber, metricRecord } from '@/lib/format'
import { CurvePlot } from '@/lib/plot'
import { downloadPlotPng } from '@/lib/plotExport'

import {
  curveMetricLabel,
  hasPhysicalDynamicVariation,
} from './recipes'

/* Chart props are intentionally memoized across polling-only updates. */
/* eslint-disable react-hooks/preserve-manual-memoization */

export type AnalysisMode = 'sensitivity' | 'temporal'

export function CurvesView({
  metrics,
  scenario,
  sweepableFields,
  onBackToExperiment,
  initialMode,
  initialBaseRunId,
}: {
  metrics: CatalogMetric[]
  scenario: ScenarioPayload
  sweepableFields: CatalogField[]
  onBackToExperiment: () => void
  initialMode?: AnalysisMode
  initialBaseRunId?: string
}) {
  const runs = useDesignerStore((state) => state.runs)
  const curves = useDesignerStore((state) => state.curves)
  const activeSweep = useDesignerStore((state) => state.activeSweep)
  const beginSweep = useDesignerStore((state) => state.beginSweep)
  const updateSweepStatus = useDesignerStore((state) => state.updateSweepStatus)
  const finishSweep = useDesignerStore((state) => state.finishSweep)
  const hydrateCurveResult = useDesignerStore((state) => state.hydrateCurveResult)
  const clearActiveSweep = useDesignerStore((state) => state.clearActiveSweep)
  const latestRun = runs.at(-1) ?? null
  const latestCurve = curves.at(-1) ?? null
  const requestedBaseRun = initialBaseRunId ? runs.find((run) => run.jobId === initialBaseRunId) ?? null : latestRun
  const initialBaseScenario = requestedBaseRun?.scenario ?? scenario
  const initialDynamicTargets = dynamicProfileTargets(initialBaseScenario)
  const initialAnalysisMode: AnalysisMode = initialMode === 'temporal' && initialDynamicTargets.length
    ? 'temporal'
    : 'sensitivity'
  const initialFields = sweepableFields.filter((field) => catalogFieldApplies(field, initialBaseScenario))
  const initialAxisField = initialFields.find((field) => field.key === 'channel.distance_km') ?? initialFields[0] ?? timeAxisField
  const initialRange = initialAnalysisMode === 'temporal'
    ? dynamicTimeRange(initialBaseScenario)
    : defaultFieldRange(initialAxisField, initialBaseScenario)
  const initialMetrics = metrics.filter((item) => item.key !== 'secure' && metricApplies(item, initialBaseScenario))
  const [baseId, setBaseId] = useState(requestedBaseRun ? `run:${requestedBaseRun.jobId}` : 'draft')
  const [analysisMode, setAnalysisMode] = useState<AnalysisMode>(initialAnalysisMode)
  const [axisTarget, setAxisTarget] = useState(initialAnalysisMode === 'temporal' ? 'time_s' : initialAxisField.key)
  const [metric, setMetric] = useState(initialMetrics.find((item) => item.key === 'qber')?.key ?? initialMetrics[0]?.key ?? initialDynamicTargets[0] ?? 'qber')
  const [start, setStart] = useState(initialRange.start)
  const [stop, setStop] = useState(initialRange.stop)
  const [steps, setSteps] = useState(initialRange.steps)
  const [scale, setScale] = useState<'linear' | 'log'>(initialRange.scale)
  const [repeats, setRepeats] = useState(1)
  const [seriesTarget, setSeriesTarget] = useState('')
  const [seriesValues, setSeriesValues] = useState('')
  const [graphElement, setGraphElement] = useState<HTMLElement | null>(null)
  const [resumeError, setResumeError] = useState<Error | null>(null)
  const [resumeVersion, setResumeVersion] = useState(0)
  const operation = useRef<{ generation: number; controller: AbortController; jobId: string | null } | null>(null)
  const generation = useRef(0)

  useEffect(() => () => {
    generation.current += 1
    operation.current?.controller.abort()
    operation.current = null
  }, [])

  const latestCurveNeedsHydration = Boolean(
    latestCurve && Object.keys(latestCurve.result).length === 0,
  )
  useEffect(() => {
    if (!latestCurve || !latestCurveNeedsHydration) return undefined
    const controller = new AbortController()
    void fetchSweepResult(latestCurve.jobId, controller.signal)
      .then((result) => {
        setResumeError(null)
        hydrateCurveResult(latestCurve.jobId, result)
      })
      .catch((error: unknown) => {
        if (!isAbortError(error)) {
          setResumeError(error instanceof Error ? error : new Error('No se pudo recuperar la curva persistida.'))
        }
      })
    return () => controller.abort()
  }, [hydrateCurveResult, latestCurve, latestCurveNeedsHydration])

  const baseRun = baseId.startsWith('run:') ? runs.find((run) => `run:${run.jobId}` === baseId) ?? latestRun : null
  const baseScenario = baseRun?.scenario ?? scenario
  const baseDigest = baseRun?.digest ?? 'draft'
  const baseLabel = baseRun ? `${baseRun.label} · ${baseRun.digest.slice(0, 10)}` : 'Borrador actual'
  const effectiveScenario = baseScenario
  const applicableFields = sweepableFields.filter((field) => catalogFieldApplies(field, effectiveScenario))
  const availableFields = analysisMode === 'temporal' ? [timeAxisField] : applicableFields
  const resolvedAxisTarget = availableFields.some((field) => field.key === axisTarget)
    ? axisTarget
    : availableFields[0]?.key ?? axisTarget
  const axisField = availableFields.find((field) => field.key === resolvedAxisTarget) ?? null
  const availableMetrics = metrics.filter((item) => item.key !== 'secure' && metricApplies(item, effectiveScenario))
  const dynamicTargets = dynamicProfileTargets(effectiveScenario)
  const outputOptions = analysisOutputs(availableMetrics, dynamicTargets, sweepableFields, analysisMode)
  const resolvedMetric = outputOptions.some((item) => item.key === metric)
    ? metric
    : outputOptions[0]?.key ?? metric
  const builderValidation = validateBuilder({ start, stop, steps, repeats, scale, axisField })
  const temporalVariationAvailable = analysisMode !== 'temporal'
    || hasPhysicalDynamicVariation(baseScenario, start, stop)
  const series = useMemo(
    () => analysisMode === 'sensitivity' && seriesTarget
      ? { target: seriesTarget, values: parseSeriesValues(seriesValues) }
      : null,
    [analysisMode, seriesTarget, seriesValues],
  )
  const validation = [
    ...builderValidation,
    ...(analysisMode === 'sensitivity' && seriesTarget && series?.values.length === 0 ? ['Introduce al menos un valor para la serie.'] : []),
    ...(!temporalVariationAvailable ? ['La ventana elegida no contiene variación física de los perfiles dinámicos.'] : []),
  ]
  const request = {
    scenario: effectiveScenario,
    axis: { target: resolvedAxisTarget, values: { start, stop, steps, scale } } satisfies AxisRequest,
    series,
    repeats,
  }
  const requestJson = JSON.stringify(request)
  const debouncedRequestJson = useDebouncedValue(requestJson, 500)
  const debouncedRequest = JSON.parse(debouncedRequestJson) as typeof request
  const estimate = useQuery({
    queryKey: ['sweep-estimate', debouncedRequestJson],
    queryFn: ({ signal }) => estimateSweep(debouncedRequest, signal),
    enabled: validation.length === 0,
    retry: false,
  })
  const estimateReady = debouncedRequestJson === requestJson
    && Boolean(estimate.data)
    && !estimate.isFetching
    && !estimate.isError

  const configureMode = (nextMode: AnalysisMode, nextScenario = baseScenario) => {
    const nextFields = sweepableFields.filter((field) => catalogFieldApplies(field, nextScenario))
    const nextDynamicTargets = dynamicProfileTargets(nextScenario)
    const effectiveMode = nextMode === 'temporal' && nextDynamicTargets.length === 0
      ? 'sensitivity'
      : nextMode
    const nextAxis = effectiveMode === 'temporal'
      ? timeAxisField
      : nextFields.find((field) => field.key === resolvedAxisTarget) ?? nextFields.find((field) => field.key === 'channel.distance_km') ?? nextFields[0] ?? timeAxisField
    const nextRange = effectiveMode === 'temporal'
      ? dynamicTimeRange(nextScenario)
      : defaultFieldRange(nextAxis, nextScenario)
    setAnalysisMode(effectiveMode)
    setAxisTarget(nextAxis.key)
    setStart(nextRange.start)
    setStop(nextRange.stop)
    setSteps(nextRange.steps)
    setScale(nextRange.scale)
    setSeriesTarget('')
    setSeriesValues('')
    const nextMetrics = metrics.filter((item) => item.key !== 'secure' && metricApplies(item, nextScenario))
    const nextOutputs = analysisOutputs(nextMetrics, nextDynamicTargets, sweepableFields, effectiveMode)
    if (!nextOutputs.some((output) => output.key === resolvedMetric)) setMetric(nextOutputs[0]?.key ?? 'qber')
  }

  const changeAxis = (nextTarget: string) => {
    const nextField = applicableFields.find((field) => field.key === nextTarget)
    setAxisTarget(nextTarget)
    if (!nextField) return
    const nextRange = defaultFieldRange(nextField, baseScenario)
    setStart(nextRange.start)
    setStop(nextRange.stop)
    setSteps(nextRange.steps)
    setScale(nextRange.scale)
  }

  const changeBase = (nextBaseId: string) => {
    const nextRun = nextBaseId.startsWith('run:') ? runs.find((run) => `run:${run.jobId}` === nextBaseId) ?? null : null
    const nextScenario = nextRun?.scenario ?? scenario
    setBaseId(nextBaseId)
    configureMode(analysisMode, nextScenario)
  }

  const sweepMutation = useMutation({
    mutationFn: async (): Promise<CurveSnapshot> => {
      operation.current?.controller.abort()
      clearActiveSweep()
      const requestGeneration = ++generation.current
      const controller = new AbortController()
      operation.current = { generation: requestGeneration, controller, jobId: null }
      const scenarioSnapshot = cloneJson(effectiveScenario)
      const finalRequest = { ...request, scenario: scenarioSnapshot }
      const created = await createSweep(finalRequest, controller.signal)
      ensureCurrentSweep(requestGeneration, generation.current)
      operation.current.jobId = created.job_id
      const active: ActiveSweep = {
        jobId: created.job_id,
        baseDigest,
        baseLabel,
        scenario: scenarioSnapshot,
        axis: finalRequest.axis,
        series: finalRequest.series,
        metric: resolvedMetric,
        repeats,
        startedAt: new Date().toISOString(),
        costEstimate: created.cost_estimate,
        status: null,
      }
      beginSweep(active)
      const status = await pollJobStatus((signal) => fetchSweepStatus(created.job_id, signal), {
        signal: controller.signal,
        onStatus: (snapshot) => {
          if (requestGeneration === generation.current) updateSweepStatus(snapshot)
        },
      })
      ensureCurrentSweep(requestGeneration, generation.current)
      const result = status.status === 'done' ? await fetchSweepResult(created.job_id, controller.signal) : null
      if (status.status !== 'done' || !result) throw new ApiError(status.error ?? `El sweep terminó con estado ${status.status}.`, 422, status.issues ?? [])
      return {
        jobId: created.job_id,
        baseDigest,
        baseLabel,
        scenario: scenarioSnapshot,
        axis: finalRequest.axis,
        series: finalRequest.series,
        metric: resolvedMetric,
        repeats,
        createdAt: new Date().toISOString(),
        result,
        costEstimate: active.costEstimate,
      }
    },
    onSuccess: (curve) => {
      finishSweep(curve)
      operation.current = null
      setResumeError(null)
    },
    onError: (error) => {
      const hasServerJob = Boolean(operation.current?.jobId || useDesignerStore.getState().activeSweep)
      operation.current = null
      if (!isAbortError(error)) {
        if (hasServerJob) setResumeError(error instanceof Error ? error : new Error('No se pudo consultar el sweep.'))
        else clearActiveSweep()
        if (hasServerJob) setResumeVersion((version) => version + 1)
      }
    },
  })

  const resumableSweepId = activeSweep && (!activeSweep.status || runningStates.has(activeSweep.status.status)) ? activeSweep.jobId : null
  useEffect(() => {
    if (!resumableSweepId || operation.current) return
    const stored = useDesignerStore.getState().activeSweep
    if (!stored || stored.jobId !== resumableSweepId) return
    const requestGeneration = ++generation.current
    const controller = new AbortController()
    operation.current = { generation: requestGeneration, controller, jobId: stored.jobId }
    const resume = async () => {
      try {
        const status = await pollJobStatus((signal) => fetchSweepStatus(stored.jobId, signal), { signal: controller.signal, onStatus: updateSweepStatus })
        ensureCurrentSweep(requestGeneration, generation.current)
        if (status.status === 'done') {
          const result = await fetchSweepResult(stored.jobId, controller.signal)
          finishSweep({
            jobId: stored.jobId,
            baseDigest: stored.baseDigest,
            baseLabel: stored.baseLabel,
            scenario: stored.scenario,
            axis: stored.axis,
            series: stored.series,
            metric: stored.metric,
            repeats: stored.repeats,
            createdAt: new Date().toISOString(),
            result,
            costEstimate: stored.costEstimate,
          })
        } else if (status.status !== 'cancelled') {
          throw new ApiError(status.error ?? `El sweep terminó con estado ${status.status}.`, 422, status.issues ?? [])
        }
      } catch (error) {
        if (!isAbortError(error)) {
          setResumeError(error instanceof Error ? error : new Error('No se pudo reanudar el sweep.'))
          if (!useDesignerStore.getState().activeSweep) clearActiveSweep()
        }
      } finally {
        if (operation.current?.generation === requestGeneration) operation.current = null
      }
    }
    void resume()
    return () => controller.abort()
  }, [clearActiveSweep, finishSweep, resumableSweepId, resumeVersion, updateSweepStatus])

  const cancel = useMutation({
    mutationFn: async () => {
      const stored = useDesignerStore.getState().activeSweep
      if (!stored) return null
      generation.current += 1
      operation.current?.controller.abort()
      operation.current = null
      return { stored, response: await cancelSweep(stored.jobId) }
    },
    onSuccess: (payload) => {
      if (!payload) return
      const status = payload.response.status ?? (payload.response.cancelled ? 'cancelled' : payload.response.cancellation_requested ? 'cancellation_requested' : payload.stored.status?.status ?? 'running')
      updateSweepStatus({ ...(payload.stored.status ?? { job_id: payload.stored.jobId, progress: { done: 0, total: 1 }, elapsed_s: 0 }), status })
      setResumeVersion((version) => version + 1)
    },
    onError: () => setResumeVersion((version) => version + 1),
  })

  const displayedCurve = latestCurve
  const rows = useMemo(() => displayedCurve && Array.isArray(displayedCurve.result.rows) ? displayedCurve.result.rows.filter(isRecord) : [], [displayedCurve])
  const summaryRows = useMemo(() => displayedCurve ? sweepSummaryRows(displayedCurve.result.summary) : [], [displayedCurve])
  const displayedMetric = displayedCurve?.metric ?? resolvedMetric
  const displayedAxis = displayedCurve?.axis.target ?? resolvedAxisTarget
  const displayedSeries = displayedCurve?.series?.target ?? ''
  const plotRows = useMemo(() => summaryRows.some((row) => `${displayedMetric}_mean` in row) ? summaryRows : rows, [displayedMetric, rows, summaryRows])
  const displayedBaseRun = displayedCurve ? runs.find((run) => run.digest === displayedCurve.baseDigest) ?? null : baseRun
  const basePointX = displayedBaseRun ? finiteNumber(readTarget(displayedBaseRun.scenario, displayedAxis)) : null
  const basePointY = displayedBaseRun ? finiteNumber(metricRecord(displayedBaseRun.status.result_summary ?? {})[displayedMetric]) : null
  const displayedOutputLabel = metrics.find((item) => item.key === displayedMetric)?.label_es
    ?? sweepableFields.find((field) => field.key === displayedMetric)?.label_es
    ?? curveMetricLabel(displayedMetric)
  const traces = useMemo(() => [
    ...curveTraces(plotRows, displayedAxis, displayedMetric, displayedSeries, displayedOutputLabel),
    ...(basePointX !== null && basePointY !== null ? [{
      x: [basePointX], y: [basePointY], mode: 'markers', name: 'Run de partida', type: 'scatter',
      marker: { color: '#f8fafc', line: { color: '#8b5cf6', width: 2 }, size: 11, symbol: 'diamond' },
    }] : []),
  ], [basePointX, basePointY, displayedAxis, displayedMetric, displayedOutputLabel, displayedSeries, plotRows])
  const status = activeSweep?.status ?? null
  const progress = status?.progress
  const progressPercent = progress && progress.total > 0 ? (100 * progress.done) / progress.total : 0
  const qberThreshold = finiteNumber(readTarget(displayedCurve?.scenario ?? effectiveScenario, 'post_processing.qber_abort_threshold'))
  const xField = displayedAxis === 'time_s' ? timeAxisField : sweepableFields.find((field) => field.key === displayedAxis)
  const yMetric = metrics.find((item) => item.key === displayedMetric)
  const yField = sweepableFields.find((field) => field.key === displayedMetric)
  const exportPayload = displayedCurve ? {
    schema_version: 1,
    kind: 'qkd_curve',
    generated_at: displayedCurve.createdAt,
    job_id: displayedCurve.jobId,
    base_digest: displayedCurve.baseDigest,
    base_label: displayedCurve.baseLabel,
    scenario: displayedCurve.scenario,
    axis: displayedCurve.axis,
    series: displayedCurve.series,
    metric: displayedCurve.metric,
    repeats: displayedCurve.repeats,
    cost_estimate: displayedCurve.costEstimate,
    result: displayedCurve.result,
  } : null
  const chartTitle = `${displayedOutputLabel} vs ${xField?.label_es ?? displayedAxis}`
  const chartXLabel = axisTitle(xField, displayedAxis)
  const chartYLabel = metricTitle(yMetric, yField, displayedMetric)

  return (
    <div className="min-w-0 space-y-5 p-4 sm:p-6">
      <header className="flex flex-col gap-3 border-b border-border pb-5 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <button
            className="mb-2 flex items-center gap-1 rounded-control px-1.5 py-1 -mx-1.5 text-xs text-slate-500 transition-colors hover:bg-white/5 hover:text-cyan"
            onClick={onBackToExperiment}
            type="button"
          >
            <ArrowLeft aria-hidden="true" size={13} /> Volver al experimento
          </button>
          <p className="text-2xs font-semibold uppercase tracking-eyebrow text-cyan">Estudio visual</p>
          <h1 className="mt-1 text-xl font-semibold tracking-tight text-white">Análisis y curvas</h1>
        </div>
        <Badge className="h-7 shrink-0 gap-1.5 px-3 font-normal text-slate-400" variant="outline">
          <span className="font-mono font-medium text-slate-200">{curves.length}</span> curva{curves.length === 1 ? '' : 's'} guardada{curves.length === 1 ? '' : 's'}
          <InfoTip
            label="Curvas guardadas"
            text="Cada curva conserva el run o draft que le sirvió de punto de partida, de modo que el barrido es reproducible."
          />
        </Badge>
      </header>

      <div className="grid min-w-0 gap-5 xl:grid-cols-[420px_minmax(0,1fr)]">
        <Panel className="min-w-0 overflow-hidden">
          <div className="border-b border-border bg-background/30 p-4">
            <p className="text-2xs font-semibold uppercase tracking-[0.12em] text-slate-500">Origen de datos</p>
            <SelectField label="Snapshot del experimento" onChange={changeBase} options={[{ value: 'draft', label: 'Borrador actual' }, ...runs.map((run) => ({ value: `run:${run.jobId}`, label: `${run.label} · ${run.digest.slice(0, 8)}` }))]} value={baseId} />
            <p className="mt-2 text-xs leading-5 text-slate-500">Se conserva íntegro. El análisis solo varía la dimensión que definas debajo.</p>
          </div>
          <div className="space-y-5 p-4">
            <fieldset>
              <legend className="text-2xs font-semibold uppercase tracking-[0.12em] text-slate-500">Tipo de análisis</legend>
              <div className="mt-2 grid grid-cols-2 gap-2">
                <ModeButton active={analysisMode === 'sensitivity'} description="Respuesta ante un parámetro" icon={<SlidersHorizontal size={15} />} label="Sensibilidad" onClick={() => configureMode('sensitivity')} />
                <ModeButton active={analysisMode === 'temporal'} description={dynamicTargets.length ? profileCountLabel(dynamicTargets.length) : 'Sin perfiles dinámicos'} disabled={!dynamicTargets.length} icon={<Clock3 size={15} />} label="Evolución" onClick={() => configureMode('temporal')} />
              </div>
            </fieldset>

            <section aria-labelledby="independent-variable-heading">
              <div className="flex items-center gap-2"><span className="flex h-5 w-5 items-center justify-center rounded-full bg-cyan/10 font-mono text-2xs text-cyan">1</span><h2 className="text-sm font-semibold text-white" id="independent-variable-heading">Dimensión de análisis</h2></div>
              <div className="mt-3 space-y-3 border-l border-border pl-3">
                {analysisMode === 'sensitivity' ? (
                  <>
                    <SelectField label="Variable independiente (eje X)" onChange={changeAxis} options={availableFields.map((field) => ({ value: field.key, label: fieldOptionLabel(field, effectiveScenario) }))} value={resolvedAxisTarget} />
                    {axisField ? <AxisDescription field={axisField} scenario={effectiveScenario} /> : null}
                  </>
                ) : (
                  <DynamicProfileSummary fields={sweepableFields} scenario={baseScenario} targets={dynamicTargets} />
                )}
                <fieldset>
                  <legend className="text-xs text-slate-500">Dominio de cálculo</legend>
                  <div className="mt-1 grid grid-cols-2 gap-2">
                    <NumberField label={analysisMode === 'temporal' ? 'Inicio [s]' : 'Inicio'} onChange={setStart} value={start} />
                    <NumberField label={analysisMode === 'temporal' ? 'Fin [s]' : 'Fin'} onChange={setStop} value={stop} />
                    <NumberField integer label="Puntos" max={101} min={2} onChange={setSteps} value={steps} />
                    <SelectField label="Escala" onChange={(value) => setScale(value as 'linear' | 'log')} options={[{ value: 'linear', label: 'Lineal' }, { value: 'log', label: 'Logarítmica' }]} value={scale} />
                  </div>
                </fieldset>
              </div>
            </section>

            <section aria-labelledby="output-heading">
              <div className="flex items-center gap-2"><span className="flex h-5 w-5 items-center justify-center rounded-full bg-violet/10 font-mono text-2xs text-violet">2</span><h2 className="text-sm font-semibold text-white" id="output-heading">Variable de respuesta</h2></div>
              <div className="mt-3 border-l border-border pl-3">
                <SelectField label="Resultado a representar (eje Y)" onChange={setMetric} options={outputOptions.map((item) => ({ value: item.key, label: `${item.kind === 'profile' ? 'Perfil efectivo' : 'Métrica'} · ${item.label}${item.unit ? ` [${item.unit}]` : ''}` }))} value={resolvedMetric} />
                {analysisMode === 'temporal' ? <p className="mt-2 text-xs leading-5 text-slate-500">Puedes representar una métrica simulada o inspeccionar directamente el valor efectivo de cualquiera de los perfiles configurados.</p> : null}
              </div>
            </section>

            <section aria-labelledby="precision-heading">
              <div className="flex items-center gap-2"><span className="flex h-5 w-5 items-center justify-center rounded-full bg-white/5 font-mono text-2xs text-slate-400">3</span><h2 className="text-sm font-semibold text-white" id="precision-heading">Precisión y comparación</h2></div>
              <div className="mt-3 space-y-3 border-l border-border pl-3">
                <NumberField integer label="Repeticiones por punto" max={50} min={1} onChange={setRepeats} value={repeats} />
                {analysisMode === 'sensitivity' ? (
                  <Accordion className="border-border bg-background/35" collapsible type="single">
                    <AccordionItem className="border-none" value="series">
                      <AccordionTrigger className="px-3 py-2.5 text-xs text-slate-300 hover:no-underline">Añadir serie comparativa</AccordionTrigger>
                      <AccordionContent className="space-y-2 border-t border-border pt-3">
                        <SelectField label="Segundo parámetro" onChange={setSeriesTarget} options={[{ value: '', label: 'Sin serie' }, ...applicableFields.filter((field) => field.key !== resolvedAxisTarget).map((field) => ({ value: field.key, label: fieldOptionLabel(field, effectiveScenario) }))]} value={seriesTarget} />
                        <label className="block"><span className="text-xs text-slate-500">Valores discretos separados por comas</span><input className={inputClass} disabled={!seriesTarget} onChange={(event) => setSeriesValues(event.target.value)} placeholder="0.6, 0.8, 0.95" value={seriesValues} /></label>
                      </AccordionContent>
                    </AccordionItem>
                  </Accordion>
                ) : null}
              </div>
            </section>

            <div className="rounded-control border border-cyan/20 bg-cyan/[0.04] px-3 py-2.5">
              <p className="text-sm text-slate-200"><span className="font-medium">{outputLabel(outputOptions, resolvedMetric)}</span> frente a <span className="font-medium">{axisField?.label_es ?? resolvedAxisTarget}</span></p>
              <p className="mt-1 text-xs text-slate-500">{steps} puntos · {repeatLabel(repeats)} · escenario sin modificaciones ocultas</p>
            </div>
            {validation.map((message) => <p className="text-xs text-danger" key={message}>{message}</p>)}
            <div className="border-y border-border py-3 text-xs">
              <div className="flex items-center justify-between gap-3"><span className="text-slate-500">Ejecuciones</span><span className="font-mono text-slate-200">{steps * repeats * Math.max(1, series?.values.length ?? 1)}</span></div>
              <div className="mt-1 flex items-center justify-between gap-3"><span className="text-slate-500">Cota estimada</span><span className="font-mono text-slate-200">{estimateReady && estimate.data ? `${estimate.data.total_pulse_events.toLocaleString('es-ES')} pulsos` : estimate.isFetching || debouncedRequestJson !== requestJson ? 'calculando…' : 'no disponible'}</span></div>
            </div>
            <div className="flex flex-wrap gap-2">
              <Button className="flex-1" disabled={sweepMutation.isPending || !estimateReady || validation.length > 0 || Boolean(activeSweep && runningStates.has(activeSweep.status?.status ?? 'queued'))} onClick={() => sweepMutation.mutate()} tone="primary" type="button"><Play aria-hidden="true" size={15} /> Ejecutar análisis · {steps} puntos</Button>
              <Button disabled={!activeSweep || !runningStates.has(activeSweep.status?.status ?? 'queued')} onClick={() => cancel.mutate()} tone="warning" type="button"><Square aria-hidden="true" size={14} /> Cancelar</Button>
            </div>
            {status ? (
              <div aria-live="polite" className="rounded-control border border-cyan/25 bg-cyan/[0.04] px-3 py-2.5">
                <div className="flex justify-between text-xs">
                  <span className="font-medium text-cyan">{statusLabel(status.status)}</span>
                  <span className="font-mono tabular-nums text-slate-400">{status.progress.done}/{status.progress.total}</span>
                </div>
                <Progress
                  aria-label={`Progreso del barrido: ${statusLabel(status.status)}`}
                  className="mt-2 h-1.5 bg-background"
                  value={progressPercent}
                />
              </div>
            ) : null}
            {sweepMutation.error && !isAbortError(sweepMutation.error) ? <ApiErrorSummary error={sweepMutation.error} /> : null}
            {estimate.error instanceof Error ? <ApiErrorSummary error={estimate.error} /> : null}
            {resumeError ? <ApiErrorSummary error={resumeError} /> : null}
          </div>
        </Panel>

        <div className="min-w-0 space-y-5">
          <Panel className="min-w-0 overflow-hidden">
            <div className="flex flex-col gap-3 border-b border-border px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <h2 className="text-sm font-semibold text-white">{displayedCurve ? `${displayedOutputLabel} frente a ${xField?.label_es ?? displayedAxis}` : 'Curva del experimento'}</h2>
                <p className="mt-1 text-xs text-slate-500">{displayedCurve ? `${displayedCurve.baseLabel} · ${repeatLabel(displayedCurve.repeats)} · job ${displayedCurve.jobId}` : 'Configura las variables y ejecuta el análisis para calcular la curva.'}</p>
              </div>
              <div aria-label="Exportar la curva" className="flex flex-wrap items-center gap-1 rounded-control border border-border bg-background/50 p-1" role="toolbar">
                <span className="px-1.5 text-2xs uppercase tracking-[0.08em] text-slate-600">Exportar</span>
                <Button disabled={!rows.length} onClick={() => downloadCsv(rows, `${safeFileName(displayedMetric)}-vs-${safeFileName(displayedAxis)}.csv`)} size="sm" tone="ghost" type="button"><Download aria-hidden="true" size={13} /> CSV</Button>
                <Button disabled={!rows.length} onClick={() => downloadCurveSvg(rows, displayedAxis, displayedMetric, { xLabel: xField?.label_es ?? displayedAxis, xUnit: xField?.unit ?? null, yLabel: displayedOutputLabel, yUnit: yMetric?.unit ?? yField?.unit ?? null })} size="sm" tone="ghost" type="button"><Download aria-hidden="true" size={13} /> SVG</Button>
                <Button disabled={!graphElement || !rows.length} onClick={() => graphElement && void downloadPlotPng(graphElement, `${safeFileName(displayedMetric)}-vs-${safeFileName(displayedAxis)}.png`)} size="sm" tone="ghost" type="button"><Download aria-hidden="true" size={13} /> PNG</Button>
                <Button disabled={!exportPayload} onClick={() => exportPayload && downloadJson(`${safeFileName(displayedMetric)}-sweep.json`, exportPayload)} size="sm" tone="ghost" type="button"><FileJson aria-hidden="true" size={13} /> JSON</Button>
              </div>
            </div>
            {rows.length ? (
              <div className="h-[430px] min-w-0 p-2" ref={setGraphElement}>
                <CurvePlot traces={traces} title={chartTitle} xLabel={chartXLabel} yLabel={chartYLabel} threshold={displayedMetric === 'qber' ? qberThreshold : null} />
              </div>
            ) : <div className="p-4"><EmptyState description="La gráfica mostrará valores finitos, bandas p05–p95 cuando haya repeticiones, el run de partida y el umbral QBER si procede." title="Aún no hay puntos calculados" /></div>}
          </Panel>
          {displayedCurve ? <CurveSummary curve={displayedCurve} label={displayedOutputLabel} rows={plotRows} /> : null}
          {rows.length ? <AccessibleCurveTable axisKey={displayedAxis} metricKey={displayedMetric} rows={plotRows} seriesKey={displayedSeries} /> : null}
        </div>
      </div>
    </div>
  )
}

const dataCellClass = 'whitespace-nowrap px-3 py-2 align-middle font-mono text-slate-300'
const inputClass = 'mt-1 h-9 w-full rounded-control border border-border bg-background px-3 font-mono text-xs text-white outline-none transition-[color,border-color,box-shadow] hover:border-border-strong focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/25 disabled:cursor-not-allowed disabled:opacity-40'
const runningStates = new Set<JobStatus['status']>(['queued', 'running', 'cancellation_requested'])

function SelectField({ label, options, value, onChange }: { label: string; options: Array<{ value: string; label: string }>; value: string; onChange: (value: string) => void }) {
  return <label className="block"><span className="text-xs text-slate-500">{label}</span><select className={inputClass} onChange={(event) => onChange(event.target.value)} value={value}>{options.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}</select></label>
}

function NumberField({ label, value, min, max, integer = false, onChange }: { label: string; value: number; min?: number; max?: number; integer?: boolean; onChange: (value: number) => void }) {
  return <label className="block"><span className="text-xs text-slate-500">{label}</span><input className={inputClass} max={max} min={min} onChange={(event) => onChange(integer ? Math.round(Number(event.target.value)) : Number(event.target.value))} step={integer ? 1 : 'any'} type="number" value={Number.isFinite(value) ? value : 0} /></label>
}

function AxisDescription({ field, scenario }: { field: CatalogField; scenario: ScenarioPayload }) {
  return <div className="border-l-2 border-cyan/40 bg-background/50 px-3 py-2 text-xs"><p className="text-slate-300">Actual <span className="font-mono text-white">{String(readTarget(scenario, field.key) ?? '—')} {field.unit ?? ''}</span></p><p className="mt-1 text-slate-500">Rango razonable {field.min ?? '−∞'}–{field.max ?? '∞'} {field.unit ?? ''} · escala {field.scale ?? 'lineal'} · bloque {field.key.split('.')[0]}</p>{field.effect_reason ? <p className="mt-1 text-warning">{field.effect_reason}</p> : null}</div>
}

function ModeButton({ active, description, disabled = false, icon, label, onClick }: { active: boolean; description: string; disabled?: boolean; icon: ReactNode; label: string; onClick: () => void }) {
  return (
    <button
      aria-pressed={active}
      className={`rounded-control border p-3 text-left outline-none transition-colors focus-visible:ring-3 focus-visible:ring-ring/25 disabled:cursor-not-allowed disabled:opacity-40 ${active ? 'border-cyan/60 bg-cyan/[0.08] text-cyan' : 'border-border bg-background/40 text-slate-400 hover:border-border-strong hover:text-slate-200'}`}
      disabled={disabled}
      onClick={onClick}
      type="button"
    >
      <span className="flex items-center gap-2 text-xs font-medium">{icon}{label}</span>
      <span className="mt-1 block text-2xs leading-4 text-slate-500">{description}</span>
    </button>
  )
}

function DynamicProfileSummary({ fields, scenario, targets }: { fields: CatalogField[]; scenario: ScenarioPayload; targets: string[] }) {
  return (
    <div className="rounded-control border border-violet/25 bg-violet/[0.04] p-3">
      <p className="text-xs font-medium text-violet">Eje X · Tiempo de evaluación</p>
      <ul className="mt-2 space-y-1.5">
        {targets.map((target) => {
          const field = fields.find((candidate) => candidate.key === target)
          const schedule = scenario.dynamic.parameter_schedules.find((candidate) => candidate.target === target)
          const profile = isRecord(schedule?.profile) ? schedule.profile : null
          return (
            <li className="flex items-center justify-between gap-3 text-xs" key={target}>
              <span className="truncate text-slate-300">{field?.label_es ?? target}</span>
              <span className="shrink-0 font-mono text-2xs text-slate-500">{profileKindLabel(profile?.kind)}</span>
            </li>
          )
        })}
      </ul>
    </div>
  )
}

function CurveSummary({ curve, label, rows }: { curve: CurveSnapshot; label: string; rows: JsonObject[] }) {
  const first = rows.find((row) => finiteNumber(row[curve.metric]) !== null || finiteNumber(row[`${curve.metric}_mean`]) !== null)
  const last = [...rows].reverse().find((row) => finiteNumber(row[curve.metric]) !== null || finiteNumber(row[`${curve.metric}_mean`]) !== null)
  const firstValue = first ? finiteNumber(first[`${curve.metric}_mean`] ?? first[curve.metric]) : null
  const lastValue = last ? finiteNumber(last[`${curve.metric}_mean`] ?? last[curve.metric]) : null
  return <Panel className="p-4"><h2 className="text-sm font-semibold text-white">Resumen descriptivo</h2><p className="mt-2 text-sm leading-6 text-slate-300">{firstValue === null || lastValue === null ? 'No hay suficientes valores finitos para resumir la serie.' : `En los puntos calculados, ${label} pasa de ${formatNumber(firstValue)} a ${formatNumber(lastValue)}. Esta variación describe el modelo simulado; no demuestra causalidad ni seguridad operacional.`}</p><p className="mt-2 text-xs text-slate-500">Procedencia: {curve.baseLabel} · {repeatLabel(curve.repeats)} · semillas disponibles en los datos exportados.</p></Panel>
}

function repeatLabel(count: number): string {
  return `${count} ${count === 1 ? 'repetición' : 'repeticiones'}`
}

function profileCountLabel(count: number): string {
  return `${count} ${count === 1 ? 'perfil activo' : 'perfiles activos'}`
}

export function AccessibleCurveTable({ rows, axisKey, metricKey, seriesKey }: { rows: JsonObject[]; axisKey: string; metricKey: string; seriesKey: string }) {
  const [page, setPage] = useState(0)
  const pageSize = 256
  const pageCount = Math.max(1, Math.ceil(rows.length / pageSize))
  const metricValue = (row: JsonObject) => row[`${metricKey}_mean`] ?? row[metricKey]
  const safePage = Math.min(page, pageCount - 1)
  const visibleRows = rows.slice(safePage * pageSize, (safePage + 1) * pageSize)
  const columns = [axisKey, ...(seriesKey ? [seriesKey] : []), metricKey, 'p05', 'p95']
  return (
    <Accordion className="border-border bg-surface shadow-panel" collapsible type="single">
      <AccordionItem className="border-none" value="table">
        <AccordionTrigger className="px-4 py-3 text-slate-300 hover:text-white hover:no-underline">
          Datos accesibles de la curva ({rows.length} filas; pagina {safePage + 1}/{pageCount})
        </AccordionTrigger>
        <AccordionContent className="px-0 pb-0">
          <div className="max-h-80 overflow-auto border-t border-border">
            <Table className="min-w-[520px] text-xs">
              <TableHeader className="sticky top-0 z-10 bg-raised">
                <TableRow className="border-border hover:bg-transparent">
                  {columns.map((column) => (
                    <TableHead className="h-9 px-3 text-2xs uppercase tracking-[0.08em] text-slate-500" key={column} scope="col">
                      {column}
                    </TableHead>
                  ))}
                </TableRow>
              </TableHeader>
              {/* Plain row/cell elements on purpose: this body renders up to
                  256 rows per page, and the styled wrappers run clsx +
                  tailwind-merge on every single cell. The chrome above still
                  uses the kit, so the look is identical. */}
              <tbody>
                {visibleRows.map((row, index) => (
                  <tr className="border-b border-border transition-colors hover:bg-white/[0.02]" key={`${String(row[axisKey])}-${safePage * pageSize + index}`}>
                    <td className={dataCellClass}>{String(row[axisKey] ?? '—')}</td>
                    {seriesKey ? <td className={dataCellClass}>{String(row[seriesKey] ?? '—')}</td> : null}
                    <td className={`${dataCellClass} text-white`}>{String(metricValue(row) ?? '—')}</td>
                    <td className={`${dataCellClass} text-slate-400`}>{String(row[`${metricKey}_p05`] ?? '—')}</td>
                    <td className={`${dataCellClass} text-slate-400`}>{String(row[`${metricKey}_p95`] ?? '—')}</td>
                  </tr>
                ))}
              </tbody>
            </Table>
          </div>
          {pageCount > 1 ? (
            <div className="flex items-center justify-between gap-3 border-t border-border px-3 py-2 text-xs text-slate-400">
              <span>Mostrando {safePage * pageSize + 1}-{Math.min(rows.length, (safePage + 1) * pageSize)} de {rows.length}</span>
              <span className="flex gap-2">
                <Button disabled={safePage === 0} onClick={() => setPage((value) => Math.max(0, value - 1))} size="sm" tone="neutral" type="button">Anterior</Button>
                <Button disabled={safePage + 1 >= pageCount} onClick={() => setPage((value) => Math.min(pageCount - 1, value + 1))} size="sm" tone="neutral" type="button">Siguiente</Button>
              </span>
            </div>
          ) : null}
        </AccordionContent>
      </AccordionItem>
    </Accordion>
  )
}

function validateBuilder({ start, stop, steps, repeats, scale, axisField }: { start: number; stop: number; steps: number; repeats: number; scale: 'linear' | 'log'; axisField: CatalogField | null }): string[] {
  const issues: string[] = []
  if (!axisField) issues.push('Elige un parámetro X efectivo y compatible.')
  if (!Number.isFinite(start) || !Number.isFinite(stop) || stop <= start) issues.push('El fin del rango debe ser mayor que el inicio.')
  if (scale === 'log' && start <= 0) issues.push('La escala logarítmica requiere un inicio mayor que cero.')
  if (!Number.isInteger(steps) || steps < 2 || steps > 101) issues.push('Usa entre 2 y 101 puntos.')
  if (!Number.isInteger(repeats) || repeats < 1 || repeats > 50) issues.push('Usa entre 1 y 50 repeticiones.')
  if (axisField?.min != null && start < axisField.min) issues.push(`El inicio está por debajo del mínimo ${axisField.min}.`)
  if (axisField?.max != null && stop > axisField.max) issues.push(`El fin supera el máximo ${axisField.max}.`)
  return issues
}

const timeAxisField: CatalogField = {
  key: 'time_s',
  label_es: 'Tiempo de evaluación',
  type: 'number',
  unit: 's',
  default: 0,
  min: 0,
  sweepable: true,
  dynamic: true,
  effect_status: 'active',
  effect_reason: 'Muestrea una agenda dinámica física dentro de la ventana temporal.',
}

function catalogFieldApplies(field: CatalogField, scenario: ScenarioPayload): boolean {
  return field.effect_status !== 'ignored' && field.effect_status !== 'unsupported' && includesScenarioValue(field.applicable_protocols, scenario.protocol.name) && includesScenarioValue(field.applicable_source_kinds, scenario.source.kind) && includesScenarioValue(field.applicable_channel_kinds, scenario.channel.kind)
}

function metricApplies(metric: CatalogMetric, scenario: ScenarioPayload): boolean {
  return includesScenarioValue(metric.applicable_protocols, scenario.protocol.name)
}

function includesScenarioValue(allowed: string[] | undefined, value: string): boolean {
  return !allowed?.length || allowed.includes(value)
}

function parseSeriesValues(value: string): Array<number | string | boolean | null> {
  return value.split(',').map((part) => part.trim()).filter(Boolean).map((part) => part === 'true' ? true : part === 'false' ? false : part === 'null' ? null : Number.isFinite(Number(part)) ? Number(part) : part)
}

function fieldOptionLabel(field: CatalogField, scenario: ScenarioPayload): string {
  return `${field.label_es}${field.unit ? ` [${field.unit}]` : ''} · actual ${String(readTarget(scenario, field.key) ?? '—')}`
}

function axisTitle(field: CatalogField | undefined, fallback: string): string {
  return `${field?.label_es ?? fallback}${field?.unit ? ` [${field.unit}]` : ''}`
}

function metricTitle(metric: CatalogMetric | undefined, field: CatalogField | undefined, fallback: string): string {
  const label = metric?.label_es ?? field?.label_es ?? curveMetricLabel(fallback)
  const unit = metric?.unit ?? field?.unit
  return `${label}${unit ? ` [${unit}]` : ''}`
}

type AnalysisOutput = {
  key: string
  kind: 'metric' | 'profile'
  label: string
  unit: string | null
}

function analysisOutputs(metrics: CatalogMetric[], targets: string[], fields: CatalogField[], mode: AnalysisMode): AnalysisOutput[] {
  const outputs: AnalysisOutput[] = metrics.map((metric) => ({
    key: metric.key,
    kind: 'metric',
    label: metric.label_es,
    unit: metric.unit,
  }))
  if (mode !== 'temporal') return outputs
  const existing = new Set(outputs.map((output) => output.key))
  for (const target of targets) {
    if (existing.has(target)) continue
    const field = fields.find((candidate) => candidate.key === target)
    outputs.push({ key: target, kind: 'profile', label: field?.label_es ?? target, unit: field?.unit ?? null })
  }
  return outputs
}

function outputLabel(outputs: AnalysisOutput[], key: string): string {
  return outputs.find((output) => output.key === key)?.label ?? curveMetricLabel(key)
}

function dynamicProfileTargets(scenario: ScenarioPayload): string[] {
  return [...new Set(scenario.dynamic.parameter_schedules
    .map((schedule) => typeof schedule.target === 'string' ? schedule.target : null)
    .filter((target): target is string => Boolean(target)))]
}

function dynamicTimeRange(scenario: ScenarioPayload): { start: number; stop: number; steps: number; scale: 'linear' } {
  const boundaries = scenario.dynamic.parameter_schedules.flatMap((schedule) => {
    const profile = isRecord(schedule.profile) ? schedule.profile : null
    if (!profile) return []
    return [finiteNumber(profile.start_s), finiteNumber(profile.end_s)].filter((value): value is number => value !== null)
  })
  const start = boundaries.length ? Math.min(...boundaries) : 0
  const maximum = boundaries.length ? Math.max(...boundaries) : 1
  return { start, stop: maximum > start ? maximum : start + 1, steps: 25, scale: 'linear' }
}

function defaultFieldRange(field: CatalogField, scenario: ScenarioPayload): { start: number; stop: number; steps: number; scale: 'linear' | 'log' } {
  const current = finiteNumber(readTarget(scenario, field.key)) ?? finiteNumber(field.default) ?? 0
  const minimum = finiteNumber(field.min)
  const maximum = finiteNumber(field.max)
  const scale = field.scale === 'log' && (minimum ?? current) > 0 ? 'log' : 'linear'
  if (minimum !== null && maximum !== null && maximum > minimum) {
    return { start: minimum, stop: maximum, steps: 25, scale }
  }
  if (scale === 'log') {
    const start = Math.max(minimum ?? 0, current > 0 ? current / 4 : field.step ?? 0.001)
    return { start, stop: maximum ?? Math.max(start * 100, current * 4), steps: 25, scale }
  }
  const start = minimum ?? (current === 0 ? 0 : Math.min(0, current / 2))
  const suggestedSpan = suggestedFieldSpan(field, current)
  const stop = maximum ?? Math.max(start + suggestedSpan, current > start ? current * 2 : start + suggestedSpan)
  return { start, stop, steps: 25, scale }
}

function suggestedFieldSpan(field: CatalogField, current: number): number {
  if (field.key === 'channel.distance_km') return 100
  if (field.key === 'scenario.pulses') return Math.max(8_192, current * 4)
  if (field.unit === 'dB' || field.unit === 'dB/km') return 10
  if (field.unit === 'Hz') return Math.max(1_000, Math.abs(current) * 2)
  if (field.unit === 'rad') return Math.max(0.00001, Math.abs(current) * 10)
  return Math.max((field.step ?? 0.05) * 20, Math.abs(current), 1)
}

function profileKindLabel(value: unknown): string {
  const labels: Record<string, string> = { constant: 'constante', linear: 'lineal', exponential: 'exponencial', piecewise: 'por tramos', sinusoidal: 'senoidal' }
  return typeof value === 'string' ? labels[value] ?? value : 'perfil'
}

function statusLabel(status: JobStatus['status']): string {
  const labels: { [key in JobStatus['status']]: string } = { queued: 'En cola', running: 'Calculando curva', cancellation_requested: 'Cancelación solicitada', cancelled: 'Cancelado', timed_out: 'Tiempo agotado', done: 'Completado', error: 'Error', interrupted: 'Interrumpido al reiniciar', expired: 'Expirado' }
  return labels[status]
}

function finiteNumber(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

function ensureCurrentSweep(expected: number, current: number): void {
  if (expected !== current) throw new DOMException('Stale sweep response', 'AbortError')
}
