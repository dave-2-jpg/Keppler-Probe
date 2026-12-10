import katex from 'katex'
import { useMemo, useRef } from 'react'
import { usePortrait } from '../portrait'
import { useReveal } from '../reveal'
import type { GNode, Graph, RunManifest, Section } from '../types'
import { BODY_LABEL, KIND_LABEL, dependents, prerequisites, type Progress } from '../study'

interface Props {
  node: GNode
  graph: Graph
  manifest: RunManifest
  sections: Map<string, Section>
  mark: Progress | undefined
  path: string[] | null
  marks: Record<string, Progress>
  onMark: (p: Progress | null) => void
  onShowPath: () => void
  onClearPath: () => void
  onJump: (id: string) => void
  onClose: () => void
}

function Latex({ tex }: { tex: string }) {
  const html = useMemo(() => {
    try {
      return katex.renderToString(tex, { displayMode: true, throwOnError: false })
    } catch {
      return null
    }
  }, [tex])
  return html ? <div className="latex" dangerouslySetInnerHTML={{ __html: html }} /> : <code>{tex}</code>
}

export default function NodePanel(p: Props) {
  const { node: n, graph } = p
  const byId = useMemo(() => new Map(graph.nodes.map((x) => [x.id, x])), [graph])
  const prereqs = prerequisites(n.id, graph.edges).map((id) => byId.get(id)).filter(Boolean) as GNode[]
  const needed = dependents(n.id, graph.edges).map((id) => byId.get(id)).filter(Boolean) as GNode[]
  const others = graph.edges.filter((e) => (e.source === n.id || e.target === n.id) && e.type !== 'depends_on')
  const chapter = n.chapter_id ? p.sections.get(n.chapter_id) : undefined
  const section = n.section_id ? p.sections.get(n.section_id) : undefined
  const doc = p.manifest.documents.find((d) => d.id === n.doc_id)
  const wantsWording = ['theorem', 'definition', 'formula'].includes(n.kind)
  const ref = useRef<HTMLElement>(null)
  useReveal(ref)
  const isPerson = n.kind === 'person' || n.body === 'comet'
  const portrait = usePortrait(isPerson && !n.stub ? n.name : null)

  return (
    <aside className={`panel kind-${n.kind}`} data-avoid data-scroll-root ref={ref}>
      <button className="close" onClick={p.onClose} aria-label="Close">×</button>
      <div className="panel-kind">
        <span className={`dot body-${n.body}`} /> {KIND_LABEL[n.kind]}
        {n.stub ? ' · not found in the book' : ''}
        <span className="importance" title="Exam importance (1-5)">{'★'.repeat(n.importance)}{'☆'.repeat(5 - n.importance)}</span>
      </div>
      <h2 className="ink-heading"><span className="ink">{n.name}</span></h2>
      {n.aliases.length > 0 && <div className="aliases">also: {n.aliases.join(', ')}</div>}
      <div className="where">
        {chapter && <span>{chapter.title}</span>}
        {section && section.id !== chapter?.id && <span> › {section.title}</span>}
        {n.source_page && <span> · p. {n.source_page}</span>}
        {doc && p.manifest.documents.length > 1 && <span> · {doc.title}</span>}
      </div>
      <div className="body-label">{BODY_LABEL[n.body]}</div>

      {isPerson && (
        <figure className="portrait">
          {portrait ? (
            <img src={portrait.src} alt={`Portrait of ${n.name}`} loading="lazy" />
          ) : (
            <div className={`portrait-fallback ${portrait === undefined && !n.stub ? 'loading' : ''}`} aria-hidden="true">
              {initials(n.name)}
            </div>
          )}
          {portrait && portrait.page && (
            <figcaption>
              Picture: <a href={portrait.page} target="_blank" rel="noreferrer">Wikipedia</a>
            </figcaption>
          )}
          {portrait === null && <figcaption>No picture found</figcaption>}
        </figure>
      )}

      {n.verbatim_status === 'verified' && n.verbatim && (
        <section className={`block block-${n.kind} reveal`}>
          <h3>Exact wording <span className="badge ok">✓ matched to PDF p. {n.source_page}</span></h3>
          <blockquote>{n.verbatim}</blockquote>
        </section>
      )}
      {n.verbatim_status === 'unverified' && (
        <section className={`block block-${n.kind} reveal`}>
          <h3>Exact wording <span className="badge warn">not verified</span></h3>
          <p className="muted">
            The agent's copy of this statement could not be found in the PDF's text on p. {n.source_page} (often
            because the PDF stores equations as images). Check the page before relying on the wording.
          </p>
          {n.transcribed && (
            <details>
              <summary>Show the agent's transcription (unverified)</summary>
              <blockquote className="unverified">{n.transcribed}</blockquote>
            </details>
          )}
        </section>
      )}
      {n.verbatim_status === 'none' && wantsWording && !n.stub && (
        <section className={`block block-${n.kind} reveal`}>
          <h3>Exact wording</h3>
          <p className="muted">No statement was extracted for this item.</p>
        </section>
      )}

      {n.latex && (
        <section className={`block block-${n.kind} reveal`}>
          <h3>Formula <span className="badge ai">AI-rendered</span></h3>
          <Latex tex={n.latex} />
        </section>
      )}

      {n.plain_english && (
        <section className="reveal">
          <h3>In plain English <span className="badge ai">AI-written</span></h3>
          <p>{n.plain_english}</p>
        </section>
      )}

      <section className="progress-buttons reveal">
        <button className={p.mark === 'learned' ? 'on learned' : ''} onClick={() => p.onMark(p.mark === 'learned' ? null : 'learned')}>
          ✓ Learned
        </button>
        <button className={p.mark === 'review' ? 'on review' : ''} onClick={() => p.onMark(p.mark === 'review' ? null : 'review')}>
          ↻ Needs review
        </button>
      </section>

      <section className="reveal">
        <h3>Study path</h3>
        {p.path ? (
          <>
            <ol className="path">
              {p.path.map((id) => {
                const x = byId.get(id)
                if (!x) return null
                return (
                  <li key={id} className={p.marks[id] ?? ''}>
                    <button className="link" onClick={() => p.onJump(id)}>{x.name}</button>
                    {p.marks[id] === 'learned' && ' ✓'}
                    {p.marks[id] === 'review' && ' ↻'}
                  </li>
                )
              })}
            </ol>
            <button onClick={p.onClearPath}>Hide path</button>
          </>
        ) : prereqs.length ? (
          <button onClick={p.onShowPath}>Light up everything I need first</button>
        ) : (
          <p className="muted">No prerequisites recorded: a good starting point.</p>
        )}
      </section>

      {prereqs.length > 0 && (
        <section className="reveal">
          <h3>Depends on</h3>
          <div className="chips">
            {prereqs.map((x) => (
              <button key={x.id} className="chip" onClick={() => p.onJump(x.id)}>
                <span className={`dot body-${x.body}`} /> {x.name}
              </button>
            ))}
          </div>
        </section>
      )}
      {needed.length > 0 && (
        <section className="reveal">
          <h3>Needed for</h3>
          <div className="chips">
            {needed.map((x) => (
              <button key={x.id} className="chip" onClick={() => p.onJump(x.id)}>
                <span className={`dot body-${x.body}`} /> {x.name}
              </button>
            ))}
          </div>
        </section>
      )}
      {others.length > 0 && (
        <section className="reveal">
          <h3>Other links</h3>
          <ul className="links">
            {others.map((e, i) => {
              const otherId = e.source === n.id ? e.target : e.source
              const other = byId.get(otherId)
              if (!other) return null
              const label = e.source === n.id ? e.type.replace('_', ' ') : `${e.type.replace('_', ' ')} (from)`
              return (
                <li key={i}>
                  <span className="muted">{label}</span>{' '}
                  <button className="link" onClick={() => p.onJump(otherId)}>{other.name}</button>
                </li>
              )
            })}
          </ul>
        </section>
      )}
    </aside>
  )
}

function initials(name: string) {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .map((w) => w[0])
    .slice(0, 2)
    .join('')
    .toUpperCase()
}
