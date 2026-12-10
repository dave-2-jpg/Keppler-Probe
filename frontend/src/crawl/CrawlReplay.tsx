import { useEffect, useMemo, useRef, useState } from 'react'
import { smoothPath } from '../celestial/shape'
import { useReveal } from '../reveal'
import type { RunBundle, Section, TraceEvent } from '../types'

const SIZE = 1000
const C = SIZE / 2
const RING = [0, 170, 300, 410]

interface Pos { x: number; y: number; a: number }

interface CrawlState {
  indexed: Set<string>
  scores: Record<string, number>
  opened: Set<string>
  reading: Set<string>
  read: Set<string>
  skipped: Set<string>
  threads: { from: string | null; to: string }[]
  missing: number
  found: number
  tokens: number
  probeAt: string | null
  trail: string[]
  lastFound: { section: string; names: string[] } | null
}

function fold(events: TraceEvent[], upto: number): CrawlState {
  const s: CrawlState = {
    indexed: new Set(), scores: {}, opened: new Set(), reading: new Set(), read: new Set(), skipped: new Set(),
    threads: [], missing: 0, found: 0, tokens: 0, probeAt: null, trail: [], lastFound: null,
  }
  for (let i = 0; i <= upto && i < events.length; i++) {
    const e = events[i]
    const sid = e.section_id
    if (e.type === 'indexed' && sid) s.indexed.add(sid)
    else if (e.type === 'scores') {
      for (const [k, v] of Object.entries(e.data.scores ?? {})) s.scores[k] = (v as { score: number }).score
    } else if (e.type === 'open' && sid) s.opened.add(sid)
    else if (e.type === 'skip' && sid) s.skipped.add(sid)
    else if (e.stage === 'read' && e.type === 'start' && sid) {
      s.reading.add(sid)
      s.tokens += e.data.tokens ?? 0
    } else if (e.stage === 'read' && e.type === 'done' && sid) {
      s.reading.delete(sid)
      s.read.add(sid)
      const names: string[] = e.data.names ?? []
      s.found += (e.data.new_nodes ?? []).length
      s.lastFound = { section: sid, names }
    } else if (e.type === 'prereq') s.threads.push({ from: sid, to: e.data.target })
    else if (e.type === 'missing') s.missing += 1
    if (sid && (e.stage === 'scout' || e.stage === 'read' || e.stage === 'follow') && e.type !== 'scores') {
      const target = e.type === 'prereq' ? e.data.target : sid
      if (s.probeAt !== target) {
        s.probeAt = target
        s.trail = [...s.trail.slice(-10), target]
      }
    }
  }
  return s
}

function layoutWeb(sections: Section[]): Map<string, Pos> {
  const byId = new Map(sections.map((s) => [s.id, s]))
  const weight = new Map<string, number>()
  const w = (s: Section): number => {
    if (weight.has(s.id)) return weight.get(s.id)!
    const v = s.children.length ? s.children.reduce((a, c) => a + w(byId.get(c)!), 0) : 1
    weight.set(s.id, v)
    return v
  }
  const roots = sections.filter((s) => !s.parent)
  const total = roots.reduce((a, r) => a + w(r), 0) || 1
  const pos = new Map<string, Pos>()
  const place = (s: Section, a0: number, a1: number, depth: number) => {
    const a = (a0 + a1) / 2
    const r = RING[Math.min(depth, RING.length - 1)]
    pos.set(s.id, { x: C + Math.cos(a) * r, y: C + Math.sin(a) * r, a })
    let cur = a0
    for (const cid of s.children) {
      const c = byId.get(cid)!
      const span = ((a1 - a0) * w(c)) / w(s)
      place(c, cur, cur + span, depth + 1)
      cur += span
    }
  }
  let cur = -Math.PI / 2
  for (const r of roots) {
    const span = (Math.PI * 2 * w(r)) / total
    place(r, cur, cur + span, 1)
    cur += span
  }
  return pos
}

const DELAY: Record<string, number> = { indexed: 70, scores: 900, start: 650, done: 750, open: 700, skip: 260, prereq: 900 }

