import { api, qs } from './client'

const BASE = '/api/alerts'

export interface AlertRule {
  id: string
  name: string
  description: string | null
  event_type: string
  condition_key: string | null
  condition_value: string | null
  webhook_url: string
  is_active: boolean
  created_at: string
  updated_at: string
}

export interface AlertNotification {
  id: string
  rule_id: string
  event_type: string
  event_payload: Record<string, unknown>
  webhook_url: string
  status: 'DELIVERED' | 'FAILED'
  attempts: number
  error_message: string | null
  delivered_at: string | null
  created_at: string
}

export const alertsApi = {
  listRules: (params?: { is_active?: boolean }) =>
    api.get<AlertRule[]>(`${BASE}/alert-rules${qs(params ?? {})}`),

  createRule: (body: Omit<AlertRule, 'id' | 'created_at' | 'updated_at'>) =>
    api.post<AlertRule>(`${BASE}/alert-rules`, body),

  getRule: (id: string) =>
    api.get<AlertRule>(`${BASE}/alert-rules/${id}`),

  updateRule: (id: string, body: Partial<Omit<AlertRule, 'id' | 'created_at' | 'updated_at' | 'event_type'>>) =>
    api.patch<AlertRule>(`${BASE}/alert-rules/${id}`, body),

  deleteRule: (id: string) =>
    api.delete(`${BASE}/alert-rules/${id}`),

  listNotifications: (params?: { rule_id?: string; status?: string; page?: number; page_size?: number }) =>
    api.get<AlertNotification[]>(`${BASE}/notifications${qs(params ?? {})}`),
}
