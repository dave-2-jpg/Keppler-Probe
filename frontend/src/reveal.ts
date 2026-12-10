import { useEffect, type RefObject } from 'react'

/**
 * Fades `.reveal` children of `root` up into place the first time each one scrolls into view.
 * Each element reveals once; scrolling back does not replay it. CSS disables this under reduced motion.
 */
export function useReveal(root: RefObject<HTMLElement | null>) {
  useEffect(() => {
    const el = root.current
    if (!el) return
    const items = [...el.querySelectorAll<HTMLElement>('.reveal:not(.in)')]
    if (!items.length) return
    let batch = 0
    let frame = 0
    const io = new IntersectionObserver(
      (entries) => {
        for (const e of entries) {
          if (!e.isIntersecting) continue
          const t = e.target as HTMLElement
          t.style.transitionDelay = `${Math.min(batch, 10) * 50}ms`
          t.classList.add('in')
          t.addEventListener('transitionend', () => (t.style.transitionDelay = ''), { once: true })
          io.unobserve(t)
          batch++
        }
        cancelAnimationFrame(frame)
        frame = requestAnimationFrame(() => (batch = 0))
      },
      { root: el.matches('[data-scroll-root]') ? el : null, threshold: 0.05 },
    )
    items.forEach((i) => io.observe(i))
    return () => {
      io.disconnect()
      cancelAnimationFrame(frame)
    }
  }, [root])
}
