import { useEffect, useRef, useState } from 'react'
import * as pdfjs from 'pdfjs-dist'
import workerUrl from 'pdfjs-dist/build/pdf.worker.min.mjs?url'
import type { PDFDocumentProxy } from 'pdfjs-dist'
import { pdfUrl } from '../api'
import type { BBox } from '../types'
import { pageKey, type Mark, type SurveyState } from './replay'

pdfjs.GlobalWorkerOptions.workerSrc = workerUrl

const CYAN = '111,220,245'
const AMBER = '255,194,97'
const SLEW_MS = 620
const STEP_MS = 240 // rough real time between events, used to age marks after a seek
const reduced = window.matchMedia('(prefers-reduced-motion: reduce)')

interface Props {
  runId: string
  state: SurveyState
}

interface Fit {
  ox: number
  oy: number
  sc: number
  pw: number
  ph: number
}

const ease = (t: number) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2)

/** The star field: the current PDF page, dimmed, with the probe surveying it. */
export default function PageField({ runId, state }: Props) {
  const wrapRef = useRef<HTMLDivElement>(null)
  const pageCanvas = useRef<HTMLCanvasElement>(null)
  const overlay = useRef<HTMLCanvasElement>(null)
  const stateRef = useRef(state)
  const stamp = useRef({ index: -1, time: 0 })
  useEffect(() => {
    // Forward by one event: animate it. A jump (seek): show the result without replaying the animation.
    const jump = Math.abs(state.index - stateRef.current.index) > 1
    stamp.current = { index: state.index, time: performance.now() - (jump ? 5000 : 0) }
    stateRef.current = state
  }, [state])
  const docs = useRef(new Map<string, Promise<PDFDocumentProxy | null>>())
  const images = useRef(new Map<string, HTMLCanvasElement>())
  const size = useRef({ w: 800, h: 600 })
  const [missing, setMissing] = useState<Set<string>>(new Set())
  const [tick, setTick] = useState(0)

  // Resize.
  useEffect(() => {
    const el = wrapRef.current!
    const ro = new ResizeObserver(() => {
      const r = el.getBoundingClientRect()
      size.current = { w: r.width, h: r.height }
      images.current.clear()
      setTick((t) => t + 1)
    })
    ro.observe(el)
    return () => ro.disconnect()
  }, [])

  const fitFor = (w: number, h: number): Fit => {
    const { w: W, h: H } = size.current
    const sc = Math.max(0.1, Math.min((W - 56) / w, (H - 56) / h))
    return { sc, pw: w * sc, ph: h * sc, ox: (W - w * sc) / 2, oy: (H - h * sc) / 2 }
  }

  // Render the current page with pdf.js (cached per page and size).
  useEffect(() => {
    const doc = state.doc
    if (!doc) return
    const key = `${pageKey(doc, state.page)}@${Math.round(size.current.w)}x${Math.round(size.current.h)}`
    if (images.current.has(key)) return
    let alive = true
    if (!docs.current.has(doc)) {
      docs.current.set(
        doc,
        pdfjs.getDocument({ url: pdfUrl(runId, doc) }).promise.catch(() => {
          setMissing((m) => new Set(m).add(doc))
          return null
        }),
      )
    }
    docs.current.get(doc)!.then(async (pdf) => {
      if (!pdf || !alive) return
      const page = await pdf.getPage(state.page)
      const base = page.getViewport({ scale: 1 })
      const fit = fitFor(base.width, base.height)
      const dpr = Math.min(2, window.devicePixelRatio || 1)
      const viewport = page.getViewport({ scale: fit.sc * dpr })
      const c = document.createElement('canvas')
      c.width = Math.ceil(viewport.width)
      c.height = Math.ceil(viewport.height)
      await page.render({ canvas: c, viewport }).promise
      if (images.current.size > 16) images.current.delete(images.current.keys().next().value!)
      images.current.set(key, c)
    })
    return () => {
      alive = false
    }
  }, [runId, state.doc, state.page, tick])

  // One animation loop for the page and the overlay.
  useEffect(() => {
    let raf = 0
    let last = performance.now()
    const probe = { x: -1, y: -1, vx: 0 }
    let shownKey = ''
    let prevImg: HTMLCanvasElement | null = null
    let slewStart = -1e9
    let slewDir = 1
    let lastPage = { doc: '', page: 0 }

    const draw = (now: number) => {
      raf = requestAnimationFrame(draw)
      const dt = Math.min(0.05, (now - last) / 1000)
      last = now
      const s = stateRef.current
      const pc = pageCanvas.current
      const oc = overlay.current
      if (!pc || !oc) return
      const { w: W, h: H } = size.current
      const dpr = Math.min(2, window.devicePixelRatio || 1)
      for (const c of [pc, oc]) {
        if (c.width !== Math.round(W * dpr) || c.height !== Math.round(H * dpr)) {
          c.width = Math.round(W * dpr)
          c.height = Math.round(H * dpr)
          c.style.width = `${W}px`
          c.style.height = `${H}px`
        }
      }
      const age = (at: number) => now - stamp.current.time + (stamp.current.index - at) * STEP_MS
      const fit = fitFor(s.w, s.h)
      const key = `${pageKey(s.doc, s.page)}@${Math.round(W)}x${Math.round(H)}`
      const img = images.current.get(key) ?? null

      // Slew: a new page glides in from the direction of travel.
      if (s.doc && (s.doc !== lastPage.doc || s.page !== lastPage.page)) {
        if (lastPage.doc) {
          prevImg = images.current.get(shownKey) ?? null
          slewDir = s.doc !== lastPage.doc ? 1 : Math.sign(s.page - lastPage.page) || 1
          slewStart = reduced.matches || age(s.pageAt) > 2000 ? -1e9 : now
        }
        lastPage = { doc: s.doc, page: s.page }
        shownKey = key
      }
      if (img) shownKey = key
      const e = ease(Math.min(1, (now - slewStart) / SLEW_MS))

      const pctx = pc.getContext('2d')!
      pctx.setTransform(dpr, 0, 0, dpr, 0, 0)
      pctx.clearRect(0, 0, W, H)
      const drawPage = (im: HTMLCanvasElement | null, dx: number, alpha: number) => {
        pctx.globalAlpha = alpha
        if (im) pctx.drawImage(im, fit.ox + dx, fit.oy, fit.pw, fit.ph)
        else {
          // No PDF (or still rendering): a plain sheet so the survey still reads.
          pctx.fillStyle = '#f2f2f2'
          pctx.fillRect(fit.ox + dx, fit.oy, fit.pw, fit.ph)
        }
        pctx.globalAlpha = 1
      }
      if (s.doc) {
        if (e < 1 && prevImg) drawPage(prevImg, -slewDir * fit.pw * 0.18 * e, 1 - e)
        drawPage(img, slewDir * fit.pw * 0.18 * (1 - e), e < 1 ? e : 1)
      }

      // Overlay.
      const ctx = oc.getContext('2d')!
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
      ctx.clearRect(0, 0, W, H)
      if (!s.doc) return
      ctx.globalAlpha = e
      // The sheet's edge, since the paper itself blends into the sky.
      ctx.strokeStyle = 'rgba(255,255,255,0.14)'
      ctx.lineWidth = 1
      roundRect(ctx, fit.ox - 0.5, fit.oy - 0.5, fit.pw + 1, fit.ph + 1, 6)
      ctx.stroke()
      const toScreen = (b: BBox) => ({
        x: fit.ox + b[0] * fit.sc, y: fit.oy + b[1] * fit.sc, w: (b[2] - b[0]) * fit.sc, h: (b[3] - b[1]) * fit.sc,
      })
      const pk = pageKey(s.doc, s.page)
      const looks = s.looks.get(pk) ?? []
      const detects = s.detects.get(pk) ?? []

      // Observed: a soft cyan glow that settles to a faint trace.
      for (const m of looks) {
        const a = age(m.at)
        const fresh = Math.max(0, 1 - a / 700)
        glowRect(ctx, toScreen(m.bbox), CYAN, 0.16 + 0.5 * fresh, fresh)
      }
      // Constellation lines between this section's detections on the page.
      const centers = detects.map((m) => {
        const r = toScreen(m.bbox)
        return { x: r.x + Math.min(r.w, 18), y: r.y + r.h / 2 }
      })
      if (centers.length > 1) {
        ctx.strokeStyle = `rgba(${AMBER},0.32)`
        ctx.lineWidth = 1
        ctx.beginPath()
        centers.forEach((c, i) => (i ? ctx.lineTo(c.x, c.y) : ctx.moveTo(c.x, c.y)))
        ctx.stroke()
      }
      // Detected: bright amber glow with one pulse ring.
      for (const m of detects) {
        const a = age(m.at)
        const r = toScreen(m.bbox)
        glowRect(ctx, r, AMBER, 0.55, Math.max(0, 1 - a / 900))
        if (a < 750 && !reduced.matches) {
          const p = a / 750
          ctx.strokeStyle = `rgba(${AMBER},${(0.8 * (1 - p)).toFixed(3)})`
          ctx.lineWidth = 1.5
          roundRect(ctx, r.x - 4 - p * 16, r.y - 4 - p * 16, r.w + 8 + p * 32, r.h + 8 + p * 32, 6)
          ctx.stroke()
        }
      }
      for (const c of centers) {
        ctx.fillStyle = `rgba(255,236,200,0.9)`
        ctx.beginPath()
        ctx.arc(c.x, c.y, 2, 0, Math.PI * 2)
        ctx.fill()
      }

      // The probe drifts toward what it is examining.
      const focus = [s.lastLook, s.lastDetect]
        .filter((m): m is Mark => !!m && !!(s.looks.get(pk)?.includes(m) || s.detects.get(pk)?.includes(m)))
        .sort((a, b) => b.at - a.at)[0]
      const fr = focus ? toScreen(focus.bbox) : null
      const tx = fr ? Math.max(fit.ox + 14, fr.x - 30) : fit.ox + fit.pw - 30
      const ty = fr ? Math.max(fit.oy + 14, fr.y - 26) : fit.oy + 30
      if (probe.x < 0 || reduced.matches) {
        probe.x = tx
        probe.y = ty
      } else {
        const k = 1 - Math.exp(-dt * 5)
        const nx = probe.x + (tx - probe.x) * k
        probe.vx = (nx - probe.x) / Math.max(dt, 1e-3)
        probe.x = nx
        probe.y += (ty - probe.y) * k
      }
      // Scan beam to the current target.
      if (fr && focus) {
        const a = age(focus.at)
        const isDetect = focus.id !== undefined
        const alpha = Math.max(0, 1 - a / (isDetect ? 900 : 520))
        if (alpha > 0) {
          const col = isDetect ? AMBER : CYAN
          const g = ctx.createLinearGradient(probe.x, probe.y, fr.x + fr.w / 2, fr.y + fr.h / 2)
          g.addColorStop(0, `rgba(${col},${(0.75 * alpha).toFixed(3)})`)
          g.addColorStop(1, `rgba(${col},${(0.1 * alpha).toFixed(3)})`)
          ctx.fillStyle = g
          ctx.beginPath()
          ctx.moveTo(probe.x, probe.y)
          ctx.lineTo(fr.x, fr.y + fr.h)
          ctx.lineTo(fr.x + Math.min(fr.w, 260), fr.y + fr.h)
          ctx.closePath()
          ctx.globalAlpha = e * 0.35
          ctx.fill()
          ctx.globalAlpha = e
          ctx.strokeStyle = g
          ctx.lineWidth = 1
          ctx.beginPath()
          ctx.moveTo(probe.x, probe.y)
          ctx.lineTo(fr.x + Math.min(fr.w, 260) / 2, fr.y + fr.h / 2)
          ctx.stroke()
        }
      }
      drawProbe(ctx, probe.x, probe.y, Math.max(-0.35, Math.min(0.35, probe.vx / 900)))
      ctx.globalAlpha = 1
    }
    raf = requestAnimationFrame(draw)
    return () => cancelAnimationFrame(raf)
  }, [])

  const noPdf = state.doc ? missing.has(state.doc) : false
  return (
    <div className="page-field" ref={wrapRef} data-avoid>
      <canvas ref={pageCanvas} className="page-canvas" aria-hidden="true" />
      <canvas ref={overlay} className="page-overlay" aria-hidden="true" />
      {state.section && (
        <div className="field-label" key={state.section.id}>
          <span className="label">Field</span>
          <span className="field-title">{state.section.title}</span>
        </div>
      )}
      {state.doc && (
        <div className="page-tag">
          p.{state.page}
          {noPdf && <span className="muted"> · PDF not available here, showing positions only</span>}
        </div>
      )}
      {!state.doc && <div className="field-wait muted">Waiting for the probe to point at a page…</div>}
    </div>
  )
}

