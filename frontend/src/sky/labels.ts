/** Labels for the sky map: short but faithful names, and zoom-dependent visibility. */

const NUMBERED = /^(definition|theorem|lemma|corollary|proposition|example|exercise|equation|formula)\s+[\d.]+[a-z]?\s*[:.]?\s*/i
// Words a trimmed label should not end on. Negations are kept on purpose: "… do not…" must not read as "… do…".
const DANGLING = /\s+(of|the|a|an|and|or|for|to|in|on|with|by|from|as|at|its)$/i

// Never end a cut label on a maths operator ("det(A) +…").
const TRAILING_OP = /\s*[+\-−=<>≤≥≠×·*/^]$/

/**
 * A short label that still says what the object is:
 * 1. drop numbering ("Theorem 3.6 Spectral theorem" -> "Spectral theorem"),
 * 2. drop a trailing parenthetical qualifier if that is enough,
 * 3. use the book's own shorter alias if there is one,
 * 4. otherwise cut at a word boundary and mark the cut with an ellipsis.
 */
export function shortLabel(name: string, aliases: string[] = [], max = 28): string {
  return capitalize(shorten(name, aliases, max))
}

/** Labels start with a capital, unless they start with maths or a symbol. */
export const capitalize = (s: string) => (/^[a-z][a-z]/.test(s) ? s.charAt(0).toUpperCase() + s.slice(1) : s)

function shorten(name: string, aliases: string[], max: number): string {
  let s = name.trim().replace(/\s+/g, ' ')
  const stripped = s.replace(NUMBERED, '')
  if (stripped.length >= 3) s = stripped
  if (s.length <= max + 6) return s // nearly fits: whole is better than clipped
  const base = s.replace(/\s*\([^)]*\)\s*$/, '')
  if (base.length >= 3 && base.length <= max + 6) return base
  const alias = aliases
    .map((a) => a.trim())
    .filter((a) => a.length >= 3 && a.length <= max)
    .sort((a, b) => a.length - b.length)[0]
  if (alias) return alias
  let out = ''
  const body = (base.length >= 3 ? base : s).replace(/^(the|a|an)\s+/i, '')
  for (const w of body.split(' ')) {
    if (`${out} ${w}`.trim().length > max - 1) break
    out = `${out} ${w}`.trim()
  }
  while (DANGLING.test(out) || TRAILING_OP.test(out)) out = out.replace(DANGLING, '').replace(TRAILING_OP, '')
  return (out || body.slice(0, max - 1)).replace(/[,;:]$/, '') + '…'
}

export const smooth = (a: number, b: number, x: number) => {
  const t = Math.max(0, Math.min(1, (x - a) / (b - a)))
  return t * t * (3 - 2 * t)
}

/** Zoom level at which each kind of body gets its name. */
export const LABEL_ZOOM: Record<string, number> = {
  star: 0.45,
  dim_star: 0.9,
  comet: 0.9,
  planet: 1.4,
  moon: 2.4,
}

export interface Rect {
  x: number
  y: number
  w: number
  h: number
}

export const overlaps = (a: Rect, b: Rect, pad = 3) =>
  a.x < b.x + b.w + pad && b.x < a.x + a.w + pad && a.y < b.y + b.h + pad && b.y < a.y + a.h + pad
