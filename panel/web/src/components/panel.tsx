import { useCallback, useRef, type ButtonHTMLAttributes, type ReactNode } from 'react'
import { AlertTriangle, CircleHelp, Inbox, Loader2 } from 'lucide-react'

import { Badge } from '@/components/ui/badge'
import { Button as UIButton } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/components/ui/dialog'
import { Sheet, SheetContent, SheetHeader } from '@/components/ui/sheet'
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from '@/components/ui/tooltip'

import {
  ApiError,
  type ApiValidationIssue,
  type JsonObject,
  type ResultAssessment,
} from '@/api/client'
import { resultPresentation, type ResultStatusTone } from '@/features/results/resultSemantics'

export function StatusPill({
  label,
  detail,
  tone = 'cyan',
}: {
  label: string
  detail: string
  tone?: 'cyan' | 'success' | 'danger' | 'warning'
}) {
  const toneClass = {
    cyan: 'text-cyan',
    success: 'text-success',
    warning: 'text-warning',
    danger: 'text-danger',
  }[tone]
  return (
    <div className="rounded-control border border-border bg-surface px-3 py-2 text-right">
      <p className={`text-xs font-semibold ${toneClass}`}>{label}</p>
      <p className="mt-0.5 max-w-48 truncate font-mono text-2xs text-slate-500" title={detail}>
        {detail}
      </p>
    </div>
  )
}

export function ValidationSummary({ issues }: { issues: ApiValidationIssue[] }) {
  const hasErrors = issues.some((issue) => issue.severity !== 'warning')
  return (
    <section
      aria-live="polite"
      className={`rounded-panel border px-4 py-3 ${
        hasErrors ? 'border-danger/50 bg-danger/5' : 'border-warning/50 bg-warning/5'
      }`}
    >
      <p className={`text-sm font-medium ${hasErrors ? 'text-danger' : 'text-warning'}`}>
        {hasErrors ? 'Validación pendiente' : 'Advertencias de aplicabilidad'}
      </p>
      <IssueList issues={issues} />
    </section>
  )
}

export function ApiErrorSummary({
  error,
  recoveryHint = 'Revisa la conexión con la API y valida el escenario antes de reintentar.',
}: {
  error: Error
  recoveryHint?: string
}) {
  const issues = error instanceof ApiError ? error.issues : []
  return (
    <section aria-live="assertive" className="mt-3 rounded-panel border border-danger/50 bg-danger/5 px-3 py-2">
      <p className="text-sm text-danger">{error.message}</p>
      {issues.length > 0 ? (
        <IssueList issues={issues} />
      ) : (
        <p className="mt-1 text-xs text-slate-400">{recoveryHint}</p>
      )}
    </section>
  )
}

function IssueList({ issues }: { issues: ApiValidationIssue[] }) {
  return (
    <ul className="mt-2 space-y-2">
      {issues.slice(0, 8).map((issue) => (
        <li
          className="rounded-control border border-border bg-background px-2 py-1 text-xs text-slate-200"
          key={`${issue.code ?? 'issue'}-${issue.loc}-${issue.msg}`}
        >
          <p>
            <span className="font-mono text-slate-500">{issue.loc}</span>: {localizeIssueMessage(issue.msg)}
          </p>
          {issue.suggestion ? <p className="mt-1 text-cyan">Sugerencia: {localizeSuggestion(issue.suggestion)}</p> : null}
        </li>
      ))}
    </ul>
  )
}

function localizeIssueMessage(message: string): string {
  const greaterOrEqual = message.match(/^(?:[\w.]+ )?must be greater than or equal to (.+)$/i)
  if (greaterOrEqual) return `El valor debe ser mayor o igual que ${greaterOrEqual[1]}.`
  const greaterThan = message.match(/^(?:[\w.]+ )?must be greater than (.+)$/i)
  if (greaterThan) return `El valor debe ser mayor que ${greaterThan[1]}.`
  const lessThan = message.match(/^(?:[\w.]+ )?must be less than (.+)$/i)
  if (lessThan) return `El valor debe ser menor que ${lessThan[1]}.`
  if (/^field required$/i.test(message)) return 'Este valor es obligatorio.'
  return message
}

function localizeSuggestion(suggestion: string): string {
  return suggestion.replace(
    /^Use one of the supported channel kinds:/i,
    'Usa uno de los modelos de canal compatibles:',
  )
}

