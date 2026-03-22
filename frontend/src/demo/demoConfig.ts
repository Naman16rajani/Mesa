/**
 * demoConfig.ts — Demo mode flag, isolated to break the circular dependency
 * between useMesaStore and demoPlayer.
 */
export const IS_DEMO_MODE = import.meta.env.VITE_DEMO_MODE === 'cached'

/** If set (0–6), startDemoPipeline fails after completing steps 0..n-1 (resume demo). */
export const DEMO_FAIL_AFTER_STEP: number = (() => {
  const v = import.meta.env.VITE_DEMO_FAIL_AFTER_STEP
  if (v === undefined || v === '') return -1
  const n = parseInt(String(v), 10)
  return Number.isNaN(n) ? -1 : n
})()
