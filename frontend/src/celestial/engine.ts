import { buildCluster, buildPlanets, buildStarLayers, drawField, type Field } from './background'
import { DEFAULT_CONFIG, type CelestialConfig } from './config'
import { addShapesToPath, readAvoidShapes, shapesSignature, type Shape } from './space'
import { ConstellationStar } from './star'

/**
 * Owns the fixed background canvas and the single requestAnimationFrame loop that drives
 * the starfield, parallax and the travelling constellation star.
 */
export class Celestial {
  private canvas: HTMLCanvasElement
  private ctx: CanvasRenderingContext2D
  private cfg: CelestialConfig
  private star: ConstellationStar
  private field: Field | null = null
  private shapes: Shape[] = []
  private sig = ''
  private w = 0
  private h = 0
  private dpr = 1
  private raf = 0
  private last = 0
  private t = 0
  private paused = false
  private onScreen = true
  private reduced: MediaQueryList
  private debounce = 0
  private cleanup: (() => void)[] = []

  constructor(canvas: HTMLCanvasElement, cfg: Partial<CelestialConfig> = {}) {
    this.canvas = canvas
    this.ctx = canvas.getContext('2d')!
    this.cfg = { ...DEFAULT_CONFIG, ...cfg }
    this.star = new ConstellationStar(this.cfg)
    this.reduced = window.matchMedia('(prefers-reduced-motion: reduce)')
  }

  private get still() {
    return this.reduced.matches
  }

  start() {
    const schedule = () => {
      clearTimeout(this.debounce)
      this.debounce = window.setTimeout(() => this.refresh(), 200)
    }
    window.addEventListener('resize', schedule)
    this.cleanup.push(() => window.removeEventListener('resize', schedule))

    // Content appearing, disappearing or moving (tab switches, panels opening) re-plans the figure.
    const mo = new MutationObserver(schedule)
    mo.observe(document.body, { childList: true, subtree: true })
    this.cleanup.push(() => mo.disconnect())
    const ro = new ResizeObserver(schedule)
    ro.observe(document.body)
    this.cleanup.push(() => ro.disconnect())

    const onVis = () => this.kick()
    document.addEventListener('visibilitychange', onVis)
    this.cleanup.push(() => document.removeEventListener('visibilitychange', onVis))

    const io = new IntersectionObserver((entries) => {
      this.onScreen = entries.some((e) => e.isIntersecting)
      this.kick()
    })
    io.observe(this.canvas)
    this.cleanup.push(() => io.disconnect())

    const onMotion = () => this.refresh(true)
    this.reduced.addEventListener('change', onMotion)
    this.cleanup.push(() => this.reduced.removeEventListener('change', onMotion))

    const onScroll = () => {
      if (this.still) return
      this.kick()
    }
    window.addEventListener('scroll', onScroll, { passive: true })
    this.cleanup.push(() => window.removeEventListener('scroll', onScroll))

    requestAnimationFrame(() => this.refresh(true))
  }

  /** Pause the loop while the background is fully covered (e.g. by the interactive sky map). */
  setPaused(p: boolean) {
    if (p === this.paused) return
    this.paused = p
    // Coming back from a covered view: the content around the canvas has changed.
    if (!p) this.refresh()
  }

  destroy() {
    cancelAnimationFrame(this.raf)
    clearTimeout(this.debounce)
    this.cleanup.forEach((f) => f())
    this.cleanup = []
  }

  /** Re-reads the viewport and content positions; rebuilds only what changed. */
  private refresh(force = false) {
    const w = window.innerWidth
    const h = window.innerHeight
    const dpr = Math.min(2, window.devicePixelRatio || 1)
    const resized = w !== this.w || h !== this.h || dpr !== this.dpr
    if (resized || force) {
      this.w = w
      this.h = h
      this.dpr = dpr
      this.canvas.width = Math.round(w * dpr)
      this.canvas.height = Math.round(h * dpr)
      const { layers, twinklers } = buildStarLayers(w, h, dpr, this.cfg)
      this.field = { w, h, layers, twinklers, cluster: null, planets: null }
    }
    const shapes = readAvoidShapes()
    const sig = shapesSignature(shapes)
    const moved = sig !== this.sig
    this.shapes = shapes
    this.sig = sig
    if (this.field && (moved || resized || force)) {
      this.field.cluster = buildCluster(w, h, dpr, this.cfg, shapes)
      this.field.planets = buildPlanets(w, h, dpr, this.cfg, shapes)
    }
    if (this.cfg.star && (resized || force || (moved && this.star.blocked(shapes)))) {
      this.star.generate(shapes, w, h, this.still)
    }
    if (this.still) this.render()
    else this.kick()
  }

  private running() {
    return !this.paused && !document.hidden && this.onScreen && !this.still
  }

  private kick() {
    if (this.raf || !this.running()) return
    this.last = performance.now()
    this.raf = requestAnimationFrame(this.frame)
  }

  private frame = (now: number) => {
    this.raf = 0
    if (!this.running()) return
    const dt = Math.min(0.05, (now - this.last) / 1000) // clamp after stalls
    this.last = now
    this.t += dt
    if (this.cfg.star) {
      const r = this.star.update(dt)
      if (r) this.star.generate(this.shapes, this.w, this.h)
    }
    this.render()
    this.raf = requestAnimationFrame(this.frame)
  }

  private render() {
    const { ctx, field } = this
    if (!field) return
    ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0)
    ctx.clearRect(0, 0, this.w, this.h)
    // Keep every decorative mark out of content regions.
    ctx.save()
    ctx.beginPath()
    ctx.rect(0, 0, this.w, this.h)
    addShapesToPath(ctx, this.shapes)
    ctx.clip('evenodd')
    drawField(ctx, field, this.t, window.scrollY, this.cfg, this.still)
    if (this.cfg.star) this.star.draw(ctx)
    ctx.restore()
  }
}
