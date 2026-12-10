// Mirrors backend/keppler/schema.py

export type NodeKind = 'theorem' | 'definition' | 'concept' | 'formula' | 'example' | 'person'
export type EdgeType = 'depends_on' | 'proves' | 'generalizes' | 'example_of' | 'uses_formula' | 'related_to'
export type Body = 'star' | 'planet' | 'moon' | 'comet' | 'dim_star'

export interface Document {
  id: string
  title: string
  file_name: string
  page_count: number
  has_toc: boolean
  has_back_index: boolean
}

export interface RunManifest {
  id: string
  title: string
  goal: string
  mode: 'goal' | 'coverage'
  created: string
  documents: Document[]
  budget_tokens: number
  spent_tokens: number
  sections_read: number
  sections_total: number
  node_count: number
  edge_count: number
  cost_usd: number
  audit: Record<string, unknown>
  sample: boolean
}

export interface Section {
  id: string
  doc_id: string
  title: string
  level: number
  page_start: number
  page_end: number
  parent: string | null
  children: string[]
  tokens: number
  equation_count: number
  summary: string
  key_terms: string[]
  status: 'read' | 'opened' | 'skipped' | 'unvisited'
  score: { sem?: number; kw?: number; eq?: number; idx?: number; score?: number }
}

export interface GNode {
  id: string
  kind: NodeKind
  name: string
  aliases: string[]
  verbatim: string | null
  verbatim_status: 'verified' | 'unverified' | 'none'
  transcribed: string | null
  plain_english: string
  latex: string | null
  importance: number
  doc_id: string | null
  source_page: number | null
  section_id: string | null
  chapter_id: string | null
  stub: boolean
  body: Body
  orbits: string | null
  brightness: number
}

export interface GEdge {
  source: string
  target: string
  type: EdgeType
}

export interface Graph {
  nodes: GNode[]
  edges: GEdge[]
}

export interface TraceEvent {
  seq: number
  stage: 'parse' | 'index' | 'scout' | 'read' | 'follow' | 'merge' | 'audit' | 'done'
  type: string
  message: string
  section_id: string | null
  data: Record<string, any> // eslint-disable-line @typescript-eslint/no-explicit-any
}

export interface RunBundle {
  manifest: RunManifest
  sections: Section[]
  graph: Graph
  trace: TraceEvent[]
}
