/** Tunables for the celestial background and the travelling constellation star. */
export interface CelestialConfig {
  /** Points on the travelling star, 4–8. */
  starPoints: number
  /** Travel speed of the star in CSS px per second. */
  starSpeed: number
  /** Anchors per constellation, 6–12. */
  anchorCount: number
  /** Background star density multiplier (1 ≈ 1,100 stars on a 1440×900 screen). */
  starDensity: number
  planets: boolean
  parallax: boolean
  star: boolean
}

export const DEFAULT_CONFIG: CelestialConfig = {
  starPoints: 5,
  starSpeed: 90,
  anchorCount: 8,
  starDensity: 1,
  planets: true,
  parallax: true,
  star: true,
}

/** Accent palette (matches the CSS tokens in index.css), as "r,g,b". */
export const ACCENTS = {
  warm: '255,129,112',
  amber: '255,194,97',
  cool: '79,240,207',
  blue: '184,166,255', // soft violet
} as const

export const ACCENT_LIST = [ACCENTS.warm, ACCENTS.amber, ACCENTS.cool, ACCENTS.blue]

/** Elements the decoration must keep clear of. `data-avoid="circle"` uses the inscribed circle of the box. */
export const AVOID_SELECTOR = '[data-avoid]'
export const AVOID_PAD = 32
