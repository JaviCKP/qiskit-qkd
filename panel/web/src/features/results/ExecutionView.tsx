import { useCallback, useEffect, useRef, useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { AlertTriangle, BrainCircuit, Database, Download, Play, Square } from 'lucide-react'

import {
  ApiError,
  type AdaptiveEveRunConfig,
  type AdaptiveEveStudyCostEstimate,
  type AdaptiveEveStudyProgressPlan,
  type AdaptiveEveStudyRequest,
  cancelAdaptiveEveStudy,
  cancelRun,
  type CostEstimate,
  createAdaptiveEveStudy,
  createRun,
  estimateAdaptiveEveStudy,
  fetchAdaptiveEveStudyResult,
  fetchAdaptiveEveStudyStatus,
  fetchRunResult,
  fetchRunStatus,
  type JobStatus,
  type JsonObject,
  type ScenarioPayload,
} from '@/api/client'
import { pollJobStatus } from '@/api/polling'
import { ApiErrorSummary, Button, ConfirmPanel, Dialog, EmptyState, InfoTip, StatusBadge } from '@/components/panel'
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from '@/components/ui/accordion'
import { Progress } from '@/components/ui/progress'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import {
  type ActiveRun,
  type ExecutionMode,
  type RunSnapshot,
  useDesignerStore,
} from '@/features/designer/scenarioStore'
import { fieldHelp } from '@/features/experiment/fieldHelp'
import { cloneJson, isRecord } from '@/features/shared/scenarioPaths'
import { isAbortError } from '@/lib/async'
import { downloadCsv, downloadJson, safeFileName } from '@/lib/download'
import { formatNumber, metricRecord } from '@/lib/format'

import {
  resultPresentation,
  visibleResultTabs,
  type ResultPresentation,
  type ResultTab,
} from './resultSemantics'
import {
  ClassicalResultView,
  DecoyResultView,
  GenericStructuredResultView,
  ProvenanceResultView,
  SummaryDataView,
} from './StructuredResultViews'
import { AdaptiveEveResultView } from './AdaptiveEveResultView'
import {
  AdaptiveEveStudyConfig,
} from './AdaptiveEveStudyConfig'
import {
  type AdaptiveEveStudyConfigValue,
  hydrateAdaptiveEveStudyConfig,
} from './adaptiveEveStudyConfigModel'
import { AdaptiveEveStudyResultView } from './AdaptiveEveStudyResultView'

export type { RunSnapshot } from '@/features/designer/scenarioStore'

const runningStates = new Set<JobStatus['status']>(['queued', 'running', 'cancellation_requested'])

export function ExecutionView({
  scenario,
  costEstimate,
  currentDigest,
  validationBlocked = false,
  apiOffline = false,
}: {
  scenario: ScenarioPayload
  costEstimate?: CostEstimate
  currentDigest?: string | null
  validationBlocked?: boolean
  apiOffline?: boolean
}) {
  const persistedActiveRun = useDesignerStore.getState().activeRun
  const [label, setLabel] = useState('Ejecución principal')
  const [executionMode, setExecutionMode] = useState<ExecutionMode>(() => persistedActiveRun?.executionMode ?? 'standard')
  const [adaptiveBlocks, setAdaptiveBlocks] = useState(() => persistedActiveRun?.adaptiveEve?.blocks ?? 8)
  const [adaptiveExploration, setAdaptiveExploration] = useState(() => persistedActiveRun?.adaptiveEve?.initial_exploration_rate ?? 0.65)
  const [adaptivePolicySeed, setAdaptivePolicySeed] = useState(() => persistedActiveRun?.adaptiveEve?.policy_seed ?? scenario.seed)
  const [adaptiveStudy, setAdaptiveStudy] = useState<AdaptiveEveStudyConfigValue>(() => (
    hydrateAdaptiveEveStudyConfig(persistedActiveRun?.adaptiveEveStudy, scenario.seed)
  ))
  const [studyEstimate, setStudyEstimate] = useState<AdaptiveEveStudyCostEstimate | null>(null)
  const [studyEstimateError, setStudyEstimateError] = useState<Error | null>(null)
  const [studyEstimatePending, setStudyEstimatePending] = useState(false)
  const [studyEstimateKey, setStudyEstimateKey] = useState('')
  const [confirming, setConfirming] = useState(false)
  const [blockedAttempt, setBlockedAttempt] = useState(false)
  const [resumeVersion, setResumeVersion] = useState(0)
  const [resumeError, setResumeError] = useState<Error | null>(null)
  const [hydrationError, setHydrationError] = useState<Error | null>(null)
  const runs = useDesignerStore((state) => state.runs)
  const activeRun = useDesignerStore((state) => state.activeRun)
  const beginRun = useDesignerStore((state) => state.beginRun)
  const updateRunStatus = useDesignerStore((state) => state.updateRunStatus)
  const finishRun = useDesignerStore((state) => state.finishRun)
  const hydrateRunResult = useDesignerStore((state) => state.hydrateRunResult)
  const clearActiveRun = useDesignerStore((state) => state.clearActiveRun)
  const updateField = useDesignerStore((state) => state.updateField)
  const latestRun = runs.at(-1) ?? null
  const previousRun = runs.length > 1 ? runs.at(-2) ?? null : null
  const operation = useRef<{ generation: number; controller: AbortController; jobId: string | null } | null>(null)
  const submissionLocked = useRef(false)
  const generation = useRef(0)
  const requestRunRef = useRef<() => void>(() => undefined)
  const adaptiveEnabled = executionMode !== 'standard'
  const adaptiveTraceEnabled = executionMode === 'adaptive_eve'
  const adaptiveStudyEnabled = executionMode === 'adaptive_eve_study'
  const adaptiveSupported = scenario.protocol.name.toLowerCase() === 'bb84'
    && scenario.dynamic.parameter_schedules.length === 0
  const adaptiveConfig: AdaptiveEveRunConfig | null = adaptiveTraceEnabled
    ? {
        blocks: adaptiveBlocks,
        policy_seed: adaptivePolicySeed,
        initial_exploration_rate: adaptiveExploration,
      }
    : null
  const adaptiveStudyRequest: AdaptiveEveStudyRequest = {
    scenario,
    label: label.trim() || 'Estudio comparativo de EVE',
    ...adaptiveStudy,
  }
  const studyEstimateRequestKey = JSON.stringify({ scenario, adaptiveStudy })
  const currentStudyEstimate = studyEstimateKey === studyEstimateRequestKey ? studyEstimate : null
  const currentStudyEstimateError = studyEstimateKey === studyEstimateRequestKey ? studyEstimateError : null
  const currentStudyEstimatePending = adaptiveStudyEnabled
    && (studyEstimateKey !== studyEstimateRequestKey || studyEstimatePending)
  const displayedCostEstimate = adaptiveStudyEnabled
    ? currentStudyEstimate ?? undefined
    : adaptiveTraceEnabled && costEstimate
      ? scaleAdaptiveCost(costEstimate, adaptiveBlocks)
      : costEstimate

  useEffect(() => () => {
    generation.current += 1
    operation.current?.controller.abort()
    operation.current = null
  }, [])

  useEffect(() => {
    if (!adaptiveStudyEnabled || !adaptiveSupported) return undefined
    const controller = new AbortController()
    void Promise.resolve().then(async () => {
      if (controller.signal.aborted) return
      setStudyEstimateKey(studyEstimateRequestKey)
      setStudyEstimatePending(true)
      setStudyEstimateError(null)
      setStudyEstimate(null)
      try {
        const estimate = await estimateAdaptiveEveStudy(
          { scenario, ...adaptiveStudy },
          controller.signal,
        )
        setStudyEstimate(estimate)
      } catch (error) {
        if (!isAbortError(error)) {
          setStudyEstimateError(error instanceof Error ? error : new Error('No se pudo calcular el coste del estudio.'))
        }
      } finally {
        if (!controller.signal.aborted) setStudyEstimatePending(false)
      }
    })
    return () => controller.abort()
  }, [adaptiveStudy, adaptiveStudyEnabled, adaptiveSupported, scenario, studyEstimateRequestKey])

  const latestRunNeedsHydration = Boolean(
    latestRun && Object.keys(latestRun.result).length === 0,
  )
  useEffect(() => {
    if (!latestRun || !latestRunNeedsHydration) return undefined
    const controller = new AbortController()
    void fetchResultForMode(
      latestRun.jobId,
      controller.signal,
      latestRun.executionMode,
    )
      .then((result) => {
        setHydrationError(null)
        hydrateRunResult(latestRun.jobId, result)
      })
      .catch((error: unknown) => {
        if (!isAbortError(error)) {
          setHydrationError(error instanceof Error ? error : new Error('No se pudo recuperar el resultado persistido.'))
        }
      })
    return () => controller.abort()
  }, [hydrateRunResult, latestRun, latestRunNeedsHydration])

  useEffect(() => {
    const handleExternalRun = () => requestRunRef.current()
    window.addEventListener('qkd:request-run', handleExternalRun)
    return () => window.removeEventListener('qkd:request-run', handleExternalRun)
  }, [])

  const runMutation = useMutation({
    mutationFn: async (): Promise<RunSnapshot> => {
      operation.current?.controller.abort()
      clearActiveRun()
      const requestGeneration = ++generation.current
      const controller = new AbortController()
      const scenarioSnapshot = cloneJson(scenario)
      const startedAt = new Date().toISOString()
      operation.current = { generation: requestGeneration, controller, jobId: null }
      const runLabel = label.trim() || (adaptiveStudyEnabled ? 'Estudio comparativo de EVE' : 'Ejecución')
      let studyProgressPlan: AdaptiveEveStudyProgressPlan | null = null
      const created = adaptiveStudyEnabled
        ? await createAdaptiveEveStudy(
            { ...adaptiveStudyRequest, scenario: scenarioSnapshot, label: runLabel },
            controller.signal,
          ).then((value) => {
            studyProgressPlan = value.progress_plan
            return value
          })
        : await createRun(
            scenarioSnapshot,
            runLabel,
            controller.signal,
            adaptiveConfig,
          )
      ensureCurrentGeneration(requestGeneration, generation.current)
      operation.current.jobId = created.job_id
      const active: ActiveRun = {
        jobId: created.job_id,
        label: runLabel,
        digest: created.digest,
        scenario: scenarioSnapshot,
        startedAt,
        costEstimate: created.cost_estimate,
        status: null,
        executionMode,
        adaptiveEve: adaptiveConfig,
        adaptiveEveStudy: adaptiveStudyEnabled ? adaptiveStudy : null,
        studyProgressPlan,
      }
      beginRun(active)
      const status = await pollJobStatus(
        (signal) => adaptiveStudyEnabled
          ? fetchAdaptiveEveStudyStatus(created.job_id, signal)
          : fetchRunStatus(created.job_id, signal),
        {
        signal: controller.signal,
        onStatus: (snapshot) => {
          if (requestGeneration === generation.current) updateRunStatus(snapshot)
        },
        },
      )
      ensureCurrentGeneration(requestGeneration, generation.current)
      if (status.status !== 'done') {
        throw new ApiError(status.error ?? `La ejecución terminó con estado ${status.status}.`, 422, status.issues ?? [])
      }
      const result = await fetchResultForMode(
        created.job_id,
        controller.signal,
        executionMode,
      )
      ensureCurrentGeneration(requestGeneration, generation.current)
      return {
        jobId: created.job_id,
        label: active.label,
        digest: created.digest,
        scenario: scenarioSnapshot,
        seed: adaptiveStudyEnabled ? adaptiveStudy.experiment_seed : scenarioSnapshot.seed,
        startedAt,
        completedAt: new Date().toISOString(),
        status,
        result,
        costEstimate: active.costEstimate,
        executionMode,
        adaptiveEve: adaptiveConfig,
        adaptiveEveStudy: adaptiveStudyEnabled ? adaptiveStudy : null,
        studyProgressPlan,
      }
    },
    onSuccess: (snapshot) => {
      submissionLocked.current = false
      finishRun(snapshot)
      operation.current = null
      setResumeError(null)
    },
    onError: (error) => {
      submissionLocked.current = false
      const hasServerJob = Boolean(operation.current?.jobId || useDesignerStore.getState().activeRun)
      operation.current = null
      if (!isAbortError(error)) {
        if (hasServerJob) setResumeError(error instanceof Error ? error : new Error('No se pudo consultar el run.'))
        else clearActiveRun()
        if (hasServerJob) setResumeVersion((version) => version + 1)
      }
    },
  })

  const resumableRunId = activeRun && (!activeRun.status || runningStates.has(activeRun.status.status)) ? activeRun.jobId : null
  useEffect(() => {
    if (!resumableRunId || operation.current) return
    const stored = useDesignerStore.getState().activeRun
    if (!stored || stored.jobId !== resumableRunId) return
    const requestGeneration = ++generation.current
    const controller = new AbortController()
    operation.current = { generation: requestGeneration, controller, jobId: stored.jobId }
    const resume = async () => {
      try {
        const status = await pollJobStatus((signal) => stored.executionMode === 'adaptive_eve_study'
          ? fetchAdaptiveEveStudyStatus(stored.jobId, signal)
          : fetchRunStatus(stored.jobId, signal), {
          signal: controller.signal,
          onStatus: updateRunStatus,
        })
        ensureCurrentGeneration(requestGeneration, generation.current)
        if (status.status !== 'done') {
          if (status.status === 'cancelled') return
          throw new ApiError(status.error ?? `La ejecución terminó con estado ${status.status}.`, 422, status.issues ?? [])
        }
        const result = await fetchResultForMode(
          stored.jobId,
          controller.signal,
          stored.executionMode,
        )
        ensureCurrentGeneration(requestGeneration, generation.current)
        finishRun({
          jobId: stored.jobId,
          label: stored.label,
          digest: stored.digest,
          scenario: stored.scenario,
          seed: stored.executionMode === 'adaptive_eve_study'
            ? stored.adaptiveEveStudy?.experiment_seed ?? stored.scenario.seed
            : stored.scenario.seed,
          startedAt: stored.startedAt,
          completedAt: new Date().toISOString(),
          status,
          result,
          costEstimate: stored.costEstimate,
          executionMode: stored.executionMode ?? 'standard',
          adaptiveEve: stored.adaptiveEve ?? null,
          adaptiveEveStudy: stored.adaptiveEveStudy ?? null,
          studyProgressPlan: stored.studyProgressPlan ?? null,
        })
      } catch (error) {
        if (!isAbortError(error)) {
          setResumeError(error instanceof Error ? error : new Error('No se pudo reanudar la ejecución.'))
          // A status GET may fail after the backend accepted the job.  Keep
          // the job id so a later mount/visibility change can resume it.
          if (!useDesignerStore.getState().activeRun) clearActiveRun()
        }
      } finally {
        if (operation.current?.generation === requestGeneration) operation.current = null
      }
    }
    void resume()
    return () => controller.abort()
  }, [clearActiveRun, finishRun, resumableRunId, resumeVersion, updateRunStatus])

  const cancelMutation = useMutation({
    mutationFn: async () => {
      const current = useDesignerStore.getState().activeRun
      if (!current) return null
      generation.current += 1
      operation.current?.controller.abort()
      operation.current = null
      const response = current.executionMode === 'adaptive_eve_study'
        ? await cancelAdaptiveEveStudy(current.jobId)
        : await cancelRun(current.jobId)
      return { current, response }
    },
    onSuccess: (payload) => {
      if (!payload) return
      const status = payload.response.status ?? (payload.response.cancelled ? 'cancelled' : payload.response.cancellation_requested ? 'cancellation_requested' : payload.current.status?.status ?? 'running')
      updateRunStatus({
        ...(payload.current.status ?? {
          job_id: payload.current.jobId,
          progress: { done: 0, total: 1 },
          elapsed_s: 0,
        }),
        status,
      })
      setResumeVersion((version) => version + 1)
    },
    onError: () => {
      // The cancellation request may fail after the local poll was aborted.
      // Resume monitoring so the run never becomes stranded in the UI.
      setResumeVersion((version) => version + 1)
    },
  })

  const displayedStatus = activeRun?.status ?? null
  const progress = displayedStatus?.progress
  const progressPercent = progress && progress.total > 0 ? (100 * progress.done) / progress.total : 0
  const progressStatusLabel = displayedStatus && activeRun?.executionMode === 'adaptive_eve_study'
    ? studyProgressLabel(displayedStatus, activeRun.studyProgressPlan ?? null)
    : displayedStatus
      ? statusLabel(displayedStatus.status)
      : ''
  const draftChanged = Boolean(latestRun && currentDigest && latestRun.digest !== currentDigest)
  const requiresConfirmation = Boolean(displayedCostEstimate && (displayedCostEstimate.total_pulse_events >= 1_000_000 || displayedCostEstimate.warnings.length > 0))
  const studyEstimateBlocked = adaptiveStudyEnabled && (currentStudyEstimatePending || !currentStudyEstimate || Boolean(currentStudyEstimateError))
  const runIsActive = Boolean(activeRun && runningStates.has(activeRun.status?.status ?? 'queued'))
  const startRun = useCallback(() => {
    if (submissionLocked.current) return
    submissionLocked.current = true
    runMutation.mutate()
  }, [runMutation])
  const requestRun = useCallback(() => {
    if (submissionLocked.current || runMutation.isPending || runIsActive) return
    setResumeError(null)
    if (validationBlocked || apiOffline || (adaptiveEnabled && !adaptiveSupported) || studyEstimateBlocked) {
      setBlockedAttempt(true)
      return
    }
    setBlockedAttempt(false)
    if (requiresConfirmation) setConfirming(true)
    else startRun()
  }, [adaptiveEnabled, adaptiveSupported, apiOffline, requiresConfirmation, runIsActive, runMutation.isPending, startRun, studyEstimateBlocked, validationBlocked])
  useEffect(() => {
    requestRunRef.current = requestRun
  }, [requestRun])
  const runButtonLabel = runMutation.isPending
    ? 'Preparando…'
    : runIsActive
      ? 'Ejecutando…'
      : adaptiveStudyEnabled && currentStudyEstimatePending
        ? 'Calculando coste…'
        : 'Ejecutar experimento'
  const selectExecutionMode = (mode: ExecutionMode) => {
    if (mode !== 'standard' && !adaptiveSupported) return
    setExecutionMode(mode)
    setBlockedAttempt(false)
    if (mode !== 'standard') {
      if (scenario.post_processing.qber_sample_fraction <= 0) {
        updateField('post_processing.qber_sample_fraction', 0.25)
      }
      if (scenario.post_processing.qber_abort_threshold === null) {
        updateField('post_processing.qber_abort_threshold', 0.11)
      }
    }
  }

  return (
    <section aria-labelledby="execution-title" className="overflow-hidden rounded-panel border border-border bg-surface">
      <div className="border-b border-border px-4 py-4 sm:px-5">
        <div className="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
          <div>
            {/* Descriptive kicker like the sibling panels: the workflow stepper
                at the top of the page is what tracks position in the flow. */}
            <p className="text-2xs font-semibold uppercase tracking-eyebrow text-slate-500">Ejecución y coste</p>
            <div className="mt-1 flex items-center gap-1">
              <h2 className="text-base font-semibold text-white" id="execution-title">Ejecutar experimento</h2>
              <InfoTip label="Ejecutar experimento" text="La ejecución congela un snapshot; el draft seguirá siendo editable." />
            </div>
          </div>
          <div className="flex flex-col gap-2 sm:flex-row sm:items-end">
            <label className="block min-w-0 sm:w-64">
              <span className="flex items-center gap-1 text-xs text-slate-500">Etiqueta del run <InfoTip label="Etiqueta del run" text="Es el nombre con el que identificarás este snapshot en resultados y curvas." /></span>
              <input className="mt-1 h-10 w-full rounded-control border border-border bg-background px-3 text-sm text-white outline-none transition-[color,border-color,box-shadow] hover:border-border-strong focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/25" maxLength={120} onChange={(event) => setLabel(event.target.value)} value={label} />
            </label>
            <Button disabled={apiOffline || runMutation.isPending || runIsActive || studyEstimateBlocked} onClick={requestRun} tone="primary" type="button">
              <Play aria-hidden="true" size={16} /> {runButtonLabel}
            </Button>
            <Button disabled={!activeRun || !runningStates.has(activeRun.status?.status ?? 'queued') || cancelMutation.isPending} onClick={() => cancelMutation.mutate()} tone="warning" type="button">
              <Square aria-hidden="true" size={15} /> Cancelar
            </Button>
          </div>
        </div>
        <div className="mt-4 grid gap-2 sm:grid-cols-2" role="radiogroup" aria-label="Modo de ejecución">
          <button
            aria-checked={!adaptiveEnabled}
            className={`flex items-start gap-3 rounded-control border px-3 py-3 text-left transition-colors ${!adaptiveEnabled ? 'border-cyan/45 bg-cyan/[0.07]' : 'border-border bg-background/45 hover:border-border-strong'}`}
            disabled={runIsActive}
            onClick={() => selectExecutionMode('standard')}
            role="radio"
            type="button"
          >
            <Play aria-hidden="true" className={!adaptiveEnabled ? 'text-cyan' : 'text-slate-500'} size={17} />
            <span>
              <span className="block text-sm font-medium text-white">Simulación normal</span>
              <span className="mt-0.5 block text-xs leading-5 text-slate-500">Un único bloque con la configuración actual de EVE.</span>
            </span>
          </button>
          <button
            aria-checked={adaptiveEnabled}
            className={`flex items-start gap-3 rounded-control border px-3 py-3 text-left transition-colors ${adaptiveEnabled ? 'border-violet-400/45 bg-violet-400/[0.08]' : 'border-border bg-background/45 hover:border-border-strong'} disabled:cursor-not-allowed disabled:opacity-45`}
            disabled={runIsActive || !adaptiveSupported}
            onClick={() => selectExecutionMode('adaptive_eve')}
            role="radio"
            type="button"
          >
            <BrainCircuit aria-hidden="true" className={adaptiveEnabled ? 'text-violet-300' : 'text-slate-500'} size={18} />
            <span>
              <span className="block text-sm font-medium text-white">EVE adaptativa</span>
              <span className="mt-0.5 block text-xs leading-5 text-slate-500">Aprende entre bloques BB84 y cambia de estrategia según el resultado público.</span>
            </span>
          </button>
        </div>
        {!adaptiveSupported ? (
          <p className="mt-2 text-xs text-warning">EVE adaptativa requiere BB84 y un escenario sin curvas temporales.</p>
        ) : null}
        {adaptiveEnabled ? (
          <div aria-label="Tipo de ejecución adaptativa" className="mt-3 grid gap-2 rounded-control border border-border bg-background/45 p-1 sm:grid-cols-2" role="radiogroup">
            <button
              aria-checked={adaptiveTraceEnabled}
              className={`rounded-[6px] px-3 py-2 text-left transition-colors ${adaptiveTraceEnabled ? 'bg-raised text-white' : 'text-slate-400 hover:text-white'}`}
              disabled={runIsActive}
              onClick={() => selectExecutionMode('adaptive_eve')}
              role="radio"
              type="button"
            >
              <span className="block text-xs font-medium">Traza didáctica</span>
              <span className="mt-0.5 block text-2xs leading-4 text-slate-500">Explica cada ronda de una secuencia de aprendizaje.</span>
            </button>
            <button
              aria-checked={adaptiveStudyEnabled}
              className={`rounded-[6px] px-3 py-2 text-left transition-colors ${adaptiveStudyEnabled ? 'bg-violet-400/10 text-white' : 'text-slate-400 hover:text-white'}`}
              disabled={runIsActive}
              onClick={() => selectExecutionMode('adaptive_eve_study')}
              role="radio"
              type="button"
            >
              <span className="block text-xs font-medium">Estudio comparativo</span>
              <span className="mt-0.5 block text-2xs leading-4 text-slate-500">Entrena, congela y compara contra baselines con semillas comunes.</span>
            </button>
          </div>
        ) : null}
        {adaptiveTraceEnabled ? (
          <div className="mt-3 rounded-panel border border-violet-400/20 bg-violet-400/[0.04] p-3">
            <div className="grid gap-3 sm:grid-cols-3">
              <label className="block">
                <span className="text-xs font-medium text-slate-300">Rondas de aprendizaje</span>
                <input
                  aria-label="Rondas de aprendizaje"
                  className="mt-1.5 h-9 w-full rounded-control border border-border bg-background px-3 font-mono text-sm text-white focus:border-violet-400"
                  max={128}
                  min={1}
                  onChange={(event) => setAdaptiveBlocks(Math.max(1, Math.min(128, Math.trunc(Number(event.target.value) || 1))))}
                  step={1}
                  type="number"
                  value={adaptiveBlocks}
                />
              </label>
              <label className="block">
                <span className="text-xs font-medium text-slate-300">Semilla de la política</span>
                <input
                  aria-label="Semilla de la política"
                  className="mt-1.5 h-9 w-full rounded-control border border-border bg-background px-3 font-mono text-sm text-white focus:border-violet-400"
                  min={0}
                  onChange={(event) => setAdaptivePolicySeed(Math.max(0, Math.trunc(Number(event.target.value) || 0)))}
                  step={1}
                  type="number"
                  value={adaptivePolicySeed}
                />
              </label>
              <label className="block">
                <span className="text-xs font-medium text-slate-300">Exploración inicial</span>
                <input
                  aria-label="Exploración inicial"
                  className="mt-1.5 h-9 w-full rounded-control border border-border bg-background px-3 font-mono text-sm text-white focus:border-violet-400"
                  max={1}
                  min={0.05}
                  onChange={(event) => setAdaptiveExploration(Math.max(0.05, Math.min(1, Number(event.target.value) || 0.05)))}
                  step={0.05}
                  type="number"
                  value={adaptiveExploration}
                />
              </label>
            </div>
            <p className="mt-2 text-2xs leading-5 text-slate-500">
              Retroalimentación honesta: se revela el {(scenario.post_processing.qber_sample_fraction * 100).toLocaleString('es-ES', { maximumFractionDigits: 1 })} % de los bits sifted para estimar QBER. La primera activación configura un 25 % si el escenario no tenía muestra pública.
            </p>
          </div>
        ) : null}
        {adaptiveStudyEnabled ? (
          <AdaptiveEveStudyConfig disabled={runIsActive} onChange={setAdaptiveStudy} value={adaptiveStudy} />
        ) : null}
        <div className="mt-4 grid gap-3 rounded-panel border border-border bg-background/55 p-3 sm:grid-cols-2 xl:grid-cols-[0.9fr_0.9fr_0.9fr_1.45fr]">
          <label className="block">
            <span className="flex items-center gap-1 text-xs font-medium text-slate-300">Señales / pulsos <InfoTip label="Señales / pulsos" text={fieldHelp('scenario.pulses')} /></span>
            <input
              aria-label="Señales / pulsos"
              className="mt-1.5 h-10 w-full rounded-control border border-border bg-surface px-3 font-mono text-sm text-white outline-none transition-[color,border-color,box-shadow] hover:border-border-strong focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/25"
              min={1}
              onChange={(event) => updateField('scenario.pulses', Number(event.target.value))}
              step={1}
              type="number"
              value={scenario.pulses}
            />
          </label>
          <label className="block">
            <span className="flex items-center gap-1 text-xs font-medium text-slate-300">Semilla reproducible <InfoTip label="Semilla reproducible" text={fieldHelp('scenario.seed')} /></span>
            <input
              aria-label="Semilla reproducible"
              className="mt-1.5 h-10 w-full rounded-control border border-border bg-surface px-3 font-mono text-sm text-white outline-none transition-[color,border-color,box-shadow] hover:border-border-strong focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/25"
              min={0}
              onChange={(event) => updateField('scenario.seed', Number(event.target.value))}
              step={1}
              type="number"
              value={scenario.seed}
            />
          </label>
          <label className="block">
            <span className="flex items-center gap-1 text-xs font-medium text-slate-300">Reloj de emisión <InfoTip label="Reloj de emisión" text={fieldHelp('scenario.clock_rate_hz')} /></span>
            <input
              aria-label="Reloj de emisión"
              className="mt-1.5 h-10 w-full rounded-control border border-border bg-surface px-3 font-mono text-sm text-white outline-none transition-[color,border-color,box-shadow] hover:border-border-strong focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/25"
              min={1}
              onChange={(event) => updateField('scenario.clock_rate_hz', Number(event.target.value))}
              step="any"
              type="number"
              value={scenario.clock_rate_hz}
            />
          </label>
          <div className="rounded-control border border-border bg-surface/70 p-3">
            <label className="flex cursor-pointer items-start gap-3">
              <input
                checked={scenario.store_full_event_log}
                className="mt-0.5 h-4 w-4 accent-cyan"
                onChange={(event) => updateField('scenario.store_full_event_log', event.target.checked)}
                type="checkbox"
              />
              <span className="min-w-0">
                <span className="flex items-center gap-2 text-xs font-medium text-slate-200"><Database aria-hidden="true" className="text-cyan" size={14} /> Conservar todos los eventos <InfoTip label="Conservar todos los eventos" text={fieldHelp('scenario.store_full_event_log')} /></span>
                <span className="mt-1 block text-2xs leading-4 text-slate-500">Guarda cada muestra para inspección y descarga. Límite del panel: 20.000 eventos.</span>
              </span>
            </label>
            {!scenario.store_full_event_log ? (
              <label className="mt-3 flex items-center justify-between gap-3 border-t border-border pt-3 text-xs text-slate-400">
                <span className="flex items-center gap-1">Muestra representativa <InfoTip label="Muestra representativa" text={fieldHelp('scenario.event_sample_size')} /></span>
                <span className="flex items-center gap-2">
                  <input
                    aria-label="Tamaño de la muestra de eventos"
                    className="h-8 w-24 rounded-control border border-border bg-background px-2 text-right font-mono text-white outline-none transition-[color,border-color,box-shadow] hover:border-border-strong focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/25"
                    max={200}
                    min={0}
                    onChange={(event) => updateField('scenario.event_sample_size', Number(event.target.value))}
                    step={1}
                    type="number"
                    value={scenario.event_sample_size}
                  />
                  <span>eventos</span>
                </span>
              </label>
            ) : (
              <p className="mt-3 border-t border-warning/20 pt-3 text-2xs text-warning">El coste de memoria crece con cada pulso.</p>
            )}
          </div>
        </div>
        <div className="mt-3 flex flex-wrap gap-x-5 gap-y-1 text-xs text-slate-500">
          <span>Semilla <b className="font-mono font-normal text-slate-300">{scenario.seed}</b></span>
          <span>Coste <b className="font-mono font-normal text-slate-300">{displayedCostEstimate ? `${displayedCostEstimate.total_pulse_events.toLocaleString('es-ES')} pulsos` : 'calculando'}</b></span>
          <span>Backend <b className="font-mono font-normal text-slate-300">{displayedCostEstimate?.backend ?? '—'}</b></span>
          {adaptiveStudyEnabled && currentStudyEstimate ? <span>Políticas <b className="font-mono font-normal text-slate-300">{currentStudyEstimate.policy_count}</b></span> : null}
        </div>
        {currentStudyEstimateError ? <ApiErrorSummary error={currentStudyEstimateError} recoveryHint="Reduce episodios o revisa los comparadores del estudio." /> : null}
        {apiOffline ? <p className="mt-3 text-sm text-warning" role="status">La API no está disponible: ejecutarás cuando vuelva la conexión.</p> : null}
        {validationBlocked ? <p className="mt-3 text-sm text-danger">Corrige los errores de validación antes de ejecutar.</p> : null}
        {blockedAttempt && validationBlocked ? (
          <p className="mt-3 rounded-control border border-danger/40 bg-danger/5 px-3 py-2 text-sm text-danger" role="alert">
            No se puede ejecutar todavía: corrige los campos marcados y vuelve a intentarlo.
          </p>
        ) : null}
        {blockedAttempt && studyEstimateBlocked && !validationBlocked ? (
          <p className="mt-3 rounded-control border border-warning/40 bg-warning/5 px-3 py-2 text-sm text-warning" role="alert">
            Espera a que el servidor valide el coste del estudio antes de ejecutarlo.
          </p>
        ) : null}
        {confirming && displayedCostEstimate ? (
          <Dialog
            description={`${displayedCostEstimate.total_pulse_events.toLocaleString('es-ES')} pulsos y hasta ${displayedCostEstimate.estimated_max_shots.toLocaleString('es-ES')} shots. ${displayedCostEstimate.warnings.join(' ')}`}
            onClose={() => setConfirming(false)}
            open
            title="Confirmar ejecución"
          >
            <ConfirmPanel
              confirmLabel="Ejecutar con esta cota"
              description={`${displayedCostEstimate.total_pulse_events.toLocaleString('es-ES')} pulsos y hasta ${displayedCostEstimate.estimated_max_shots.toLocaleString('es-ES')} shots. ${displayedCostEstimate.warnings.join(' ')}`}
              onCancel={() => setConfirming(false)}
              onConfirm={() => { setConfirming(false); startRun() }}
              pending={runMutation.isPending}
              title="Trabajo de coste elevado"
            />
          </Dialog>
        ) : null}
        {displayedStatus ? (
          <div aria-live="polite" className="mt-4 rounded-control border border-cyan/25 bg-cyan/[0.04] px-3 py-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
              <span className="truncate font-mono text-slate-300">{displayedStatus.job_id}</span>
              <span className="flex shrink-0 items-center gap-2 text-slate-400">
                <span className="font-medium text-cyan">{progressStatusLabel}</span>
                <span aria-hidden="true" className="text-slate-700">·</span>
                <span className="font-mono tabular-nums">{displayedStatus.elapsed_s.toFixed(2)} s</span>
                <span aria-hidden="true" className="text-slate-700">·</span>
                <span className="font-mono tabular-nums">{Math.round(progressPercent)} %</span>
              </span>
            </div>
            <div aria-label={`Progreso ${Math.round(progressPercent)} %`} className="mt-2 h-1.5 overflow-hidden rounded-full bg-background" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(progressPercent)}>
              <div className="h-full rounded-full bg-gradient-to-r from-cyan/70 to-cyan transition-[width] duration-300 ease-emphasis" style={{ width: `${progressPercent}%` }} />
            </div>
          </div>
        ) : null}
        {runMutation.error && !isAbortError(runMutation.error) ? <ApiErrorSummary error={runMutation.error} /> : null}
        {resumeError ? <ApiErrorSummary error={resumeError} /> : null}
        {hydrationError ? <ApiErrorSummary error={hydrationError} recoveryHint="El job puede haber caducado; guarda los resultados importantes en la biblioteca." /> : null}
        {cancelMutation.error ? <ApiErrorSummary error={cancelMutation.error} /> : null}
      </div>

      {latestRun ? (
        <div className="p-4 sm:p-5">
          {draftChanged ? (
            <div className="mb-4 flex gap-3 rounded-control border border-warning/30 bg-warning/5 px-3 py-2.5 text-sm text-warning">
              <AlertTriangle aria-hidden="true" className="mt-0.5 shrink-0" size={16} />
              <p>Hay cambios sin ejecutar. El resultado mostrado pertenece al snapshot <span className="font-mono">{latestRun.digest.slice(0, 12)}</span>, no al draft actual.</p>
            </div>
          ) : null}
          <ResultDetails latestRun={latestRun} previousRun={previousRun} />
        </div>
      ) : (
        <div className="p-4 sm:p-5">
          <EmptyState description="Al ejecutar se guardarán escenario, digest, semilla, hora, coste y resultado como un snapshot inmutable." title="Todavía no hay runs en este experimento" />
        </div>
      )}
    </section>
  )
}

