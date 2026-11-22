import { api, qs } from './client'
import type { MachineStatusSnapshot, OEEResult, DashboardResponse, IntelDowntimeRecord } from '../types'

const BASE = '/api/intelligence'

export const intelligenceApi = {
  getMachineStatus: (machineId: string) =>
    api.get<MachineStatusSnapshot>(`${BASE}/analytics/machines/${machineId}/status`),

  getMachineOEE: (machineId: string, params: {
    from_time: string
    to_time: string
    planned_production_time_seconds: number
    break_time_seconds?: number
    ideal_cycle_time_seconds?: number
  }) => api.get<OEEResult>(`${BASE}/analytics/machines/${machineId}/oee${qs(params)}`),

  getLineOEE: (lineId: string, params: {
    from_time: string
    to_time: string
    planned_production_time_seconds: number
    break_time_seconds?: number
    ideal_cycle_time_seconds?: number
  }) => api.get<OEEResult>(`${BASE}/analytics/lines/${lineId}/oee${qs(params)}`),

  getLineDashboard: (lineId: string, params: {
    from_time: string
    to_time: string
    planned_production_time_seconds: number
    break_time_seconds?: number
    ideal_cycle_time_seconds?: number
  }) => api.get<DashboardResponse>(`${BASE}/analytics/lines/${lineId}/dashboard${qs(params)}`),

  getMachineDowntime: (machineId: string, params?: {
    from_time?: string
    to_time?: string
    open_only?: boolean
    page?: number
    page_size?: number
  }) => api.get<IntelDowntimeRecord[]>(`${BASE}/analytics/machines/${machineId}/downtime${qs({ page: 1, page_size: 100, ...params })}`),
}
