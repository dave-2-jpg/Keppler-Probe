import { ACCENTS, ACCENT_LIST, type CelestialConfig } from './config'
import { clearance, freeCells, type Shape } from './space'

/** Extra canvas around each layer so parallax drift never shows an edge. */
export const LAYER_PAD = 48
const DRIFT = 22 // max drift in px for the nearest layer

export function mulberry32(seed: number) {
  let a = seed >>> 0
  return () => {
    a = (a + 0x6d2b79f5) >>> 0
    let t = a
    t = Math.imul(t ^ (t >>> 15), t | 1)
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61)
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

interface Twinkler {
  x: number
  y: number
  r: number
  a: number
  color: string
  speed: number
  phase: number
  layer: number
}

interface Layer {
  canvas: HTMLCanvasElement
  depth: number
}

interface Sprite {
  canvas: HTMLCanvasElement
  x: number // top-left, CSS px, before parallax
  y: number
  w: number // CSS px
  h: number
  depth: number
}

export interface Field {
  w: number
  h: number
  layers: Layer[]
  twinklers: Twinkler[]
  cluster: Sprite | null
  planets: Sprite | null
}

function makeCanvas(w: number, h: number, dpr: number) {
  const c = document.createElement('canvas')
  c.width = Math.max(1, Math.ceil(w * dpr))
  c.height = Math.max(1, Math.ceil(h * dpr))
  const ctx = c.getContext('2d')!
  ctx.scale(dpr, dpr)
  return { c, ctx }
}

function starColor(rnd: () => number): string {
  const v = rnd()
  if (v < 0.62) return '255,255,255'
  if (v < 0.995) return ACCENT_LIST[Math.floor(rnd() * ACCENT_LIST.length)]
  return '236,72,153' // rare single magenta particle, never a UI colour
}

/** Static starfield layers (depend only on viewport size), pre-rendered once. */
export function buildStarLayers(w: number, h: number, dpr: number, cfg: CelestialConfig): Pick<Field, 'layers' | 'twinklers'> {
  const rnd = mulberry32(0x5eed)
  const mobile = w < 640
  const base = 1100 * ((w * h) / (1440 * 900)) * cfg.starDensity * (mobile ? 0.4 : 1)
  const count = Math.round(Math.min(1500, Math.max(mobile ? 120 : 300, base)))
  const depths = [0.35, 1]
  const lw = w + LAYER_PAD * 2
  const lh = h + LAYER_PAD * 2
  const made = depths.map(() => makeCanvas(lw, lh, dpr))
  const twinklers: Twinkler[] = []
  for (let i = 0; i < count; i++) {
    const layer = rnd() < 0.65 ? 0 : 1
    const bright = rnd() < 0.06
    const x = rnd() * lw
    const y = rnd() * lh
    const r = bright ? 0.9 + rnd() * 0.9 : 0.25 + rnd() * 0.6 // radius: 0.5–1.8px diameter
    const a = bright ? 0.38 + rnd() * 0.1 : 0.14 + rnd() * 0.22 // kept soft so nearby text stays crisp
    const color = starColor(rnd)
    if (rnd() < 0.045) {
      twinklers.push({ x, y, r, a, color, speed: 0.35 + rnd() * 0.8, phase: rnd() * Math.PI * 2, layer })
      continue
    }
    const ctx = made[layer].ctx
    ctx.fillStyle = `rgba(${color},${a})`
    ctx.beginPath()
    ctx.arc(x, y, r, 0, Math.PI * 2)
    ctx.fill()
  }
  return { layers: made.map((m, i) => ({ canvas: m.c, depth: depths[i] })), twinklers }
}

/** The particle cloud, placed in the roomiest open area (biased right). */
export function buildCluster(w: number, h: number, dpr: number, cfg: CelestialConfig, shapes: Shape[]): Sprite | null {
  const cells = freeCells(shapes, w, h, 40, 0)
  if (!cells.length) return null
  let best = cells[0]
  let bestScore = -Infinity
  for (const c of cells) {
    const score = Math.min(c.c, 320) + (c.x / w) * 140
    if (score > bestScore) {
      bestScore = score
      best = c
    }
  }
  const R = Math.max(90, Math.min(best.c * 1.15, Math.min(w, h) * 0.32, 300))
  const size = R * 2.4
  const { c, ctx } = makeCanvas(size, size, dpr)
  const rnd = mulberry32(0xc1)
  const n = Math.round(900 * cfg.starDensity * (w < 640 ? 0.4 : 1))
  const cx = size / 2
  const cy = size / 2
  for (let i = 0; i < n; i++) {
    // Box-Muller gaussian, slightly elongated.
    const g1 = Math.sqrt(-2 * Math.log(rnd() + 1e-9)) * Math.cos(2 * Math.PI * rnd())
    const g2 = Math.sqrt(-2 * Math.log(rnd() + 1e-9)) * Math.cos(2 * Math.PI * rnd())
    const dx = g1 * R * 0.42
    const dy = g2 * R * 0.3 + dx * 0.25
    const side = dx / (R * 0.42) + (rnd() - 0.5) * 1.2 // warm on the left, cool on the right
    const color =
      rnd() < 0.3 ? '255,255,255' : side < -0.3 ? (rnd() < 0.6 ? ACCENTS.warm : ACCENTS.amber) : side > 0.3 ? (rnd() < 0.6 ? ACCENTS.cool : ACCENTS.blue) : ACCENTS.amber
    const falloff = Math.exp(-(dx * dx + dy * dy) / (R * R * 0.35))
    ctx.fillStyle = `rgba(${color},${(0.1 + 0.35 * falloff * rnd()).toFixed(3)})`
    ctx.beginPath()
    ctx.arc(cx + dx, cy + dy, 0.3 + rnd() * 0.65, 0, Math.PI * 2)
    ctx.fill()
  }
  return { canvas: c, x: best.x - size / 2, y: best.y - size / 2, w: size, h: size, depth: 0.6 }
}

/** Two or three dim planets in the margins, partly off-screen. */
export function buildPlanets(w: number, h: number, dpr: number, cfg: CelestialConfig, shapes: Shape[]): Sprite | null {
  if (!cfg.planets || w < 640) return null
  const { c, ctx } = makeCanvas(w + LAYER_PAD * 2, h + LAYER_PAD * 2, dpr)
  ctx.translate(LAYER_PAD, LAYER_PAD)
  const big = Math.min(w, h)
  const candidates = [
    { x: w + big * 0.12, y: h * 0.82, r: big * 0.26, color: ACCENTS.warm, ring: true, peek: { x: w - 30, y: h * 0.8 } },
    { x: -big * 0.06, y: h * 0.16, r: big * 0.13, color: ACCENTS.cool, ring: false, peek: { x: 30, y: h * 0.18 } },
    { x: w * 0.58, y: -big * 0.05, r: big * 0.07, color: ACCENTS.blue, ring: false, peek: { x: w * 0.58, y: 30 } },
  ]
  let drawn = 0
  for (const p of candidates) {
    if (drawn >= 3) break
    if (clearance(shapes, p.peek.x, p.peek.y) < 8) continue // the visible part would be under content
    drawn++
    // Body: near-black disc.
    ctx.fillStyle = '#070b17'
    ctx.beginPath()
    ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2)
    ctx.fill()
    // Thin rim light around the edge, brightest on the upper-left arc (stroked below).
    const rim = ctx.createRadialGradient(p.x, p.y, p.r * 0.86, p.x, p.y, p.r * 1.02)
    rim.addColorStop(0, `rgba(${p.color},0)`)
    rim.addColorStop(0.85, `rgba(${p.color},0.05)`)
    rim.addColorStop(1, `rgba(${p.color},0.14)`)
    ctx.fillStyle = rim
    ctx.beginPath()
    ctx.arc(p.x, p.y, p.r * 1.02, 0, Math.PI * 2)
    ctx.fill()
    ctx.strokeStyle = `rgba(${p.color},0.3)`
    ctx.lineWidth = 1
    ctx.beginPath()
    ctx.arc(p.x, p.y, p.r, Math.PI * 0.95, Math.PI * 1.75)
    ctx.stroke()
    if (p.ring) {
      ctx.strokeStyle = `rgba(${p.color},0.14)`
      ctx.lineWidth = 1
      ctx.beginPath()
      ctx.ellipse(p.x, p.y, p.r * 1.7, p.r * 0.32, -0.32, 0, Math.PI * 2)
      ctx.stroke()
    }
  }
  if (!drawn) return null
  return { canvas: c, x: -LAYER_PAD, y: -LAYER_PAD, w: w + LAYER_PAD * 2, h: h + LAYER_PAD * 2, depth: 0.2 }
}

