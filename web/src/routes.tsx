// The app's route tree, in its own module so the app (main.tsx), the jsdom tests (renderRoutes from
// strata-react/testing) and the stories build their routers from the same objects: a test that
// hand-copied the tree would keep passing after the app's routes changed.
//
// Routes are real paths (/search?q=steer, /settings?tab=appearance), not #hashes: the server answers every
// page path with the app (src/taxonomy/server/app.py), so a reload or a shared link opens that screen,
// and anything a person would link to (a search, a tab) lives in the URL's search.
import { RouteError } from 'strata-react'
import type { RouteObject } from 'react-router'
import { DomainsScreen } from './screens/DomainsScreen'
import { EntryScreen } from './screens/EntryScreen'
import { Layout } from './screens/Layout'
import { NotFoundScreen } from './screens/NotFoundScreen'
import { SearchScreen } from './screens/SearchScreen'
import { SettingsScreen } from './screens/SettingsScreen'
import { SystemScreen } from './screens/SystemScreen'
import { WorldScreen } from './screens/WorldScreen'

export const routes: RouteObject[] = [
  {
    element: <Layout />,
    // a throw outside the shell's own boundaries shows Strata's page, not the router's
    errorElement: <RouteError />,
    children: [
      { index: true, element: <DomainsScreen /> },
      { path: 'search', element: <SearchScreen /> },
      { path: 'entries/:domain/:file/:key', element: <EntryScreen /> },
      { path: 'world', element: <WorldScreen /> },
      { path: 'system', element: <SystemScreen /> },
      { path: 'settings', element: <SettingsScreen /> },
      { path: '*', element: <NotFoundScreen /> },
    ],
  },
]
