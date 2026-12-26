import type { Meta, StoryObj } from '@storybook/react-vite'
import { worldEmpty, worldError, worldLoading, worldNoGaps } from '../src/mocks/handlers'
import { AppAt } from './app-at'

const meta = {
  title: 'Screens/World',
  render: () => <AppAt route="/world" />,
  tags: ['visual-wide'],
} satisfies Meta
export default meta
type Story = StoryObj<typeof meta>

export const Ready: Story = {}
export const Complete: Story = { beforeEach: ({ msw }) => msw.use(worldNoGaps) }
export const Loading: Story = { beforeEach: ({ msw }) => msw.use(worldLoading) }
export const Empty: Story = { beforeEach: ({ msw }) => msw.use(worldEmpty) }
export const ServerError: Story = { beforeEach: ({ msw }) => msw.use(worldError) }
