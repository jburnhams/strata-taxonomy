// The one question: "Which word do I use for this?" The search and its narrowing are held in the URL
// (?q=nudge&domain=agents), so a link opens the same answer. The server puts the best answer first; an entry
// found by another name says which, because that is the answer: the word to use instead
// of the one typed. A picture found by a keyword only goes with it (a cow is not the word for milk), so it says that.
import { Link, useSearchParams } from 'react-router'
import { apiPage, chosenFilters, EmptyState, FilterBar, InfiniteList, PageHeader, Skeleton, useInfiniteLoad, useLoad } from 'strata-react'
import { api, entryPath, type Hit, type Kind, keys, kinds, placeOf, statuses } from '../api'

/** Entries per page: a few screens' worth, small enough that the first page is quick. */
export const PAGE_SIZE = 50

function HitRow({ hit }: { hit: Hit }) {
  return (
    <div className="grid gap-1 py-3">
      <div className="flex flex-wrap items-baseline gap-x-3">
        <Link to={entryPath(hit)} className="type-label underline underline-offset-4">
          {hit.label}
        </Link>
        <span className="type-caption text-muted-foreground">{placeOf(hit)}</span>
      </div>
      {hit.found_by !== null && (
        <p className="type-body-sm">
          {hit.found_by.kind === 'keyword' ? `Goes with “${hit.found_by.text}”.` : `Use this for “${hit.found_by.text}”.`}
        </p>
      )}
      {hit.description !== null && <p className="type-body-sm text-muted-foreground">{hit.description}</p>}
    </div>
  )
}

/** Mirrors a row: the word, then its line of description. */
function RowsSkeleton({ rows = 3 }: { rows?: number }) {
  return (
    <div className="grid" aria-hidden>
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="grid gap-2 py-3">
          <Skeleton className="h-4 w-48" />
          <Skeleton className="h-3.5 w-full" />
        </div>
      ))}
    </div>
  )
}

export function SearchScreen() {
  const domains = useLoad({ queryKey: keys.domains, queryFn: () => api.get('/api/domains') })
  const names = domains.status === 'ready' ? domains.data.map(d => ({ value: d.name, label: d.name })) : []
  const fields = [
    { param: 'domain', label: 'Domain', any: 'Any domain', options: names },
    { param: 'kind', label: 'Kind', any: 'Any kind', options: kinds },
    { param: 'status', label: 'Status', any: 'Any status', options: statuses },
  ]
  const search = { param: 'q', label: 'Search', placeholder: 'a word, or part of its meaning' }
  const [params] = useSearchParams() // read only: the FilterBar writes these
  const chosen = chosenFilters(params, fields, [], search)

  const list = useInfiniteLoad({
    queryKey: [...keys.entries, chosen],
    queryFn: ({ cursor, signal }) =>
      api.get('/api/entries', {
        query: {
          q: chosen.q ?? '',
          domain: chosen.domain ?? null,
          kind: (chosen.kind as Kind | undefined) ?? null,
          status: chosen.status ?? null,
          after: cursor === undefined ? null : Number(cursor),
          limit: PAGE_SIZE,
        },
        signal,
      }),
    itemKey: (h: Hit) => String(h.id),
    ...apiPage<Hit>(),
  })

  return (
    <>
      <PageHeader title="Search" scope="Terms, facets, words and pictures in every domain" />
      <FilterBar label="Narrow the entries" fields={fields} search={search} />
      <InfiniteList
        state={list}
        label="Entries"
        scroll="page"
        listClassName="grid divide-y divide-border"
        moreLabel="Show more entries"
        skeleton={<RowsSkeleton rows={8} />}
        moreSkeleton={<RowsSkeleton />}
        empty={
          <EmptyState title="Nothing matches">No label, other name or definition has those words. Try fewer, or any domain.</EmptyState>
        }
        end="That is every entry that matches."
      >
        {hit => <HitRow hit={hit} />}
      </InfiniteList>
    </>
  )
}
