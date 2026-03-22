import { create } from 'zustand'
import { IS_DEMO_MODE } from '../demo/demoConfig'
import { API_BASE } from '../config'

export const OUTPUT_KEYS: Record<string, number> = {
  research_output: 0,
  profile_output: 1,
  audience_output: 2,
  content_output: 3,
  sales_output: 4,
  ads_output: 5,
}

export interface ResearchProgressStep {
  step: string
  status: 'pending' | 'running' | 'done'
}

/** Response from GET /runs/{run_id} — hydrates the wizard from Neon. */
export interface RunDetailApi {
  run_id: string
  created_at: string
  url: string
  company_name: string | null
  tokens_used: number
  status: string
  output: Record<string, unknown>
}

interface MesaStore {
  runId: string | null
  currentStep: number
  viewStep: number
  agentOutputs: Record<number, unknown>
  isRunning: boolean
  researchProgress: ResearchProgressStep[]
  error: string | null
  activeAgentId: string | null
  setRunId: (id: string) => void
  setStep: (step: number) => void
  setViewStep: (step: number) => void
  setAgentOutput: (step: number, output: unknown) => void
  setIsRunning: (running: boolean) => void
  addResearchProgress: (evt: { step: string; status: string }) => void
  clearResearchProgress: () => void
  setError: (err: string | null) => void
  setActiveAgentId: (id: string | null) => void
  startPipeline: (url: string) => Promise<void>
  resumePipeline: (fromStep: number) => Promise<void>
  loadRunFromApi: (detail: RunDetailApi) => void
  reset: () => void
}