function ensureCurrentGeneration(expected: number, current: number): void {
  if (expected !== current) throw new DOMException('Stale run response', 'AbortError')
}

export function ResultDetails({ latestRun, previousRun }: { latestRun: RunSnapshot; previousRun: RunSnapshot | null }) {
  const [activeTab, setActiveTab] = useState<ResultTab>('summary')
  const summary = latestRun.status.result_summary ?? {}
  const previousSummary = previousRun?.status.result_summary ?? null
  const presentation = resultPresentation(summary)
  const tabs = visibleResultTabs(latestRun.result, summary)
  const selectedTab = tabs.includes(activeTab) ? activeTab : tabs[0]
  if (latestRun.executionMode === 'adaptive_eve_study') {
    if (!isAdaptiveEveStudyResultValue(latestRun.result)) {
      return <EmptyState description="El resultado del estudio no está disponible o pertenece a una versión incompatible." title="No se pudo leer el estudio comparativo" />
    }
    return (
      <div>
        <div className="mb-4 flex flex-col gap-3 md:flex-row md:items-start md:justify-between">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="text-base font-semibold text-white">{latestRun.label}</h3>
              <span className="rounded-full border border-violet-400/35 bg-violet-400/10 px-2 py-0.5 text-2xs font-semibold text-violet-200">ESTUDIO EVE</span>
            </div>
            <p className="mt-1 font-mono text-xs text-slate-500">{latestRun.digest.slice(0, 16)} · seed {latestRun.seed} · {formatTimestamp(latestRun.completedAt)}</p>
          </div>
          <p className="break-all text-xs text-slate-500">job <span className="font-mono text-slate-300">{latestRun.jobId}</span></p>
        </div>
        <AdaptiveEveStudyResultView value={latestRun.result as unknown as import('@/api/client').AdaptiveEveStudyResult} />
      </div>
    )
  }
  if (latestRun.executionMode === 'adaptive_eve') {
    const diagnostics = isRecord(latestRun.result.diagnostics)
      ? latestRun.result.diagnostics as JsonObject
      : latestRun.result
    return (
      <div>
        <div className="mb-4 flex flex-col gap-3 md:flex-row md:items-start md:justify-between">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="text-base font-semibold text-white">{latestRun.label}</h3>
              <span className="rounded-full border border-violet-400/35 bg-violet-400/10 px-2 py-0.5 text-2xs font-semibold text-violet-200">EVE ADAPTATIVA</span>
            </div>
            <p className="mt-1 font-mono text-xs text-slate-500">
              {latestRun.digest.slice(0, 16)} · seed {latestRun.seed} · {formatTimestamp(latestRun.completedAt)}
            </p>
          </div>
          <p className="text-xs text-slate-500">job <span className="font-mono text-slate-300">{latestRun.jobId}</span></p>
        </div>
        <AdaptiveEveResultView value={diagnostics} />
      </div>
    )
  }

  return (
    <div>
      <div className="flex flex-col gap-3 md:flex-row md:items-start md:justify-between">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-base font-semibold text-white">{latestRun.label}</h3>
            <StatusBadge summary={summary} />
          </div>
          <p className="mt-1 font-mono text-xs text-slate-500">
            {latestRun.digest.slice(0, 16)} · seed {latestRun.seed} · {formatTimestamp(latestRun.completedAt)}
          </p>
        </div>
        <p className="text-xs text-slate-500">job <span className="font-mono text-slate-300">{latestRun.jobId}</span></p>
      </div>
      <ResultMetricGrid current={summary} previous={previousSummary} />
      <SignalFunnel summary={summary} />
      <ResultInterpretation presentation={presentation} result={latestRun.result} summary={summary} />
      <Tabs
        className="mt-5 gap-0"
        onValueChange={(next) => setActiveTab(next as ResultTab)}
        value={selectedTab}
      >
        <TabsList
          aria-label="Secciones del resultado"
          className="h-auto w-full flex-wrap justify-start gap-1 rounded-none border-b border-border bg-transparent p-0 group-data-horizontal/tabs:h-auto"
          variant="line"
        >
          {tabs.map((tab) => (
            <TabsTrigger
              className="-mb-px flex-none rounded-none border-b-2 border-transparent! px-3 py-2 text-sm font-medium text-slate-400 after:hidden hover:border-border-strong hover:text-white data-active:border-cyan! data-active:bg-transparent data-active:text-cyan"
              key={tab}
              value={tab}
            >
              {tabLabel(tab)}
            </TabsTrigger>
          ))}
        </TabsList>
        {tabs.map((tab) => (
          <TabsContent className="mt-4" key={tab} value={tab}>
            {renderResultTab(
              tab,
              latestRun.result,
              summary,
              latestRun.label,
              latestRun.scenario.store_full_event_log,
            )}
          </TabsContent>
        ))}
      </Tabs>
    </div>
  )
}

