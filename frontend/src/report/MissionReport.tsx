import katex from 'katex'
import { useMemo, useRef } from 'react'
import { useReveal } from '../reveal'
import type { GNode, NodeKind, RunBundle } from '../types'

const GROUPS: { kinds: NodeKind[]; title: string; cls: string }[] = [
  { kinds: ['definition'], title: 'Definitions', cls: 'definition' },
  { kinds: ['formula'], title: 'Key equations', cls: 'formula' },
  { kinds: ['theorem'], title: 'Theorems and results', cls: 'theorem' },
  { kinds: ['example'], title: 'Worked examples', cls: 'example' },
  { kinds: ['pitfall'], title: 'Common pitfalls', cls: 'pitfall' },
  { kinds: ['concept'], title: 'Concepts', cls: 'concept' },
  { kinds: ['person'], title: 'People', cls: 'person' },
]

function Tex({ tex }: { tex: string }) {
  const html = useMemo(() => {
    try {
      return katex.renderToString(tex, { displayMode: true, throwOnError: false })
    } catch {
      return null
    }
  }, [tex])
  return html ? <div className="latex" dangerouslySetInnerHTML={{ __html: html }} /> : <code>{tex}</code>
}

function Card({ n, sections }: { n: GNode; sections: Map<string, string> }) {
  const where = n.section_id ? sections.get(n.section_id) : undefined
  return (
    <article className={`discovery block block-${n.kind} reveal`}>
      <div className="card-head">
        <h4>{n.name}</h4>
        <span className="cite">p.{n.source_page}</span>
      </div>
      {n.verbatim_status === 'verified' && n.verbatim ? (
        <blockquote>{n.verbatim}</blockquote>
      ) : n.quote ? (
        <blockquote className={n.confirmed ? '' : 'unverified'}>“{n.quote}”</blockquote>
      ) : null}
      {n.latex && <Tex tex={n.latex} />}
      {n.plain_english && <p className="plain">{n.plain_english}</p>}
      <footer className="muted">
        {where ? `${where} · ` : ''}p. {n.source_page}
        {n.confirmed === true && <span className="cat-ok"> · ✓ confirmed on page</span>}
        {n.confirmed === false && <span className="cat-warn"> · unconfirmed</span>}
        {n.resolved_by === 'index' && ' · found via the book index'}
      </footer>
    </article>
  )
}

/** Discovery cards grouped by type, every one citing its page, with the confirmation tally underneath. */
export default function MissionReport({ run }: { run: RunBundle }) {
  const ref = useRef<HTMLDivElement>(null)
  useReveal(ref)
  const { graph, manifest, sections } = run
  const titles = useMemo(() => new Map(sections.map((s) => [s.id, s.title])), [sections])
  const found = graph.nodes.filter((n) => !n.stub)
  const checked = found.some((n) => n.confirmed !== undefined && n.confirmed !== null)
  const good = checked ? found.filter((n) => n.confirmed) : found
  const weak = checked ? found.filter((n) => n.confirmed === false) : []
  const order = (a: GNode, b: GNode) => b.importance - a.importance || (a.source_page ?? 0) - (b.source_page ?? 0)

  return (
    <div className="report" ref={ref} data-scroll-root>
      <div className="report-inner">
        <header className="report-head reveal" data-avoid>
          <span className="label">Mission report</span>
          <h2 className="ink-heading"><span className="ink">{manifest.goal}</span></h2>
          <p className="muted">{manifest.title}</p>
        </header>
        {GROUPS.map((g) => {
          const items = good.filter((n) => g.kinds.includes(n.kind)).sort(order)
          if (!items.length) return null
          return (
            <section key={g.title} className="report-group" data-avoid>
              <h3 className="mission-h reveal">{g.title} <span className="muted">{items.length}</span></h3>
              <div className="cards">
                {items.map((n) => <Card key={n.id} n={n} sections={titles} />)}
              </div>
            </section>
          )
        })}
        {weak.length > 0 && (
          <section className="report-group" data-avoid>
            <h3 className="mission-h reveal">Unconfirmed signals <span className="muted">{weak.length}</span></h3>
            <p className="muted small reveal">
              These could not be matched to the text of their cited page. Check the page before relying on them.
            </p>
            <div className="cards">
              {weak.sort(order).map((n) => <Card key={n.id} n={n} sections={titles} />)}
            </div>
          </section>
        )}
        <footer className="report-foot" data-avoid>
          {found.length} discoveries ·{' '}
          {checked ? `${good.length} confirmations` : 'confirmations not run for this run'} · every object cites its page
        </footer>
      </div>
    </div>
  )
}