function roundRect(ctx: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, r: number) {
  ctx.beginPath()
  ctx.roundRect(x, y, w, h, r)
}

function glowRect(ctx: CanvasRenderingContext2D, r: { x: number; y: number; w: number; h: number }, col: string, a: number, fresh: number) {
  ctx.save()
  ctx.shadowColor = `rgba(${col},${(0.9 * a).toFixed(3)})`
  ctx.shadowBlur = 6 + 16 * fresh
  ctx.fillStyle = `rgba(${col},${(0.16 * a + 0.06).toFixed(3)})`
  roundRect(ctx, r.x - 3, r.y - 2, r.w + 6, r.h + 4, 4)
  ctx.fill()
  ctx.shadowBlur = 0
  ctx.strokeStyle = `rgba(${col},${(0.8 * a).toFixed(3)})`
  ctx.lineWidth = 1
  ctx.stroke()
  ctx.restore()
}

/** Original probe glyph: a small body, two ruled solar panels and a dish. */
function drawProbe(ctx: CanvasRenderingContext2D, x: number, y: number, tilt: number) {
  ctx.save()
  ctx.translate(x, y)
  ctx.rotate(tilt)
  const glow = ctx.createRadialGradient(0, 0, 0, 0, 0, 22)
  glow.addColorStop(0, `rgba(${CYAN},0.35)`)
  glow.addColorStop(1, `rgba(${CYAN},0)`)
  ctx.fillStyle = glow
  ctx.beginPath()
  ctx.arc(0, 0, 22, 0, Math.PI * 2)
  ctx.fill()
  // panels
  ctx.fillStyle = '#0f2d45'
  ctx.strokeStyle = `rgba(${CYAN},0.95)`
  ctx.lineWidth = 1
  for (const side of [-1, 1]) {
    const px = side < 0 ? -17 : 7
    ctx.fillRect(px, -4, 10, 8)
    ctx.strokeRect(px + 0.5, -3.5, 9, 7)
    ctx.beginPath()
    ctx.moveTo(px + 5, -3.5)
    ctx.lineTo(px + 5, 3.5)
    ctx.stroke()
    ctx.beginPath()
    ctx.moveTo(side < 0 ? -7 : 4, 0)
    ctx.lineTo(side < 0 ? -4 : 7, 0)
    ctx.stroke()
  }
  // body
  ctx.fillStyle = '#ffffff'
  ctx.beginPath()
  ctx.roundRect(-4, -5, 8, 10, 2)
  ctx.fill()
  // dish
  ctx.strokeStyle = '#ffffff'
  ctx.beginPath()
  ctx.arc(0, 8.5, 3.2, Math.PI * 0.05, Math.PI * 0.95)
  ctx.stroke()
  ctx.restore()
}