function ResultMetricGrid({ current, previous }: { current: JsonObject; previous: JsonObject | null }) {
  const metrics = metricRecord(current)
  const previousMetrics = previous ? metricRecord(previous) : {}
  const presentation = resultPresentation(current)
  const previousPresentation = previous ? resultPresentation(previous) : null
  const cards = [
    metricCard('Detecciones', metrics.detected, previousMetrics.detected),
    metricCard('Bits sifted', metrics.sifted, previousMetrics.sifted),
    metricCard('Errores', metrics.errors, previousMetrics.errors),
    {
      label: 'QBER',
      value: presentation.qberDefined ? `${formatNumber(presentation.qberValue)} (n=${presentation.sampleSize})` : `No definido (n=${presentation.sampleSize})`,
      delta: interpretableDelta(presentation.qberValue, previousPresentation?.qberValue ?? null),
    },
    metricCard('Ganancia', metrics.gain, previousMetrics.gain),
    metricCard('Tasa sifted', metrics.sifted_key_rate_bps, previousMetrics.sifted_key_rate_bps, 'bit/s'),
    {
      label: 'Tasa secreta estimada',
      value: estimatedRateLabel(presentation),
      delta: interpretableDelta(presentation.rateEstimateBps, previousPresentation?.rateEstimateBps ?? null),
    },
    metricCard('Pérdida', metrics.loss_db, previousMetrics.loss_db, 'dB'),
  ]
  if (presentation.assessment?.protocol === 'e91' || presentation.observedChshS !== null) {
    cards.push({
      label: 'CHSH observado',
      value: presentation.observedChshS === null ? 'No definido' : `${formatNumber(presentation.observedChshS)} (${presentation.chshSampleSize === null ? 'n no disponible' : `n=${presentation.chshSampleSize}`})`,
      delta: interpretableDelta(presentation.observedChshS, previousPresentation?.observedChshS ?? null),
    })
  }
  return (
    <div className="mt-4 grid grid-cols-2 overflow-hidden rounded-panel border border-border bg-background/40 sm:grid-cols-4 xl:grid-cols-8">
      {cards.map((card) => (
        <article className="min-w-0 border-b border-r border-border p-3 transition-colors last:border-r-0 hover:bg-white/[0.02] sm:[&:nth-last-child(-n+4)]:border-b-0 xl:border-b-0" key={card.label}>
          <p className="flex items-center gap-1 text-2xs text-slate-500">{card.label}<InfoTip label={card.label} text={resultMetricHelp(card.label)} /></p>
          <p className="mt-1 break-words font-mono text-sm font-medium tabular-nums text-white">{card.value}</p>
          {/* Direction only, never green/red: whether "up" is good depends on
              the metric (a rising QBER is bad, a rising key rate is good). */}
          {card.delta !== null ? (
            <p className="mt-1 font-mono text-2xs tabular-nums text-slate-500" title="Diferencia frente al run anterior">
              {card.delta > 0 ? '▲' : card.delta < 0 ? '▼' : 'Δ'} {formatNumber(Math.abs(card.delta))}
            </p>
          ) : null}
        </article>
      ))}
    </div>
  )
}

