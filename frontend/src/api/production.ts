import { api, qs } from './client'
import type { ProductionLine, Machine, MachineStateEvent, CurrentMachineState, DowntimePeriod, MachineEventHistory, PaginationParams } from '../types'

const BASE = '/api/production'

export const productionApi = {
  listLines: (params?: PaginationParams & { plant_id?: string }) =>
    api.get<{ items: ProductionLine[] }>(`${BASE}/production-lines${qs({ page: 1, page_size: 50, ...params })}`)
      .then(r => r.items),

  createLine: (body: { plant_id: string; name: string; description?: string; ideal_cycle_time_seconds?: number }) =>
    api.post<ProductionLine>(`${BASE}/production-lines`, body),

  getLine: (id: string) =>
    api.get<ProductionLine>(`${BASE}/production-lines/${id}`),

  listMachines: (lineId: string, params?: { plant_id?: string }) =>
    api.get<{ items: Machine[] }>(`${BASE}/machines${qs({ line_id: lineId, page: 1, page_size: 100, ...params })}`)
      .then(r => r.items),

  createMachine: (body: { line_id: string; plant_id: string; name: string; machine_type: string; serial_number?: string }) =>
    api.post<Machine>(`${BASE}/machines`, body),

  getMachine: (id: string) =>
    api.get<Machine>(`${BASE}/machines/${id}`),

  ingestEvent: (body: {
    event_id?: string
    machine_id: string
    line_id: string
    plant_id: string
    new_state: string
    event_time: string
    operator_id?: string
    downtime_reason_code?: string
    downtime_category?: string
  }) => api.post<MachineStateEvent>(`${BASE}/machine-events`, body),

  getMachineState: (machineId: string) =>
    api.get<CurrentMachineState>(`${BASE}/machine-events/machines/${machineId}/state`),

  getDowntime: (machineId: string, params?: { open_only?: boolean; page?: number; page_size?: number }) =>
    api.get<DowntimePeriod[]>(`${BASE}/machine-events/machines/${machineId}/downtime${qs({ page: 1, page_size: 50, ...params })}`),

  getMachineEventHistory: (machineId: string, params?: { page?: number; page_size?: number }) =>
    api.get<MachineEventHistory[]>(`${BASE}/machine-events/machines/${machineId}/history${qs({ page: 1, page_size: 50, ...params })}`),
}
