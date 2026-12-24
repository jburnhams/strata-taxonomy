import type { Meta, StoryObj } from '@storybook/react-vite'
import { entriesError, entriesLoading, entriesMany } from '../src/mocks/handlers'
import { AppAt } from './app-at'

const meta = {
  title: 'Screens/Search',
  render: () => <AppAt route="/search" />,
  tags: ['visual-wide'],
} satisfies Meta
export default meta
type Story = StoryObj<typeof meta>

export const Ready: Story = {}
/** An alias leads to the word to use instead. */
export const FoundByAnotherName: Story = { render: () => <AppAt route="/search?q=nudge" /> }
export const NothingFound: Story = { render: () => <AppAt route="/search?q=zebra" /> }
/** 120 entries, 50 to a page. Not screenshotted: when the next page lands depends on timing. */
export const Many: Story = { beforeEach: ({ msw }) => msw.use(entriesMany), tags: ['no-visual'] }
export const Loading: Story = { beforeEach: ({ msw }) => msw.use(entriesLoading) }
export const ServerError: Story = { beforeEach: ({ msw }) => msw.use(entriesError) }
