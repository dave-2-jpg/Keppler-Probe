/** Vertices of an n-pointed star centred on the origin, first point straight up. */
export function starVertices(points: number, outer: number, innerRatio = 0.45): [number, number][] {
  const n = Math.max(4, Math.min(8, Math.round(points)))
  const inner = outer * innerRatio
  const out: [number, number][] = []
  for (let i = 0; i < n * 2; i++) {
    const r = i % 2 === 0 ? outer : inner
    const a = (i * Math.PI) / n - Math.PI / 2
    out.push([Math.cos(a) * r, Math.sin(a) * r])
  }
  return out
}

/** The same star as an SVG path `d` string. */
export function starPath(points: number, outer: number, innerRatio = 0.45): string {
  return (
    starVertices(points, outer, innerRatio)
      .map(([x, y], i) => `${i ? 'L' : 'M'}${x.toFixed(2)},${y.toFixed(2)}`)
      .join('') + 'Z'
  )
}

export function easeInOutCubic(t: number): number {
  return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2
}

type Pt = { x: number; y: number }

/** Uniform Catmull-Rom point between p1 and p2 at u ∈ [0,1]. */
export function catmullRom(p0: Pt, p1: Pt, p2: Pt, p3: Pt, u: number): Pt {
  const u2 = u * u
  const u3 = u2 * u
  const f = (a: number, b: number, c: number, d: number) =>
    0.5 * (2 * b + (-a + c) * u + (2 * a - 5 * b + 4 * c - d) * u2 + (-a + 3 * b - 3 * c + d) * u3)
  return { x: f(p0.x, p1.x, p2.x, p3.x), y: f(p0.y, p1.y, p2.y, p3.y) }
}

/** Smooth SVG path through points (Catmull-Rom converted to cubic Béziers). */
export function smoothPath(pts: Pt[]): string {
  if (pts.length < 2) return ''
  let d = `M${pts[0].x},${pts[0].y}`
  for (let i = 0; i < pts.length - 1; i++) {
    const p0 = pts[i - 1] ?? pts[i]
    const p1 = pts[i]
    const p2 = pts[i + 1]
    const p3 = pts[i + 2] ?? p2
    const c1x = p1.x + (p2.x - p0.x) / 6
    const c1y = p1.y + (p2.y - p0.y) / 6
    const c2x = p2.x - (p3.x - p1.x) / 6
    const c2y = p2.y - (p3.y - p1.y) / 6
    d += ` C${c1x.toFixed(1)},${c1y.toFixed(1)} ${c2x.toFixed(1)},${c2y.toFixed(1)} ${p2.x},${p2.y}`
  }
  return d
}
