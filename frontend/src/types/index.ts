// ── Production & Machine types ──────────────────────────────────────────────

export type LineStatus = 'ACTIVE' | 'INACTIVE' | 'MAINTENANCE'
export type MachineStatus = 'ACTIVE' | 'INACTIVE' | 'DECOMMISSIONED'
export type MachineState = 'RUNNING' | 'IDLE' | 'STOPPED' | 'FAULT'

export interface ProductionLine {
  id: string
  plant_id: string
  name: string
  description: string | null
  status: LineStatus
  ideal_cycle_time_seconds: number | null
  created_at: string
  updated_at: string
}

export interface ProductionLineListResponse {
  items: ProductionLine[]
  total: number
  page: number
  page_size: number
}

export interface Machine {
  id: string
  line_id: string
  plant_id: string
  name: string
  machine_type: string
  serial_number: string | null
  status: MachineStatus
  ideal_cycle_time_seconds: number | null
  created_at: string
  updated_at: string
}

export interface MachineListResponse {
  items: Machine[]
  total: number
  page: number
  page_size: number
}

export interface MachineStateEvent {
  event_id: string
  machine_id: string
  current_state: MachineState
  previous_state: MachineState | null
  event_time: string
  state_entered_at: string | null
  downtime_period_opened: boolean
  downtime_period_closed: boolean
}

export interface CurrentMachineState {
  machine_id: string
  current_state: MachineState
  state_entered_at: string | null
  last_applied_event_id: string | null
  last_applied_event_time: string | null
  updated_at: string
}

export interface DowntimePeriod {
  id: string
  machine_id: string
  line_id: string
  plant_id: string
  start_event_id: string
  end_event_id: string | null
  started_at: string
  ended_at: string | null
  downtime_reason_code: string | null
  downtime_category: string | null
  severity: string | null
}

// ── Quality types ─────────────────────────────────────────────────────────────

export type BatchStatus = 'OPEN' | 'CLOSED'
export type NCStatus = 'OPEN' | 'UNDER_REVIEW' | 'DISPOSITIONED'
export type NCDisposition = 'USE_AS_IS' | 'REWORK' | 'SCRAP' | 'RETURN_TO_SUPPLIER' | 'CONCESSION'
export type NCSeverity = 'CRITICAL' | 'MAJOR' | 'MINOR' | 'OBSERVATION'

export interface InspectionBatch {
  id: string
  work_order_id: string
  machine_id: string
  line_id: string
  plant_id: string
  status: BatchStatus
  total_inspected: number
  total_conforming: number
  total_nonconforming: number
  notes: string | null
  opened_at: string
  closed_at: string | null
  created_at: string
  updated_at: string
}

export interface InspectionBatchListResponse {
  items: InspectionBatch[]
  total: number
  page: number
  page_size: number
}

export interface InspectionRecord {
  id: string
  batch_id: string
  inspected_quantity: number
  conforming_quantity: number
  nonconforming_quantity: number
  inspection_time: string
  operator_id: string | null
  notes: string | null
  created_at: string
}

export interface NonconformanceRecord {
  id: string
  inspection_record_id: string
  batch_id: string
  defect_code: string
  defect_category: string
  severity: NCSeverity
  quantity_affected: number
  detected_at: string
  status: NCStatus
  disposition_outcome: NCDisposition | null
  disposition_notes: string | null
  dispositioned_by: string | null
  dispositioned_at: string | null
  created_at: string
  updated_at: string
}

export interface NonconformanceListResponse {
  items: NonconformanceRecord[]
  total: number
  page: number
  page_size: number
}

// ── Intelligence / OEE types ──────────────────────────────────────────────────

export type DataQuality = 'FULL' | 'PARTIAL' | 'UNAVAILABLE'

export interface OEEResult {
  machine_id?: string
  line_id?: string
  from_time: string
  to_time: string
  planned_production_time_seconds: number
  total_downtime_seconds: number
  run_time_seconds: number
  availability: number | null
  performance: number | null
  quality: number | null
  oee: number | null
  total_pieces: number
  good_pieces: number
  data_quality: DataQuality
}

export interface MachineStatusSnapshot {
  machine_id: string
  line_id: string
  plant_id: string
  current_state: MachineState
  state_entered_at: string | null
  updated_at: string
}

export interface IntelDowntimeRecord {
  id: string
  machine_id: string
  line_id: string
  downtime_reason_code: string | null
  downtime_category: string | null
  started_at: string
  ended_at: string | null
}

export interface DashboardResponse {
  line_id: string
  plant_id: string
  from_time: string
  to_time: string
  machine_statuses: MachineStatusSnapshot[]
  oee: OEEResult
  active_downtime_count: number
  total_downtime_records: number
}

// ── Incident types ────────────────────────────────────────────────────────────

export type IncidentStatus = 'OPEN' | 'INVESTIGATING' | 'RESOLVED' | 'CLOSED'
export type IncidentType = 'MACHINE_DOWNTIME' | 'QUALITY_NC'
export type IncidentSeverity = 'CRITICAL' | 'MAJOR' | 'MINOR' | 'OBSERVATION'
export type CAStatus = 'OPEN' | 'COMPLETED' | 'CANCELLED'

export interface Incident {
  id: string
  idempotency_key: string
  source_event_id: string
  source_service: string
  incident_type: IncidentType
  title: string
  description: string | null
  severity: IncidentSeverity
  status: IncidentStatus
  machine_id: string | null
  line_id: string | null
  plant_id: string | null
  assigned_to: string | null
  opened_at: string
  resolved_at: string | null
  closed_at: string | null
  created_at: string
  updated_at: string
}

export interface IncidentListResponse {
  items: Incident[]
  total: number
  page: number
  page_size: number
}

export interface CorrectiveAction {
  id: string
  incident_id: string
  action_type: string
  description: string
  assigned_to: string | null
  due_date: string | null
  status: CAStatus
  completed_at: string | null
  created_at: string
  updated_at: string
}

export interface AuditHistoryEntry {
  id: string
  incident_id: string
  action: string
  old_value: string | null
  new_value: string | null
  actor: string | null
  timestamp: string
}

export interface MachineEventHistory {
  event_id: string
  machine_id: string
  line_id: string
  new_state: MachineState
  previous_state: MachineState | null
  event_time: string
  operator_id: string | null
  notes: string | null
}

// ── Generic API helpers ───────────────────────────────────────────────────────

export interface ApiError {
  detail: string | { msg: string; type: string }[]
}

export interface PaginationParams {
  page?: number
  page_size?: number
}

// ── Auth types ────────────────────────────────────────────────────────────────

export interface User {
  id: string
  email: string
  role: 'viewer' | 'operator' | 'admin'
  scopes: string[]
}

export interface LoginResponse {
  access_token: string
  token_type: string
  expires_in: number
  user: { email: string; role: string }
}
