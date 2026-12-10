import { forceCollide, forceLink, forceManyBody, forceRadial, forceSimulation, forceX, forceY } from 'd3-force'
import type { SimulationLinkDatum, SimulationNodeDatum } from 'd3-force'
import { ACCENT_LIST } from '../celestial/config'
import type { Graph, GNode, Section } from '../types'

export interface Placed {
  node: GNode
  x: number
  y: number
  r: number // drawn radius
  orbitR?: number // distance from host (planets, moons)
  hostId?: string
}

export interface Constellation {
  id: string
  title: string
  docId: string
  /** Accent colour as "r,g,b". */
  color: string
  x: number
  y: number
  r: number
}

export interface Galaxy {
  id: string
  title: string
  x: number
  y: number
}

export interface SkyLayout {
  placed: Map<string, Placed>
  constellations: Constellation[]
  galaxies: Galaxy[]
  bounds: { minX: number; minY: number; maxX: number; maxY: number }
}

interface SimNode extends SimulationNodeDatum {
  id: string
  cx: number
  cy: number
  system: number // radius of the star plus its orbiting bodies
  stub: boolean
}

const STAR_R = (b: number) => 4 + 7 * b

export function layoutSky(graph: Graph, sections: Section[], docTitles: Record<string, string>): SkyLayout {
  const byId = new Map(graph.nodes.map((n) => [n.id, n]))
  const chapters = sections.filter((s) => s.parent === null)
  const chapterIds = new Set(graph.nodes.map((n) => n.chapter_id).filter(Boolean) as string[])
  const usedChapters = chapters.filter((c) => chapterIds.has(c.id))
  const docs = [...new Set(usedChapters.map((c) => c.doc_id))]

  // Orbiting bodies grouped by host.
  const satellites = new Map<string, GNode[]>()
  for (const n of graph.nodes) {
    if ((n.body === 'planet' || n.body === 'moon') && n.orbits && byId.has(n.orbits)) {
      const list = satellites.get(n.orbits) ?? []
      list.push(n)
      satellites.set(n.orbits, list)
    }
  }
  const systemRadius = (id: string, depth = 0): number => {
    const sats = satellites.get(id) ?? []
    if (!sats.length) return 0
    return 22 + sats.length * 9 + Math.max(...sats.map((s) => (depth < 2 ? systemRadius(s.id, depth + 1) : 0)))
  }

  // Constellation (chapter) centres: each document is a galaxy, its chapters spread on a ring.
  const constellations: Constellation[] = []
  const galaxies: Galaxy[] = []
  const nodesPerChapter = new Map<string, number>()
  for (const n of graph.nodes) if (n.chapter_id) nodesPerChapter.set(n.chapter_id, (nodesPerChapter.get(n.chapter_id) ?? 0) + 1)
  let gx = 0
  docs.forEach((docId, di) => {
    const chs = usedChapters.filter((c) => c.doc_id === docId)
    const ringR = chs.length <= 1 ? 0 : Math.max(260, chs.length * 120)
    const gxCenter = gx + ringR + 300
    galaxies.push({ id: docId, title: docTitles[docId] ?? docId, x: gxCenter, y: -ringR - 260 })
    chs.forEach((c, i) => {
      const a = (i / chs.length) * Math.PI * 2 - Math.PI / 2
      const size = Math.sqrt(nodesPerChapter.get(c.id) ?? 1)
      constellations.push({
        id: c.id,
        title: c.title,
        docId,
        color: ACCENT_LIST[(di + i) % ACCENT_LIST.length],
        x: gxCenter + Math.cos(a) * ringR,
        y: Math.sin(a) * ringR,
        r: 90 + size * 40,
      })
    })
    gx = gxCenter + ringR + 300
  })
  const cMap = new Map(constellations.map((c) => [c.id, c]))

  // Force layout for stars, comets and dim stars; planets and moons are placed on orbits afterwards.
  const free = graph.nodes.filter((n) => !(n.body === 'planet' || n.body === 'moon') || !n.orbits || !byId.has(n.orbits))
  const allX = constellations.map((c) => c.x)
  const midX = allX.length ? (Math.min(...allX) + Math.max(...allX)) / 2 : 0
  const outerR = Math.max(500, ...constellations.map((c) => Math.hypot(c.x - midX, c.y) + c.r + 200))
  const sim: SimNode[] = free.map((n) => {
    const c = n.chapter_id ? cMap.get(n.chapter_id) : undefined
    return {
      id: n.id,
      cx: c ? c.x : midX,
      cy: c ? c.y : 0,
      x: (c ? c.x : midX) + (hash(n.id + 'x') - 0.5) * 80,
      y: (c ? c.y : 0) + (hash(n.id + 'y') - 0.5) * 80,
      system: STAR_R(n.brightness) + systemRadius(n.id),
      stub: n.stub || !c,
    }
  })
  const simIds = new Set(sim.map((s) => s.id))
  const links: SimulationLinkDatum<SimNode>[] = graph.edges
    .filter((e) => e.type === 'depends_on' && simIds.has(e.source) && simIds.has(e.target))
    .map((e) => ({ source: e.source, target: e.target }))

  const s = forceSimulation(sim)
    .force('charge', forceManyBody<SimNode>().strength(-60))
    .force('collide', forceCollide<SimNode>((d) => d.system + 14))
    .force('x', forceX<SimNode>((d) => d.cx).strength((d) => (d.stub ? 0 : 0.18)))
    .force('y', forceY<SimNode>((d) => d.cy).strength((d) => (d.stub ? 0 : 0.18)))
    .force('outer', forceRadial<SimNode>(outerR, midX, 0).strength((d) => (d.stub ? 0.3 : 0)))
    .force('link', forceLink<SimNode, SimulationLinkDatum<SimNode>>(links).id((d) => d.id).strength(0.02).distance(160))
    .stop()
  for (let i = 0; i < 320; i++) s.tick()

  const placed = new Map<string, Placed>()
  for (const d of sim) {
    const n = byId.get(d.id)!
    placed.set(d.id, { node: n, x: d.x!, y: d.y!, r: n.body === 'star' ? STAR_R(n.brightness) : n.body === 'dim_star' ? 3.5 : 4 })
  }
  const placeSatellites = (hostId: string, depth: number) => {
    const host = placed.get(hostId)
    const sats = satellites.get(hostId) ?? []
    if (!host || depth > 3) return
    sats.forEach((n, i) => {
      const orbitR = host.r + 16 + i * 9 + (depth > 0 ? -4 : 0)
      const a = (i / sats.length) * Math.PI * 2 + hash(n.id) * 0.9
      placed.set(n.id, {
        node: n,
        x: host.x + Math.cos(a) * orbitR,
        y: host.y + Math.sin(a) * orbitR,
        r: n.body === 'planet' ? 4.5 : 2.6,
        orbitR,
        hostId,
      })
      placeSatellites(n.id, depth + 1)
    })
  }
  for (const d of sim) placeSatellites(d.id, 0)

  // Fit each constellation's halo to its members.
  for (const c of constellations) {
    const members = [...placed.values()].filter((p) => p.node.chapter_id === c.id)
    if (!members.length) continue
    c.x = members.reduce((a, p) => a + p.x, 0) / members.length
    c.y = members.reduce((a, p) => a + p.y, 0) / members.length
    c.r = Math.max(110, ...members.map((p) => Math.hypot(p.x - c.x, p.y - c.y) + 50))
  }
  for (const g of galaxies) {
    const cs = constellations.filter((c) => c.docId === g.id)
    if (cs.length) {
      g.x = cs.reduce((a, c) => a + c.x, 0) / cs.length
      g.y = Math.min(...cs.map((c) => c.y - c.r)) - 60
    }
  }

  const xs = [...placed.values()].map((p) => p.x)
  const ys = [...placed.values()].map((p) => p.y)
  const bounds = xs.length
    ? { minX: Math.min(...xs) - 150, minY: Math.min(...ys, ...galaxies.map((g) => g.y)) - 80, maxX: Math.max(...xs) + 150, maxY: Math.max(...ys) + 150 }
    : { minX: -500, minY: -500, maxX: 500, maxY: 500 }
  return { placed, constellations, galaxies, bounds }
}

export function hash(s: string): number {
  let h = 2166136261
  for (let i = 0; i < s.length; i++) h = Math.imul(h ^ s.charCodeAt(i), 16777619)
  return ((h >>> 0) % 10000) / 10000
}
