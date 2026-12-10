import { AVOID_PAD, AVOID_SELECTOR } from './config'

/** A region of the viewport that decoration must stay out of (CSS px, viewport coordinates). */
export type Shape =
  | { kind: 'rect'; x: number; y: number; w: number; h: number }
  | { kind: 'circle'; x: number; y: number; r: number }

export function readAvoidShapes(): Shape[] {
  const out: Shape[] = []
  for (const el of document.querySelectorAll<Element>(AVOID_SELECTOR)) {
    const r = el.getBoundingClientRect()
    if (r.width === 0 && r.height === 0) continue
    if (el.getAttribute('data-avoid') === 'circle') {
      out.push({ kind: 'circle', x: r.left + r.width / 2, y: r.top + r.height / 2, r: Math.min(r.width, r.height) / 2 })
    } else {
      out.push({ kind: 'rect', x: r.left, y: r.top, w: r.width, h: r.height })
    }
  }
  return out
}

/** Distance from a point to a shape's edge (0 inside). */
export function distanceTo(s: Shape, x: number, y: number): number {
  if (s.kind === 'circle') return Math.max(0, Math.hypot(x - s.x, y - s.y) - s.r)
  const dx = Math.max(s.x - x, 0, x - (s.x + s.w))
  const dy = Math.max(s.y - y, 0, y - (s.y + s.h))
  return Math.hypot(dx, dy)
}

export function clearance(shapes: Shape[], x: number, y: number): number {
  let d = Infinity
  for (const s of shapes) d = Math.min(d, distanceTo(s, x, y))
  return d
}

export function isFree(shapes: Shape[], x: number, y: number, pad = AVOID_PAD): boolean {
  return clearance(shapes, x, y) > pad
}

/** Signature used to tell whether the layout moved enough to matter. */
export function shapesSignature(shapes: Shape[]): string {
  return shapes
    .map((s) =>
      s.kind === 'circle'
        ? `c${Math.round(s.x / 8)},${Math.round(s.y / 8)},${Math.round(s.r / 8)}`
        : `r${Math.round(s.x / 8)},${Math.round(s.y / 8)},${Math.round(s.w / 8)},${Math.round(s.h / 8)}`,
    )
    .join('|')
}

/** Adds every avoid shape to the current path, so `clip('evenodd')` with a full-viewport rect cuts them out. */
export function addShapesToPath(ctx: CanvasRenderingContext2D, shapes: Shape[], pad = 18) {
  for (const s of shapes) {
    if (s.kind === 'circle') {
      ctx.moveTo(s.x + s.r + pad, s.y)
      ctx.arc(s.x, s.y, s.r + pad, 0, Math.PI * 2)
    } else {
      ctx.rect(s.x - pad, s.y - pad, s.w + pad * 2, s.h + pad * 2)
    }
  }
}

/** Free sample points on a grid, each with its clearance from content. */
export function freeCells(shapes: Shape[], w: number, h: number, step = 32, margin = 20) {
  const cells: { x: number; y: number; c: number }[] = []
  for (let y = margin; y < h - margin; y += step) {
    for (let x = margin; x < w - margin; x += step) {
      const c = clearance(shapes, x, y)
      if (c > AVOID_PAD) cells.push({ x, y, c })
    }
  }
  return cells
}
