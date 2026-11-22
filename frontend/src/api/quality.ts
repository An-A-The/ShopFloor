import { api, qs } from './client'
import type { InspectionBatch, InspectionRecord, NonconformanceRecord, PaginationParams } from '../types'

const BASE = '/api/quality'

export const qualityApi = {
  listBatches: (params?: PaginationParams & { status?: string; machine_id?: string; line_id?: string }) =>
    api.get<{ items: InspectionBatch[] }>(`${BASE}/inspection-batches${qs({ page: 1, page_size: 50, ...params })}`)
      .then(r => r.items),

  createBatch: (body: { work_order_id: string; machine_id: string; line_id: string; plant_id: string; notes?: string }) =>
    api.post<InspectionBatch>(`${BASE}/inspection-batches`, body),

  getBatch: (id: string) =>
    api.get<InspectionBatch>(`${BASE}/inspection-batches/${id}`),

  closeBatch: (id: string) =>
    api.post<InspectionBatch>(`${BASE}/inspection-batches/${id}/close`, {}),

  submitResult: (batchId: string, body: {
    inspected_quantity: number
    conforming_quantity: number
    nonconforming_quantity: number
    inspection_time?: string
    operator_id?: string
    notes?: string
  }) => api.post<InspectionRecord>(`${BASE}/inspection-batches/${batchId}/results`, {
    inspection_time: new Date().toISOString(),
    ...body,
  }),

  listResults: (batchId: string) =>
    api.get<InspectionRecord[]>(`${BASE}/inspection-batches/${batchId}/results`),

  listNCs: (params?: PaginationParams & { status?: string; severity?: string; batch_id?: string }) =>
    api.get<{ items: NonconformanceRecord[] }>(`${BASE}/nonconformances${qs({ page: 1, page_size: 50, ...params })}`)
      .then(r => r.items),

  getNc: (id: string) =>
    api.get<NonconformanceRecord>(`${BASE}/nonconformances/${id}`),

  raiseNc: (inspectionRecordId: string, body: {
    defect_code?: string
    defect_category: string
    severity: string
    quantity_affected: number
    detected_at?: string
    notes?: string
  }) => api.post<NonconformanceRecord>(`${BASE}/nonconformances/inspection-records/${inspectionRecordId}`, {
    defect_code: body.defect_code ?? body.defect_category,
    detected_at: new Date().toISOString(),
    ...body,
  }),

  transitionNc: (id: string, body: { target_status: string; actor?: string; disposition_outcome?: string; disposition_notes?: string }) =>
    api.post<NonconformanceRecord>(`${BASE}/nonconformances/${id}/transition`, body),
}
