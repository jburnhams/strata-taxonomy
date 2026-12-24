import { describe, expect, it } from 'vite-plus/test'
import { openApp, screen, within } from '../utils/render'

const section = (name: string) => within(screen.getByRole('region', { name }))

describe('An entry', () => {
  it('gives the definition, the other names, the rest of its fields and its links both ways', async () => {
    openApp('/entries/agents/glossary/steer')
    expect(await screen.findByRole('heading', { level: 1, name: 'steer' })).toBeInTheDocument()
    expect(screen.getByText(/^A steer is a message/)).toBeInTheDocument()
    expect(section('Also found by').getByText('nudge')).toBeInTheDocument()
    expect(section('More about it').getByText('Near miss')).toBeInTheDocument()
    expect(section('Points to').getByRole('link', { name: 'eval' })).toHaveAttribute('href', '/entries/agents/glossary/eval')
    expect(section('Points to').getByText('loop-detection, not in the database')).toBeInTheDocument()
    expect(section('Pointed to by').getByRole('link', { name: 'delivery direction (voice)' })).toBeInTheDocument()
  })

  it('lists the same word elsewhere without claiming it is the same thing', async () => {
    const { user, router } = openApp('/entries/pictures/concepts/205')
    expect(await screen.findByText('subject group')).toBeInTheDocument()
    await user.click(section('The same word elsewhere').getByRole('link', { name: 'word in learning, candidate' }))
    expect(router.state.location.pathname).toBe('/entries/learning/picture-words/pig')
  })

  it('shows an entry with nothing but its label and place', async () => {
    openApp('/entries/agents/glossary/eval')
    expect(await screen.findByText('term in agents, approved')).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'More about it' })).toBeNull()
    expect(section('The same word elsewhere').getByRole('link', { name: 'term in learning, approved' })).toBeInTheDocument()
  })

  it('says when there is no such entry', async () => {
    openApp('/entries/agents/glossary/gone')
    expect(await screen.findByRole('alert')).toHaveTextContent('There is no gone in agents/glossary')
  })
})
