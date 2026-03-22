import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import Wizard from '../components/Wizard'
import { API_BASE } from '../config'
import { useMesaStore, type RunDetailApi } from '../store/useMesaStore'

export default function PastRunView() {
  const { runId } = useParams<{ runId: string }>()
  const loadRunFromApi = useMesaStore((s) => s.loadRunFromApi)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    if (!runId) {
      setLoading(false)
      setError('Missing run id')
      return
    }
    let cancelled = false
    fetch(`${API_BASE}/runs/${runId}`)
      .then((r) => {
        if (!r.ok) {
          return r.json().then((body) => {
            const msg = typeof body?.detail === 'string' ? body.detail : `HTTP ${r.status}`
            throw new Error(msg)
          })
        }
        return r.json()
      })
      .then((data: RunDetailApi) => {
        if (!cancelled) {
          loadRunFromApi(data)
          setError(null)
        }
      })
      .catch((e: Error) => {
        if (!cancelled) setError(e.message ?? 'Failed to load run')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [runId, loadRunFromApi])

  if (loading) {
    return (
      <div className="min-h-screen bg-cream flex items-center justify-center text-ink-muted">
        Loading run…
      </div>
    )
  }

  if (error) {
    return (
      <div className="min-h-screen bg-cream flex flex-col items-center justify-center gap-4 px-4">
        <p className="text-error text-center max-w-md">{error}</p>
        <Link to="/history" className="text-teal-700 font-medium hover:underline">
          Back to history
        </Link>
      </div>
    )
  }

  return (
    <div className="bg-cream text-ink min-h-screen">
      <Wizard />
    </div>
  )
}
