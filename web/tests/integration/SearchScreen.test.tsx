import { describe, expect, it } from 'vite-plus/test'
import { entriesError, entriesMany } from '../../src/mocks/handlers'
import { openApp, screen, waitFor, within } from '../utils/render'
import { server } from '../utils/server'

const shown = () => within(screen.getByRole('list', { name: 'Entries' })).getAllByRole('listitem')

describe('Search', () => {
  it('finds the word to use from another name for it, and opens it', async () => {
    const { user, router } = openApp('/search')
    await user.type(await screen.findByRole('searchbox', { name: 'Search' }), 'nudge')
    expect(await screen.findByText('Use this for “nudge”.')).toBeInTheDocument()
    await waitFor(() => expect(router.state.location.search).toBe('?q=nudge'))
    await user.click(await screen.findByRole('link', { name: 'steer' }))
    expect(router.state.location.pathname).toBe('/entries/agents/glossary/steer')
  })

  it('does not offer a picture as the word for one of its keywords', async () => {
    openApp('/search?q=farm')
    expect(await screen.findByText('Goes with “farm”.')).toBeInTheDocument()
  })

  it('opens narrowed from a link', async () => {
    openApp('/search?kind=word&status=candidate')
    expect(await screen.findByRole('link', { name: 'milk' })).toHaveAttribute('href', '/entries/learning/picture-words/milk')
    expect(shown()).toHaveLength(1)
  })

  it('reads a long list a page at a time', async () => {
    server.use(entriesMany)
    const { user } = openApp('/search')
    await user.click(await screen.findByRole('button', { name: 'Show more entries' }))
    expect(await screen.findByRole('link', { name: 'word 100' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'word 101' })).toBeNull()
  })

  it('says when nothing matches', async () => {
    openApp('/search?q=zebra')
    expect(await screen.findByText('Nothing matches')).toBeInTheDocument()
  })

  it('says the server could not answer', async () => {
    server.use(entriesError)
    openApp('/search')
    expect(await screen.findByRole('alert')).toHaveTextContent('The server could not answer (503)')
  })
})
