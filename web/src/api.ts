// The server's endpoints, typed from the server itself. `./taxonomy openapi` writes web/openapi.json from the
// FastAPI routes, and `npm run api-types` (strata-react's strata-api-types) turns it into
// api.generated.ts, which is committed and never edited: a route or model change on the Python side
// shows up here as a type error, and CI fails a stale file on both sides (`app openapi --check`,
// `npm run api-types:check`).
//
// Reads go through useLoad / useInfiniteLoad and writes through useAsyncAction; both call `api`, a
// createTypedApi over the generated paths, so the path, its {params}, the query, the JSON body and the
// answer are all checked. It puts the app's base before every path (the server gives every page a
// relative <base> back to its root, so the app works behind a reverse proxy at /<prefix>/), and a
// non-2xx answer throws HttpError with the server's own sentence (`detail`) as its `reason`.
import { createTypedApi } from 'strata-react'
import type { paths, Schema } from './api.generated'

export type Settings = Schema<'TaxonomySettings'>
export type DomainSummary = Schema<'DomainSummary'>
export type EntrySummary = Schema<'EntrySummary'>
export type EntryDetail = Schema<'EntryDetail'>
export type Hit = Schema<'Hit'>
export type HitPage = Schema<'Page_Hit_'>
export type LinkTo = Schema<'LinkTo'>
export type Kind = Hit['kind']
export type Folder = Schema<'Folder'>
/** `GET /api/system`: strata-python's SystemInfo plus this app's own numbers (src/taxonomy/system.py AppNumbers),
 *  merged into one schema by `add_system`, so nothing here is written by hand. */
export type SystemStatus = Schema<'StrataTaxonomySystemInfo'>
export type ConceptOut = Schema<'ConceptOut'>
export type ConceptBook = Schema<'Book'>
export type WorldFactsOut = Schema<'WorldFactsOut'>
export type WorldFactsIn = Schema<'WorldFactsIn'>
export type Material = Schema<'Material'>
export type ColourEntry = Schema<'ColourEntry'>
export type WorldGapsReport = Schema<'WorldGapsReport'>

export const api = createTypedApi<paths>()

/** The query keys the screens share. */
export const keys = {
  system: ['system'],
  settings: ['settings'],
  domains: ['domains'],
  entries: ['entries'],
  entry: (domain: string, file: string, key: string) => ['entries', domain, file, key],
  concepts: ['concepts'],
  materials: ['materials'],
  colours: ['colours'],
  worldGaps: ['world-gaps'],
} as const

/** The kinds of entry in the order the search offers them, as a person says them. */
export const kinds: { value: Kind; label: string }[] = [
  { value: 'term', label: 'Term' },
  { value: 'facet', label: 'Facet' },
  { value: 'word', label: 'Word' },
  { value: 'picture', label: 'Picture' },
]

export const statuses = [
  { value: 'approved', label: 'Approved' },
  { value: 'candidate', label: 'Candidate' },
  { value: 'deprecated', label: 'Deprecated' },
]

/** An entry's own page. */
export const entryPath = (e: { domain: string; file: string; key: string }) =>
  `/entries/${[e.domain, e.file, e.key].map(encodeURIComponent).join('/')}`

/** "word in learning, candidate": which vocabulary an entry is in, what it is, and how settled it is. */
export const placeOf = (e: { domain: string; kind: Kind; status: string | null }) =>
  `${e.kind} in ${e.domain}${e.status ? `, ${e.status}` : ''}`
