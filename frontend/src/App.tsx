import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import Shell from './components/layout/Shell'
import Dashboard from './pages/Dashboard'
import ProductionLines from './pages/production/ProductionLines'
import MachineList from './pages/production/MachineList'
import MachineDetail from './pages/production/MachineDetail'
import InspectionBatches from './pages/quality/InspectionBatches'
import BatchDetail from './pages/quality/BatchDetail'
import Nonconformances from './pages/quality/Nonconformances'
import OEEDashboard from './pages/intelligence/OEEDashboard'
import DowntimeAnalytics from './pages/intelligence/DowntimeAnalytics'
import IncidentList from './pages/incidents/IncidentList'
import IncidentDetail from './pages/incidents/IncidentDetail'
import Simulator from './pages/Simulator'

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<Shell />}>
          <Route index element={<Dashboard />} />
          <Route path="production" element={<ProductionLines />} />
          <Route path="production/lines/:lineId" element={<MachineList />} />
          <Route path="production/machines/:machineId" element={<MachineDetail />} />
          <Route path="quality" element={<Navigate to="/quality/batches" replace />} />
          <Route path="quality/batches" element={<InspectionBatches />} />
          <Route path="quality/batches/:batchId" element={<BatchDetail />} />
          <Route path="quality/nc" element={<Nonconformances />} />
          <Route path="intelligence" element={<Navigate to="/intelligence/oee" replace />} />
          <Route path="intelligence/oee" element={<OEEDashboard />} />
          <Route path="intelligence/downtime" element={<DowntimeAnalytics />} />
          <Route path="incidents" element={<IncidentList />} />
          <Route path="incidents/:incidentId" element={<IncidentDetail />} />
          <Route path="simulator" element={<Simulator />} />
        </Route>
      </Routes>
    </BrowserRouter>
  )
}