export function MetricCard({ label, value }: { label: string; value: string }) {
  return (
    <article className="min-w-0 border-l border-border px-3 py-1 first:border-l-0">
      <p className="truncate text-2xs uppercase tracking-[0.08em] text-slate-500" title={label}>{label}</p>
      <p className="mt-1 truncate font-mono text-base font-semibold text-white" title={value}>{value}</p>
    </article>
  )
}

export function StatusBadge({
  summary = {},
  metrics,
  assessment,
}: {
  summary?: JsonObject
  metrics?: JsonObject
  assessment?: ResultAssessment | null
}) {
  const normalizedSummary: JsonObject = {
    ...summary,
    ...(metrics ? { metrics } : {}),
    ...(assessment !== undefined ? { assessment: assessment as unknown as JsonObject } : {}),
  }
  const presentation = resultPresentation(normalizedSummary)
  const toneClasses: { [tone in ResultStatusTone]: string } = {
    cyan: 'border-cyan/70 text-cyan',
    danger: 'border-danger/70 text-danger',
    warning: 'border-warning/70 text-warning',
    neutral: 'border-border text-slate-300',
  }

  return (
    <span className={`rounded-control border px-2 py-1 text-2xs font-semibold uppercase tracking-[0.08em] ${toneClasses[presentation.tone]}`}>
      {presentation.label}
    </span>
  )
}

export function JsonBlock({ value }: { value: unknown }) {
  return (
    <pre className="max-h-96 overflow-auto rounded-control border border-border bg-background p-3 text-xs text-slate-300">
      {JSON.stringify(value, null, 2)}
    </pre>
  )
}

/**
 * Carries its own `TooltipProvider` so an `InfoTip` can be dropped anywhere —
 * including into a view rendered in isolation by a test — without every host
 * remembering to mount a provider. Radix tolerates the nesting.
 */
export function InfoTip({ label, text }: { label: string; text: string }) {
  return (
    <TooltipProvider delayDuration={150}>
      <Tooltip>
        <TooltipTrigger
          aria-label={`Información sobre ${label}`}
          className="inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-slate-500 transition-colors hover:bg-cyan/10 hover:text-cyan focus-visible:bg-cyan/10 focus-visible:text-cyan"
          onClick={(event) => { event.preventDefault(); event.stopPropagation() }}
          type="button"
        >
          <CircleHelp aria-hidden="true" size={14} />
        </TooltipTrigger>
        <TooltipContent className="w-64 text-2xs leading-5" sideOffset={6}>
          {text}
        </TooltipContent>
      </Tooltip>
    </TooltipProvider>
  )
}

const buttonTones = {
  primary: { variant: 'default', className: '' },
  neutral: { variant: 'secondary', className: 'border border-border' },
  success: { variant: 'ghost', className: 'border border-success/60 bg-success/5 text-success hover:bg-success/15 hover:text-success' },
  warning: { variant: 'ghost', className: 'border border-warning/60 bg-warning/5 text-warning hover:bg-warning/15 hover:text-warning' },
  danger: { variant: 'ghost', className: 'border border-danger/60 bg-danger/5 text-danger hover:bg-danger/15 hover:text-danger' },
  ghost: { variant: 'ghost', className: '' },
} as const

