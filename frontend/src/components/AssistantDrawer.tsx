import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { API_BASE } from '../config'
import { useMesaStore } from '../store/useMesaStore'

/** Matches GET /runs items */
interface RunListItem {
  run_id: string
  created_at: string
  url: string
  company_name: string | null
  tokens_used: number
  status: string
}

interface AssistantDrawerProps {
  open: boolean
  onClose: () => void
}

export default function AssistantDrawer({ open, onClose }: AssistantDrawerProps) {
  const { researchProgress, isRunning, error, runId } = useMesaStore()
  const [runs, setRuns] = useState<RunListItem[]>([])
  const [runsLoading, setRunsLoading] = useState(false)
  const [runsError, setRunsError] = useState<string | null>(null)

  useEffect(() => {
    if (!open) return
    let cancelled = false
    setRunsLoading(true)
    setRunsError(null)
    fetch(`${API_BASE}/runs`)
      .then((r) => {
        if (!r.ok) {
          return r.json().then((body) => {
            const msg = typeof body?.detail === 'string' ? body.detail : `HTTP ${r.status}`
            throw new Error(msg)
          })
        }
        return r.json()
      })
      .then((data: RunListItem[]) => {
        if (!cancelled) setRuns(data)
      })
      .catch((e: Error) => {
        if (!cancelled) setRunsError(e.message ?? 'Failed to load runs')
      })
      .finally(() => {
        if (!cancelled) setRunsLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [open])

  if (!open) return null

  return (
    <>
      <button
        type="button"
        className="fixed inset-0 z-40 bg-ink/20"
        aria-label="Close assistant"
        onClick={onClose}
      />
      <aside
        className="fixed inset-y-0 right-0 z-50 flex w-full max-w-md flex-col border-l border-ink/10 bg-cream shadow-2xl"
        role="dialog"
        aria-labelledby="assistant-title"
      >
        <div className="flex items-center justify-between border-b border-ink/10 px-4 py-3 bg-cream-dark/60">
          <h2 id="assistant-title" className="font-display text-lg font-bold text-ink">
            Assistant
          </h2>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-2 text-ink-muted hover:bg-white/80 hover:text-ink"
            aria-label="Close"
          >
            <svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" />
            </svg>
          </button>
        </div>

        <div className="flex-1 overflow-y-auto px-4 py-5 space-y-8">
          <section>
            <h3 className="text-xs font-semibold uppercase tracking-wider text-ink-faint mb-3">Run history</h3>
            {runsLoading && <p className="text-sm text-ink-muted">Loading…</p>}
            {runsError && (
              <p className="text-sm text-error bg-error/5 border border-error/20 rounded-xl px-3 py-2">{runsError}</p>
            )}
            {!runsLoading && !runsError && runs.length === 0 && (
              <p className="text-sm text-ink-muted">No runs yet. Start a pipeline from the home page.</p>
            )}
            {!runsLoading && runs.length > 0 && (
              <ul className="space-y-2">
                {runs.slice(0, 12).map((run) => (
                  <li key={run.run_id}>
                    <Link
                      to={`/run/${run.run_id}`}
                      onClick={onClose}
                      className="block rounded-xl border border-ink/10 bg-white px-3 py-2 text-sm hover:border-teal-600/30 hover:bg-teal-50/50 transition-colors"
                    >
                      <span className="font-medium text-ink truncate block">{run.url}</span>
                      <span className="text-xs text-ink-faint">{run.status} · {run.run_id.slice(0, 8)}…</span>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
            <Link
              to="/history"
              onClick={onClose}
              className="mt-3 inline-block text-sm font-medium text-teal-700 hover:underline"
            >
              Open full history →
            </Link>
          </section>

          <section>
            <h3 className="text-xs font-semibold uppercase tracking-wider text-ink-faint mb-3">Pipeline activity</h3>
            {runId && (
              <p className="text-xs text-ink-muted mb-2">
                Current run: <span className="font-mono text-ink">{runId.slice(0, 8)}…</span>
              </p>
            )}
            {error && (
              <div className="mb-3 rounded-xl border border-error/25 bg-error/5 px-3 py-2 text-sm text-error">{error}</div>
            )}
            {isRunning && researchProgress.length === 0 && (
              <p className="text-sm text-ink-muted">Running agents…</p>
            )}
            {!isRunning && researchProgress.length === 0 && !error && (
              <p className="text-sm text-ink-muted">
                No live progress events yet. Sub-step updates (e.g. research) appear here while the pipeline runs.
              </p>
            )}
            {researchProgress.length > 0 && (
              <ul className="space-y-2">
                {researchProgress.map((p, i) => (
                  <li
                    key={`${p.step}-${i}`}
                    className="rounded-xl border border-ink/8 bg-white px-3 py-2 text-sm"
                  >
                    <span className="text-ink font-medium">{p.step}</span>
                    <span className="text-ink-muted"> — {p.status}</span>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
      </aside>
    </>
  )
}