/**
 * Retention funnel across the protocol stages. Stages are an ordered sequence
 * of one quantity, so they wear a single-hue ordinal ramp (light→dark,
 * validated for visible step gaps against the panel surface) rather than
 * categorical hues — five unrelated colours would imply five unrelated things.
 */
const funnelRamp = ['#9ec5f4', '#6da7ec', '#3987e5', '#256abf', '#184f95']

function SignalFunnel({ summary }: { summary: JsonObject }) {
  const metrics = metricRecord(summary)
  const stages = [
    { label: 'Pulsos', value: finiteNumber(metrics.pulses) },
    { label: 'Emitidos', value: finiteNumber(metrics.emitted) },
    { label: 'Transmitidos', value: finiteNumber(metrics.transmitted) },
    { label: 'Detectados', value: finiteNumber(metrics.detected) },
    { label: 'Sifted', value: finiteNumber(metrics.sifted) },
  ]
  const maximum = Math.max(0, ...stages.map((stage) => stage.value ?? 0))
  if (maximum === 0) return null
  return (
    <section aria-label="Recorrido de las señales" className="mt-4 rounded-panel border border-border bg-background/35 p-3 sm:p-4">
      <div className="flex items-baseline justify-between gap-2">
        <p className="text-xs font-medium text-slate-300">Recorrido de la muestra</p>
        <p className="text-2xs text-slate-500">Fracción que sobrevive en cada etapa</p>
      </div>
      <ul className="mt-3 space-y-1.5">
        {stages.map((stage, index) => {
          const ratio = stage.value === null ? 0 : stage.value / maximum
          const previous = stages[index - 1]?.value ?? null
          const step = previous && stage.value !== null && previous > 0 ? stage.value / previous : null
          return (
            <li className="flex items-center gap-3" key={stage.label}>
              <span className="w-24 shrink-0 truncate text-2xs text-slate-400" title={stage.label}>{stage.label}</span>
              <span className="relative h-5 min-w-0 flex-1 overflow-hidden rounded bg-surface/70">
                <span
                  className="absolute inset-y-0 left-0 rounded transition-[width] duration-500 ease-emphasis"
                  style={{ width: `${Math.max(0.6, ratio * 100)}%`, backgroundColor: funnelRamp[index] }}
                />
              </span>
              <span className="w-24 shrink-0 text-right font-mono text-xs tabular-nums text-white">
                {stage.value === null ? '—' : stage.value.toLocaleString('es-ES')}
              </span>
              <span className="hidden w-14 shrink-0 text-right font-mono text-2xs tabular-nums text-slate-500 sm:block">
                {step === null ? '' : `${(step * 100).toLocaleString('es-ES', { maximumFractionDigits: 1 })} %`}
              </span>
            </li>
          )
        })}
      </ul>
    </section>
  )
}

