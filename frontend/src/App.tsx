import { useEffect, useState } from 'react'
import { listRuns, loadRun } from './api'
import CelestialBackground from './celestial/CelestialBackground'
import { starPath } from './celestial/shape'
import CrawlReplay from './crawl/CrawlReplay'
import ConstellationView from './sky/ConstellationView'
import type { RunBundle, RunManifest } from './types'

type Tab = 'crawl' | 'sky'

export default function App() {
  const [runs, setRuns] = useState<RunManifest[] | null>(null)
  const [runId, setRunId] = useState<string | null>(() => new URLSearchParams(location.search).get('run'))
  const [run, setRun] = useState<RunBundle | null>(null)
  const [tab, setTab] = useState<Tab>('crawl')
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

  return (
    <div className="app">
      <CelestialBackground paused={!!run && tab === 'sky'} />
      <header data-avoid>
        <div className="brand">
          <svg className="logo" viewBox="-10 -10 20 20" aria-hidden="true"><path d={starPath(5, 9)} /></svg>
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
          <button className={tab === 'crawl' ? 'on' : ''} aria-pressed={tab === 'crawl'} onClick={() => setTab('crawl')}>Probe crawl</button>
          <button className={tab === 'sky' ? 'on' : ''} aria-pressed={tab === 'sky'} onClick={() => setTab('sky')}>Constellation</button>
        </nav>
        {run && (
          <div className="run-meta">
            {run.manifest.sections_read}/{run.manifest.sections_total} sections read
            {!run.manifest.sample && ` · $${run.manifest.cost_usd.toFixed(2)}`}
          </div>
        )}
      </header>
      {run?.manifest.sample && (
        <div className="sample-banner" data-avoid>Sample data, written by hand to demo the interface. It was not extracted from a real PDF.</div>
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
        {run && tab === 'crawl' && <CrawlReplay key={run.manifest.id} run={run} onOpenSky={() => setTab('sky')} />}
        {run && tab === 'sky' && <ConstellationView key={run.manifest.id} run={run} />}
      </main>
    </div>
  )
}