export default function CrawlReplay({ run, onOpenSky }: { run: RunBundle; onOpenSky: () => void }) {
  const { trace, sections, manifest } = run
  const pos = useMemo(() => layoutWeb(sections), [sections])
  const byId = useMemo(() => new Map(sections.map((s) => [s.id, s])), [sections])
  const [i, setI] = useState(0)
  const [playing, setPlaying] = useState(true)
  const [speed, setSpeed] = useState(1)
  const [hover, setHover] = useState<string | null>(null)
  const logRef = useRef<HTMLOListElement>(null)
  const sideRef = useRef<HTMLDivElement>(null)
  useReveal(sideRef)
  const state = useMemo(() => fold(trace, i), [trace, i])
  const done = i >= trace.length - 1

  useEffect(() => {
    if (!playing || done) return
    const next = trace[i + 1]
    const t = setTimeout(() => setI((x) => x + 1), (DELAY[next?.type] ?? 500) / speed)
    return () => clearTimeout(t)
  }, [i, playing, speed, done, trace])

  useEffect(() => {
    // Scroll only the log itself, never the page or the crawl column around it.
    const log = logRef.current
    if (log) log.scrollTop = log.scrollHeight
  }, [i])

  const probe = state.probeAt ? pos.get(state.probeAt) : undefined
  const sx = probe?.x ?? C
  const sy = probe?.y ?? C
  const trailPts = state.trail.map((id) => pos.get(id)).filter((p): p is Pos => !!p)
  const maxScore = Math.max(0.001, ...Object.values(state.scores))
  const rings = [1, 2, 3].map((lvl) =>
    sections.filter((s) => s.level === lvl || (lvl === 1 && !s.parent)).map((s) => pos.get(s.id)!).filter(Boolean).sort((a, b) => a.a - b.a),
  )
  const hovered = hover ? byId.get(hover) : undefined
  const current = trace[i]

  return (
    <div className="crawl">
      <div className="web-wrap">
        <svg viewBox={`0 0 ${SIZE} ${SIZE}`} className="web">
          <defs>
            <radialGradient id="hub">
              <stop offset="0%" stopColor="#3ee6c4" stopOpacity="0.35" />
              <stop offset="100%" stopColor="#3ee6c4" stopOpacity="0" />
            </radialGradient>
            <filter id="glow"><feGaussianBlur stdDeviation="4" /></filter>
            <radialGradient id="orb-shade" cx="35%" cy="30%" r="75%">
              <stop offset="0%" stopColor="#ffffff" />
              <stop offset="25%" stopColor="#c9fbef" />
              <stop offset="60%" stopColor="#3ee6c4" />
              <stop offset="100%" stopColor="#0b4a40" />
            </radialGradient>
            <radialGradient id="probe-glow">
              <stop offset="0%" stopColor="#3ee6c4" stopOpacity="0.55" />
              <stop offset="45%" stopColor="#3ee6c4" stopOpacity="0.14" />
              <stop offset="100%" stopColor="#3ee6c4" stopOpacity="0" />
            </radialGradient>
          </defs>
          <circle cx={C} cy={C} r={60} fill="url(#hub)" />
          {/* decorative capture spiral */}
          {[60, 100, 140, 230, 350, 455].map((r) => (
            <circle key={r} cx={C} cy={C} r={r} className="silk faint" data-avoid={r === 455 ? 'circle' : undefined} />
          ))}
          {rings.map((ring, k) =>
            ring.length > 2 ? (
              <polygon key={k} points={ring.map((p) => `${p.x},${p.y}`).join(' ')} className="silk ring" />
            ) : null,
          )}
          {/* radial threads */}
          {sections.map((s) => {
            const p = pos.get(s.id)!
            const parent = s.parent ? pos.get(s.parent)! : { x: C, y: C }
            const active = state.read.has(s.id) || state.reading.has(s.id) || state.opened.has(s.id)
            return <line key={s.id} x1={parent.x} y1={parent.y} x2={p.x} y2={p.y} className={`silk ${active ? 'lit' : ''}`} />
          })}
          {/* prerequisite threads */}
          {state.threads.map((t, k) => {
            const a = t.from ? pos.get(t.from) : undefined
            const b = pos.get(t.to)
            if (!a || !b) return null
            return (
              <path key={k} d={`M${a.x},${a.y} Q${C},${C} ${b.x},${b.y}`} className="prereq-thread" />
            )
          })}
          {/* probe trail: the constellation it has traced so far */}
          {trailPts.length > 1 && <path d={smoothPath(trailPts)} className="trail" />}
          {trailPts.slice(0, -1).map((p, k) => (
            <circle key={`${state.trail[k]}-${k}`} cx={p.x} cy={p.y} r={2.4} className="trail-node" />
          ))}
          {/* sections */}
          {sections.map((s) => {
            const p = pos.get(s.id)!
            const r = Math.max(5, Math.min(18, Math.sqrt(s.tokens) / 9))
            const score = state.scores[s.id]
            const cls = state.reading.has(s.id)
              ? 'reading'
              : state.read.has(s.id)
                ? 'read'
                : state.skipped.has(s.id)
                  ? 'skipped'
                  : state.opened.has(s.id)
                    ? 'opened'
                    : state.indexed.has(s.id)
                      ? 'indexed'
                      : 'unseen'
            return (
              <g key={s.id} onMouseEnter={() => setHover(s.id)} onMouseLeave={() => setHover(null)}>
                {score !== undefined && cls !== 'read' && cls !== 'skipped' && (
                  <circle cx={p.x} cy={p.y} r={r + 10 * (score / maxScore)} className="score-glow" style={{ opacity: 0.15 + 0.6 * (score / maxScore) }} />
                )}
                <circle cx={p.x} cy={p.y} r={r} className={`sec ${cls}`} />
                {cls === 'skipped' && (
                  <path d={`M${p.x - 4},${p.y - 4}L${p.x + 4},${p.y + 4}M${p.x + 4},${p.y - 4}L${p.x - 4},${p.y + 4}`} className="xmark" />
                )}
              </g>
            )
          })}
          {/* chapter labels */}
          {sections.filter((s) => !s.parent).map((s) => {
            const p = pos.get(s.id)!
            const lx = C + Math.cos(p.a) * 475
            const ly = C + Math.sin(p.a) * 475
            return (
              <text key={s.id} x={lx} y={ly} className="ch-label" data-avoid textAnchor={Math.cos(p.a) > 0.2 ? 'start' : Math.cos(p.a) < -0.2 ? 'end' : 'middle'}>
                {s.title.length > 34 ? s.title.slice(0, 33) + '…' : s.title}
              </text>
            )
          })}
          {/* found-node burst */}
          {state.lastFound && pos.get(state.lastFound.section) && current?.type === 'done' && (
            <g className="burst" key={i}>
              {state.lastFound.names.slice(0, 4).map((n, k) => (
                <text key={k} x={pos.get(state.lastFound!.section)!.x} y={pos.get(state.lastFound!.section)!.y - 22 - k * 16} textAnchor="middle">
                  ✦ {n}
                </text>
              ))}
            </g>
          )}
          {/* the probe: a glowing orb marking the section being worked on */}
          <g className="probe" style={{ transform: `translate(${sx}px, ${sy}px)` }}>
            <circle r={30} fill="url(#probe-glow)" />
            <circle r={9} fill="url(#orb-shade)" className="probe-orb" />
          </g>
        </svg>
        {hovered && (
          <div className="sec-tip" data-avoid>
            <b>{hovered.title}</b>
            <div className="muted">pp. {hovered.page_start}–{hovered.page_end} · {hovered.tokens.toLocaleString()} tokens · {hovered.equation_count} equations</div>
            {hovered.summary && <div>{hovered.summary}</div>}
            {state.scores[hovered.id] !== undefined && (
              <div className="muted">
                score {hovered.score.score?.toFixed(2)} = meaning {hovered.score.sem?.toFixed(2)} · keywords {hovered.score.kw?.toFixed(2)} · formulas {hovered.score.eq?.toFixed(2)} · index {hovered.score.idx?.toFixed(2)}
              </div>
            )}
          </div>
        )}
      </div>

      <div className="crawl-side" data-avoid ref={sideRef}>
        <div className="goal reveal"><span className="label">Goal</span><h2 className="ink-heading"><span className="ink">{manifest.goal}</span></h2></div>
        <div className="stats reveal">
          <div><b>{state.read.size}</b><span>sections read</span></div>
          <div><b>{sections.length - state.read.size}</b><span>never read</span></div>
          <div><b>{state.found}</b><span>bodies found</span></div>
          <div><b>{Math.round((100 * state.tokens) / manifest.budget_tokens)}%</b><span>of budget</span></div>
        </div>
        <div className="controls reveal">
          <button onClick={() => { if (done) setI(0); setPlaying(!playing || done) }}>{playing && !done ? '❚❚ Pause' : done ? '↺ Replay' : '▶ Play'}</button>
          <button onClick={() => setI((x) => Math.min(trace.length - 1, x + 1))} disabled={done}>Step ›</button>
          <select value={speed} onChange={(e) => setSpeed(Number(e.target.value))}>
            {[0.5, 1, 2, 4, 8].map((s) => <option key={s} value={s}>{s}×</option>)}
          </select>
        </div>
        <input type="range" min={0} max={trace.length - 1} value={i} onChange={(e) => { setI(Number(e.target.value)); setPlaying(false) }} className="scrub" />
        <div className="legend-row reveal">
          <span><i className="sec-key unseen" /> not yet seen</span>
          <span><i className="sec-key indexed" /> indexed</span>
          <span><i className="sec-key reading" /> reading</span>
          <span><i className="sec-key read" /> read</span>
          <span><i className="sec-key skipped" /> skipped</span>
          <span><i className="thread-key" /> prerequisite</span>
        </div>
        <ol className="log" ref={logRef}>
          {trace.slice(Math.max(0, i - 60), i + 1).filter((e) => e.type !== 'indexed' || e.seq === i).map((e) => (
            <li key={e.seq} className={`stage-${e.stage} ${e.seq === i ? 'now' : ''}`} onClick={() => { setI(e.seq); setPlaying(false) }}>
              <span className="tag">{e.stage}</span> {e.message}
            </li>
          ))}
        </ol>
        {done && <button className="primary" onClick={onOpenSky}>View the constellation →</button>}
      </div>
    </div>
  )
}
