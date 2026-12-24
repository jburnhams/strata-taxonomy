import type { Meta, StoryObj } from '@storybook/react-vite'
import { entryError, entryLoading } from '../src/mocks/handlers'
import { AppAt } from './app-at'

const meta = {
  title: 'Screens/Entry',
  render: () => <AppAt route="/entries/agents/glossary/steer" />,
  tags: ['visual-wide'],
} satisfies Meta
export default meta
type Story = StoryObj<typeof meta>

export const Term: Story = {}
export const Facet: Story = { render: () => <AppAt route="/entries/agents/facets/area" /> }
/** The same word in another place: listed, not merged, because it may be another idea. */
export const PictureWithTheSameWordElsewhere: Story = { render: () => <AppAt route="/entries/pictures/concepts/205" /> }
export const Loading: Story = { beforeEach: ({ msw }) => msw.use(entryLoading) }
export const NotThere: Story = { render: () => <AppAt route="/entries/agents/glossary/gone" /> }
export const ServerError: Story = { beforeEach: ({ msw }) => msw.use(entryError) }