export function Button({
  children,
  className = '',
  tone = 'neutral',
  size = 'md',
  loading = false,
  disabled,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & {
  children: ReactNode
  tone?: keyof typeof buttonTones
  size?: 'sm' | 'md'
  /** Shows a spinner and blocks input without changing the button's width. */
  loading?: boolean
}) {
  const toneSpec = buttonTones[tone]
  return (
    <UIButton
      aria-busy={loading || undefined}
      className={`relative rounded-control font-medium ${toneSpec.className} ${className}`}
      disabled={disabled || loading}
      size={size === 'sm' ? 'sm' : 'default'}
      variant={toneSpec.variant}
      {...props}
    >
      {loading ? (
        <span aria-hidden="true" className="absolute inset-0 flex items-center justify-center">
          <Loader2 className="animate-spin" size={size === 'sm' ? 14 : 16} />
        </span>
      ) : null}
      <span className={`inline-flex items-center gap-2 ${loading ? 'invisible' : ''}`}>{children}</span>
    </UIButton>
  )
}

export function Panel({
  children,
  className = '',
  as: Element = 'section',
}: {
  children: ReactNode
  className?: string
  as?: 'section' | 'article' | 'div'
}) {
  return (
    <Element className={`rounded-panel border border-border bg-surface bg-panel-sheen shadow-panel ${className}`}>
      {children}
    </Element>
  )
}

/**
 * Section heading used at the top of every workspace block, so the eyebrow /
 * title / subtitle rhythm stays identical across views instead of being
 * re-typed with slightly different sizes each time.
 */
export function SectionHeading({
  eyebrow,
  title,
  description,
  id,
  action,
  tone = 'accent',
}: {
  eyebrow: string
  title: string
  description?: string
  id?: string
  action?: ReactNode
  tone?: 'accent' | 'violet' | 'muted'
}) {
  const eyebrowTone = {
    accent: 'text-cyan',
    violet: 'text-violet',
    muted: 'text-slate-500',
  }[tone]
  return (
    <div className="flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
      <div className="min-w-0">
        <p className={`text-2xs font-semibold uppercase tracking-eyebrow ${eyebrowTone}`}>{eyebrow}</p>
        <h2 className="mt-1 text-lg font-semibold tracking-tight text-white" id={id}>{title}</h2>
        {description ? <p className="mt-1 text-sm leading-6 text-slate-400">{description}</p> : null}
      </div>
      {action ? <div className="shrink-0">{action}</div> : null}
    </div>
  )
}

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string
  description: string
  action?: ReactNode
}) {
  return (
    <div className="flex min-h-44 flex-col items-center justify-center rounded-panel border border-dashed border-border bg-background/40 px-5 py-8 text-center">
      <span className="flex h-11 w-11 items-center justify-center rounded-full border border-border bg-surface text-slate-500">
        <Inbox aria-hidden="true" size={20} />
      </span>
      <p className="mt-3 text-sm font-medium text-slate-200">{title}</p>
      <p className="mt-1 max-w-lg text-sm leading-6 text-slate-500">{description}</p>
      {action ? <div className="mt-4">{action}</div> : null}
    </div>
  )
}

export function LoadingBlock({ label = 'Cargando' }: { label?: string }) {
  return (
    <div aria-label={label} aria-live="polite" className="space-y-3 rounded-panel border border-border bg-surface p-4">
      <div className="qkd-skeleton h-3 w-28 rounded" />
      <div className="qkd-skeleton h-8 rounded" />
      <div className="qkd-skeleton h-8 w-3/4 rounded" />
    </div>
  )
}

export function ConfirmPanel({
  title,
  description,
  confirmLabel,
  onConfirm,
  onCancel,
  pending = false,
}: {
  title: string
  description: string
  confirmLabel: string
  onConfirm: () => void
  onCancel: () => void
  pending?: boolean
}) {
  return (
    <div className="mt-3 flex flex-col gap-3 rounded-panel border border-warning/50 bg-warning/5 p-3 sm:flex-row sm:items-center sm:justify-between">
      <div className="flex gap-3">
        <AlertTriangle aria-hidden="true" className="mt-0.5 shrink-0 text-warning" size={18} />
        <div>
          <p className="text-sm font-medium text-white">{title}</p>
          <p className="mt-1 text-xs text-slate-400">{description}</p>
        </div>
      </div>
      <div className="flex shrink-0 gap-2">
        <Button disabled={pending} onClick={onCancel} size="sm" tone="ghost" type="button">
          Volver
        </Button>
        <Button disabled={pending} onClick={onConfirm} size="sm" tone="warning" type="button">
          {confirmLabel}
        </Button>
      </div>
    </div>
  )
}

type OverlayProps = {
  open: boolean
  title: string
  description?: string
  onClose: () => void
  children: ReactNode
  className?: string
  labelledBy?: string
  closeOnBackdrop?: boolean
}

function overlayHeaderProps({
  title,
  description,
  labelledBy,
}: Pick<OverlayProps, 'title' | 'description' | 'labelledBy'>) {
  return {
    title,
    description,
    titleProps: labelledBy ? { id: labelledBy } : undefined,
  }
}

/**
 * Radix's modal content cancels its own focus restoration and hands focus back
 * to `DialogTrigger` — which this kit never renders, because `open` lives in
 * the caller's state. Left alone the invoking control silently loses focus on
 * close, so we note it and restore it ourselves.
 *
 * Radix fires the open-autofocus event *before* it moves focus into the
 * overlay, so that handler still sees the control the user came from.
 */
