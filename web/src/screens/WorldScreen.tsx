// Concept-level physical and behavioural world model browser and editor.
// Reads `/api/v1/concepts`, `/api/v1/materials`, `/api/v1/colours`, and `/api/v1/world/gaps`
// using generated OpenAPI types, and writes edits via `PUT /api/v1/concepts/{id}/world`.
import { useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import {
  AsyncButton,
  DataView,
  EmptyState,
  Field,
  format,
  Input,
  Metric,
  MetricStrip,
  NativeSelect,
  PageHeader,
  Skeleton,
  useAsyncAction,
  useLoad,
} from 'strata-react'
import { api, type ColourEntry, type ConceptBook, type ConceptOut, keys, type WorldFactsOut } from '../api'

export type WorldFilter = 'all' | 'with-facts' | 'missing-facts'

/** Formats a world record's real-world dimension, keeping tiny positive values distinct from zero. */
export function formatWorldSize(world: WorldFactsOut): string {
  if (world.size_m === null) return 'Unknown'
  const verb = world.measure === 'h' ? 'tall' : world.measure === 'd' ? 'across' : 'long'
  if (world.size_m < 0.01) return `${Number((world.size_m * 1000).toPrecision(2))} mm ${verb}`
  if (world.size_m < 1) return `${Number((world.size_m * 100).toPrecision(2))} cm ${verb}`
  return `${Number(world.size_m.toFixed(2))} m ${verb}`
}

/** Formats a world record's mass, keeping tiny positive values distinct from zero and `0` as `Immovable`. */
export function formatWorldMass(world: WorldFactsOut): string {
  if (world.mass_kg === null) return 'Unknown'
  if (world.mass_kg === 0) return 'Immovable'
  if (world.mass_kg < 0.001) return `${Number((world.mass_kg * 1000).toPrecision(2))} g`
  if (world.mass_kg < 1) return `${Math.round(world.mass_kg * 1000)} g`
  return `${Number(world.mass_kg.toFixed(1))} kg`
}

/** Filters concepts by name/hypernym query and world-facts presence. */
export function filterConcepts(concepts: ConceptOut[], query: string, mode: WorldFilter): ConceptOut[] {
  const q = query.trim().toLowerCase()
  return concepts.filter(c => {
    if (mode === 'with-facts' && c.world === null) return false
    if (mode === 'missing-facts' && c.world !== null) return false
    if (!q) return true
    return c.name.toLowerCase().includes(q) || c.kind_of.some(k => k.toLowerCase().includes(q))
  })
}

export function WorldScreen() {
  const conceptsLoad = useLoad({ queryKey: keys.concepts, queryFn: () => api.get('/api/v1/concepts') })
  const materialsLoad = useLoad({ queryKey: keys.materials, queryFn: () => api.get('/api/v1/materials') })
  const coloursLoad = useLoad({ queryKey: keys.colours, queryFn: () => api.get('/api/v1/colours') })
  const gapsLoad = useLoad({ queryKey: keys.worldGaps, queryFn: () => api.get('/api/v1/world/gaps') })

  const gapCount = gapsLoad.status === 'ready' ? gapsLoad.data.gaps.length : null
  const summaryError =
    materialsLoad.status === 'error'
      ? { text: `Materials could not load (${materialsLoad.message}).`, retry: materialsLoad.retry }
      : gapsLoad.status === 'error'
        ? { text: `Gap checks could not load (${gapsLoad.message}).`, retry: gapsLoad.retry }
        : null

  return (
    <>
      <PageHeader
        title="World"
        scope="Physical facts, materials, colours, parts and states shared by every app"
        finding={
          conceptsLoad.status === 'ready' && conceptsLoad.data.concepts.length > 0 && gapCount !== null
            ? {
                text:
                  gapCount === 0
                    ? 'Every concept has size and mass.'
                    : `${format.count(gapCount, 'concept')} still ${gapCount === 1 ? 'needs' : 'need'} size or mass.`,
              }
            : undefined
        }
      />
      {summaryError !== null && (
        <div role="alert" className="flex flex-wrap items-center gap-3 type-body-sm text-danger">
          <span>{summaryError.text}</span>
          <button type="button" onClick={summaryError.retry} className="underline underline-offset-4">
            Try again
          </button>
        </div>
      )}
      <DataView
        state={conceptsLoad}
        isEmpty={book => book.concepts.length === 0}
        skeleton={<Skeleton className="h-64 w-full" />}
        empty={
          <EmptyState title="No concepts yet">
            Import a checkout with <code className="font-mono">taxonomy import FOLDER</code> to populate concepts.
          </EmptyState>
        }
      >
        {book => (
          <WorldBrowser
            book={book}
            materialsCount={materialsLoad.status === 'ready' ? materialsLoad.data.length : null}
            coloursState={coloursLoad}
            gapCount={gapCount}
          />
        )}
      </DataView>
    </>
  )
}

function WorldBrowser({
  book,
  materialsCount,
  coloursState,
  gapCount,
}: {
  book: ConceptBook
  materialsCount: number | null
  coloursState: ReturnType<typeof useLoad<ColourEntry[]>>
  gapCount: number | null
}) {
  const [query, setQuery] = useState('')
  const [mode, setMode] = useState<WorldFilter>('all')
  const [selectedId, setSelectedId] = useState<number>(book.concepts[0].id)

  const withFacts = book.concepts.filter(c => c.world !== null).length
  const filtered = filterConcepts(book.concepts, query, mode)
  const selected = filtered.find(c => c.id === selectedId) ?? filtered[0]

  return (
    <div className="grid gap-8">
      <MetricStrip label="World model summary">
        <Metric label="Concepts" value={format.integer(book.concepts.length)} />
        <Metric label="With facts" value={format.integer(withFacts)} />
        <Metric label="Missing size/mass" value={gapCount === null ? '—' : format.integer(gapCount)} />
        <Metric label="Materials" value={materialsCount === null ? '—' : format.integer(materialsCount)} />
      </MetricStrip>

      <section aria-label="Canonical colours" className="grid gap-3">
        <h2 className="type-heading">Canonical colours</h2>
        <DataView
          state={coloursState}
          isEmpty={rows => rows.length === 0}
          skeleton={<Skeleton className="h-8 w-full" />}
          empty={<p className="type-body-sm text-muted-foreground">No colours returned.</p>}
        >
          {colours => (
            <ul className="flex flex-wrap gap-2">
              {colours.map(colour => (
                <li key={colour.name} className="flex items-center gap-2 rounded-full border border-border px-3 py-1 type-caption">
                  <span
                    aria-hidden
                    className="inline-block h-3 w-3 rounded-full border border-border"
                    style={{ backgroundColor: colour.hex }}
                  />
                  <span>{colour.name}</span>
                  <span className="font-mono text-muted-foreground">{colour.hex}</span>
                </li>
              ))}
            </ul>
          )}
        </DataView>
      </section>

      <div className="grid gap-4 sm:grid-cols-[1fr_14rem]">
        <Field label="Filter concepts">
          <Input
            value={query}
            onChange={e => setQuery(e.target.value)}
            placeholder="name or WordNet kind_of"
            aria-label="Filter concepts"
          />
        </Field>
        <Field label="Facts">
          <NativeSelect aria-label="Facts" value={mode} onChange={e => setMode(e.target.value as WorldFilter)}>
            <option value="all">All concepts</option>
            <option value="with-facts">With world facts</option>
            <option value="missing-facts">Missing world facts</option>
          </NativeSelect>
        </Field>
      </div>

      {filtered.length === 0 ? (
        <EmptyState title="No matching concepts">Clear the filter to see every concept.</EmptyState>
      ) : (
        <div className="grid gap-6 md:grid-cols-[18rem_1fr]">
          <ul aria-label="Concepts" className="grid content-start divide-y divide-border rounded-md border border-border">
            {filtered.map(c => {
              const active = c.id === selected.id
              return (
                <li key={c.id}>
                  <button
                    type="button"
                    aria-pressed={active}
                    onClick={() => setSelectedId(c.id)}
                    className={`flex w-full items-baseline justify-between gap-2 px-3 py-2.5 text-left type-body-sm ${
                      active ? 'bg-surface-muted font-medium' : 'hover:bg-surface-muted/60'
                    }`}
                  >
                    <span>{c.name}</span>
                    <span className="type-caption text-muted-foreground">{c.world ? 'facts' : 'gap'}</span>
                  </button>
                </li>
              )
            })}
          </ul>
          <ConceptInspector key={selected.id} concept={selected} />
        </div>
      )}
    </div>
  )
}

function ConceptInspector({ concept }: { concept: ConceptOut }) {
  const queryClient = useQueryClient()
  const w = concept.world
  const [measure, setMeasure] = useState<string>(w?.measure ?? '')
  const [sizeText, setSizeText] = useState<string>(w?.size_m !== null && w?.size_m !== undefined ? String(w.size_m) : '')
  const [massText, setMassText] = useState<string>(w?.mass_kg !== null && w?.mass_kg !== undefined ? String(w.mass_kg) : '')
  const [statesText, setStatesText] = useState<string>((w?.states ?? []).join(', '))

  const save = useAsyncAction(async () => {
    const parsedSize = sizeText.trim() === '' ? null : Number(sizeText)
    const parsedMass = massText.trim() === '' ? null : Number(massText)
    const parsedStates = statesText
      .split(',')
      .map(s => s.trim())
      .filter(Boolean)
    await api.put('/api/v1/concepts/{id}/world', {
      path: { id: concept.id },
      json: {
        measure: measure === '' ? null : measure,
        size_m: parsedSize,
        mass_kg: parsedMass,
        shape_hint: w?.shape_hint ?? null,
        restitution: w?.restitution ?? null,
        friction: w?.friction ?? null,
        material_family: w?.material_family ?? null,
        density_kg_m3: w?.density_kg_m3 ?? null,
        typical_materials: w?.typical_materials ?? [],
        usual_colours: w?.usual_colours ?? [],
        affordances: w?.affordances ?? [],
        wear_slot: w?.wear_slot ?? null,
        actions: w?.actions ?? [],
        states: parsedStates,
        sound_actions: w?.sound_actions ?? {},
        basis: w?.basis ?? 'typical',
        source: w?.source ?? 'web editor',
      },
    })
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: keys.concepts }),
      queryClient.invalidateQueries({ queryKey: keys.worldGaps }),
    ])
  })

  const onSubmit = (e: FormEvent) => {
    e.preventDefault()
    void save.run()
  }

  return (
    <section aria-label={concept.name} className="grid content-start gap-6 rounded-md border border-border p-5">
      <div className="grid gap-1">
        <h2 className="type-heading">{concept.name}</h2>
        <p className="type-caption text-muted-foreground">
          Concept #{concept.id}
          {concept.kind_of.length > 0 ? ` · kind of ${concept.kind_of.join(', ')}` : ''}
        </p>
      </div>

      {w === null ? (
        <p className="type-body-sm text-muted-foreground">No world facts recorded yet.</p>
      ) : (
        <dl className="grid grid-cols-2 gap-4 type-body-sm">
          <div>
            <dt className="type-label">Size</dt>
            <dd>{formatWorldSize(w)}</dd>
          </div>
          <div>
            <dt className="type-label">Mass</dt>
            <dd>{formatWorldMass(w)}</dd>
          </div>
          {w.typical_materials.length > 0 && (
            <div>
              <dt className="type-label">Materials</dt>
              <dd>{w.typical_materials.join(', ')}</dd>
            </div>
          )}
          {w.usual_colours.length > 0 && (
            <div>
              <dt className="type-label">Usual colours</dt>
              <dd>{w.usual_colours.join(', ')}</dd>
            </div>
          )}
          {w.affordances.length > 0 && (
            <div>
              <dt className="type-label">Affordances</dt>
              <dd>{w.affordances.join(', ')}</dd>
            </div>
          )}
          {w.states.length > 0 && (
            <div>
              <dt className="type-label">States</dt>
              <dd>{w.states.join(', ')}</dd>
            </div>
          )}
          {w.parts.length > 0 && (
            <div className="col-span-2">
              <dt className="type-label">Parts</dt>
              <dd>{w.parts.map(p => `${p.name}${p.joint ? ` (${p.joint})` : ''}`).join(', ')}</dd>
            </div>
          )}
        </dl>
      )}

      <form onSubmit={onSubmit} noValidate className="grid gap-4 border-t border-border pt-4">
        <h3 className="type-label">Update world facts</h3>
        <div className="grid gap-4 sm:grid-cols-3">
          <Field label="Measure">
            <NativeSelect aria-label="Measure" value={measure} onChange={e => setMeasure(e.target.value)}>
              <option value="">Unset</option>
              <option value="h">Height (h)</option>
              <option value="l">Length (l)</option>
              <option value="d">Diameter (d)</option>
            </NativeSelect>
          </Field>
          <Field label="Size (m)">
            <Input aria-label="Size (m)" value={sizeText} onChange={e => setSizeText(e.target.value)} placeholder="0.75" />
          </Field>
          <Field label="Mass (kg)">
            <Input aria-label="Mass (kg)" value={massText} onChange={e => setMassText(e.target.value)} placeholder="18" />
          </Field>
        </div>
        <Field label="States" hint="Comma-separated, e.g. open, closed, locked.">
          <Input aria-label="States" value={statesText} onChange={e => setStatesText(e.target.value)} placeholder="open, closed" />
        </Field>
        <div className="flex flex-wrap items-center gap-3">
          <AsyncButton
            type="submit"
            variant="default"
            phase={save.phase}
            error={save.error}
            labels={{ idle: 'Save world facts', pending: 'Saving…', done: 'Saved' }}
          />
          {save.phase === 'error' && <p className="type-body-sm text-danger">{save.error} World facts were not changed.</p>}
        </div>
      </form>
    </section>
  )
}
