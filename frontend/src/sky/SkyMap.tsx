import { useEffect, useRef } from 'react'
import { select } from 'd3-selection'
import { zoom, zoomIdentity, type ZoomBehavior, type ZoomTransform } from 'd3-zoom'
import type { Graph } from '../types'
import type { Progress } from '../study'
import { ACCENT_LIST } from '../celestial/config'
import { hash, type Placed, type SkyLayout } from './layout'

interface Props {
  layout: SkyLayout
  graph: Graph
  selectedId: string | null
  focusId: string | null
  focusNonce: number
  matches: Set<string> | null // null = no filter
  path: string[] | null
  marks: Record<string, Progress>
  showAllLinks: boolean
  onSelect: (id: string | null) => void
}

const EDGE_COLOR: Record<string, string> = {
  depends_on: '255,194,97',
  proves: '132,173,255',
  generalizes: '79,240,207',
  example_of: '160,240,220',
  uses_formula: '255,129,112',
  related_to: '161,161,170',
}

const BG_STARS = Array.from({ length: 700 }, (_, i) => ({
  x: hash(`bx${i}`),
  y: hash(`by${i}`),
  r: 0.3 + hash(`br${i}`) * 1.1,
  a: 0.15 + hash(`ba${i}`) * 0.45,
  c: hash(`bc${i}`) < 0.65 ? '255,255,255' : ACCENT_LIST[Math.floor(hash(`bk${i}`) * ACCENT_LIST.length)],
}))

