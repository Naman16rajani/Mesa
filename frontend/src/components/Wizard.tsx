import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useMesaStore } from '../store/useMesaStore'

const reset = () => useMesaStore.getState().reset()
import AgentStep from './AgentStep'
import AssistantDrawer from './AssistantDrawer'
import SummaryPage from './SummaryPage'

const AGENTS = [
  { name: 'Research Scout', description: 'Company intelligence & competitor analysis' },
  { name: 'Marketing Profile', description: 'Brand DNA, positioning & USPs' },
  { name: 'Audience Identifier', description: 'Synthetic audience segments' },
  { name: 'Content Strategist', description: 'Social, email, blog & calendar' },
  { name: 'Sales Agent', description: 'Outreach sequences & pipeline stages' },
  { name: 'Ad Creative', description: 'Ad copy, visuals & A/B variants' },
  { name: 'Marketing Package', description: 'Your complete marketing materials' },
]

function StepStatus({ index, currentStep }: { index: number; currentStep: number }) {
  if (index < currentStep) {
    // Completed
    return (
      <div className="w-6 h-6 rounded-full bg-success flex items-center justify-center flex-shrink-0">
        <svg className="w-3 h-3 text-white" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={3}>
          <path strokeLinecap="round" strokeLinejoin="round" d="M5 13l4 4L19 7" />
        </svg>
      </div>
    )
  }
  if (index === currentStep) {
    // Active
    return (
      <div className="w-6 h-6 rounded-full border-2 border-teal-600 bg-teal-100 flex items-center justify-center flex-shrink-0">
        <div className="w-2 h-2 rounded-full bg-teal-600 animate-pulse" />
      </div>
    )
  }
  // Pending
  return (
    <div className="w-6 h-6 rounded-full border-2 border-ink/20 bg-cream-dark flex items-center justify-center flex-shrink-0">
      <span className="text-ink-faint text-xs font-medium">{index + 1}</span>
    </div>
  )
}

function firstMissingAgentIndex(agentOutputs: Record<number, unknown>): number | null {
  for (let i = 0; i <= 5; i++) {
    if (agentOutputs[i] === undefined) return i
  }
  return null
}

