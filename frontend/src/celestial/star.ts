import { ACCENT_LIST, type CelestialConfig } from './config'
import { catmullRom, easeInOutCubic, starVertices } from './shape'
import { freeCells, isFree, type Shape } from './space'
import { mulberry32 } from './background'

type Pt = { x: number; y: number }

interface Segment {
  pts: Pt[] // sampled along the curve
  len: number
}

type Phase = 'travel' | 'pause' | 'fade' | 'idle' | 'rest'

const SAMPLES = 28
const FADE_S = 2
const IGNITE_S = 0.7

/** A star that travels from anchor to anchor, drawing a constellation behind it, then starts a new one. */
export class ConstellationStar {
  private cfg: CelestialConfig
  private rnd = mulberry32(Date.now() & 0xffff)
  private pos: Pt = { x: -100, y: -100 }
  private anchors: Pt[] = []
  private segs: Segment[] = []
  private k = 0 // current segment
  private u = 0 // eased progress on the current segment
  private segT = 0 // raw progress on the current segment
  private phase: Phase = 'idle'
  private timer = 0
  private ignitedAt: number[] = []
  private lineAlpha = 1
  private starAlpha = 0
  private visible = false
  private rotation = 0
  private colorIdx = 0
  private clock = 0

  constructor(cfg: CelestialConfig) {
    this.cfg = cfg
  }

  get color() {
    return ACCENT_LIST[this.colorIdx % ACCENT_LIST.length]
  }

  /** Builds a new constellation starting where the star is. Returns false when there is no room. */
  generate(shapes: Shape[], w: number, h: number, still = false): boolean {
    const cells = freeCells(shapes, w, h, 28, 16)
    if (cells.length < 10) {
      this.anchors = []
      this.segs = []
      this.phase = still ? 'rest' : 'idle'
      this.timer = 1.5
      this.visible = false
      return false
    }
    let start = this.pos
    if (!isFree(shapes, start.x, start.y) || start.x < 0 || start.y < 0 || start.x > w || start.y > h) {
      const c = cells[Math.floor(this.rnd() * cells.length)]
      start = { x: c.x, y: c.y }
      this.starAlpha = 0 // fade in at the new spot rather than jumping visibly
    }
    const target = Math.max(6, Math.min(12, this.cfg.anchorCount))
    let best: Pt[] = []
    for (let attempt = 0; attempt < 6 && best.length < target; attempt++) {
      const pts = this.walk(start, cells, shapes, target)
      if (pts.length > best.length) best = pts
    }
    if (best.length < 4) {
      this.anchors = []
      this.segs = []
      this.phase = still ? 'rest' : 'idle'
      this.timer = 1.5
      this.visible = false
      return false
    }
    this.anchors = best
    this.segs = this.buildSegments(best, shapes)
    this.ignitedAt = best.map(() => -Infinity)
    this.ignitedAt[0] = this.clock
    this.k = 0
    this.u = 0
    this.segT = 0
    this.lineAlpha = 1
    this.colorIdx++
    this.pos = { ...start }
    this.visible = true
    if (still) {
      // Reduced motion: show the finished figure with the star resting at its last node.
      this.k = this.segs.length
      this.pos = { ...best[best.length - 1] }
      this.ignitedAt = best.map(() => -Infinity)
      this.starAlpha = 1
      this.phase = 'rest'
    } else {
      this.phase = 'pause'
      this.timer = 0.4
    }
    return true
  }

  /** True if any part of the current figure now overlaps content. */
  blocked(shapes: Shape[]): boolean {
    if (!this.visible) return true
    return this.segs.some((s) => s.pts.some((p) => !isFree(shapes, p.x, p.y, 10)))
  }

  private walk(start: Pt, cells: { x: number; y: number; c: number }[], shapes: Shape[], target: number): Pt[] {
    const pts: Pt[] = [start]
    while (pts.length < target) {
      const prev = pts[pts.length - 1]
      const options = cells.filter((c) => {
        const d = Math.hypot(c.x - prev.x, c.y - prev.y)
        if (d < 70 || d > 300) return false
        if (pts.some((p) => Math.hypot(p.x - c.x, p.y - c.y) < 56)) return false
        // The straight segment must stay clear of content.
        const steps = Math.ceil(d / 12)
        for (let i = 1; i < steps; i++) {
          const t = i / steps
          if (!isFree(shapes, prev.x + (c.x - prev.x) * t, prev.y + (c.y - prev.y) * t)) return false
        }
        return true
      })
      if (!options.length) break
      // Prefer roomy spots and gentle turns so the figure reads as a constellation, not a scribble.
      const before = pts[pts.length - 2]
      let pick = options[0]
      let bestScore = -Infinity
      for (const o of options) {
        let score = Math.min(o.c, 120) / 120 + this.rnd() * 1.2
        if (before) {
          const a1 = Math.atan2(prev.y - before.y, prev.x - before.x)
          const a2 = Math.atan2(o.y - prev.y, o.x - prev.x)
          const turn = Math.abs(((a2 - a1 + Math.PI * 3) % (Math.PI * 2)) - Math.PI)
          score += turn > 2.6 ? -1 : 0 // avoid doubling straight back
        }
        if (score > bestScore) {
          bestScore = score
          pick = o
        }
      }
      pts.push({ x: pick.x, y: pick.y })
    }
    return pts
  }

