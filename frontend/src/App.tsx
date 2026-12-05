import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import { AuthProvider } from './context/AuthContext'
import ProtectedRoute from './components/auth/ProtectedRoute'
import Login from './pages/Login'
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
import CommandCentre from './pages/CommandCentre'
import AlertRules from './pages/alerts/AlertRules'
import EventTimeline from './pages/EventTimeline'
import ShiftHandover from './pages/ShiftHandover'

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          {/* Public routes */}
          <Route path="/" element={<Navigate to="/login" replace />} />
          <Route path="/login" element={<Login />} />

          {/* Protected shell */}
          <Route element={<ProtectedRoute />}>
            <Route path="/" element={<Shell />}>
              <Route path="dashboard" element={<Dashboard />} />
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
              <Route path="live" element={<CommandCentre />} />
              <Route path="alerts" element={<AlertRules />} />
              <Route path="timeline" element={<EventTimeline />} />
              <Route path="handover" element={<ShiftHandover />} />
              <Route path="simulator" element={<Simulator />} />
            </Route>
          </Route>
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  )
}
