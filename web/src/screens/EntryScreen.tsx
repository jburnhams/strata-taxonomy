// The one question: "What does this word mean here, and what is it connected to?" The definition comes
// first, then the other names it answers to, the rest of what its file says, and its links both ways. The
// same word in other places is listed last, because it may be the same idea or only the same spelling.
import { Link, useParams } from 'react-router'
import { DataView, EmptyState, PageHeader, RichText, Skeleton, useLoad } from 'strata-react'
import { api, type EntryDetail, type EntrySummary, entryPath, keys, type LinkTo, placeOf } from '../api'

/** Fields said elsewhere on the page: in the header, the names or the links. */
const shownAbove = new Set(['Definition', 'Question', 'Aliases', 'Hidden', 'Status', 'status', 'aliases', 'plural', 'id', 'name', 'word'])

/** The fields left to list: not the ones above, nor those that are only links. `Matches` stays, because it is a sentence about its links. */
export function restOf(e: EntryDetail) {
  const linked = new Set(e.links.map(x => x.kind).filter(k => k !== 'Matches'))
  return e.fields.filter(f => !shownAbove.has(f.name) && !linked.has(f.name))
}

/** Links in groups by kind, in the order the server gives them. */
export function byKind(links: LinkTo[]): [string, LinkTo[]][] {
  const groups = new Map<string, LinkTo[]>()
  for (const x of links) groups.set(x.kind, [...(groups.get(x.kind) ?? []), x])
  return [...groups]
}

/** "subject_group" as a person reads it. */
const words = (field: string) => field.replaceAll('_', ' ')

export function EntryScreen() {
  const { domain = '', file = '', key = '' } = useParams()
  const load = useLoad({
    queryKey: keys.entry(domain, file, key),
    queryFn: () => api.get('/api/entries/{domain}/{file}/{key}', { path: { domain, file, key } }),
  })
  return (
    <DataView
      state={load}
      isEmpty={() => false}
      skeleton={<Skeleton className="h-64 w-full" />}
      empty={<EmptyState title="No such entry">The database has nothing at this address.</EmptyState>}
    >
      {e => <Entry e={e} />}
    </DataView>
  )
}

function Entry({ e }: { e: EntryDetail }) {
  const rest = restOf(e)
  return (
    <div className="grid gap-8">
      <PageHeader title={e.label} scope={placeOf(e)} />
      {e.description !== null && (
        <div className="type-body max-w-prose">
          <RichText>{e.description}</RichText>
        </div>
      )}
      {e.names.length > 0 && (
        <Section title="Also found by">
          <p className="type-body">{e.names.map(n => n.text).join(', ')}</p>
        </Section>
      )}
      {rest.length > 0 && (
        <Section title="More about it">
          <dl className="grid max-w-prose gap-4">
            {rest.map(f => (
              <div key={f.name} className="grid gap-1">
                <dt className="type-label">{words(f.name)}</dt>
                <dd className="type-body-sm">
                  <RichText>{f.value}</RichText>
                </dd>
              </div>
            ))}
          </dl>
        </Section>
      )}
      {e.links.length > 0 && <Links title="Points to" links={e.links} from={e.domain} />}
      {e.linked_from.length > 0 && <Links title="Pointed to by" links={e.linked_from} from={e.domain} />}
      {e.same_word.length > 0 && <SameWord entries={e.same_word} />}
    </div>
  )
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section aria-label={title} className="grid gap-3">
      <h2 className="type-heading">{title}</h2>
      {children}
    </section>
  )
}

function Links({ title, links, from }: { title: string; links: LinkTo[]; from: string }) {
  return (
    <Section title={title}>
      <dl className="grid gap-3">
        {byKind(links).map(([kind, group]) => (
          <div key={kind} className="grid gap-1">
            <dt className="type-label">{kind}</dt>
            <dd className="flex flex-wrap gap-x-4 gap-y-1">
              {group.map(x => (
                <LinkedEntry key={entryPath(x)} x={x} from={from} />
              ))}
            </dd>
          </div>
        ))}
      </dl>
    </Section>
  )
}

/** A link's target by its word, with its domain when that is another one; one that is not in the database is only named. */
function LinkedEntry({ x, from }: { x: LinkTo; from: string }) {
  const where = x.domain === from ? '' : ` (${x.domain})`
  if (x.label === null) {
    return (
      <span className="type-body-sm text-muted-foreground">
        {x.key}
        {where}, not in the database
      </span>
    )
  }
  return (
    <Link to={entryPath(x)} className="type-body-sm underline underline-offset-4">
      {x.label}
      {where}
    </Link>
  )
}

function SameWord({ entries }: { entries: EntrySummary[] }) {
  return (
    <Section title="The same word elsewhere">
      <ul className="grid gap-3">
        {entries.map(o => (
          <li key={entryPath(o)} className="grid gap-1">
            <Link to={entryPath(o)} className="type-body-sm underline underline-offset-4">
              {placeOf(o)}
            </Link>
            {o.description !== null && <span className="type-body-sm text-muted-foreground">{o.description}</span>}
          </li>
        ))}
      </ul>
    </Section>
  )
}