export default function Wizard() {
  const [assistantOpen, setAssistantOpen] = useState(false)
  const { currentStep, viewStep, setViewStep, runId, agentOutputs, error, resumePipeline, isRunning } =
    useMesaStore()
  const canGoNext = viewStep < currentStep || (agentOutputs[viewStep] !== undefined && viewStep < AGENTS.length - 1)
  const pipelineStopped = !isRunning && !!runId
  const missingStep = firstMissingAgentIndex(agentOutputs)
  const resumeFromStep = pipelineStopped && missingStep !== null && missingStep <= currentStep + 1
    ? missingStep
    : null

  return (
    <div className="min-h-screen bg-cream flex flex-col">
      <header className="flex-shrink-0 flex items-center justify-end gap-2 px-4 py-3 border-b border-ink/10 bg-cream-dark/50">
        <button
          type="button"
          onClick={() => setAssistantOpen(true)}
          className="flex items-center gap-2 rounded-xl px-4 py-2 text-sm font-semibold text-ink bg-white border border-ink/10 shadow-sm hover:border-teal-600/30 hover:bg-teal-50/50 transition-colors"
        >
          <svg className="w-5 h-5 text-teal-700" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              d="M19 11a7 7 0 01-7 7m0 0a7 7 0 01-7-7m7 7v4m0 0H8m4 0h4m-4-8a3 3 0 01-3-3V5a3 3 0 116 0v6a3 3 0 01-3 3z"
            />
          </svg>
          Assistant
        </button>
      </header>

      <div className="flex flex-1 min-h-0">
      {/* Sidebar — step indicator */}
      <aside className="w-72 border-r border-ink/10 bg-cream-dark flex flex-col py-8 px-6 gap-2">
        {/* Mesa wordmark */}
        <div className="mb-8">
          <h1 className="font-display text-2xl font-black tracking-tighter bg-gradient-to-r from-teal-700 to-gold-500 bg-clip-text text-transparent">
            Mesa
          </h1>
          {runId && (
            <p className="text-ink-faint text-xs mt-1 truncate">
              Run: {runId.slice(0, 8)}...
            </p>
          )}
          <div className="mt-3 flex flex-col gap-1.5 text-xs">
            <Link to="/history" className="text-teal-700 font-medium hover:underline">
              Run history
            </Link>
            <Link to="/" onClick={reset} className="text-ink-muted hover:text-ink hover:underline">
              New pipeline
            </Link>
          </div>
        </div>

        {/* Steps */}
        <div className="flex flex-col gap-1">
          {AGENTS.map((agent, index) => {
            const isActive = index === currentStep
            const isComplete = index < currentStep
            const isClickable = index <= currentStep
            const isViewing = index === viewStep

            return (
              <div
                key={index}
                onClick={isClickable ? () => setViewStep(index) : undefined}
                className={`flex items-start gap-3 p-3 rounded-xl transition-all duration-200 ${
                  isViewing
                    ? 'bg-teal-100 border border-teal-600/20'
                    : isActive
                      ? 'bg-teal-50 border border-teal-600/10'
                      : 'border border-transparent hover:bg-white/60'
                } ${isClickable ? 'cursor-pointer' : ''}`}
              >
                <div className="mt-0.5">
                  <StepStatus index={index} currentStep={currentStep} />
                </div>
                <div className="flex flex-col gap-0.5 min-w-0">
                  <span
                    className={`text-sm font-semibold truncate ${
                      isViewing ? 'text-teal-700' : isActive ? 'text-teal-600' : isComplete ? 'text-ink-muted' : 'text-ink-faint'
                    }`}
                  >
                    {agent.name}
                  </span>
                  <span className="text-xs text-ink-faint truncate">
                    {agent.description}
                  </span>
                </div>
              </div>
            )
          })}
        </div>

        {/* Connector line — visual guide between steps */}
        <div className="mt-auto pt-6 border-t border-ink/10">
          <div className="flex items-center gap-2">
            <div className="w-2 h-2 rounded-full bg-teal-600" />
            <p className="text-ink-faint text-xs">
              Step {currentStep + 1} of {AGENTS.length}
            </p>
          </div>
        </div>
      </aside>

      {/* Main content area */}
      <main className="flex-1 overflow-y-auto bg-cream">
        <div className="max-w-3xl mx-auto py-12 px-8">
          {error && (
            <div
              role="alert"
              className="mb-6 rounded-xl border border-error/30 bg-error/5 px-4 py-3 text-sm text-error"
            >
              <p className="font-semibold text-error">Pipeline stopped</p>
              <p className="mt-1 text-error/90 whitespace-pre-wrap break-words">{error}</p>
            </div>
          )}
          {/* "Back to current step" banner */}
          {viewStep !== currentStep && viewStep < 6 && (
            <button
              onClick={() => setViewStep(currentStep)}
              className="mb-6 w-full flex items-center justify-between px-4 py-3 rounded-xl bg-teal-50 border border-teal-200 text-teal-700 text-sm font-medium hover:bg-teal-100 transition-colors"
            >
              <span>Viewing: {AGENTS[viewStep]?.name} (completed)</span>
              <span className="flex items-center gap-1">
                Back to {AGENTS[currentStep]?.name ?? 'current step'}
                <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                  <path strokeLinecap="round" strokeLinejoin="round" d="M9 5l7 7-7 7" />
                </svg>
              </span>
            </button>
          )}

          {viewStep >= 6 ? (
            <SummaryPage />
          ) : viewStep < currentStep ? (
            <AgentStep
              stepIndex={viewStep}
              agentName={AGENTS[viewStep]?.name ?? 'Agent'}
              readOnly
            />
          ) : (
            <AgentStep
              stepIndex={viewStep}
              agentName={AGENTS[viewStep]?.name ?? 'Agent'}
            />
          )}

          {/* Next / Previous navigation */}
          {viewStep < 6 && (
            <div className="flex items-center justify-between mt-8 pt-6 border-t border-ink/10 gap-3 flex-wrap">
              <button
                onClick={() => setViewStep(viewStep - 1)}
                disabled={viewStep === 0}
                className="flex items-center gap-2 px-4 py-2.5 rounded-xl text-sm font-medium transition-colors disabled:opacity-0 disabled:pointer-events-none text-ink-muted hover:text-ink hover:bg-white/80"
              >
                <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                  <path strokeLinecap="round" strokeLinejoin="round" d="M15 19l-7-7 7-7" />
                </svg>
                Previous
              </button>
              <div className="flex items-center gap-2 flex-wrap justify-end">
                {resumeFromStep !== null && (
                  <button
                    type="button"
                    onClick={() => resumePipeline(resumeFromStep)}
                    disabled={isRunning}
                    className="flex items-center gap-2 px-4 py-2.5 rounded-xl text-sm font-semibold transition-all disabled:opacity-40 disabled:pointer-events-none border-2 border-rust/40 text-rust bg-white hover:bg-rust/5"
                  >
                    Restart from {AGENTS[resumeFromStep]?.name ?? 'this step'}
                  </button>
                )}
                <button
                  onClick={() => setViewStep(viewStep + 1)}
                  disabled={!canGoNext}
                  className="flex items-center gap-2 px-5 py-2.5 rounded-xl text-sm font-semibold transition-all disabled:opacity-40 disabled:pointer-events-none bg-teal-600 text-white hover:bg-teal-700 shadow-sm"
                >
                  {viewStep === AGENTS.length - 2 ? 'View Summary' : `Next: ${AGENTS[viewStep + 1]?.name ?? ''}`}
                  <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                    <path strokeLinecap="round" strokeLinejoin="round" d="M9 5l7 7-7 7" />
                  </svg>
                </button>
              </div>
            </div>
          )}
        </div>
      </main>
      </div>

      <AssistantDrawer open={assistantOpen} onClose={() => setAssistantOpen(false)} />
    </div>
  )
}
