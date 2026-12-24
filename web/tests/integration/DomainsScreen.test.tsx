import { describe, expect, it } from 'vite-plus/test'
import { domainsEmpty, domainsError } from '../../src/mocks/handlers'
import { openApp, screen, within } from '../utils/render'
import { server } from '../utils/server'

describe('Domains', () => {
  it('says how settled the vocabularies are and what each domain holds', async () => {
    openApp('/')
    expect(await screen.findByText(/546 terms in 3 domains\. 214 still to approve\./)).toBeInTheDocument()
    const row = screen.getByRole('row', { name: /learning/ })
    expect(row).toHaveTextContent('369')
    expect(row).toHaveTextContent('2 of 3 files')
  })

  it('opens the search narrowed to a domain', async () => {
    const { user, router } = openApp('/')
    await user.click(await screen.findByRole('link', { name: 'agents' }))
    expect(router.state.location.pathname + router.state.location.search).toBe('/search?domain=agents')
    const list = await screen.findByRole('list', { name: 'Entries' })
    expect(await within(list).findByRole('link', { name: 'steer' })).toBeInTheDocument()
    expect(within(list).queryByRole('link', { name: 'milk' })).toBeNull()
  })

  it('says how to fill an empty database', async () => {
    server.use(domainsEmpty)
    openApp('/')
    expect(await screen.findByText('Nothing is imported yet')).toBeInTheDocument()
    expect(screen.getByText('taxonomy import FOLDER')).toBeInTheDocument()
  })

  it('says the server could not answer', async () => {
    server.use(domainsError)
    openApp('/')
    expect(await screen.findByRole('alert')).toHaveTextContent('The server could not answer (503)')
  })
})