/** Parallax offset of a layer at time `t` (s) and page scroll. */
export function layerOffset(depth: number, t: number, scrollY: number, cfg: CelestialConfig, still: boolean) {
  if (still || !cfg.parallax) return { x: 0, y: 0 }
  const a = DRIFT * depth
  const sy = Math.max(-(LAYER_PAD - DRIFT), Math.min(LAYER_PAD - DRIFT, -scrollY * 0.06 * depth))
  // Peak speed ≈ a·0.12 px/s: a few px per second at most.
  return { x: a * Math.sin(t * 0.12 + depth * 3), y: a * 0.6 * Math.cos(t * 0.09 + depth * 5) + sy }
}

export function drawField(ctx: CanvasRenderingContext2D, f: Field, t: number, scrollY: number, cfg: CelestialConfig, still: boolean) {
  const sprite = (s: Sprite | null) => {
    if (!s) return
    const o = layerOffset(s.depth, t, scrollY, cfg, still)
    ctx.drawImage(s.canvas, s.x + o.x, s.y + o.y, s.w, s.h)
  }
  sprite(f.planets)
  f.layers.forEach((l, i) => {
    const o = layerOffset(l.depth, t, scrollY, cfg, still)
    ctx.drawImage(l.canvas, -LAYER_PAD + o.x, -LAYER_PAD + o.y, f.w + LAYER_PAD * 2, f.h + LAYER_PAD * 2)
    for (const s of f.twinklers) {
      if (s.layer !== i) continue
      const k = still ? 0.7 : 0.55 + 0.45 * Math.sin(t * s.speed + s.phase)
      ctx.fillStyle = `rgba(${s.color},${(s.a * k).toFixed(3)})`
      ctx.beginPath()
      ctx.arc(s.x - LAYER_PAD + o.x, s.y - LAYER_PAD + o.y, s.r, 0, Math.PI * 2)
      ctx.fill()
    }
  })
  sprite(f.cluster)
}
