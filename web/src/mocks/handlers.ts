// The mock server: MSW handlers for every endpoint the app calls, answering like a healthy server.
// One set serves the jsdom tests (Node, tests/utils/server.ts), Storybook (a service worker,
// .storybook/preview.tsx) and the visual suite (Node, strata-visual.config.ts), so the app's real
// fetch, query and DataView code runs in all three and nothing is a module mock.
//
// The named handlers below each replace one route to put a test, story or screenshot into another
// state: `server.use(domainsError)` in a test, `msw.use(domainsError)` in a story's beforeEach,
// `states: { error: [domainsError] }` in the visual config.
import { delay, HttpResponse, http } from 'msw'
import type { ConceptBook, Hit, HitPage, Settings, WorldFactsIn, WorldFactsOut } from '../api'
import {
  colours,
  conceptBook,
  defaultSettings,
  domains,
  entries,
  hits,
  manyHits,
  materials,
  systemNearlyFull as nearlyFull,
  systemStatus,
  worldGaps,
  worldGapsComplete,
} from './fixtures'

/** What the mock server holds. A write changes it, so a test can save a setting and see it kept. */
export const mock = {
  settings: { ...defaultSettings } as Settings,
  book: structuredClone(conceptBook) as ConceptBook,
}

/** Back to the healthy state: call between tests and stories. */
export function resetMock() {
  mock.settings = { ...defaultSettings }
  mock.book = structuredClone(conceptBook)
}

// Matched as paths, so they answer whatever origin and base the app runs under.
const at = (path: string) => `*${path}`

/** The endpoints, as the server's paths (src/taxonomy/server/app.py; the same keys as api.generated.ts). */
export const paths = {
  health: '/api/health',
  system: '/api/system',
  settings: '/api/settings',
  domains: '/api/domains',
  entries: '/api/entries',
  entry: '/api/entries/:domain/:file/:key',
  concepts: '/api/v1/concepts',
  conceptWorld: '/api/v1/concepts/:id/world',
  materials: '/api/v1/materials',
  colours: '/api/v1/colours',
  worldGaps: '/api/v1/world/gaps',
} as const

/** Serves `GET /api/entries` from a list, as vocabulary.search does: narrowed, then a Page with the server's own `next` cursor. */
export function hitPage(url: string, list: Hit[]): HitPage {
  const params = new URL(url).searchParams
  const q = (params.get('q') ?? '').toLowerCase()
  const wanted = (h: Hit) =>
    [h.label, h.found_by?.text, h.description].some(text => text?.toLowerCase().includes(q)) &&
    (['domain', 'kind', 'status'] as const).every(f => !params.has(f) || params.get(f) === h[f])
  // The other name is only said when the search was for it.
  const found = list.filter(wanted).map(h => (q && h.found_by?.text.includes(q) ? h : { ...h, found_by: null }))
  const start = found.findIndex(h => String(h.id) === params.get('after')) + 1
  const limit = Number(params.get('limit') ?? 50)
  const items = found.slice(start, start + limit)
  return { items, next: found.length > start + limit ? String(items[items.length - 1].id) : null, total: null }
}

const refused = (detail: string, status = 400) => HttpResponse.json({ detail, payload: null }, { status })
const down = () => new HttpResponse(null, { status: 503, statusText: 'Service Unavailable' })

