import type { Graph, RunBundle, RunManifest, Section, SurveyEvent, TraceEvent } from './types'

async function get<T>(path: string): Promise<T> {
  const r = await fetch(path)
  if (!r.ok) throw new Error(`${path}: ${r.status} ${r.statusText}`)
  return r.json() as Promise<T>
}

export const listRuns = () => get<RunManifest[]>('/api/runs')

export async function loadEvents(id: string, since = 0) {
  return get<{ events: SurveyEvent[]; next: number; exists: boolean }>(
    `/api/runs/${encodeURIComponent(id)}/events?since=${since}`,
  )
}

export const pdfUrl = (runId: string, docId: string) =>
  `/api/runs/${encodeURIComponent(runId)}/pdf/${encodeURIComponent(docId)}`

export async function loadRun(id: string): Promise<RunBundle> {
  const base = `/api/runs/${encodeURIComponent(id)}`
  const [manifest, sections, graph, trace] = await Promise.all([
    get<RunManifest>(`${base}/manifest`),
    get<Section[]>(`${base}/sections`),
    get<Graph>(`${base}/graph`),
    get<TraceEvent[]>(`${base}/trace`),
  ])
  return { manifest, sections, graph, trace }
}
