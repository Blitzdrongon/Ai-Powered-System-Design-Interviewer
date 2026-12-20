import { useState, type ReactNode } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { API, useEvaluation } from './useEvaluation'
import { formatScore, getDimensionLabel, getCategoryWeight, scoreBandLabel, orderDimensions } from './reportHelpers'
import type { EvaluationReport } from './types'
import { History } from './History'

const INTERVIEW_URL = import.meta.env.VITE_INTERVIEW_URL || 'http://localhost:5173'

function Shell({ children }: { children: ReactNode }) {
  return <>
    <a className="skip" href="#content">Skip to report</a>
    <header className="topbar"><Link className="brand" to="/"><span className="brand-mark" aria-hidden="true">AI</span> AI-Powered System Design Interview <span className="brand-sub">/ Evaluation</span></Link>
      <nav className="tools" aria-label="Main navigation"><Link className="button" to="/">History</Link><a className="button primary" href={INTERVIEW_URL}>New interview <span aria-hidden="true">↗</span></a></nav></header>
    {children}
    <footer className="page-footer">Built for better conversations about system design.</footer>
  </>
}

export function App() {
  const [room, setRoom] = useState('')
  const navigate = useNavigate()
  return <Shell><main id="content" className="report-layout">
    <p className="eyebrow">YOUR NEXT STEP</p><h1>Turn feedback<br />into your next breakthrough.</h1>
    <p className="lede">Review your interview, understand your decisions, and leave with a focused practice plan.</p>
    <History />
    <form className="panel lookup" onSubmit={e => { e.preventDefault(); if (room.trim()) navigate(`/report/${encodeURIComponent(room.trim())}`) }}>
      <label htmlFor="room">Open an interview report</label><p id="room-help">Enter the room ID from your interview link.</p>
      <div className="form-row"><input id="room" required value={room} onChange={e => setRoom(e.target.value)} placeholder="interview-…" aria-describedby="room-help" /><button className="primary">View report →</button></div>
    </form>
  </main></Shell>
}

export function Report() {
  const { roomName = '' } = useParams()
  return <ReportRoom key={roomName} room={roomName} />
}

function ReportRoom({ room }: { room: string }) {
  const [cycle, setCycle] = useState(0)
  const [retrying, setRetrying] = useState(false)
  const [retryError, setRetryError] = useState('')
  const { data, error, expired } = useEvaluation(room, cycle)
  async function retry() {
    if (retrying) return
    setRetrying(true); setRetryError('')
    try {
      const response = await fetch(`${API}/retry/${encodeURIComponent(room)}`, { method: 'POST', signal: AbortSignal.timeout(15_000) })
      if (!response.ok) throw new Error(`Could not retry evaluation (HTTP ${response.status}).`)
      setCycle(c => c + 1)
    } catch (e) { setRetryError(e instanceof Error ? e.message : 'Could not retry evaluation.') }
    finally { setRetrying(false) }
  }
  const report = data?.status === 'done' ? data.report : null
  const failed = data?.status === 'failed'
  const insufficient = data?.status === 'insufficient_data'
  const missing = expired && data?.status === 'not_found'
  const title = failed ? 'We couldn’t finish your report.' : insufficient ? 'A little more conversation is needed.'
    : missing ? 'We couldn’t find this interview.' : expired ? 'Your report needs more time.' : 'Your report is taking shape.'
  return <Shell><main id="content" className="report-layout">
    <div className="page-heading"><div><p className="eyebrow">SYSTEM DESIGN · INTERVIEW REVIEW</p><h1>{report ? 'Your interview, in perspective.' : 'Interview report'}</h1>
      <p className="session-id">{room}{data?.updated_at && ` · ${new Date(data.updated_at).toLocaleString()}`}</p></div>
      {report && <div className="tools"><button onClick={() => window.print()}>Print / Save PDF</button><button onClick={() => download(report, room)}>Download JSON</button></div>}
    </div>
    {report ? <Dashboard report={report} room={room} /> : <section className="panel pending">
      {!failed && !insufficient && !expired && <progress aria-label="Preparing interview report" />}
      <h2>{title}</h2>
      <p>{failed ? 'Your interview is saved. Try generating the evaluation again.' : insufficient ? 'No candidate answers were recorded. Start another interview and answer a question to receive feedback.'
        : missing ? 'Check the room ID, or return to your interview link.' : expired ? 'You can check again without starting another evaluation.'
        : data?.status === 'interview_in_progress' || data?.status === 'not_found' ? 'Waiting for the interview to finish saving…' : 'Reviewing your answers and preparing your feedback. You can return to this link later.'}</p>
      {failed && data?.error && <p className="error" role="alert">{data.error}</p>}
      {(error || retryError) && <p className="error" role="alert">{retryError || error} Check that the evaluation service is available.</p>}
      <div className="tools">{failed && <button className="primary" disabled={retrying} onClick={retry}>{retrying ? 'Retrying…' : 'Retry evaluation'}</button>}
        {(expired || error) && <button onClick={() => setCycle(c => c + 1)}>Check again</button>}
        {missing && <Link className="button" to="/">Find a report</Link>}</div>
    </section>}
  </main></Shell>
}

