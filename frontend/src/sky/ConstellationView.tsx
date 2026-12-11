import { useEffect, useMemo, useRef, useState } from 'react'
import { useReveal } from '../reveal'
import type { Body, RunBundle } from '../types'
import { BODY_LABEL, matchesQuery, studyPath, useProgress } from '../study'
import { layoutSky } from './layout'
import NodePanel from './NodePanel'
import SkyMap from './SkyMap'

const PANEL_WIDTH = 420 // matches .panel-dock in index.css
const NARROW = '(max-width: 900px)' // panel docks at the bottom instead of the right

function useNarrow() {
  const [narrow, setNarrow] = useState(() => window.matchMedia(NARROW).matches)
  useEffect(() => {
    const mq = window.matchMedia(NARROW)
    const on = () => setNarrow(mq.matches)
    mq.addEventListener('change', on)
    return () => mq.removeEventListener('change', on)
  }, [])
  return narrow
}

const BODIES: Body[] = ['star', 'planet', 'moon', 'comet', 'dim_star']
type ProgressFilter = 'all' | 'todo' | 'review' | 'learned'

export default function ConstellationView({ run }: { run: RunBundle }) {
  const { manifest, graph, sections } = run
  const sectionMap = useMemo(() => new Map(sections.map((s) => [s.id, s])), [sections])
  const docTitles = useMemo(() => Object.fromEntries(manifest.documents.map((d) => [d.id, d.title])), [manifest])
  const layout = useMemo(() => layoutSky(graph, sections, docTitles), [graph, sections, docTitles])
  const { marks, mark } = useProgress(manifest.id)

  const [selectedId, setSelectedId] = useState<string | null>(null)
  // The node the panel shows. It outlives the selection while the panel slides out, so closing
  // animates instead of blinking away; it is cleared once the slide has finished.
  const [panelId, setPanelId] = useState<string | null>(null)
  const select = (id: string | null) => {
    setSelectedId(id)
    if (id) setPanelId(id)
  }
  const [focus, setFocus] = useState<{ id: string | null; nonce: number }>({ id: null, nonce: 0 })
  const [query, setQuery] = useState('')
  const [bodies, setBodies] = useState<Set<Body>>(new Set(BODIES))
  const [chapter, setChapter] = useState<string>('all')
  const [progress, setProgress] = useState<ProgressFilter>('all')
  const [pathFor, setPathFor] = useState<string | null>(null)
  const [showAllLinks, setShowAllLinks] = useState(false)
  const sideRef = useRef<HTMLElement>(null)
  useReveal(sideRef)

  const chapters = layout.constellations
  const filtered = useMemo(() => {
    const active = query || bodies.size < BODIES.length || chapter !== 'all' || progress !== 'all'
    if (!active) return null
    return new Set(
      graph.nodes
        .filter((n) => matchesQuery(n, query))
        .filter((n) => bodies.has(n.body))
        .filter((n) => chapter === 'all' || n.chapter_id === chapter)
        .filter((n) =>
          progress === 'all' ? true : progress === 'todo' ? !marks[n.id] : marks[n.id] === progress,
        )
        .map((n) => n.id),
    )
  }, [graph, query, bodies, chapter, progress, marks])

  const results = useMemo(
    () => (query ? graph.nodes.filter((n) => matchesQuery(n, query)).slice(0, 12) : []),
    [graph, query],
  )
  const path = useMemo(() => (pathFor ? studyPath(pathFor, graph.edges) : null), [pathFor, graph])
  const shown = panelId ? graph.nodes.find((n) => n.id === panelId) : undefined
  const narrow = useNarrow()

  const jump = (id: string) => {
    select(id)
    setFocus((f) => ({ id, nonce: f.nonce + 1 }))
  }
  const learned = graph.nodes.filter((n) => marks[n.id] === 'learned').length
  const studyable = graph.nodes.filter((n) => !n.stub).length

  return (
    <div className="constellation">
      <aside className="sidebar" data-avoid data-scroll-root ref={sideRef}>
        <div className="search reveal">
          <input placeholder="Search theorems, concepts, formulas…" value={query} onChange={(e) => setQuery(e.target.value)} />
          {results.length > 0 && (
            <ul className="results">
              {results.map((n) => (
                <li key={n.id}>
                  <button onClick={() => jump(n.id)}>
                    <span className={`dot body-${n.body}`} /> {n.name}
                    <span className="muted"> · {n.kind}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="group reveal">
          <label>Constellation (chapter)</label>
          <select value={chapter} onChange={(e) => setChapter(e.target.value)}>
            <option value="all">All chapters</option>
            {chapters.map((c) => (
              <option key={c.id} value={c.id}>{c.title}</option>
            ))}
          </select>
        </div>

        <div className="group reveal">
          <label>Show</label>
          {BODIES.map((b) => (
            <label key={b} className="check">
              <input
                type="checkbox"
                checked={bodies.has(b)}
                onChange={() => {
                  const next = new Set(bodies)
                  if (next.has(b)) next.delete(b)
                  else next.add(b)
                  setBodies(next)
                }}
              />
              <span className={`dot body-${b}`} /> {BODY_LABEL[b]}
            </label>
          ))}
          <label className="check">
            <input type="checkbox" checked={showAllLinks} onChange={(e) => setShowAllLinks(e.target.checked)} />
            Show all links
          </label>
        </div>

        <div className="group reveal">
          <label>Progress · {learned}/{studyable} learned</label>
          <div className="meter"><div style={{ width: `${studyable ? (100 * learned) / studyable : 0}%` }} /></div>
          <div className="seg">
            {(['all', 'todo', 'review', 'learned'] as ProgressFilter[]).map((p) => (
              <button key={p} className={progress === p ? 'on' : ''} onClick={() => setProgress(p)}>
                {p === 'todo' ? 'not started' : p}
              </button>
            ))}
          </div>
        </div>

        <div className="group legend reveal">
          <label>How to read the sky</label>
          <p>Each <b>coloured nebula</b> is a chapter. <b>Lines between stars</b> mean “needs this first”. Click any body to study it; scroll to zoom, drag to pan.</p>
        </div>
      </aside>

      <div className="sky" data-avoid>
        <SkyMap
          layout={layout}
          graph={graph}
          selectedId={selectedId}
          focusId={focus.id}
          focusNonce={focus.nonce}
          matches={filtered}
          path={path}
          marks={marks}
          showAllLinks={showAllLinks}
          insetRight={selectedId && !narrow ? PANEL_WIDTH : 0}
          onSelect={select}
        />
        {path && (
          <div className="path-banner" data-avoid>
            Study path to <b>{graph.nodes.find((n) => n.id === pathFor)?.name}</b>: {path.length} steps, follow the numbers.
            <button onClick={() => setPathFor(null)}>Clear</button>
          </div>
        )}
      </div>

      <div
        className={`panel-dock${selectedId ? ' open' : ''}`}
        onTransitionEnd={(e) => {
          if (e.target === e.currentTarget && e.propertyName === 'transform' && !selectedId) setPanelId(null)
        }}
      >
        {shown && (
          <NodePanel
            key={shown.id}
            node={shown}
            graph={graph}
            manifest={manifest}
            sections={sectionMap}
            mark={marks[shown.id]}
            marks={marks}
            path={pathFor === shown.id ? path : null}
            onMark={(p) => mark(shown.id, p)}
            onShowPath={() => setPathFor(shown.id)}
            onClearPath={() => setPathFor(null)}
            onJump={jump}
            onClose={() => select(null)}
          />
        )}
      </div>
    </div>
  )
}