export default function SkyMap(props: Props) {
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const propsRef = useRef(props)
  propsRef.current = props
  const transformRef = useRef<ZoomTransform>(zoomIdentity)
  const zoomRef = useRef<ZoomBehavior<HTMLCanvasElement, unknown> | null>(null)
  const hoverRef = useRef<string | null>(null)
  const sizeRef = useRef({ w: 800, h: 600 })

  // Zoom/pan, resize, click and hover.
  useEffect(() => {
    const canvas = canvasRef.current!
    const sel = select(canvas)
    const z = zoom<HTMLCanvasElement, unknown>()
      .scaleExtent([0.05, 10])
      .on('zoom', (e) => {
        transformRef.current = e.transform
      })
    zoomRef.current = z
    sel.call(z).on('dblclick.zoom', null)

    const resize = () => {
      const r = canvas.parentElement!.getBoundingClientRect()
      const dpr = Math.min(2, window.devicePixelRatio || 1)
      canvas.width = r.width * dpr
      canvas.height = r.height * dpr
      canvas.style.width = `${r.width}px`
      canvas.style.height = `${r.height}px`
      sizeRef.current = { w: r.width, h: r.height }
    }
    resize()
    const ro = new ResizeObserver(resize)
    ro.observe(canvas.parentElement!)

    const pick = (ev: MouseEvent): string | null => {
      const rect = canvas.getBoundingClientRect()
      const [wx, wy] = transformRef.current.invert([ev.clientX - rect.left, ev.clientY - rect.top])
      let best: string | null = null
      let bestD = Infinity
      const k = transformRef.current.k
      for (const p of propsRef.current.layout.placed.values()) {
        const d = Math.hypot(p.x - wx, p.y - wy)
        if (d < Math.max(p.r + 4, 10 / k) && d < bestD) {
          best = p.node.id
          bestD = d
        }
      }
      return best
    }
    const onClick = (ev: MouseEvent) => propsRef.current.onSelect(pick(ev))
    const onMove = (ev: MouseEvent) => {
      hoverRef.current = pick(ev)
      canvas.style.cursor = hoverRef.current ? 'pointer' : 'grab'
    }
    canvas.addEventListener('click', onClick)
    canvas.addEventListener('mousemove', onMove)
    return () => {
      ro.disconnect()
      canvas.removeEventListener('click', onClick)
      canvas.removeEventListener('mousemove', onMove)
      sel.on('.zoom', null)
    }
  }, [])

  // Fit the whole sky when the layout changes.
  useEffect(() => {
    const { bounds } = props.layout
    const { w, h } = sizeRef.current
    const k = Math.min(w / (bounds.maxX - bounds.minX), h / (bounds.maxY - bounds.minY)) * 0.92
    const t = zoomIdentity
      .translate(w / 2, h / 2)
      .scale(k)
      .translate(-(bounds.minX + bounds.maxX) / 2, -(bounds.minY + bounds.maxY) / 2)
    if (zoomRef.current) select(canvasRef.current!).call(zoomRef.current.transform, t)
  }, [props.layout])

  // Fly to a node (search result, path step, prerequisite chip).
  useEffect(() => {
    const p = props.focusId ? props.layout.placed.get(props.focusId) : undefined
    if (!p || !zoomRef.current) return
    const { w, h } = sizeRef.current
    const from = transformRef.current
    const k1 = Math.max(from.k, 1.6)
    const target = zoomIdentity.translate(w / 2, h / 2).scale(k1).translate(-p.x, -p.y)
    const start = performance.now()
    let raf = 0
    const step = (now: number) => {
      const u = reduced.matches ? 1 : Math.min(1, (now - start) / 650)
      const e = u < 0.5 ? 2 * u * u : 1 - Math.pow(-2 * u + 2, 2) / 2
      const t = zoomIdentity
        .translate(from.x + (target.x - from.x) * e, from.y + (target.y - from.y) * e)
        .scale(from.k + (target.k - from.k) * e)
      select(canvasRef.current!).call(zoomRef.current!.transform, t)
      if (u < 1) raf = requestAnimationFrame(step)
    }
    raf = requestAnimationFrame(step)
    return () => cancelAnimationFrame(raf)
  }, [props.focusId, props.focusNonce, props.layout])

  // Render loop.
  useEffect(() => {
    let raf = 0
    const draw = (time: number) => {
      raf = requestAnimationFrame(draw)
      const canvas = canvasRef.current
      if (!canvas) return
      const ctx = canvas.getContext('2d')!
      const { layout, graph, selectedId, matches, path, marks, showAllLinks } = propsRef.current
      const { w, h } = sizeRef.current
      const dpr = Math.min(2, window.devicePixelRatio || 1)
      const t = transformRef.current
      const hover = hoverRef.current
      const pathSet = path ? new Set(path) : null
      const focusSet = new Set<string>()
      for (const id of [selectedId, hover]) {
        if (!id) continue
        focusSet.add(id)
        for (const e of graph.edges) {
          if (e.source === id) focusSet.add(e.target)
          if (e.target === id) focusSet.add(e.source)
        }
      }
      const alphaOf = (id: string) => {
        if (pathSet) return pathSet.has(id) ? 1 : 0.1
        if (matches) return matches.has(id) ? 1 : 0.1
        return 1
      }

      ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
      const bg = ctx.createRadialGradient(w * 0.6, 0, 0, w * 0.6, 0, Math.max(w, h))
      bg.addColorStop(0, '#0f1a35')
      bg.addColorStop(0.6, '#070b17')
      ctx.fillStyle = bg
      ctx.fillRect(0, 0, w, h)
      for (const s of BG_STARS) {
        const tw = reduced.matches ? 0.85 : 0.7 + 0.3 * Math.sin(time * 0.001 + s.x * 40)
        ctx.globalAlpha = s.a * tw * 0.7
        ctx.fillStyle = `rgb(${s.c})`
        ctx.beginPath()
        ctx.arc(((s.x * w + t.x * 0.03) % w + w) % w, ((s.y * h + t.y * 0.03) % h + h) % h, s.r, 0, Math.PI * 2)
        ctx.fill()
      }
      ctx.globalAlpha = 1

      ctx.setTransform(dpr * t.k, 0, 0, dpr * t.k, dpr * t.x, dpr * t.y)

      // Constellation nebulae.
      for (const c of layout.constellations) {
        const g = ctx.createRadialGradient(c.x, c.y, 0, c.x, c.y, c.r)
        g.addColorStop(0, `rgba(${c.color},0.1)`)
        g.addColorStop(0.6, `rgba(${c.color},0.035)`)
        g.addColorStop(1, `rgba(${c.color},0)`)
        ctx.fillStyle = g
        ctx.beginPath()
        ctx.arc(c.x, c.y, c.r, 0, Math.PI * 2)
        ctx.fill()
      }

      // Orbits.
      ctx.lineWidth = 1 / t.k
      for (const p of layout.placed.values()) {
        if (!p.hostId || !p.orbitR) continue
        const host = layout.placed.get(p.hostId)!
        ctx.strokeStyle = `rgba(255,255,255,${0.08 * alphaOf(p.node.id)})`
        ctx.beginPath()
        ctx.arc(host.x, host.y, p.orbitR, 0, Math.PI * 2)
        ctx.stroke()
      }

      // Links: constellation lines between stars always; everything else for the focused node.
      const colorOf = new Map(layout.constellations.map((c) => [c.id, c.color]))
      for (const e of graph.edges) {
        const a = layout.placed.get(e.source)
        const b = layout.placed.get(e.target)
        if (!a || !b) continue
        const starLine = e.type === 'depends_on' && isStarish(a) && isStarish(b)
        const focused = focusSet.has(e.source) && focusSet.has(e.target) && (e.source === selectedId || e.target === selectedId || e.source === hover || e.target === hover)
        if (!starLine && !focused && !showAllLinks) continue
        const al = Math.min(alphaOf(e.source), alphaOf(e.target))
        if (focused) {
          ctx.strokeStyle = `rgba(${EDGE_COLOR[e.type]},${0.85 * al})`
          ctx.lineWidth = 1.6 / t.k
        } else if (starLine) {
          const col = colorOf.get(a.node.chapter_id ?? '') ?? '255,255,255'
          ctx.strokeStyle = `rgba(${col},${0.35 * al})`
          ctx.lineWidth = 1 / t.k
        } else {
          ctx.strokeStyle = `rgba(${EDGE_COLOR[e.type]},${0.16 * al})`
          ctx.lineWidth = 0.8 / t.k
        }
        ctx.setLineDash(e.type === 'related_to' ? [4 / t.k, 4 / t.k] : [])
        ctx.beginPath()
        ctx.moveTo(a.x, a.y)
        ctx.lineTo(b.x, b.y)
        ctx.stroke()
        if (focused && e.type === 'depends_on') arrow(ctx, a, b, t.k)
      }
      ctx.setLineDash([])

      // Study path.
      if (path && path.length > 1) {
        ctx.strokeStyle = 'rgba(255,194,97,0.9)'
        ctx.lineWidth = 2.4 / t.k
        ctx.shadowColor = 'rgba(255,194,97,0.8)'
        ctx.shadowBlur = 12
        ctx.beginPath()
        path.forEach((id, i) => {
          const p = layout.placed.get(id)
          if (!p) return
          if (i === 0) ctx.moveTo(p.x, p.y)
          else ctx.lineTo(p.x, p.y)
        })
        ctx.stroke()
        ctx.shadowBlur = 0
      }

      // Bodies.
      for (const p of layout.placed.values()) {
        const a = alphaOf(p.node.id)
        ctx.globalAlpha = a
        drawBody(ctx, p, time, t.k)
        const mark = marks[p.node.id]
        if (mark) {
          ctx.strokeStyle = mark === 'learned' ? '#4ff0cf' : '#ffc261'
          ctx.lineWidth = 1.8 / t.k
          ctx.beginPath()
          ctx.arc(p.x, p.y, p.r + 4 / t.k + 2, 0, Math.PI * 2)
          ctx.stroke()
        }
        if (p.node.id === selectedId) {
          ctx.strokeStyle = '#ffffff'
          ctx.lineWidth = 1.5 / t.k
          ctx.setLineDash([4 / t.k, 3 / t.k])
          ctx.lineDashOffset = reduced.matches ? 0 : -time * 0.01 / t.k
          ctx.beginPath()
          ctx.arc(p.x, p.y, p.r + 9 / t.k + 3, 0, Math.PI * 2)
          ctx.stroke()
          ctx.setLineDash([])
        }
      }
      ctx.globalAlpha = 1

      // Labels in screen space so they stay readable at any zoom.
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
      ctx.textAlign = 'center'
      for (const g of layout.galaxies) {
        const [sx, sy] = t.apply([g.x, g.y])
        ctx.font = `700 15px ${FONT}`
        pill(ctx, `✦ ${g.title.toUpperCase()} ✦`, sx, sy, 'rgba(238,243,251,0.82)')
      }
      for (const c of layout.constellations) {
        const [sx, sy] = t.apply([c.x, c.y - c.r * 0.82])
        ctx.font = `600 ${t.k > 0.6 ? 14 : 12}px ${FONT}`
        pill(ctx, c.title, sx, sy, `rgb(${c.color})`, `rgba(${c.color},0.35)`)
      }
      for (const p of layout.placed.values()) {
        const n = p.node
        const isFocus = focusSet.has(n.id) || (pathSet?.has(n.id) ?? false) || (matches?.has(n.id) && matches.size < 30)
        const show =
          isFocus ||
          (n.body === 'star' && t.k > 0.35) ||
          (n.body === 'dim_star' && t.k > 0.8) ||
          (n.body === 'comet' && t.k > 0.8) ||
          (n.body === 'planet' && t.k > 1.3) ||
          (n.body === 'moon' && t.k > 2.4)
        if (!show || alphaOf(n.id) < 0.5) continue
        const [sx, sy] = t.apply([p.x, p.y])
        if (sx < -100 || sy < -50 || sx > w + 100 || sy > h + 50) continue
        ctx.font = `${n.body === 'star' ? '600 13px' : '500 12px'} ${FONT}`
        pill(ctx, n.name, sx, sy + p.r * t.k + 17, n.body === 'star' ? '#ffffff' : n.stub ? '#aab6cc' : '#e4ebf7')
        if (pathSet && path) {
          const idx = path.indexOf(n.id)
          ctx.font = `700 12px ${FONT}`
          ctx.fillStyle = '#ffc261'
          ctx.fillText(String(idx + 1), sx, sy - p.r * t.k - 8)
        }
      }
    }
    raf = requestAnimationFrame(draw)
    return () => cancelAnimationFrame(raf)
  }, [])

  return <canvas ref={canvasRef} className="sky-canvas" />
}

