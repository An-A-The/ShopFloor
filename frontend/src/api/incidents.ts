import { api, qs } from './client'
import type { Incident, CorrectiveAction, AuditHistoryEntry, PaginationParams } from '../types'

const BASE = '/api/incidents'

export const incidentsApi = {
  list: (params?: PaginationParams & { status?: string; incident_type?: string; machine_id?: string; line_id?: string }) =>
    api.get<{ items: Incident[] }>(`${BASE}/incidents${qs({ page: 1, page_size: 50, ...params })}`)
      .then(r => r.items),

  get: (id: string) =>
    api.get<Incident>(`${BASE}/incidents/${id}`),

  transition: (id: string, targetStatus: string, actor?: string) =>
    api.post<Incident>(`${BASE}/incidents/${id}/transition`, { target_status: targetStatus, actor }),

  assign: (id: string, assignedTo: string, actor?: string) =>
    api.post<Incident>(`${BASE}/incidents/${id}/assign`, { assigned_to: assignedTo, actor }),

  listCAs: (incidentId: string) =>
    api.get<CorrectiveAction[]>(`${BASE}/incidents/${incidentId}/corrective-actions`),

  createCA: (incidentId: string, body: { action_type: string; description: string; assigned_to?: string; due_date?: string }) =>
    api.post<CorrectiveAction>(`${BASE}/incidents/${incidentId}/corrective-actions`, body),

  completeCA: (incidentId: string, caId: string, actor?: string) =>
    api.post<CorrectiveAction>(`${BASE}/incidents/${incidentId}/corrective-actions/${caId}/complete`, { actor }),

  getAuditHistory: (incidentId: string) =>
    api.get<AuditHistoryEntry[]>(`${BASE}/incidents/${incidentId}/audit-history`),
}