function Dashboard({ report, room }: { report: EvaluationReport; room: string }) {
  const dimensions = orderDimensions(report.category_scores)
  const assessed = dimensions.filter(d => d.score !== null)
  const [checked, setChecked] = useState<Record<string, boolean>>(() => {
    try { return JSON.parse(localStorage.getItem(`practice:${room}`) || '{}') || {} } catch { return {} }
  })
  function toggle(key: string) {
    const next = { ...checked, [key]: !checked[key] }; setChecked(next)
    try { localStorage.setItem(`practice:${room}`, JSON.stringify(next)) } catch { /* Session-only when storage is unavailable. */ }
  }
  return <>
    <nav className="section-nav" aria-label="Report sections"><a href="#overview">Overview</a><a href="#dimensions">Score breakdown</a><a href="#practice">Practice plan</a></nav>
    <section id="overview" className="overview">
      <div className="score-panel"><p className="eyebrow">OVERALL SCORE</p><div className="big-score">{report.overall_score === null ? '—' : formatScore(report.overall_score)}<span>/ 10</span></div>
        <span className="score-band">{scoreBandLabel(report.overall_score)}</span><p>A weighted assessment of your interview.</p><small>{assessed.length} of {dimensions.length} dimensions assessed. Unassessed dimensions are excluded.</small></div>
      <div className="panel"><p className="eyebrow">AT A GLANCE</p><h2>Your skill profile</h2>
        <div className="profile">{dimensions.map(d => <div key={d.category}><div className="bar-label"><span>{getDimensionLabel(d.category, report.categories_meta)}</span><strong>{d.score === null ? 'Not assessed' : `${formatScore(d.score)} / 10`}</strong></div>
          <div className="bar" aria-hidden="true"><span style={{ width: `${Math.max(0, Math.min(10, d.score ?? 0)) * 10}%` }} /></div></div>)}</div>
      </div>
    </section>
    <section id="dimensions"><div className="section-heading"><div><p className="eyebrow">THE REASONING BEHIND YOUR SCORE</p><h2>Score breakdown</h2></div><span className="muted">Grounded in your interview</span></div>
      <div className="dimension-grid">{dimensions.map((d, i) => {
        const weight = report.categories_meta ? getCategoryWeight(d.category, report.categories_meta) : null
        return <article className="panel dimension" key={d.category}><div className="dimension-top"><span className="number">0{i + 1}</span><span className="pill">{d.score === null ? 'Not assessed' : `${formatScore(d.score)} / 10`}</span></div>
          <h3>{getDimensionLabel(d.category, report.categories_meta)}</h3>{weight !== null && <p className="weight">Rubric weight · {weight}%</p>}
          <p>{d.explanation}</p>{d.limitations && <p className="limitation">{d.limitations}</p>}
          {!!d.evidence?.length && <details><summary>Interview evidence ({d.evidence.length})</summary>{d.evidence.map((quote, index) => <blockquote key={index}>{quote}
            {report.unsupported_evidence?.some(e => e.category === d.category && e.evidence === quote) && <small className="unverified">Not verified against the transcript</small>}</blockquote>)}</details>}
        </article>
      })}</div>
    </section>
    <section className="feedback-grid"><Feedback title="What worked well" eyebrow="KEEP BUILDING ON THIS" items={report.strengths} /><Feedback title="Where to focus next" eyebrow="ROOM TO GROW" items={report.weaknesses} /></section>
    <section id="practice"><div className="section-heading"><div><p className="eyebrow">FROM FEEDBACK TO ACTION</p><h2>Your practice plan</h2></div><span className="muted">Check off progress as you go</span></div>
      <div className="panel recommendations"><h3>Recommended next steps</h3>{report.improvement_recommendations?.length ? <ol>{report.improvement_recommendations.map((r, i) => <li key={i}>{r}</li>)}</ol> : <p>No additional recommendations in this report.</p>}</div>
      <div className="study-grid">{report.study_plan?.map((item, i) => <article className="panel" key={i}><span className="number">PRACTICE {i + 1}</span><h3>{item.topic}</h3><p>{item.why_it_matters}</p>
        <div className="checklist">{item.actions.map((action, j) => { const key = JSON.stringify([item.topic, action]); const id = `action-${i}-${j}`; return <div key={j}><input id={id} type="checkbox" checked={!!checked[key]} onChange={() => toggle(key)} /><label htmlFor={id}>{action}</label></div> })}</div>
      </article>)}</div>
    </section>
    {!!report.limitations?.length && <section className="panel limitations"><h2>Context & limitations</h2><ul>{report.limitations.map((l, i) => <li key={i}>{l}</li>)}</ul></section>}
  </>
}

function Feedback({ title, eyebrow, items }: { title: string; eyebrow: string; items: string[] }) {
  return <article className="panel"><p className="eyebrow">{eyebrow}</p><h2>{title}</h2>{items?.length ? <ul>{items.map((item, i) => <li key={i}>{item}</li>)}</ul> : <p>No observations recorded.</p>}</article>
}

function download(report: EvaluationReport, room: string) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(report, null, 2)], { type: 'application/json' }))
  const link = document.createElement('a'); link.href = url; link.download = `${room}-report.json`; link.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
