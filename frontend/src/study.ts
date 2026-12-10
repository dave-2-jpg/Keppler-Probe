import { useCallback, useEffect, useState } from 'react'
import type { GEdge, GNode } from './types'

export type Progress = 'learned' | 'review'

/** Per-run progress marks, saved in the browser. */
export function useProgress(runId: string) {
  const key = `keppler-progress:${runId}`
  const [marks, setMarks] = useState<Record<string, Progress>>({})

  useEffect(() => {
    try {
      setMarks(JSON.parse(localStorage.getItem(key) || '{}'))
    } catch {
      setMarks({})
    }
  }, [key])

  const mark = useCallback(
    (nodeId: string, p: Progress | null) => {
      setMarks((prev) => {
        const next = { ...prev }
        if (p) next[nodeId] = p
        else delete next[nodeId]
        localStorage.setItem(key, JSON.stringify(next))
        return next
      })
    },
    [key],
  )
  return { marks, mark }
}

export function prerequisites(nodeId: string, edges: GEdge[]): string[] {
  return edges.filter((e) => e.source === nodeId && e.type === 'depends_on').map((e) => e.target)
}

export function dependents(nodeId: string, edges: GEdge[]): string[] {
  return edges.filter((e) => e.target === nodeId && e.type === 'depends_on').map((e) => e.source)
}

/** Everything `nodeId` depends on, in study order (deepest prerequisites first), ending with the node itself. */
export function studyPath(nodeId: string, edges: GEdge[]): string[] {
  const order: string[] = []
  const seen = new Set<string>()
  const visit = (id: string) => {
    if (seen.has(id)) return
    seen.add(id)
    for (const p of prerequisites(id, edges)) visit(p)
    order.push(id)
  }
  visit(nodeId)
  return order
}

export function matchesQuery(n: GNode, q: string): boolean {
  if (!q) return true
  const s = q.toLowerCase()
  return (
    n.name.toLowerCase().includes(s) ||
    n.aliases.some((a) => a.toLowerCase().includes(s)) ||
    (n.plain_english || '').toLowerCase().includes(s)
  )
}

export const KIND_LABEL: Record<string, string> = {
  theorem: 'Theorem',
  definition: 'Definition',
  concept: 'Concept',
  formula: 'Formula',
  example: 'Worked example',
  pitfall: 'Common pitfall',
  person: 'Person',
}

export const BODY_LABEL: Record<string, string> = {
  star: 'Star: key theorem or core concept',
  planet: 'Planet: supporting concept',
  moon: 'Moon: formula or worked example',
  comet: 'Comet: person',
  dim_star: 'Dim star: prerequisite not found in the book',
}
