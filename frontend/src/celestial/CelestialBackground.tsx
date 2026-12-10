import { useEffect, useRef } from 'react'
import type { CelestialConfig } from './config'
import { Celestial } from './engine'

interface Props {
  /** Stop animating while the background is fully covered. */
  paused?: boolean
  config?: Partial<CelestialConfig>
}

/** Fixed full-viewport canvas behind the app: starfield, particle cloud, planets and the constellation star. */
export default function CelestialBackground({ paused = false, config }: Props) {
  const ref = useRef<HTMLCanvasElement>(null)
  const engine = useRef<Celestial | null>(null)
  const initial = useRef(config) // read once; change it by remounting

  useEffect(() => {
    const c = new Celestial(ref.current!, initial.current)
    engine.current = c
    c.start()
    return () => {
      c.destroy()
      engine.current = null
    }
  }, [])

  useEffect(() => {
    engine.current?.setPaused(paused)
  }, [paused])

  return <canvas ref={ref} className="celestial" aria-hidden="true" />
}
