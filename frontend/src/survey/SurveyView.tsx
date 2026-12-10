import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { loadEvents } from '../api'
import type { RunBundle, SurveyEvent } from '../types'
import LightCurve from './LightCurve'
import MissionPanel from './MissionPanel'
import PageField from './PageField'
import { durationOf, foldTo } from './replay'

interface Props {
  run: RunBundle
  onOpenReport: () => void
  /** Shown for older runs that have no events.jsonl. */
  fallback: ReactNode
}

/** The probe survey: live page view, light curve and mission panel, replayed from events.jsonl. */
export default function SurveyView({ run, onOpenReport, fallback }: Props) {
  const { manifest, graph } = run
  const [events, setEvents] = useState<SurveyEvent[] | null>(null)
  const [exists, setExists] = useState(true)
  const [i, setI] = useState(0)
  const [playing, setPlaying] = useState(true)
  const [speed, setSpeed] = useState(1)
  const live = !!manifest.live
  const next = useRef(0) // events already loaded; the view is remounted per run

  // Load, and keep polling while the run is still in progress.
  useEffect(() => {
    let alive = true
    let timer = 0
    const pull = async () => {
      try {
        const r = await loadEvents(manifest.id, next.current)
        if (!alive) return
        setExists(r.exists)
        next.current = r.next
        if (r.events.length) setEvents((prev) => [...(prev ?? []), ...r.events])
        else setEvents((prev) => prev ?? [])
      } catch {
        if (alive) setEvents((prev) => prev ?? [])
      }
      if (alive && live) timer = window.setTimeout(pull, 1000)
    }
    pull()
    return () => {
      alive = false
      clearTimeout(timer)
    }
  }, [manifest.id, live])

  const evs = useMemo(() => events ?? [], [events])
  const last = evs.length - 1
  const state = useMemo(() => foldTo(evs, i), [evs, i])
  const nodes = useMemo(() => new Map(graph.nodes.map((n) => [n.id, n])), [graph])
  const done = !live && i >= last

  useEffect(() => {
    if (!playing || i >= last) return
    const t = setTimeout(() => setI((x) => Math.min(x + 1, last)), durationOf(evs[i + 1], state) / speed)
    return () => clearTimeout(t)
  }, [i, playing, speed, last, evs, state])

  if (events && !exists && !live) return <>{fallback}</>
  if (!events) return <div className="empty" data-avoid>Loading the survey…</div>

  const files = state.docs.map((d) => d.file).join(' + ') || manifest.documents.map((d) => d.file_name).join(' + ')
  const label = `${files} · ${state.done} of ${Math.max(state.total, state.done)} objects catalogued`
  const reportReached = !!state.report

  return (
    <div className="survey">
      <div className="survey-main">
        <PageField runId={manifest.id} state={state} />
        <div className="survey-bar" data-avoid>
          <div className="controls">
            <button onClick={() => { if (done) setI(0); setPlaying(!playing || done) }}>
              {playing && !done ? '❚❚ Pause' : done ? '↺ Replay' : '▶ Play'}
            </button>
            <button onClick={() => setI((x) => Math.min(last, x + 1))} disabled={i >= last}>Step ›</button>
            <select value={speed} onChange={(e) => setSpeed(Number(e.target.value))} aria-label="Replay speed">
              {[0.5, 1, 2, 4, 8].map((s) => <option key={s} value={s}>{s}×</option>)}
            </select>
            {live && <span className="live-dot">live</span>}
            {reportReached && (
              <button className="primary report-btn" onClick={onOpenReport}>Mission report →</button>
            )}
          </div>
          <LightCurve total={evs.length} index={i} dips={state.dips} label={label} onSeek={(k) => { setI(Math.max(0, Math.min(last, k))); setPlaying(false) }} />
          <div className="survey-summary">
            {state.report
              ? `${state.report.findings.length} discoveries · ${state.report.checks.passed} confirmations · every object cites its page`
              : ' '}
          </div>
        </div>
      </div>
      <MissionPanel goal={manifest.goal} state={state} nodes={nodes} onSeek={(k) => { setI(k); setPlaying(false) }} />
    </div>
  )
}
