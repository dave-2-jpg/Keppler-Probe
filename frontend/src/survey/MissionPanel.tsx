import katex from 'katex'
import { useEffect, useMemo, useRef } from 'react'
import { KIND_LABEL } from '../study'
import type { GNode } from '../types'
import type { CatalogItem, SurveyState } from './replay'

interface Props {
  goal: string
  state: SurveyState
  nodes: Map<string, GNode>
  onSeek: (index: number) => void
}

function Value({ item, node }: { item: CatalogItem; node?: GNode }) {
  const latex = node?.latex
  const html = useMemo(() => {
    if (!latex) return null
    try {
      return katex.renderToString(latex, { throwOnError: false })
    } catch {
      return null
    }
  }, [latex])
  if (html) return <span className="cat-value math" dangerouslySetInnerHTML={{ __html: html }} />
  if (!item.value) return null
  return <span className="cat-value">“{item.value.length > 90 ? item.value.slice(0, 89) + '…' : item.value}”</span>
}

function Row({ item, node, state, onSeek }: { item: CatalogItem; node?: GNode; state: SurveyState; onSeek: (i: number) => void }) {
  const ok = state.confirmed[item.id]
  return (
    <li className={`cat-row type-${item.type}`}>
      <button className="cat-hit" onClick={() => onSeek(item.at)} title="Show where it was detected">
        <span className={`cat-type type-${item.type}`}>{KIND_LABEL[item.type] ?? item.type}</span>
        <span className="cat-name">{item.text}</span>
        <span className="cat-page">p.{item.page}</span>
      </button>
      <Value item={item} node={node} />
      <div className="cat-meta">
        {ok === true && <span className="cat-ok">✓ confirmed on page</span>}
        {ok === false && <span className="cat-warn">unconfirmed signal</span>}
        {item.resolvedBy === 'index' && <span className="muted">found via the book's index, no API call</span>}
      </div>
    </li>
  )
}

/** The catalogue: detected items stream in, with the fields surveyed and the faint signals underneath. */
export default function MissionPanel({ goal, state, nodes, onSeek }: Props) {
  const listRef = useRef<HTMLDivElement>(null)
  const strong = state.items.filter((i) => i.importance >= 3)
  const faint = state.items.filter((i) => i.importance < 3)
  const count = (title: string) => state.items.filter((i) => state.sectionOf.get(i.id) === title).length

  useEffect(() => {
    const el = listRef.current
    if (el) el.scrollTop = 0
  }, [state.items.length])

  return (
    <aside className="mission" data-avoid ref={listRef}>
      <div className="mission-target">
        <span className="label">Target</span>
        <div>{goal}</div>
      </div>
      <section>
        <h3 className="mission-h">
          Catalogue <span className="muted">{strong.length}</span>
        </h3>
        {strong.length === 0 && <p className="muted small">No objects detected yet.</p>}
        <ol className="catalogue">
          {[...strong].reverse().map((it) => (
            <Row key={it.id} item={it} node={nodes.get(it.id)} state={state} onSeek={onSeek} />
          ))}
        </ol>
      </section>
      <section>
        <h3 className="mission-h">
          Fields surveyed <span className="muted">{state.fields.length}</span>
        </h3>
        <ul className="fields">
          {state.fields.map((f) => (
            <li key={f.id}>
              <button className="link" onClick={() => onSeek(f.at)}>{f.title}</button>
              <span className="muted"> · {count(f.title)} found</span>
            </li>
          ))}
        </ul>
      </section>
      <section>
        <h3 className="mission-h">
          Faint signals <span className="muted">{faint.length}</span>
        </h3>
        {faint.length === 0 && <p className="muted small">Lesser items noted along the way appear here.</p>}
        <ol className="catalogue faint">
          {[...faint].reverse().map((it) => (
            <Row key={it.id} item={it} node={nodes.get(it.id)} state={state} onSeek={onSeek} />
          ))}
        </ol>
      </section>
    </aside>
  )
}
