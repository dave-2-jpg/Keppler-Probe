import { useEffect, useState } from 'react'
import { listRuns, loadRun } from './api'
import CelestialBackground from './celestial/CelestialBackground'
import CrawlReplay from './crawl/CrawlReplay'
import MissionReport from './report/MissionReport'
import SurveyView from './survey/SurveyView'
import ConstellationView from './sky/ConstellationView'
import type { RunBundle, RunManifest } from './types'

type Tab = 'survey' | 'sky' | 'report'

export default function App() {
  const [runs, setRuns] = useState<RunManifest[] | null>(null)
  const [runId, setRunId] = useState<string | null>(() => new URLSearchParams(location.search).get('run'))
  const [run, setRun] = useState<RunBundle | null>(null)
  const [tab, setTab] = useState<Tab>('survey')
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    listRuns()
      .then((r) => {
        setRuns(r)
        setRunId((cur) => cur ?? r[0]?.id ?? null)
      })
      .catch((e) => setError(`Could not reach the API (${e.message}). Is the backend running on port 8000?`))
  }, [])

  useEffect(() => {
    if (!runId) return
    setRun(null)
    history.replaceState(null, '', `?run=${encodeURIComponent(runId)}`)
    loadRun(runId).then(setRun).catch((e) => setError(e.message))
  }, [runId])

  // A run still in progress: refresh it until it finishes (the survey streams its own events).
  const live = !!run?.manifest.live
  useEffect(() => {
    if (!live || !runId) return
    const t = setInterval(() => {
      loadRun(runId).then((r) => { if (!r.manifest.live) setRun(r) }).catch(() => {})
    }, 4000)
    return () => clearInterval(t)
  }, [live, runId])

  return (
    <div className="app">
      <CelestialBackground paused={!!run && tab === 'sky'} />
      <header data-avoid>
        <div className="brand">
          <svg className="logo" viewBox="-12 -12 24 24" aria-hidden="true">
            <g className="logo-probe">
              {/* The survey probe on a diagonal: solar panels, a body, and a dish aimed at the page. */}
              <g transform="rotate(45)">
                <rect x="-11" y="-2.8" width="6" height="5.6" rx="0.8" />
                <rect x="5" y="-2.8" width="6" height="5.6" rx="0.8" />
                <path d="M-8 -2.8v5.6M8 -2.8v5.6M-5 0h2.4M2.6 0H5M0 3.6v1.8" />
                <rect className="logo-body" x="-2.6" y="-4" width="5.2" height="7.6" rx="1.3" />
                <path className="logo-body" d="M-3.6 8.6a3.6 3.6 0 0 1 7.2 0z" />
              </g>
            </g>
          </svg>
          Keppler-Probe
        </div>
        {runs && runs.length > 0 && (
          <select className="run-pick" value={runId ?? ''} onChange={(e) => setRunId(e.target.value)}>
            {runs.map((r) => (
              <option key={r.id} value={r.id}>
                {r.title} — {r.node_count} bodies
              </option>
            ))}
          </select>
        )}
        <nav>
          <button className={tab === 'survey' ? 'on' : ''} aria-pressed={tab === 'survey'} onClick={() => setTab('survey')}>Probe survey</button>
          <button className={tab === 'sky' ? 'on' : ''} aria-pressed={tab === 'sky'} onClick={() => setTab('sky')}>Constellation</button>
          <button className={tab === 'report' ? 'on' : ''} aria-pressed={tab === 'report'} onClick={() => setTab('report')}>Report</button>
        </nav>
        {run && (
          <div className="run-meta">
            {run.manifest.sections_read}/{run.manifest.sections_total} sections read
            {!run.manifest.sample && ` · $${run.manifest.cost_usd.toFixed(2)}`}
          </div>
        )}
      </header>
      {run?.manifest.sample && (
        <div className="sample-banner" data-avoid>Sample data: a generated practice PDF, surveyed by the real free pipeline, with hand-written answers standing in for the model calls.</div>
      )}
      <main>
        {error && <div className="empty" data-avoid>{error}</div>}
        {!error && runs && runs.length === 0 && (
          <div className="empty" data-avoid>
            No runs yet. Create one with <code>python -m keppler run book.pdf --goal "…"</code>, or a sample with{' '}
            <code>python -m keppler demo</code>.
          </div>
        )}
        {!error && runId && !run && <div className="empty" data-avoid>Loading…</div>}
        {run && tab === 'survey' && (
          <SurveyView
            key={run.manifest.id}
            run={run}
            onOpenReport={() => setTab('report')}
            fallback={<CrawlReplay run={run} onOpenSky={() => setTab('sky')} />}
          />
        )}
        {run && tab === 'sky' && <ConstellationView key={run.manifest.id} run={run} />}
        {run && tab === 'report' && <MissionReport key={run.manifest.id} run={run} />}
      </main>
    </div>
  )
}