export const useMesaStore = create<MesaStore>()((set) => ({
  runId: null,
  currentStep: 0,
  viewStep: 0,
  agentOutputs: {},
  isRunning: false,
  researchProgress: [],
  error: null,
  activeAgentId: null,
  setActiveAgentId: (id) => set({ activeAgentId: id }),
  setRunId: (id) => set({ runId: id }),
  setStep: (step) => set({ currentStep: step, viewStep: step }),
  setViewStep: (step) => set({ viewStep: step }),
  setAgentOutput: (step, output) =>
    set((state) => ({ agentOutputs: { ...state.agentOutputs, [step]: output } })),
  setIsRunning: (running) => set({ isRunning: running }),
  addResearchProgress: (evt) =>
    set((state) => {
      const existing = state.researchProgress.findIndex((s) => s.step === evt.step)
      const updated =
        existing >= 0
          ? state.researchProgress.map((s, i) =>
              i === existing ? { ...s, status: evt.status as ResearchProgressStep['status'] } : s
            )
          : [
              ...state.researchProgress,
              { step: evt.step, status: evt.status as ResearchProgressStep['status'] },
            ]
      return { researchProgress: updated }
    }),
  clearResearchProgress: () => set({ researchProgress: [] }),
  setError: (err) => set({ error: err }),
  startPipeline: async (url: string) => {
    if (IS_DEMO_MODE) {
      const { startDemoPipeline } = await import('../demo/demoPlayer')
      await startDemoPipeline(url)
      return
    }
    set({ error: null, isRunning: true, researchProgress: [] })
    try {
      const res = await fetch(`${API_BASE}/pipeline/start`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ url }),
      })
      if (!res.ok) {
        const detail = await res.json().catch(() => ({}))
        const msg = typeof detail?.detail === 'string' ? detail.detail : `Server error: ${res.status}`
        throw new Error(msg)
      }

      const reader = res.body?.getReader()
      if (!reader) throw new Error('No response stream')

      const decoder = new TextDecoder()
      let buffer = ''

      while (true) {
        const { done, value } = await reader.read()
        if (done) break

        buffer += decoder.decode(value, { stream: true })
        const parts = buffer.split('\n')
        buffer = parts.pop() ?? ''

        for (const part of parts) {
          const line = part.trim()
          if (!line.startsWith('data: ')) continue
          try {
            const event = JSON.parse(line.slice(6))

            if (event.type === 'init') {
              set({ runId: event.run_id })
            }

            if (event.type === 'progress') {
              const step = event.data?.step ?? event.step
              const status = event.data?.status ?? event.status
              if (step && status) {
                const s = useMesaStore.getState()
                const existing = s.researchProgress.findIndex((p) => p.step === step)
                const updated =
                  existing >= 0
                    ? s.researchProgress.map((p, i) =>
                        i === existing ? { ...p, status: status as ResearchProgressStep['status'] } : p
                      )
                    : [...s.researchProgress, { step, status: status as ResearchProgressStep['status'] }]
                set({ researchProgress: updated })
              }
            }

            if (event.type === 'state' && event.data) {
              for (const [key, step] of Object.entries(OUTPUT_KEYS)) {
                if (event.data[key] !== undefined) {
                  set((state) => ({
                    agentOutputs: { ...state.agentOutputs, [step]: event.data[key] },
                  }))
                }
              }
              // Track pipeline progress (don't auto-advance viewStep)
              if (event.data.current_step !== undefined) {
                const step = event.data.current_step as number
                const s = useMesaStore.getState()
                if (step >= s.currentStep) {
                  set({ currentStep: step })
                }
              }
            }

            if (event.type === 'done') {
              set({ isRunning: false, error: null })
              return
            }

            if (event.type === 'error') {
              set({ error: event.message, isRunning: false })
              return
            }
          } catch {
            // ignore parse errors on partial chunks
          }
        }
      }

      // Stream ended without a done/error event
      const s = useMesaStore.getState()
      const allDone = Object.keys(s.agentOutputs).length >= 6
      if (!allDone) {
        set({
          error: 'Pipeline stream ended unexpectedly — you can restart from the failed step.',
          isRunning: false,
        })
      } else {
        set({ isRunning: false })
      }
    } catch (err) {
      set({
        error: err instanceof Error ? err.message : 'Failed to connect to backend',
        isRunning: false,
      })
    }
  },
  resumePipeline: async (fromStep: number) => {
    if (IS_DEMO_MODE) {
      const { resumeDemoPipeline } = await import('../demo/demoPlayer')
      await resumeDemoPipeline(fromStep)
      return
    }
    const { runId } = useMesaStore.getState()
    if (!runId) {
      set({ error: 'No active run to resume' })
      return
    }
    set((state) => {
      const next: Record<number, unknown> = { ...state.agentOutputs }
      for (let i = fromStep; i <= 5; i++) {
        delete next[i]
      }
      return {
        error: null,
        isRunning: true,
        researchProgress: [],
        agentOutputs: next,
        currentStep: fromStep > 0 ? fromStep - 1 : 0,
      }
    })
    try {
      const res = await fetch(`${API_BASE}/pipeline/resume`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ run_id: runId, from_step: fromStep }),
      })
      if (!res.ok) {
        const detail = await res.json().catch(() => ({}))
        const msg = typeof detail?.detail === 'string' ? detail.detail : `Server error: ${res.status}`
        throw new Error(msg)
      }

      const reader = res.body?.getReader()
      if (!reader) throw new Error('No response stream')

      const decoder = new TextDecoder()
      let buffer = ''

      while (true) {
        const { done, value } = await reader.read()
        if (done) break

        buffer += decoder.decode(value, { stream: true })
        const parts = buffer.split('\n')
        buffer = parts.pop() ?? ''

        for (const part of parts) {
          const line = part.trim()
          if (!line.startsWith('data: ')) continue
          try {
            const event = JSON.parse(line.slice(6))

            if (event.type === 'progress') {
              const step = event.data?.step ?? event.step
              const status = event.data?.status ?? event.status
              if (step && status) {
                const s = useMesaStore.getState()
                const existing = s.researchProgress.findIndex((p) => p.step === step)
                const updated =
                  existing >= 0
                    ? s.researchProgress.map((p, i) =>
                        i === existing ? { ...p, status: status as ResearchProgressStep['status'] } : p
                      )
                    : [...s.researchProgress, { step, status: status as ResearchProgressStep['status'] }]
                set({ researchProgress: updated })
              }
            }

            if (event.type === 'state' && event.data) {
              for (const [key, step] of Object.entries(OUTPUT_KEYS)) {
                if (event.data[key] !== undefined) {
                  set((state) => ({
                    agentOutputs: { ...state.agentOutputs, [step]: event.data[key] },
                  }))
                }
              }
              if (event.data.current_step !== undefined) {
                const step = event.data.current_step as number
                const s = useMesaStore.getState()
                if (step >= s.currentStep) {
                  set({ currentStep: step })
                }
              }
            }

            if (event.type === 'done') {
              set({ isRunning: false, error: null })
              return
            }

            if (event.type === 'error') {
              set({ error: event.message, isRunning: false })
              return
            }
          } catch {
            // ignore parse errors on partial chunks
          }
        }
      }

      const s = useMesaStore.getState()
      const allDone = Object.keys(s.agentOutputs).length >= 6
      if (!allDone) {
        set({
          error: 'Pipeline stream ended unexpectedly — you can restart from the failed step.',
          isRunning: false,
        })
      } else {
        set({ isRunning: false })
      }
    } catch (err) {
      set({
        error: err instanceof Error ? err.message : 'Failed to connect to backend',
        isRunning: false,
      })
    }
  },
  loadRunFromApi: (detail) => {
    const outputs: Record<number, unknown> = {}
    for (let i = 0; i <= 5; i++) {
      const v = detail.output[`agent_${i}`]
      if (v !== undefined && v !== null) {
        outputs[i] = v
      }
    }
    let maxStep = 0
    for (let i = 0; i <= 5; i++) {
      if (outputs[i] !== undefined) maxStep = i
    }
    set({
      runId: detail.run_id,
      currentStep: maxStep,
      viewStep: 0,
      agentOutputs: outputs,
      isRunning: false,
      researchProgress: [],
      error: null,
      activeAgentId: null,
    })
  },
  reset: () =>
    set({ runId: null, currentStep: 0, viewStep: 0, agentOutputs: {}, isRunning: false, researchProgress: [], error: null, activeAgentId: null }),
}))
