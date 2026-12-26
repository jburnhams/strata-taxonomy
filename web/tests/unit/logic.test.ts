import { readFileSync } from 'node:fs'
import { colorSchemeScript, format } from 'strata-react'
import { describe, expect, it } from 'vite-plus/test'
import { entryPath, placeOf } from '../../src/api'
import { domains, entries, manyHits, systemNearlyFull, systemStatus } from '../../src/mocks/fixtures'
import { hitPage } from '../../src/mocks/handlers'
import { describeDomains, describeExport } from '../../src/screens/DomainsScreen'
import { byKind, restOf } from '../../src/screens/EntryScreen'
import { describeDisk, homeDisk, ofSize } from '../../src/screens/SystemScreen'
import { filterConcepts, formatWorldMass, formatWorldSize } from '../../src/screens/WorldScreen'
import { conceptBook } from '../../src/mocks/fixtures'

describe('an entry in a list', () => {
  it('has an address and a place', () => {
    const e = { domain: 'agents', file: 'glossary', key: 'a/b', kind: 'term', status: 'approved' } as const
    expect(entryPath(e)).toBe('/entries/agents/glossary/a%2Fb')
    expect(placeOf(e)).toBe('term in agents, approved')
    expect(placeOf({ ...e, status: null })).toBe('term in agents')
  })
})

describe('the Domains finding', () => {
  it('counts terms and what waits for approval', () => {
    expect(describeDomains(domains)).toBe(`${format.count(546, 'term')} in ${format.count(3, 'domain')}. 214 still to approve.`)
    expect(describeDomains([domains[2]])).toBe(`${format.count(54, 'term')} in ${format.count(1, 'domain')}. None is waiting for approval.`)
  })

  it('says how much of a domain is exported', () => {
    expect(domains.map(describeExport)).toEqual(['Exported', '2 of 3 files', 'Kept here only'])
  })
})

describe('an entry page', () => {
  it('lists only the fields that are not said elsewhere on it', () => {
    expect(restOf(entries[0]).map(f => f.name)).toEqual(['Scope', 'Near miss'])
    const matched = {
      ...entries[0],
      fields: [{ name: 'Matches', value: 'Like `voice:x`.' }],
      links: [{ ...entries[0].links[0], kind: 'Matches' }],
    }
    expect(restOf(matched).map(f => f.name)).toEqual(['Matches'])
  })

  it('groups links by kind, in order', () => {
    const [one, two] = entries[0].links
    expect(byKind([one, { ...two, kind: 'Facet' }, two])).toEqual([
      ['Related', [one, two]],
      ['Facet', [{ ...two, kind: 'Facet' }]],
    ])
  })
})

describe('the System finding', () => {
  it("reads the home folder's disk and names the threshold crossed", () => {
    expect(homeDisk(systemStatus)).toEqual({ size: 512e9, used: 512e9 - 210.4e9, free: 210.4e9 })
    expect(
      homeDisk({
        ...systemStatus,
        folders: [{ name: 'home', path: '/x', exists: false, free_bytes: null, total_bytes: null }],
      }),
    ).toBeUndefined()
    expect(ofSize(301.6e9, 512e9)).toBe(`${format.bytes(301.6e9, 'GB')} of ${format.bytes(512e9, 'GB')}`)
    expect(describeDisk(systemStatus)).toBe(`Everything is running. The data disk is 59% full, with ${format.bytes(210.4e9)} free.`)
    expect(describeDisk(systemNearlyFull)).toMatch(/^The data disk is 96% full, .* Free space before the next import\.$/)
    const filling = {
      ...systemStatus,
      folders: [{ name: 'home', path: '/x', exists: true, total_bytes: 100, free_bytes: 15 }],
    }
    expect(describeDisk(systemStatus, false)).toBe(
      `The server is not answering. When last read, the data disk was 59% full, with ${format.bytes(210.4e9)} free.`,
    )
    expect(describeDisk(filling)).toBe(`The data disk is 85% full, with ${format.bytes(15)} free. Nothing needs doing yet.`)
    const unread = { ...systemStatus, folders: [] }
    expect(describeDisk(unread)).toBe('Everything is running. The data disk could not be read.')
    expect(describeDisk(unread, false)).toBe('The server is not answering.')
  })
})

describe('the mock server', () => {
  it("pages entries after a cursor with the server's own next, as vocabulary.search does", () => {
    const five = manyHits.slice(0, 5)
    const page = (q: string) => hitPage(`http://x/api/entries?${q}`, five)
    expect(page('limit=2')).toEqual({ items: five.slice(0, 2), next: '2', total: null })
    expect(page('after=4&limit=2')).toEqual({ items: five.slice(4), next: null, total: null })
    expect(page('domain=agents').items).toEqual([])
    expect(page('q=word%203').items).toHaveLength(1)
  })
})

describe('index.html', () => {
  it('inlines the colour-scheme script ThemeProvider expects, so a dark page does not flash light', () => {
    const html = readFileSync(new URL('../../index.html', import.meta.url), 'utf8')
    expect(html).toContain(`<script>${colorSchemeScript()}</script>`)
  })
})

describe('the World screen helpers', () => {
  const doorWorld = conceptBook.concepts[0].world!

  it('formats sizes and masses cleanly', () => {
    expect(formatWorldSize(doorWorld)).toBe('2.05 m tall')
    expect(formatWorldSize({ ...doorWorld, measure: 'd', size_m: 0.22 })).toBe('22 cm across')
    expect(formatWorldSize({ ...doorWorld, measure: 'l', size_m: 0.5 })).toBe('50 cm long')
    expect(formatWorldSize({ ...doorWorld, measure: 'l', size_m: 0.004 })).toBe('4 mm long')
    expect(formatWorldSize({ ...doorWorld, size_m: null })).toBe('Unknown')

    expect(formatWorldMass(doorWorld)).toBe('Immovable')
    expect(formatWorldMass({ ...doorWorld, mass_kg: null })).toBe('Unknown')
    expect(formatWorldMass({ ...doorWorld, mass_kg: 0.0004 })).toBe('0.4 g')
    expect(formatWorldMass({ ...doorWorld, mass_kg: 0.25 })).toBe('250 g')
    expect(formatWorldMass({ ...doorWorld, mass_kg: 4.5 })).toBe('4.5 kg')
  })

  it('filters concepts by query, kind_of, and world-facts presence', () => {
    expect(filterConcepts(conceptBook.concepts, '', 'all')).toHaveLength(2)
    expect(filterConcepts(conceptBook.concepts, '', 'with-facts').map(c => c.name)).toEqual(['door'])
    expect(filterConcepts(conceptBook.concepts, '', 'missing-facts').map(c => c.name)).toEqual(['handle'])
    expect(filterConcepts(conceptBook.concepts, 'barrier', 'all').map(c => c.name)).toEqual(['door'])
    expect(filterConcepts(conceptBook.concepts, 'han', 'all').map(c => c.name)).toEqual(['handle'])
  })
})
