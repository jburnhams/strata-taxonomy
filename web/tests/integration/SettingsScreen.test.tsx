import { describe, expect, it } from 'vite-plus/test'
import { saveSettingsFails, settingsError } from '../../src/mocks/handlers'
import { openApp, screen, waitFor } from '../utils/render'
import { mock, server } from '../utils/server'

describe('Settings', () => {
  it('starts the form from what the server holds and saves a change', async () => {
    const { user } = openApp('/settings')
    const checkout = await screen.findByRole('textbox', { name: 'Taxonomies checkout' })
    expect(checkout).toHaveValue('/home/ada/taxonomies')
    await user.clear(checkout)
    await user.type(checkout, '/home/ada/code/taxonomies')
    await user.click(screen.getByRole('button', { name: 'Save settings' }))
    expect(await screen.findByText('Saved', { selector: '[role=status]' })).toBeInTheDocument()
    expect(mock.settings).toEqual({ checkout: '/home/ada/code/taxonomies', close_distance: '0.35' })
  })

  it('says why the server refused a change', async () => {
    const { user } = openApp('/settings')
    const checkout = await screen.findByRole('textbox', { name: 'Taxonomies checkout' })
    await user.clear(checkout)
    await user.type(checkout, 'code')
    await user.click(screen.getByRole('button', { name: 'Save settings' }))
    expect(await screen.findByText(/checkout: must be an absolute path\.? The settings were not changed\./)).toBeInTheDocument()
    expect(mock.settings.checkout).toBe('/home/ada/taxonomies')
  })

  it('says what happened when saving fails', async () => {
    server.use(saveSettingsFails)
    const { user } = openApp('/settings')
    await user.click(await screen.findByRole('button', { name: 'Save settings' }))
    expect(await screen.findByText('The server could not answer (503). The settings were not changed.')).toBeInTheDocument()
  })

  it('keeps the tab in the URL, and the colour scheme choice changes the page', async () => {
    const { user, router } = openApp('/settings')
    await user.click(screen.getByRole('tab', { name: 'Appearance' }))
    expect(router.state.location.search).toBe('?tab=appearance')
    await user.click(screen.getByRole('radio', { name: 'Dark' }))
    await waitFor(() => expect(document.documentElement).toHaveClass('dark'))
  })

  it('opens on a tab from a link', () => {
    openApp('/settings?tab=appearance')
    expect(screen.getByRole('tab', { name: 'Appearance' })).toHaveAttribute('aria-selected', 'true')
    expect(screen.getByRole('radiogroup', { name: 'Colour scheme' })).toBeInTheDocument()
  })

  it('says the server could not answer', async () => {
    server.use(settingsError)
    openApp('/settings')
    expect(await screen.findByRole('alert')).toHaveTextContent('The server could not answer (503)')
  })
})