/** Label on a dark rounded backing, so it stays readable over stars and glows. Font must already be set. */
function pill(ctx: CanvasRenderingContext2D, text: string, x: number, y: number, fg: string, edge?: string) {
  const w = ctx.measureText(text).width
  const size = parseFloat(/(\d+)px/.exec(ctx.font)?.[1] ?? '12')
  const h = size + 8
  ctx.fillStyle = 'rgba(7,11,23,0.78)'
  ctx.beginPath()
  ctx.roundRect(x - w / 2 - 7, y - size + 1 - 4, w + 14, h, h / 2)
  ctx.fill()
  if (edge) {
    ctx.strokeStyle = edge
    ctx.lineWidth = 1
    ctx.stroke()
  }
  ctx.fillStyle = fg
  ctx.fillText(text, x, y)
}

const FONT = '"Inter Tight Variable", "Inter Tight", "Helvetica Neue", Helvetica, Arial, sans-serif'
const reduced = window.matchMedia('(prefers-reduced-motion: reduce)')

function isStarish(p: Placed) {
  return p.node.body === 'star' || p.node.body === 'dim_star'
}

function arrow(ctx: CanvasRenderingContext2D, a: Placed, b: Placed, k: number) {
  // Points from dependent (a) toward its prerequisite (b), stopping at b's edge.
  const ang = Math.atan2(b.y - a.y, b.x - a.x)
  const tipX = b.x - Math.cos(ang) * (b.r + 3)
  const tipY = b.y - Math.sin(ang) * (b.r + 3)
  const s = 7 / k
  ctx.fillStyle = ctx.strokeStyle
  ctx.beginPath()
  ctx.moveTo(tipX, tipY)
  ctx.lineTo(tipX - Math.cos(ang - 0.4) * s, tipY - Math.sin(ang - 0.4) * s)
  ctx.lineTo(tipX - Math.cos(ang + 0.4) * s, tipY - Math.sin(ang + 0.4) * s)
  ctx.closePath()
  ctx.fill()
}

