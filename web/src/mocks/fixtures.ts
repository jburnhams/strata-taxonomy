// Sample data for the mock server (handlers.ts): the same records answer the unit and integration
// tests, every Storybook story and the visual suite's screenshots, so a screen looks the same in
// each. Dates are fixed, so screenshots do not change from day to day.
import type {
  ColourEntry,
  ConceptBook,
  DomainSummary,
  EntryDetail,
  EntrySummary,
  Hit,
  Material,
  Settings,
  SystemStatus,
  WorldGapsReport,
} from '../api'

export const defaultSettings: Settings = { checkout: '/home/ada/taxonomies', close_distance: '0.35' }

const file = (path: string, entries: number, exported = true) => ({
  path,
  slug: path.replace(/^.*\/|\.\w+$/g, ''),
  entries,
  exported,
  changed: '2026-11-09T08:30:00Z',
})

const domain = (name: string, purpose: string, counts: Partial<DomainSummary>, files: DomainSummary['files']): DomainSummary => ({
  name,
  purpose,
  terms: 0,
  approved: 0,
  candidates: 0,
  facets: 0,
  pictures: 0,
  words: 0,
  ...counts,
  files,
})

/** Three domains, one for each way a domain can stand to the export: all of it, part of it, none. */
export const domains: DomainSummary[] = [
  domain('agents', 'to name the concepts of agent design once', { terms: 123, approved: 105, candidates: 18, facets: 8 }, [
    file('domains/agents/facets.md', 8),
    file('domains/agents/glossary.md', 123),
  ]),
  domain(
    'learning',
    'to name the concepts of early learning once',
    { terms: 369, approved: 173, candidates: 196, facets: 18, words: 192 },
    [
      file('domains/learning/facets.md', 18),
      file('domains/learning/glossary.md', 369),
      file('domains/learning/wordlists/picture-words.csv', 192, false),
    ],
  ),
  domain('pictures', 'to name the concepts pictures show once', { terms: 54, approved: 54, facets: 1, pictures: 921 }, [
    file('domains/pictures/concepts.csv', 921, false),
  ]),
]

const steer: EntrySummary = {
  domain: 'agents',
  file: 'glossary',
  key: 'steer',
  kind: 'term',
  label: 'steer',
  status: 'approved',
  description: 'A steer is a message that a harness or second model adds during a run to redirect the agent.',
}
const evalTerm: EntrySummary = {
  domain: 'agents',
  file: 'glossary',
  key: 'eval',
  kind: 'term',
  label: 'eval',
  status: 'approved',
  description: 'An eval is a repeatable test that scores what an agent does on chosen tasks.',
}
const area: EntrySummary = {
  domain: 'agents',
  file: 'facets',
  key: 'area',
  kind: 'facet',
  label: 'Area',
  status: null,
  description: 'Which part of an agent system is it about?',
}
const milk: EntrySummary = {
  domain: 'learning',
  file: 'picture-words',
  key: 'milk',
  kind: 'word',
  label: 'milk',
  status: 'candidate',
  description: 'food',
}
const pig: EntrySummary = {
  domain: 'pictures',
  file: 'concepts',
  key: '205',
  kind: 'picture',
  label: 'pig',
  status: null,
  description: 'animal',
}

const detail = (e: EntrySummary, more: Partial<EntryDetail> = {}): EntryDetail => ({
  ...e,
  names: [],
  fields: [],
  links: [],
  linked_from: [],
  same_word: [],
  pronunciation: null,
  ...more,
})

export const entries: EntryDetail[] = [
  detail(steer, {
    names: [{ kind: 'alias', text: 'nudge' }],
    fields: [
      { name: 'Definition', value: steer.description ?? '' },
      {
        name: 'Scope',
        value: 'Includes nudges, loop warnings and a reminder of a rule the agent is drifting from, whatever channel carries them.',
      },
      { name: 'Aliases', value: 'nudge' },
      { name: 'Near miss', value: 'An `approval` prompt: it asks a person, and does not redirect the model.' },
      { name: 'Related', value: '`system-reminder`, `loop-detection`' },
      { name: 'Status', value: 'approved' },
    ],
    links: [
      { kind: 'Related', domain: 'agents', file: 'glossary', key: 'eval', label: 'eval' },
      { kind: 'Related', domain: 'agents', file: 'glossary', key: 'loop-detection', label: null },
    ],
    linked_from: [{ kind: 'Matches', domain: 'voice', file: 'glossary', key: 'delivery-direction', label: 'delivery direction' }],
  }),
  detail(evalTerm, { same_word: [{ ...evalTerm, domain: 'learning', description: null }] }),
  detail(area, {
    fields: [
      { name: 'Question', value: area.description ?? '' },
      { name: 'Value notes', value: '- `model`: calling a language model.\n- `tool`: what an agent can call.' },
    ],
  }),
  detail(pig, {
    fields: [
      { name: 'id', value: '205' },
      { name: 'name', value: 'pig' },
      { name: 'subject_group', value: 'animal' },
    ],
    same_word: [{ ...milk, key: 'pig', label: 'pig', description: 'animal' }],
  }),
  detail(milk),
]

