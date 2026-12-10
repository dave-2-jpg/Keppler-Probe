import type { BBox, NodeKind, SurveyEvent } from '../types'

/** How long each event holds the screen at 1× speed (ms). Readable, never jittery. */
export function durationOf(ev: SurveyEvent | undefined, prev: SurveyState): number {
  if (!ev) return 0
  switch (ev.t) {
    case 'look':
      return 230
    case 'extract':
      return 560
    case 'page':
      return prev.doc === ev.doc && prev.page === ev.page ? 0 : 760 // slew between pages
    case 'section':
      return 650
    case 'confirm':
      return 25
    default:
      return 0
  }
}

export interface Mark {
  bbox: BBox
  at: number // event index when it appeared
  kind?: string
  id?: string
}

export interface CatalogItem {
  id: string
  type: NodeKind
  text: string
  value: string
  page: number
  doc: string
  section: string | null
  importance: number
  at: number
  resolvedBy?: string
}

export interface SurveyState {
  index: number
  doc: string | null
  page: number
  w: number
  h: number
  pageAt: number // event index of the latest slew
  section: { title: string; id: string; at: number } | null
  looks: Map<string, Mark[]> // "doc:page" -> observed marks
  detects: Map<string, Mark[]> // "doc:page" -> detected marks
  sectionOf: Map<string, string> // item id -> section title it was detected in
  lastLook: Mark | null
  lastDetect: Mark | null
  items: CatalogItem[]
  confirmed: Record<string, boolean>
  done: number
  total: number
  fields: { id: string; title: string; at: number }[]
  dips: number[] // event indices of detections (light-curve dips)
  report: Extract<SurveyEvent, { t: 'report' }> | null
  docs: Extract<SurveyEvent, { t: 'run' }>['docs']
}

export const pageKey = (doc: string | null, page: number) => `${doc}:${page}`

export function emptyState(): SurveyState {
  return {
    index: -1, doc: null, page: 0, w: 612, h: 792, pageAt: -1, section: null, looks: new Map(), detects: new Map(),
    sectionOf: new Map(), lastLook: null, lastDetect: null, items: [], confirmed: {}, done: 0, total: 0, fields: [],
    dips: [], report: null, docs: [],
  }
}

/** Applies one event to the state (mutates and returns it). */
export function step(s: SurveyState, ev: SurveyEvent, i: number): SurveyState {
  s.index = i
  switch (ev.t) {
    case 'run':
      s.docs = ev.docs
      break
    case 'section':
      s.section = { title: ev.title, id: ev.id, at: i }
      if (!s.fields.some((f) => f.id === ev.id)) s.fields.push({ id: ev.id, title: ev.title, at: i })
      break
    case 'page':
      if (s.doc !== ev.doc || s.page !== ev.page) s.pageAt = i
      s.doc = ev.doc
      s.page = ev.page
      s.w = ev.w
      s.h = ev.h
      break
    case 'look': {
      const k = pageKey(ev.doc, ev.page)
      const m = { bbox: ev.bbox, at: i, kind: ev.kind }
      s.looks.set(k, [...(s.looks.get(k) ?? []), m])
      s.lastLook = m
      break
    }
    case 'extract': {
      const k = pageKey(ev.doc, ev.page)
      const m = { bbox: ev.bbox, at: i, id: ev.item_id }
      s.detects.set(k, [...(s.detects.get(k) ?? []), m])
      s.lastDetect = m
      s.dips.push(i)
      if (s.section) s.sectionOf.set(ev.item_id, s.section.title)
      break
    }
    case 'item':
      if (!s.items.some((x) => x.id === ev.id)) {
        s.items.push({
          id: ev.id, type: ev.type, text: ev.text, value: ev.value, page: ev.page, doc: ev.doc, section: ev.section,
          importance: ev.importance, at: i, resolvedBy: ev.resolved_by,
        })
      }
      break
    case 'progress':
      s.done = ev.done
      s.total = ev.total
      break
    case 'confirm':
      s.confirmed[ev.id] = ev.ok
      break
    case 'report':
      s.report = ev
      break
  }
  return s
}

export function foldTo(events: SurveyEvent[], upto: number): SurveyState {
  const s = emptyState()
  for (let i = 0; i <= upto && i < events.length; i++) step(s, events[i], i)
  return s
}
