import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { API } from './useEvaluation'

type Interview = { room_name: string; session_id: string; started_at: string | null; updated_at: string | null; status: string; overall_score: number | null }
type HistoryResponse = { items: Interview[]; total: number }
const labels: Record<string, string> = { done: 'Report ready', failed: 'Evaluation failed', running: 'Evaluating', pending: 'Awaiting evaluation', interview_in_progress: 'Interview in progress', insufficient_data: 'No answers recorded' }
const PAGE_SIZE = 12

export function History() {
  const [params, setParams] = useSearchParams()
  const query = params.get('q') || ''
  const status = params.get('status') || 'all'
  const pageValue = Number(params.get('page') || 1)
  const page = Number.isSafeInteger(pageValue) && pageValue > 0 ? pageValue : 1
  const [search, setSearch] = useState(query)
  const [data, setData] = useState<HistoryResponse | null>(null)
  const [error, setError] = useState('')
  const [cycle, setCycle] = useState(0)
  useEffect(() => setSearch(query), [query])
  useEffect(() => {
    const controller = new AbortController()
    let timedOut = false
    const timeout = setTimeout(() => { timedOut = true; controller.abort() }, 15_000)
    setData(null); setError('')
    const request = new URLSearchParams({ q: query, status, offset: String((page - 1) * PAGE_SIZE), limit: String(PAGE_SIZE) })
    fetch(`${API}/interviews?${request}`, { signal: controller.signal }).then(async response => {
      if (!response.ok) throw new Error(`History could not load (HTTP ${response.status}).`)
      const result = await response.json()
      if (!Array.isArray(result.items) || typeof result.total !== 'number') throw new Error('The history service returned an unexpected response.')
      if (!controller.signal.aborted) setData(result)
    }).catch(e => {
      if (timedOut) setError('History took too long to load. Please try again.')
      else if (!controller.signal.aborted) setError(e instanceof Error ? e.message : 'Unable to load history.')
    }).finally(() => clearTimeout(timeout))
    return () => { controller.abort(); clearTimeout(timeout) }
  }, [query, status, page, cycle])
  function update(values: Record<string, string>) {
    const next = new URLSearchParams(params)
    for (const [key, value] of Object.entries(values)) {
      if (!value || value === 'all' || (key === 'page' && value === '1')) next.delete(key)
      else next.set(key, value)
    }
    setParams(next)
  }
  return <section className="history" aria-labelledby="history-heading">
    <div className="section-heading"><div><p className="eyebrow">YOUR PRACTICE JOURNEY</p><h2 id="history-heading">Interview history</h2></div><button onClick={() => setCycle(c => c + 1)}>Refresh history</button></div>
    <form className="history-filters" onSubmit={e => { e.preventDefault(); update({ q: search.trim(), page: '1' }) }}>
      <div><label htmlFor="history-search">Search by room ID</label><input id="history-search" maxLength={200} value={search} onChange={e => setSearch(e.target.value)} placeholder="interview-…" /></div>
      <div><label htmlFor="history-status">Status</label><select id="history-status" value={status} onChange={e => update({ status: e.target.value, page: '1' })}><option value="all">All interviews</option>{Object.entries(labels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></div>
      <button type="submit">Search</button>
    </form>
    {error ? <div className="panel"><p role="alert">{error}</p><button onClick={() => setCycle(c => c + 1)}>Try again</button></div>
      : !data ? <p role="status">Loading interview history…</p>
      : <>
        <p className="muted" role="status">{data.total} {data.total === 1 ? 'interview' : 'interviews'}{query || status !== 'all' ? ' matching your filters' : ' saved'}</p>
        {!data.items.length ? <div className="panel"><h3>{query || status !== 'all' ? 'No matching interviews' : page > 1 ? 'No interviews on this page' : 'Your first interview starts here'}</h3><p>{query || status !== 'all' ? 'Try a different room ID or clear the filters.' : page > 1 ? 'Return to the first page to see your interviews.' : 'Complete an interview and it will appear here, along with its evaluation status.'}</p>{(query || status !== 'all' || page > 1) && <button onClick={() => setParams({})}>Show all interviews</button>}</div>
          : <ul className="history-list">{data.items.map(item => <li className="panel history-row" key={item.session_id}>
            <div><span className={`pill history-status status-${item.status}`}>{labels[item.status] || item.status}</span><h3><Link to={`/report/${encodeURIComponent(item.room_name)}`}>{item.room_name}</Link></h3><p className="muted">{item.started_at ? 'Started' : 'Report updated'} {formatDate(item.started_at || item.updated_at)}</p></div>
            <div className="history-score"><span className="eyebrow">OVERALL SCORE</span><strong>{item.overall_score === null ? 'Not scored' : `${item.overall_score.toFixed(1)} / 10`}</strong></div>
            <Link className="button" to={`/report/${encodeURIComponent(item.room_name)}`}>{item.status === 'done' ? 'View report' : item.status === 'failed' ? 'Review & retry' : 'View status'} →</Link>
          </li>)}</ul>}
        {data.total > PAGE_SIZE && <nav className="history-pagination" aria-label="History pages"><button disabled={page === 1} onClick={() => update({ page: String(page - 1) })}>Previous</button><span>Page {page} of {Math.ceil(data.total / PAGE_SIZE)}</span><button disabled={page * PAGE_SIZE >= data.total} onClick={() => update({ page: String(page + 1) })}>Next</button></nav>}
      </>}
  </section>
}

function formatDate(value: string | null) {
  if (!value) return 'Date unavailable'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? 'Date unavailable' : date.toLocaleString()
}
