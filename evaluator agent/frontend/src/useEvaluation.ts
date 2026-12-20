import { useEffect, useState } from 'react'
import type { EvaluationResponse } from './types'

export const API = (import.meta.env.VITE_EVAL_API_URL || 'http://localhost:8082').replace(/\/$/, '')

// Poll sequentially: slow requests never overlap, and leaving the page cancels work.
export function useEvaluation(room: string, cycle: number) {
  const [data, setData] = useState<EvaluationResponse | null>(null)
  const [error, setError] = useState('')
  const [expired, setExpired] = useState(false)
  useEffect(() => {
    setData(null); setError(''); setExpired(false)
    const controller = new AbortController()
    const start = Date.now()
    let timer: ReturnType<typeof setTimeout>
    const deadline = setTimeout(() => {
      setExpired(true); controller.abort(); clearTimeout(timer)
    }, 300_000)
    async function poll() {
      const request = new AbortController()
      const cancel = () => request.abort()
      controller.signal.addEventListener('abort', cancel, { once: true })
      const timeout = setTimeout(cancel, 15_000)
      let terminal = false
      try {
        const res = await fetch(`${API}/evaluation/${encodeURIComponent(room)}`, { signal: request.signal })
        if (res.status === 404) {
          if (controller.signal.aborted) return
          setData({ status: 'not_found', report: null, room_name: room, updated_at: '' })
          setError('')
          terminal = Date.now() - start >= 60_000
          if (terminal) setExpired(true)
        } else {
          if (!res.ok) throw new Error(`Report service returned HTTP ${res.status}.`)
          const next: EvaluationResponse = await res.json()
          if (controller.signal.aborted) return
          if (!['pending', 'running', 'interview_in_progress', 'done', 'failed', 'insufficient_data', 'not_found'].includes(next.status)) {
            throw new Error('The report service returned an unexpected response.')
          }
          if (next.status === 'done' && (!next.report || !Array.isArray(next.report.category_scores))) {
            throw new Error('The completed report is missing its scores.')
          }
          setData(next); setError('')
          terminal = ['done', 'failed', 'insufficient_data'].includes(next.status)
        }
      } catch (e) {
        if (!controller.signal.aborted) setError(e instanceof Error && e.name !== 'AbortError'
          ? e.message : 'The report service is taking too long to respond.')
      } finally {
        clearTimeout(timeout)
        controller.signal.removeEventListener('abort', cancel)
        if (terminal) clearTimeout(deadline)
        else if (!controller.signal.aborted) timer = setTimeout(poll, 2000)
      }
    }
    void poll()
    return () => { controller.abort(); clearTimeout(timer); clearTimeout(deadline) }
  }, [room, cycle])
  return { data, error, expired }
}