  private buildSegments(pts: Pt[], shapes: Shape[]): Segment[] {
    const segs: Segment[] = []
    for (let i = 0; i < pts.length - 1; i++) {
      const p0 = pts[i - 1] ?? pts[i]
      const p1 = pts[i]
      const p2 = pts[i + 1]
      const p3 = pts[i + 2] ?? p2
      let sampled: Pt[] = []
      for (let s = 0; s <= SAMPLES; s++) sampled.push(catmullRom(p0, p1, p2, p3, s / SAMPLES))
      // If the curve bulges into content, fall back to the (already checked) straight line.
      if (sampled.some((p) => !isFree(shapes, p.x, p.y, 8))) {
        sampled = []
        for (let s = 0; s <= SAMPLES; s++) sampled.push({ x: p1.x + (p2.x - p1.x) * (s / SAMPLES), y: p1.y + (p2.y - p1.y) * (s / SAMPLES) })
      }
      let len = 0
      for (let s = 1; s < sampled.length; s++) len += Math.hypot(sampled[s].x - sampled[s - 1].x, sampled[s].y - sampled[s - 1].y)
      segs.push({ pts: sampled, len })
    }
    return segs
  }

  /** Advances the animation. Returns 'regenerate' when a new figure is due. */
  update(dt: number): 'regenerate' | 'retry' | null {
    this.clock += dt
    this.rotation += (dt * Math.PI * 2) / 25
    if (this.visible) this.starAlpha = Math.min(1, this.starAlpha + dt * 1.5)
    switch (this.phase) {
      case 'idle':
        this.timer -= dt
        return this.timer <= 0 ? 'retry' : null
      case 'rest':
        return null
      case 'pause':
        this.timer -= dt
        if (this.timer <= 0) {
          if (this.k >= this.segs.length) {
            this.phase = 'fade'
            this.timer = FADE_S
          } else {
            this.phase = 'travel'
            this.segT = 0
          }
        }
        return null
      case 'travel': {
        const seg = this.segs[this.k]
        const dur = Math.max(0.7, seg.len / this.cfg.starSpeed)
        this.segT = Math.min(1, this.segT + dt / dur)
        this.u = easeInOutCubic(this.segT)
        this.pos = sampleAt(seg.pts, this.u)
        if (this.segT >= 1) {
          this.ignitedAt[this.k + 1] = this.clock
          this.k++
          this.u = 0
          this.phase = 'pause'
          this.timer = 0.3 + this.rnd() * 0.5
        }
        return null
      }
      case 'fade':
        this.timer -= dt
        this.lineAlpha = Math.max(0, this.timer / FADE_S)
        return this.timer <= 0 ? 'regenerate' : null
    }
  }

  draw(ctx: CanvasRenderingContext2D) {
    if (!this.visible && this.starAlpha <= 0) return
    const col = this.color
    // Constellation lines: finished segments, then the part of the current one already travelled.
    ctx.lineWidth = 1
    ctx.strokeStyle = `rgba(255,255,255,${(0.25 * this.lineAlpha).toFixed(3)})`
    ctx.beginPath()
    for (let i = 0; i < Math.min(this.k, this.segs.length); i++) tracePath(ctx, this.segs[i].pts, 1)
    if (this.phase === 'travel' && this.segs[this.k]) tracePath(ctx, this.segs[this.k].pts, this.u)
    ctx.stroke()

    // Anchors that have been reached: a single pulse, then a dim glow.
    for (let i = 0; i < this.anchors.length; i++) {
      const at = this.ignitedAt[i]
      const reached = i <= this.k || this.phase === 'rest'
      if (!reached) continue
      const a = this.anchors[i]
      const age = this.clock - at
      if (age < IGNITE_S) {
        const p = age / IGNITE_S
        ctx.strokeStyle = `rgba(${col},${(0.7 * (1 - p) * this.lineAlpha).toFixed(3)})`
        ctx.beginPath()
        ctx.arc(a.x, a.y, 2 + p * 9, 0, Math.PI * 2)
        ctx.stroke()
      }
      ctx.fillStyle = `rgba(255,255,255,${(0.5 * this.lineAlpha).toFixed(3)})`
      ctx.beginPath()
      ctx.arc(a.x, a.y, 1.6, 0, Math.PI * 2)
      ctx.fill()
    }

    // The star itself.
    if (this.starAlpha <= 0) return
    const R = 9 // 18px across
    ctx.save()
    ctx.globalAlpha = this.starAlpha
    ctx.translate(this.pos.x, this.pos.y)
    const glow = ctx.createRadialGradient(0, 0, 0, 0, 0, R * 2.6)
    glow.addColorStop(0, `rgba(${col},0.45)`)
    glow.addColorStop(0.4, `rgba(${col},0.12)`)
    glow.addColorStop(1, `rgba(${col},0)`)
    ctx.fillStyle = glow
    ctx.beginPath()
    ctx.arc(0, 0, R * 2.6, 0, Math.PI * 2)
    ctx.fill()
    ctx.rotate(this.rotation)
    ctx.fillStyle = '#ffffff'
    ctx.beginPath()
    starVertices(this.cfg.starPoints, R, 0.45).forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)))
    ctx.closePath()
    ctx.fill()
    ctx.restore()
  }
}

function sampleAt(pts: Pt[], u: number): Pt {
  const f = u * (pts.length - 1)
  const i = Math.min(pts.length - 2, Math.floor(f))
  const t = f - i
  return { x: pts[i].x + (pts[i + 1].x - pts[i].x) * t, y: pts[i].y + (pts[i + 1].y - pts[i].y) * t }
}

function tracePath(ctx: CanvasRenderingContext2D, pts: Pt[], u: number) {
  if (u <= 0) return
  const end = sampleAt(pts, u)
  const last = Math.floor(u * (pts.length - 1))
  ctx.moveTo(pts[0].x, pts[0].y)
  for (let i = 1; i <= last; i++) ctx.lineTo(pts[i].x, pts[i].y)
  ctx.lineTo(end.x, end.y)
}