function ResultInterpretation({ presentation, result, summary }: { presentation: ResultPresentation; result: JsonObject; summary: JsonObject }) {
  const scopeText = presentation.securityScope === 'pedagogical_asymptotic_diagnostic'
    ? 'Estimación pedagógica y asintótica; no es un análisis finite-key ni una garantía de seguridad componible.'
    : presentation.securityScope
      ? `Alcance declarado: ${presentation.securityScope}.`
      : 'Resultado archivado sin alcance declarado; interprétalo sólo como diagnóstico.'
  const classical = isRecord(result.classical) ? result.classical : isRecord(summary.classical) ? summary.classical : {}
  const metrics = metricRecord(summary)
  const originalErrors = finiteNumber(metrics.errors)
  const corrected = finiteNumber(classical.blocks_corrected)
  const residual = finiteNumber(classical.residual_mismatches)
  const ambiguous = finiteNumber(classical.ambiguous_blocks)
  const failedVerification = presentation.status === 'verification-failed'
  return (
    <div className="mt-4 grid gap-3 lg:grid-cols-2">
      {failedVerification ? (
        <article className="border-l-2 border-danger bg-danger/5 p-3 text-sm lg:col-span-2">
          <p className="font-medium text-white">La clave se descartó durante la reconciliación automática</p>
          <p className="mt-1 leading-6 text-slate-300">
            El QBER estaba por debajo del umbral, así que el simulador intentó corregir la clave.
            {originalErrors !== null && corrected !== null && residual !== null && ambiguous !== null
              ? ` Había ${Math.trunc(originalErrors)} diferencias; se aplicó una corrección en ${Math.trunc(corrected)} bloques, pero quedaron ${Math.trunc(residual)} bits distintos en ${Math.trunc(ambiguous)} bloque${ambiguous === 1 ? '' : 's'} ambiguo${ambiguous === 1 ? '' : 's'}. Dos errores dentro de un mismo bloque pueden compensarse en la paridad y pasar inadvertidos durante esa corrección.`
              : ' La comprobación final todavía encontró bits distintos entre Alice y Bob.'}
            {' '}Como las claves no coincidían, no se entregó ninguna clave final.
          </p>
          {presentation.rateEstimateStatus === 'inconsistent_with_key_status' ? <p className="mt-2 text-xs text-warning">La tasa positiva es una estimación teórica asintótica calculada con el QBER; no es una clave que haya superado esta comprobación concreta.</p> : null}
        </article>
      ) : null}
      <article className="border-l-2 border-cyan/50 bg-background/40 p-3 text-sm">
        <p className="font-medium text-white">Lectura objetiva</p>
        <p className="mt-1 text-slate-300">{scopeText}</p>
        {presentation.rateEstimateStatus === 'inconsistent_with_key_status' ? <p className="mt-2 text-xs text-warning">La tasa numérica no concuerda con el estado de clave y se conserva sólo como diagnóstico.</p> : null}
      </article>
      <Accordion
        className="rounded-none border-0 border-l-2 border-border bg-background/40"
        collapsible
        defaultValue={presentation.reasons.length > 0 ? 'why' : undefined}
        type="single"
      >
        <AccordionItem className="border-none" value="why">
          <AccordionTrigger className="p-3 text-white hover:no-underline">¿Por qué este estado?</AccordionTrigger>
          <AccordionContent className="px-3 pb-3">
            {presentation.reasons.length ? <DisclosureList label="Condiciones observadas" values={presentation.reasons} /> : <p className="text-xs text-slate-400">El resultado no incluye razones estructuradas adicionales.</p>}
            {presentation.assumptions.length ? <DisclosureList label="Supuestos" values={presentation.assumptions} /> : null}
          </AccordionContent>
        </AccordionItem>
      </Accordion>
      {presentation.observedChshS !== null ? (
        <article className="border-l-2 border-warning/60 bg-warning/5 p-3 text-sm lg:col-span-2">
          <p className="font-medium text-white">Conclusión CHSH observada</p>
          <p className="mt-1 text-slate-300">{chshConclusion(presentation.assessment?.observed_threshold_exceeded)}</p>
          <p className="mt-1 text-xs text-warning">Diagnóstico con fair sampling y sin prueba de significación estadística.</p>
        </article>
      ) : null}
    </div>
  )
}