function drawBody(ctx: CanvasRenderingContext2D, p: Placed, time: number, k: number) {
  const { node: n, x, y, r } = p
  const ph = hash(n.id) * 6.28
  if (n.body === 'star') {
    const tw = reduced.matches ? 1 : 1 + 0.12 * Math.sin(time * 0.002 + ph)
    const glowR = r * (2.6 + n.brightness * 1.8) * tw
    const g = ctx.createRadialGradient(x, y, 0, x, y, glowR)
    g.addColorStop(0, 'rgba(255,245,225,0.9)')
    g.addColorStop(0.25, 'rgba(255,194,97,0.32)')
    g.addColorStop(1, 'rgba(255,194,97,0)')
    ctx.fillStyle = g
    ctx.beginPath()
    ctx.arc(x, y, glowR, 0, Math.PI * 2)
    ctx.fill()
    // four-point sparkle
    ctx.strokeStyle = `rgba(255,255,255,${0.5 * n.brightness})`
    ctx.lineWidth = 0.8 / k
    const sp = r * 2.4 * tw
    ctx.beginPath()
    ctx.moveTo(x - sp, y)
    ctx.lineTo(x + sp, y)
    ctx.moveTo(x, y - sp)
    ctx.lineTo(x, y + sp)
    ctx.stroke()
    ctx.fillStyle = '#ffffff'
    ctx.beginPath()
    ctx.arc(x, y, r * 0.55, 0, Math.PI * 2)
    ctx.fill()
  } else if (n.body === 'planet') {
    const g = ctx.createRadialGradient(x - r * 0.4, y - r * 0.4, r * 0.2, x, y, r)
    g.addColorStop(0, '#b8d3ff')
    g.addColorStop(1, '#1f4fa8')
    ctx.fillStyle = g
    ctx.beginPath()
    ctx.arc(x, y, r, 0, Math.PI * 2)
    ctx.fill()
  } else if (n.body === 'moon') {
    ctx.fillStyle = n.kind === 'formula' ? '#ffd9a0' : '#c4c4cc'
    ctx.beginPath()
    ctx.arc(x, y, r, 0, Math.PI * 2)
    ctx.fill()
  } else if (n.body === 'comet') {
    const tail = ctx.createLinearGradient(x, y, x - 34, y - 18)
    tail.addColorStop(0, 'rgba(79,240,207,0.7)')
    tail.addColorStop(1, 'rgba(79,240,207,0)')
    ctx.strokeStyle = tail
    ctx.lineWidth = 3
    ctx.beginPath()
    ctx.moveTo(x, y)
    ctx.lineTo(x - 34, y - 18)
    ctx.stroke()
    ctx.fillStyle = '#d6fff6'
    ctx.beginPath()
    ctx.arc(x, y, 3.2, 0, Math.PI * 2)
    ctx.fill()
  } else {
    ctx.strokeStyle = 'rgba(161,161,170,0.75)'
    ctx.lineWidth = 1 / k
    ctx.setLineDash([2 / k, 2 / k])
    ctx.beginPath()
    ctx.arc(x, y, r, 0, Math.PI * 2)
    ctx.stroke()
    ctx.setLineDash([])
  }
}
