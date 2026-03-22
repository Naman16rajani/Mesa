import { BrowserRouter, Route, Routes } from 'react-router-dom'
import History from './pages/History'
import Home from './pages/Home'
import PastRunView from './pages/PastRunView'

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<Home />} />
        <Route path="/history" element={<History />} />
        <Route path="/run/:runId" element={<PastRunView />} />
      </Routes>
    </BrowserRouter>
  )
}
