import { Route, Routes } from 'react-router-dom'

import { useSSE } from './api/useSSE'
import { Layout } from './components/Layout'
import { Checks } from './pages/Checks'
import { History } from './pages/History'
import { Overview } from './pages/Overview'
import { Problems } from './pages/Problems'

export function App() {
  // Mounted once at the root, so every page shares one EventSource connection.
  useSSE()

  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Overview />} />
        <Route path="findings/:id?" element={<Problems />} />
        <Route path="checks" element={<Checks />} />
        <Route path="history" element={<History />} />
        <Route path="*" element={<p>There is no page at this address.</p>} />
      </Route>
    </Routes>
  )
}