export const handlers = [
  http.get(at(paths.health), () => HttpResponse.json({ ok: true, version: systemStatus.version, commit: systemStatus.commit })),
  http.get(at(paths.system), () => HttpResponse.json(systemStatus)),
  http.get(at(paths.settings), () => HttpResponse.json(mock.settings)),
  http.put(at(paths.settings), async ({ request }) => {
    const body = (await request.json()) as Partial<Settings>
    if (body.checkout && !body.checkout.startsWith('/')) return refused('checkout: must be an absolute path')
    mock.settings = { ...mock.settings, ...body }
    return HttpResponse.json(mock.settings)
  }),
  http.get(at(paths.domains), () => HttpResponse.json(domains)),
  http.get(at(paths.entries), ({ request }) => HttpResponse.json(hitPage(request.url, hits))),
  http.get(at(paths.entry), ({ params }) => {
    const found = entries.find(e => e.domain === params.domain && e.file === params.file && e.key === params.key)
    return found
      ? HttpResponse.json(found)
      : refused(`There is no ${String(params.key)} in ${String(params.domain)}/${String(params.file)}.`, 404)
  }),
  http.get(at(paths.concepts), () => HttpResponse.json(mock.book)),
  http.get(at(paths.materials), () => HttpResponse.json(materials)),
  http.get(at(paths.colours), () => HttpResponse.json(colours)),
  http.get(at(paths.worldGaps), () => {
    const gaps = mock.book.concepts.flatMap(c => {
      const missing: string[] = []
      if (c.world === null || c.world.size_m === null) missing.push('size_m')
      if (c.world === null || c.world.mass_kg === null) missing.push('mass_kg')
      return missing.length > 0 ? [{ concept_id: c.id, name: c.name, missing }] : []
    })
    return HttpResponse.json({
      ...worldGaps,
      checked: mock.book.concepts.length,
      complete: mock.book.concepts.length - gaps.length,
      with_world: mock.book.concepts.filter(c => c.world !== null).length,
      gaps,
    })
  }),
  http.put(at(paths.conceptWorld), async ({ params, request }) => {
    const id = Number(params.id)
    const body = (await request.json()) as WorldFactsIn
    if (body.size_m !== null && body.size_m !== undefined && body.size_m <= 0) {
      return refused('size_m must be greater than 0.')
    }
    const target = mock.book.concepts.find(c => c.id === id)
    if (!target) return refused(`There is no concept ${id}.`, 404)
    const updated: WorldFactsOut = {
      variant: '',
      measure: (body.measure as WorldFactsOut['measure']) ?? null,
      size_m: body.size_m ?? null,
      mass_kg: body.mass_kg ?? null,
      shape_hint: (body.shape_hint as WorldFactsOut['shape_hint']) ?? null,
      restitution: body.restitution ?? null,
      friction: body.friction ?? null,
      material_family: body.material_family ?? null,
      density_kg_m3: body.density_kg_m3 ?? null,
      typical_materials: body.typical_materials ?? [],
      usual_colours: body.usual_colours ?? [],
      affordances: (body.affordances as WorldFactsOut['affordances']) ?? [],
      wear_slot: (body.wear_slot as WorldFactsOut['wear_slot']) ?? null,
      actions: body.actions ?? [],
      states: (body.states as WorldFactsOut['states']) ?? [],
      sound_actions: body.sound_actions ?? {},
      parts: target.world?.parts ?? [],
      basis: (body.basis as WorldFactsOut['basis']) ?? 'typical',
      source: body.source ?? '',
      origins: {},
    }
    target.world = updated
    return HttpResponse.json(updated)
  }),
]

// States. A request that never answers is "loading"; 503 is a server that is down. The app's query
// client retries once, so an error shows after about a second (tests turn retries off).

export const domainsLoading = http.get(at(paths.domains), () => delay('infinite'))
export const domainsEmpty = http.get(at(paths.domains), () => HttpResponse.json([]))
export const domainsError = http.get(at(paths.domains), down)

export const entriesLoading = http.get(at(paths.entries), () => delay('infinite'))
export const entriesError = http.get(at(paths.entries), down)
/** 120 entries, three pages of 50. */
export const entriesMany = http.get(at(paths.entries), ({ request }) => HttpResponse.json(hitPage(request.url, manyHits)))

export const entryLoading = http.get(at(paths.entry), () => delay('infinite'))
export const entryError = http.get(at(paths.entry), down)

export const systemLoading = http.get(at(paths.system), () => delay('infinite'))
export const systemError = http.get(at(paths.system), down)
export const systemNearlyFull = http.get(at(paths.system), () => HttpResponse.json(nearlyFull))
/** A server installed from a wheel (no source commit) whose home folder's disk could not be read. */
export const systemUnread = http.get(at(paths.system), () => HttpResponse.json({ ...systemStatus, commit: null, folders: [] }))

export const settingsLoading = http.get(at(paths.settings), () => delay('infinite'))
export const settingsError = http.get(at(paths.settings), down)
export const saveSettingsFails = http.put(at(paths.settings), down)

export const worldLoading = http.get(at(paths.concepts), () => delay('infinite'))
export const worldGapsLoading = http.get(at(paths.worldGaps), () => delay('infinite'))
export const worldMaterialsError = http.get(at(paths.materials), down)
export const worldGapsError = http.get(at(paths.worldGaps), down)
export const worldEmpty = http.get(at(paths.concepts), () => HttpResponse.json({ version: 0, concepts: [], called: {} }))
export const worldError = http.get(at(paths.concepts), down)
export const worldNoGaps = http.get(at(paths.worldGaps), () => HttpResponse.json(worldGapsComplete))
export const worldNoColours = http.get(at(paths.colours), () => HttpResponse.json([]))
export const saveWorldFails = http.put(at(paths.conceptWorld), down)