function useReturnFocus() {
  const previouslyFocused = useRef<HTMLElement | null>(null)

  const captureTrigger = useCallback(() => {
    previouslyFocused.current = document.activeElement as HTMLElement | null
  }, [])

  const returnFocus = useCallback((event: Event) => {
    event.preventDefault()
    previouslyFocused.current?.focus()
  }, [])

  return { captureTrigger, returnFocus }
}

/**
 * Centered modal over the shadcn/Radix dialog primitive. Radix owns focus
 * trapping, Escape and background inertness; callers only pass `onClose`.
 */
export function DialogPanel({
  open,
  title,
  description,
  onClose,
  children,
  className = '',
  labelledBy,
  closeOnBackdrop = true,
}: OverlayProps) {
  const { titleProps } = overlayHeaderProps({ title, description, labelledBy })
  const { captureTrigger, returnFocus } = useReturnFocus()
  return (
    <Dialog onOpenChange={(next) => { if (!next) onClose() }} open={open}>
      <DialogContent
        // Spread conditionally: an explicit `undefined` would clobber the
        // title id Radix wires up for us and leave the dialog unnamed.
        {...(labelledBy ? { 'aria-labelledby': labelledBy } : {})}
        className={`max-h-[min(90vh,760px)] gap-0 overflow-hidden rounded-panel border border-border bg-surface p-0 shadow-lifted sm:max-w-lg ${className}`}
        onCloseAutoFocus={returnFocus}
        onEscapeKeyDown={() => onClose()}
        onInteractOutside={(event) => { if (!closeOnBackdrop) event.preventDefault() }}
        onOpenAutoFocus={captureTrigger}
        showCloseButton={false}
      >
        <OverlayHeader
          closeLabel={`Cerrar ${title}`}
          description={description}
          onClose={onClose}
          title={title}
          titleProps={titleProps}
        />
        <div className="min-h-0 flex-1 overflow-y-auto p-4 sm:p-5">{children}</div>
      </DialogContent>
    </Dialog>
  )
}

/** Side panel over the shadcn/Radix sheet primitive. */
export function DrawerPanel({
  open,
  title,
  description,
  onClose,
  children,
  side = 'right',
}: Omit<OverlayProps, 'className' | 'labelledBy' | 'closeOnBackdrop'> & { side?: 'left' | 'right' }) {
  const { captureTrigger, returnFocus } = useReturnFocus()
  return (
    <Sheet onOpenChange={(next) => { if (!next) onClose() }} open={open}>
      <SheetContent
        aria-describedby={description ? undefined : null}
        className="flex w-full flex-col gap-0 border-border bg-surface p-0 sm:max-w-xl"
        onCloseAutoFocus={returnFocus}
        onEscapeKeyDown={() => onClose()}
        onOpenAutoFocus={captureTrigger}
        side={side}
        showCloseButton={false}
      >
        <OverlayHeader
          closeLabel={`Cerrar ${title}`}
          description={description}
          onClose={onClose}
          title={title}
        />
        <div className="min-h-0 flex-1 overflow-y-auto p-4 sm:p-5">{children}</div>
      </SheetContent>
    </Sheet>
  )
}

function OverlayHeader({
  title,
  description,
  onClose,
  closeLabel,
  titleProps,
}: {
  title: string
  description?: string
  onClose: () => void
  closeLabel: string
  titleProps?: { id: string }
}) {
  return (
    <SheetHeader className="shrink-0 gap-1 border-b border-border bg-panel-sheen px-4 py-4 sm:px-5">
      <div className="flex items-start justify-between gap-4 pr-1">
        <div className="min-w-0">
          <DialogTitle className="text-lg font-semibold tracking-tight text-white" {...titleProps}>{title}</DialogTitle>
          {description ? <DialogDescription className="mt-1 text-sm leading-5 text-slate-400">{description}</DialogDescription> : null}
        </div>
        <button
          aria-label={closeLabel}
          className="flex h-9 w-9 shrink-0 items-center justify-center rounded-control border border-border text-slate-400 transition-colors hover:border-border-strong hover:bg-raised hover:text-white"
          onClick={onClose}
          type="button"
        >
          <span aria-hidden="true" className="text-lg leading-none">×</span>
        </button>
      </div>
    </SheetHeader>
  )
}

/** Back-compat aliases: the rest of the app imports these names. */
export { DialogPanel as Dialog, DrawerPanel as Drawer }
export { Badge }
