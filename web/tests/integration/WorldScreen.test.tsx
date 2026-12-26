import { describe, expect, it } from 'vite-plus/test'
import {
  saveWorldFails,
  worldEmpty,
  worldError,
  worldGapsError,
  worldGapsLoading,
  worldMaterialsError,
  worldNoColours,
  worldNoGaps,
} from '../../src/mocks/handlers'
import { openApp, screen } from '../utils/render'
import { server } from '../utils/server'

describe('World', () => {
  it('shows world summary, colours, concept inspector, and saves edits', async () => {
    const { user } = openApp('/world')
    expect(await screen.findByText('1 concept still needs size or mass.')).toBeInTheDocument()
    expect(screen.getByText('Canonical colours')).toBeInTheDocument()
    expect(screen.getByText('handle (hinge), frame')).toBeInTheDocument()
    expect(screen.getByText('closed, locked, open, unlocked')).toBeInTheDocument()

    // Select the missing-facts concept and edit it.
    await user.click(screen.getByRole('button', { name: /handle/ }))
    expect(await screen.findByText('No world facts recorded yet.')).toBeInTheDocument()

    await user.selectOptions(screen.getByLabelText('Measure'), 'l')
    await user.type(screen.getByLabelText('Size (m)'), '0.15')
    await user.type(screen.getByLabelText('Mass (kg)'), '0.4')
    await user.type(screen.getByLabelText('States'), 'whole, broken')
    await user.click(screen.getByRole('button', { name: 'Save world facts' }))
    expect(await screen.findByRole('button', { name: 'Saved' })).toBeInTheDocument()
    expect(await screen.findByText('Every concept has size and mass.')).toBeInTheDocument()
  })

  it('filters concepts and handles empty filter results', async () => {
    const { user } = openApp('/world')
    await screen.findByRole('heading', { name: 'door' })
    await user.selectOptions(screen.getByLabelText('Facts'), 'missing-facts')
    expect(screen.getByText('No world facts recorded yet.')).toBeInTheDocument()

    await user.type(screen.getByLabelText('Filter concepts'), 'zzz')
    expect(screen.getByText('No matching concepts')).toBeInTheDocument()
  })

  it('handles saving empty size', async () => {
    const { user } = openApp('/world')
    await screen.findByRole('heading', { name: 'door' })
    await user.clear(screen.getByLabelText('Size (m)'))
    await user.clear(screen.getByLabelText('Mass (kg)'))
    await user.click(screen.getByRole('button', { name: 'Save world facts' }))
    expect(await screen.findByRole('button', { name: 'Saved' })).toBeInTheDocument()
  })

  it('shows server error when saving world facts fails', async () => {
    server.use(saveWorldFails)
    const { user } = openApp('/world')
    await screen.findByRole('heading', { name: 'door' })
    await user.click(screen.getByRole('button', { name: 'Save world facts' }))
    expect(await screen.findByText(/World facts were not changed\./)).toBeInTheDocument()
  })

  it('handles complete and no-colours states', async () => {
    server.use(worldNoGaps, worldNoColours)
    openApp('/world')
    expect(await screen.findByText('Every concept has size and mass.')).toBeInTheDocument()
    expect(await screen.findByText('No colours returned.')).toBeInTheDocument()
  })

  it('shows dash while gaps are still loading and surfaces auxiliary request errors', async () => {
    server.use(worldGapsLoading)
    openApp('/world')
    expect(await screen.findByRole('heading', { name: 'door' })).toBeInTheDocument()
    expect(screen.getByText('—')).toBeInTheDocument()
  })

  it('shows alert when materials fail to load', async () => {
    server.use(worldMaterialsError)
    openApp('/world')
    expect(await screen.findByText(/Materials could not load/)).toBeInTheDocument()
  })

  it('shows alert when gaps fail to load', async () => {
    server.use(worldGapsError)
    openApp('/world')
    expect(await screen.findByText(/Gap checks could not load/)).toBeInTheDocument()
  })

  it('allows leaving measure unset when saving only mass', async () => {
    const { user } = openApp('/world')
    await screen.findByRole('heading', { name: 'door' })
    await user.selectOptions(screen.getByLabelText('Measure'), '')
    await user.clear(screen.getByLabelText('Size (m)'))
    await user.click(screen.getByRole('button', { name: 'Save world facts' }))
    expect(await screen.findByRole('button', { name: 'Saved' })).toBeInTheDocument()
  })

  it('handles empty state', async () => {
    server.use(worldEmpty)
    openApp('/world')
    expect(await screen.findByText('No concepts yet')).toBeInTheDocument()
  })

  it('handles error state', async () => {
    server.use(worldError)
    openApp('/world')
    expect(await screen.findByRole('alert')).toHaveTextContent('The server could not answer (503)')
  })
})
