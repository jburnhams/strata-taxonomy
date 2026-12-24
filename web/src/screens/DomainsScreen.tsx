// The one question: "Which vocabularies are there, and how settled is each?" The finding says how many
// terms there are and how many still wait for approval; the table gives each domain's share, what else it
// holds and whether its files are part of the export. A domain's name opens the search narrowed to it.
import { Link } from 'react-router'
import { type Column, DataTable, DataView, EmptyState, format, PageHeader, TableSkeleton, useLoad } from 'strata-react'
import { api, type DomainSummary, keys } from '../api'

/** The page's finding: how many terms, and how many are still candidates. */
export function describeDomains(domains: DomainSummary[]): string {
  const terms = domains.reduce((n, d) => n + d.terms, 0)
  const waiting = domains.reduce((n, d) => n + d.candidates, 0)
  const held = `${format.count(terms, 'term')} in ${format.count(domains.length, 'domain')}.`
  return waiting === 0 ? `${held} None is waiting for approval.` : `${held} ${format.integer(waiting)} still to approve.`
}

/** Whether a domain is written by an export: all of its files, none, or which share. */
export function describeExport(d: DomainSummary): string {
  const on = d.files.filter(f => f.exported).length
  if (on === d.files.length) return 'Exported'
  return on === 0 ? 'Kept here only' : `${on} of ${d.files.length} files`
}

const columns: Column<DomainSummary>[] = [
  {
    key: 'name',
    header: 'Domain',
    value: d => d.name,
    cell: d => (
      <Link to={`/search?domain=${encodeURIComponent(d.name)}`} className="underline underline-offset-4">
        {d.name}
      </Link>
    ),
  },
  { key: 'terms', header: 'Terms', numeric: true, value: d => d.terms },
  { key: 'candidates', header: 'To approve', numeric: true, value: d => d.candidates },
  { key: 'facets', header: 'Facets', numeric: true, value: d => d.facets, hideBelow: 'sm' },
  { key: 'words', header: 'Words', numeric: true, value: d => d.words, hideBelow: 'sm' },
  { key: 'pictures', header: 'Pictures', numeric: true, value: d => d.pictures, hideBelow: 'sm' },
  { key: 'export', header: 'In the repository', value: describeExport, hideBelow: 'md' },
]

export function DomainsScreen() {
  const load = useLoad({ queryKey: keys.domains, queryFn: () => api.get('/api/domains') })
  return (
    <>
      <PageHeader
        title="Domains"
        scope="Every vocabulary in the database"
        finding={load.status === 'ready' && load.data.length > 0 ? { text: describeDomains(load.data) } : undefined}
      />
      <DataView
        state={load}
        isEmpty={domains => domains.length === 0}
        skeleton={<TableSkeleton columns={columns.length} rows={8} />}
        empty={
          <EmptyState title="Nothing is imported yet">
            Read a checkout of the taxonomies repository with <code className="font-mono">taxonomy import FOLDER</code>.
          </EmptyState>
        }
      >
        {domains => <DataTable caption="Domains" columns={columns} rows={domains} rowKey={d => `domain-${d.name}`} />}
      </DataView>
    </>
  )
}