function DisclosureList({ label, values }: { label: string; values: string[] }) {
  return <div className="mt-3"><p className="text-xs font-medium uppercase tracking-[0.08em] text-slate-500">{label}</p><ul className="mt-1 list-disc space-y-1 pl-4 text-xs text-slate-300">{values.map((value) => <li key={value}>{value}</li>)}</ul></div>
}

function renderResultTab(
  tab: ResultTab,
  result: JsonObject,
  summary: JsonObject,
  runLabel: string,
  fullEventLog: boolean,
) {
  if (tab === 'events' && Array.isArray(result.event_sample)) {
    return <EventExplorer events={result.event_sample} fullEventLog={fullEventLog} runLabel={runLabel} />
  }
  if (tab === 'decoy') return <DecoyResultView value={result.decoy ?? summary.decoy ?? {}} />
  if (tab === 'bell') return <GenericStructuredResultView value={result.bell ?? result.correlations ?? summary.bell ?? {}} />
  if (tab === 'classical') return <ClassicalResultView summary={summary} value={result.classical ?? summary.classical ?? {}} />
  if (tab === 'provenance') return <ProvenanceResultView value={result.provenance ?? summary.provenance ?? { scenario_digest: summary.scenario_digest ?? null }} />
  return <SummaryDataView summary={summary} />
}