/** What a search of the small database finds, in the server's order. */
export const hits: Hit[] = [area, evalTerm, milk, pig, steer].map((e, i) => ({
  ...e,
  id: i + 1,
  found_by: e === steer ? { kind: 'alias', text: 'nudge' } : e === pig ? { kind: 'keyword', text: 'farm' } : null,
}))

/** 120 entries, so the search needs three pages of 50. */
export const manyHits: Hit[] = Array.from({ length: 120 }, (_, i) => ({
  ...milk,
  id: i + 1,
  key: `word-${i + 1}`,
  label: `word ${i + 1}`,
  found_by: null,
}))

export const GB = 1e9

const home = (total: number, free: number) => [{ name: 'home', path: '/home/ada/.app', exists: true, total_bytes: total, free_bytes: free }]

export const systemStatus: SystemStatus = {
  version: '0.1.0',
  commit: '1427b94c0ffee5ea1d2b3c4d5e6f708192a3b4c5',
  python: '3.13.1',
  platform: 'Linux-6.8.0-x86_64-with-glibc2.39',
  started_at: '2026-11-09T08:00:00Z',
  folders: home(512 * GB, 210.4 * GB),
  services: [],
  entries: 2383,
  home_bytes: 18_432,
}

/** The same server with its disk past the "nearly full" threshold. */
export const systemNearlyFull: SystemStatus = { ...systemStatus, home_bytes: 2.4 * GB, folders: home(512 * GB, 20 * GB) }

export const colours: ColourEntry[] = [
  { name: 'red', hex: '#d32f2f', aliases: [], basic: true },
  { name: 'yellow', hex: '#fbc02d', aliases: [], basic: true },
  { name: 'blue', hex: '#1565c0', aliases: [], basic: true },
  { name: 'grey', hex: '#9e9e9e', aliases: ['gray'], basic: true },
  { name: 'gold', hex: '#f2bc1a', aliases: [], basic: false },
]

export const materials: Material[] = [
  {
    concept_id: 10,
    name: 'oak',
    family: 'wood',
    density_kg_m3: 700,
    friction: null,
    restitution: null,
    basis: 'estimate',
    source: 'handbook',
  },
  {
    concept_id: 11,
    name: 'steel',
    family: 'metal',
    density_kg_m3: 7850,
    friction: null,
    restitution: null,
    basis: 'estimate',
    source: 'handbook',
  },
]

export const conceptBook: ConceptBook = {
  version: 3,
  called: {},
  concepts: [
    {
      id: 1,
      name: 'door',
      heading: 'door',
      plural: 'doors',
      kind: 'illustration',
      category: 'buildings',
      subject_group: 'objects',
      meaning: 'oewn-03226149-n',
      description: 'A swinging barrier.',
      variants: '',
      names: [],
      merged: {},
      pronunciation: '/dɔː/',
      kind_of: ['barrier'],
      world: {
        variant: '',
        measure: 'h',
        size_m: 2.05,
        mass_kg: 0,
        shape_hint: 'box',
        restitution: null,
        friction: null,
        material_family: null,
        density_kg_m3: null,
        typical_materials: ['wood'],
        usual_colours: ['brown'],
        affordances: ['openable', 'immovable'],
        wear_slot: null,
        actions: [],
        states: ['closed', 'locked', 'open', 'unlocked'],
        sound_actions: { use: 'creak' },
        parts: [
          { concept_id: 2, name: 'handle', role: 'grip', count: 1, joint: 'hinge' },
          { concept_id: 3, name: 'frame', role: 'surround', count: 1, joint: null },
        ],
        basis: 'typical',
        source: 'curated basics',
        origins: {},
      },
      world_variants: {},
    },
    {
      id: 2,
      name: 'handle',
      heading: 'handle',
      plural: 'handles',
      kind: 'illustration',
      category: 'buildings',
      subject_group: 'objects',
      meaning: '',
      description: 'A grip attached to a door.',
      variants: '',
      names: [],
      merged: {},
      pronunciation: null,
      kind_of: [],
      world: null,
      world_variants: {},
    },
  ],
}

export const worldGaps: WorldGapsReport = {
  word_list: null,
  required: ['size_m', 'mass_kg'],
  checked: 2,
  complete: 1,
  with_world: 1,
  gaps: [{ concept_id: 2, name: 'handle', missing: ['size_m', 'mass_kg'] }],
}

export const worldGapsComplete: WorldGapsReport = {
  word_list: null,
  required: ['size_m', 'mass_kg'],
  checked: 2,
  complete: 2,
  with_world: 2,
  gaps: [],
}
