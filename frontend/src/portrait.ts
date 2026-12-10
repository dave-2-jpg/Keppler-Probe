import { useEffect, useState } from 'react'

export interface Portrait {
  src: string
  page: string // Wikipedia article, for credit
  title: string
}

const KEY = 'keppler-portraits'
const memory = new Map<string, Portrait | null>()

function loadCache(): Record<string, Portrait | null> {
  try {
    return JSON.parse(localStorage.getItem(KEY) || '{}')
  } catch {
    return {}
  }
}

function saveCache(name: string, p: Portrait | null) {
  const all = loadCache()
  all[name] = p
  try {
    localStorage.setItem(KEY, JSON.stringify(all))
  } catch {
    /* storage full or blocked: the in-memory cache still works */
  }
}

/** Looks up a person's picture from their Wikipedia article summary. null = none found. */
async function fetchPortrait(name: string): Promise<Portrait | null> {
  const url = `https://en.wikipedia.org/api/rest_v1/page/summary/${encodeURIComponent(name.replace(/ /g, '_'))}?redirect=true`
  const r = await fetch(url, { headers: { Accept: 'application/json' } })
  if (!r.ok) return null
  const d = await r.json()
  // A disambiguation page means the name alone is not enough to know who this is.
  if (d.type !== 'standard') return null
  const img = d.originalimage?.source ?? d.thumbnail?.source
  if (!img) return null
  return { src: d.thumbnail?.source ?? img, page: d.content_urls?.desktop?.page ?? '', title: d.title ?? name }
}

/** Picture for a person node. `undefined` while loading, `null` if there is none. */
export function usePortrait(name: string | null): Portrait | null | undefined {
  const [state, setState] = useState<{ name: string | null; p: Portrait | null | undefined }>({ name: null, p: undefined })

  useEffect(() => {
    if (!name) return
    let alive = true
    const cached = memory.has(name) ? memory.get(name) : loadCache()[name]
    if (cached !== undefined) {
      memory.set(name, cached)
      queueMicrotask(() => alive && setState({ name, p: cached }))
      return () => {
        alive = false
      }
    }
    fetchPortrait(name)
      .catch(() => undefined) // offline: try again next time, don't cache
      .then((p) => {
        if (p !== undefined) {
          memory.set(name, p)
          saveCache(name, p)
        }
        if (alive) setState({ name, p: p ?? null })
      })
    return () => {
      alive = false
    }
  }, [name])

  return state.name === name ? state.p : undefined
}
