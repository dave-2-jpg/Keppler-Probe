import { hash } from '../sky/layout'

interface Props {
  total: number // events in the whole survey
  index: number // current event
  dips: number[] // event indices of detections
  label: string
  onSeek?: (index: number) => void
}

const H = 54
const BASE = 16
const DEPTH = 22

/** Running light curve: flat starlight that dips at every detection (the transit signature). */
export default function LightCurve({ total, index, dips, label, onSeek }: Props) {
  const W = 1000
  const n = Math.max(1, total - 1)
  const x = (i: number) => (i / n) * W
  const pts: string[] = []
  const step = Math.max(1, Math.floor(total / 600))
  for (let i = 0; i <= Math.min(index, total - 1); i += step) {
    let flux = 0
    for (const d of dips) {
      if (d > index) break
      const k = (i - d) / 2.2
      if (k > -3.5 && k < 3.5) flux += Math.exp(-k * k) // a smooth transit dip
    }
    const noise = (hash(`lc${i}`) - 0.5) * 1.6
    pts.push(`${x(i).toFixed(1)},${(BASE + Math.min(1.2, flux) * DEPTH + noise).toFixed(1)}`)
  }
  return (
    <div className="lightcurve" data-avoid>
      <svg
        viewBox={`0 0 ${W} ${H}`}
        preserveAspectRatio="none"
        role="img"
        aria-label={`Light curve: ${dips.filter((d) => d <= index).length} detections so far`}
        onClick={(e) => {
          if (!onSeek) return
          const r = e.currentTarget.getBoundingClientRect()
          onSeek(Math.round(((e.clientX - r.left) / r.width) * n))
        }}
      >
        <line x1={0} x2={W} y1={BASE} y2={BASE} className="lc-base" />
        {pts.length > 1 && <polyline points={pts.join(' ')} className="lc-line" />}
        {dips.filter((d) => d <= index).map((d) => (
          <circle key={d} cx={x(d)} cy={BASE + DEPTH} r={2.2} className="lc-dip" />
        ))}
        <line x1={x(index)} x2={x(index)} y1={2} y2={H - 2} className="lc-head" />
      </svg>
      <div className="lc-label">{label}</div>
    </div>
  )
}