function EventExplorer({
  events,
  fullEventLog,
  runLabel,
}: {
  events: unknown[]
  fullEventLog: boolean
  runLabel: string
}) {
  const rows = events.filter(isRecord)
  const counts = events.reduce<{ [status: string]: number }>((accumulator, event) => {
    const status = isRecord(event) ? String(event.timing_status ?? 'ok') : 'unknown'
    accumulator[status] = (accumulator[status] ?? 0) + 1
    return accumulator
  }, {})
  const maxCount = Math.max(1, ...Object.values(counts))
  const columns = Array.from(new Set(rows.flatMap((row) => Object.keys(row))))
    .filter((column) => column !== 'tags' && !column.startsWith('eve_') && column !== 'eavesdropper')
    .slice(0, 8)
  const fileName = `${safeFileName(runLabel)}-eventos`
  return (
    <div className="space-y-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <p className="text-sm font-medium text-white">{rows.length.toLocaleString('es-ES')} eventos conservados</p>
          <p className="mt-1 text-xs text-slate-500">
            {fullEventLog ? 'Este run guardó el registro completo.' : 'Este run guardó una muestra representativa.'}
          </p>
        </div>
        <div className="flex gap-2">
          <Button disabled={!rows.length} onClick={() => downloadCsv(rows, `${fileName}.csv`)} size="sm" tone="neutral" type="button">
            <Download aria-hidden="true" size={13} /> CSV
          </Button>
          <Button disabled={!rows.length} onClick={() => downloadJson(`${fileName}.json`, rows)} size="sm" tone="neutral" type="button">
            <Download aria-hidden="true" size={13} /> JSON
          </Button>
        </div>
      </div>
      <div className="space-y-2" aria-label="Histograma accesible de eventos">
        {Object.entries(counts).map(([status, count]) => (
          <div className="grid grid-cols-[120px_1fr_48px] items-center gap-3" key={status}>
            <span className="font-mono text-xs text-slate-400">{status}</span>
            <Progress
              aria-label={`Muestras con estado ${status}`}
              className="h-2 bg-background *:data-[slot=progress-indicator]:bg-cyan"
              value={(100 * count) / maxCount}
            />
            <span className="text-right font-mono text-xs text-slate-400">{count}</span>
          </div>
        ))}
      </div>
      {rows.length ? (
        <Accordion className="border-border bg-background/40" collapsible type="single">
          <AccordionItem className="border-none" value="samples">
            <AccordionTrigger className="px-3 py-2.5 text-slate-300 hover:no-underline">Explorar tabla de muestras</AccordionTrigger>
            <AccordionContent className="px-0 pb-0">
              <div className="max-h-80 overflow-auto border-t border-border">
                <Table className="min-w-[720px] text-xs">
                  <TableHeader className="sticky top-0 z-10 bg-raised">
                    <TableRow className="border-border hover:bg-transparent">
                      {columns.map((column) => (
                        <TableHead className="h-9 px-3 text-2xs uppercase tracking-[0.08em] text-slate-500" key={column} scope="col">{column}</TableHead>
                      ))}
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {rows.slice(0, 100).map((row, index) => (
                      <TableRow className="border-border hover:bg-white/[0.02]" key={`${String(row.index ?? index)}-${index}`}>
                        {columns.map((column) => (
                          <TableCell className="max-w-48 truncate px-3 py-2 font-mono text-slate-300" key={column} title={String(row[column] ?? '')}>{String(row[column] ?? '—')}</TableCell>
                        ))}
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
              {rows.length > 100 ? <p className="border-t border-border px-3 py-2 text-xs text-slate-500">Vista limitada a 100 filas; las descargas incluyen las {rows.length.toLocaleString('es-ES')}.</p> : null}
            </AccordionContent>
          </AccordionItem>
        </Accordion>
      ) : null}
    </div>
  )
}

function metricCard(label: string, value: unknown, previous: unknown, unit = '') {
  const numeric = finiteNumber(value)
  const formatted = numeric === null ? 'No disponible' : `${formatNumber(numeric)}${unit ? ` ${unit}` : ''}`
  return { label, value: formatted, delta: interpretableDelta(numeric, finiteNumber(previous)) }
}

function resultMetricHelp(label: string): string {
  const help: Record<string, string> = {
    Detecciones: 'Clics registrados por Bob, tanto de señal como de ruido.',
    'Bits sifted': 'Bits conservados después de comparar bases compatibles.',
    Errores: 'Bits distintos entre Alice y Bob antes de la reconciliación.',
    QBER: 'Fracción de errores entre los bits cribados observados.',
    Ganancia: 'Fracción de pulsos enviados que acabaron en una detección.',
    'Tasa sifted': 'Bits cribados por segundo antes de corrección y privacidad.',
    'Tasa secreta estimada': 'Estimación asintótica pedagógica; no certifica una clave final verificada.',
    Pérdida: 'Pérdida óptica total estimada a lo largo del enlace.',
    'CHSH observado': 'Valor CHSH calculado con coincidencias observadas en E91.',
  }
  return help[label] ?? 'Métrica observada en el snapshot de esta ejecución.'
}

function interpretableDelta(current: number | null, previous: number | null): number | null {
  return current !== null && previous !== null ? current - previous : null
}

function finiteNumber(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

function estimatedRateLabel(presentation: ResultPresentation): string {
  if (presentation.rateEstimateBps === null || presentation.rateEstimateStatus === 'unavailable') return 'No disponible'
  return `${formatNumber(presentation.rateEstimateBps)} bit/s${presentation.rateEstimateStatus === 'inconsistent_with_key_status' ? ' (inconsistente)' : ''}`
}

function chshConclusion(exceeded: boolean | null | undefined): string {
  if (exceeded === true) return 'La muestra supera el umbral CHSH de referencia dentro del modelo observado.'
  if (exceeded === false) return 'La muestra no supera el umbral CHSH de referencia dentro del modelo observado.'
  return 'No se tomó una decisión de umbral CHSH con esta muestra.'
}

function tabLabel(tab: ResultTab): string {
  const labels: { [key: string]: string } = { summary: 'Datos', decoy: 'Decoy', bell: 'Bell', events: 'Eventos', classical: 'Clásico', provenance: 'Procedencia' }
  return labels[tab] ?? tab
}

function statusLabel(status: JobStatus['status']): string {
  const labels: { [key in JobStatus['status']]: string } = {
    queued: 'En cola', running: 'En ejecución', cancellation_requested: 'Cancelación solicitada', cancelled: 'Cancelado', timed_out: 'Tiempo agotado', done: 'Completado', error: 'Error de ejecución', interrupted: 'Interrumpido al reiniciar', expired: 'Expirado',
  }
  return labels[status]
}

function formatTimestamp(value: string): string {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : new Intl.DateTimeFormat('es-ES', { dateStyle: 'short', timeStyle: 'medium' }).format(date)
}

function isAdaptiveEveStudyResultValue(value: JsonObject): boolean {
  return value.schema_version === 1
    && value.kind === 'adaptive_eve_study'
    && value.analysis_scope === 'simulator_diagnostic'
    && isRecord(value.training)
    && isRecord(value.evaluation)
    && isRecord(value.policy)
}

function studyProgressLabel(
  status: JobStatus,
  plan: import('@/api/client').AdaptiveEveStudyProgressPlan | null,
): string {
  if (!runningStates.has(status.status) || !plan?.phases.length) return statusLabel(status.status)
  const done = status.progress.done
  const phase = [...plan.phases].reverse().find((candidate) => done >= candidate.start) ?? plan.phases[0]
  const phaseDone = Math.max(0, Math.min(phase.total, done - phase.start))
  const label = phase.id === 'training' ? 'Entrenamiento' : 'Evaluación congelada'
  return `${label} · ${phaseDone.toLocaleString('es-ES')}/${phase.total.toLocaleString('es-ES')} bloques`
}

function scaleAdaptiveCost(cost: CostEstimate, blocks: number): CostEstimate {
  return {
    ...cost,
    evaluations: blocks,
    total_pulse_events: cost.total_pulse_events * blocks,
    estimated_max_circuits: cost.estimated_max_circuits * blocks,
    estimated_max_shots: cost.estimated_max_shots * blocks,
    estimated_stored_events: cost.estimated_stored_events * blocks,
    warnings: [
      ...cost.warnings,
      `EVE adaptativa ejecuta ${blocks} bloques BB84 completos e independientes.`,
    ],
  }
}

function fetchResultForMode(
  jobId: string,
  signal: AbortSignal,
  mode: ExecutionMode | undefined,
): Promise<JsonObject> {
  if (mode === 'adaptive_eve_study') {
    return fetchAdaptiveEveStudyResult(jobId, signal) as unknown as Promise<JsonObject>
  }
  return mode === 'adaptive_eve'
    ? fetchRunResult(jobId, signal, true)
    : fetchRunResult(jobId, signal)
}
