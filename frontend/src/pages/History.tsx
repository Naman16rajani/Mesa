import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { API_BASE } from '../config'
import { useMesaStore } from '../store/useMesaStore'

export interface RunListItem {
  run_id: string
  created_at: string
  url: string
  company_name: string | null
  tokens_used: number
  status: string
}

const resetStore = () => useMesaStore.getState().reset()

export default function History() {
  const [runs, setRuns] = useState<RunListItem[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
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
        if (!cancelled) {
          setRuns(data)
          setError(null)
        }
      })
      .catch((e: Error) => {
        if (!cancelled) setError(e.message ?? 'Failed to load runs')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [])

  const deleteRun = async (runId: string) => {
    if (!confirm('Delete this run permanently?')) return
    const r = await fetch(`${API_BASE}/runs/${runId}`, { method: 'DELETE' })
    if (!r.ok) {
      const body = await r.json().catch(() => ({}))
      const msg = typeof body?.detail === 'string' ? body.detail : `HTTP ${r.status}`
      alert(msg)
      return
    }
    setRuns((prev) => prev.filter((x) => x.run_id !== runId))
  }

  const formatDate = (isoDate: string) =>
    new Date(isoDate).toLocaleString('en-US', {
      month: 'short',
      day: 'numeric',
      year: 'numeric',
      hour: 'numeric',
      minute: '2-digit',
      hour12: true,
    })

  const statusBadge = (status: string) => {
    const colors: Record<string, string> = {
      complete: 'bg-emerald-100 text-emerald-900',
      failed: 'bg-red-100 text-red-900',
      running: 'bg-amber-100 text-amber-900',
    }
    const c = colors[status] ?? 'bg-cream-dark text-ink-muted'
    const label =
      status === 'complete' ? 'Complete' : status === 'failed' ? 'Failed' : status === 'running' ? 'Running' : status
    return <span className={`px-2 py-1 rounded-md text-xs font-medium ${c}`}>{label}</span>
  }

  if (loading) {
    return (
      <div className="min-h-screen bg-cream flex items-center justify-center text-ink-muted">
        Loading run history…
      </div>
    )
  }

  return (
    <div className="min-h-screen bg-cream text-ink px-4 py-10">
      <div className="max-w-5xl mx-auto">
        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 mb-8">
          <h1 className="font-display text-3xl font-bold tracking-tight">Pipeline run history</h1>
          <Link
            to="/"
            onClick={resetStore}
            className="text-sm font-medium text-teal-700 hover:text-teal-800 underline-offset-4 hover:underline"
          >
            New run
          </Link>
        </div>

        {error && (
          <p className="mb-6 text-sm text-error bg-red-50 border border-red-100 rounded-xl px-4 py-3">{error}</p>
        )}

        <div className="rounded-2xl border border-ink/10 bg-white shadow-sm overflow-hidden">
          <table className="w-full text-sm">
            <thead>
              <tr className="bg-cream-dark/80 border-b border-ink/10 text-left text-ink-muted">
                <th className="p-4 font-medium">Date</th>
                <th className="p-4 font-medium">URL</th>
                <th className="p-4 font-medium">Company</th>
                <th className="p-4 font-medium text-right">Tokens</th>
                <th className="p-4 font-medium text-center">Status</th>
                <th className="p-4 font-medium text-center">Actions</th>
              </tr>
            </thead>
            <tbody>
              {runs.length === 0 && !error && (
                <tr>
                  <td colSpan={6} className="p-8 text-center text-ink-muted">
                    No runs yet. Start a pipeline from the home page.
                  </td>
                </tr>
              )}
              {runs.map((run) => (
                <tr key={run.run_id} className="border-t border-ink/8 hover:bg-cream/50">
                  <td className="p-4 whitespace-nowrap text-ink-muted">{formatDate(run.created_at)}</td>
                  <td className="p-4 max-w-xs truncate" title={run.url}>
                    {run.url}
                  </td>
                  <td className="p-4">{run.company_name ?? '—'}</td>
                  <td className="p-4 text-right tabular-nums">{run.tokens_used.toLocaleString()}</td>
                  <td className="p-4 text-center">{statusBadge(run.status)}</td>
                  <td className="p-4 text-center space-x-3">
                    <Link
                      to={`/run/${run.run_id}`}
                      className="text-teal-700 font-medium hover:underline"
                    >
                      View
                    </Link>
                    <button
                      type="button"
                      onClick={() => deleteRun(run.run_id)}
                      className="text-error font-medium hover:underline"
                    >
                      Delete
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}
