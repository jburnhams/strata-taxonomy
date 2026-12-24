import type { Meta, StoryObj } from '@storybook/react-vite'
import { domainsEmpty, domainsError, domainsLoading } from '../src/mocks/handlers'
import { AppAt } from './app-at'

const meta = {
  title: 'Screens/Domains',
  render: () => <AppAt route="/" />,
  tags: ['visual-wide'],
} satisfies Meta
export default meta
type Story = StoryObj<typeof meta>

export const Ready: Story = {}
export const Loading: Story = { beforeEach: ({ msw }) => msw.use(domainsLoading) }
export const Empty: Story = { beforeEach: ({ msw }) => msw.use(domainsEmpty) }
export const ServerError: Story = { beforeEach: ({ msw }) => msw.use(domainsError) }
