# FactoryPulse — Technical Walkthrough

This document is a deep-dive reference for the FactoryPulse codebase. It covers every service's internals, database schemas, messaging topology, and step-by-step traces of the three primary workflows. All file paths are repository-relative unless marked absolute.

---

## Table of Contents

1. [Repository Structure](#1-repository-structure)
2. [Service Responsibilities](#2-service-responsibilities)
3. [Frontend Architecture](#3-frontend-architecture)
4. [Database Architecture](#4-database-architecture)
5. [RabbitMQ Topology](#5-rabbitmq-topology)
6. [Transactional Outbox Pattern](#6-transactional-outbox-pattern)
7. [Event Consumer Implementation](#7-event-consumer-implementation)
8. [Docker Compose Architecture](#8-docker-compose-architecture)
9. [Kubernetes Architecture](#9-kubernetes-architecture)
10. [NGINX Gateway Routing](#10-nginx-gateway-routing)
11. [Workflow Traces](#11-workflow-traces)

---

## 1. Repository Structure

```
ShopFloor/
├── .env.example                        # template for required env vars
├── .gitignore
├── README.md
├── docker-compose.yml                  # production compose file
├── docker-compose.override.yml         # dev overrides (hot-reload, volume mounts)
├── docs/                               # architecture + walkthrough docs
├── frontend/                           # React/Vite SPA
│   ├── Dockerfile
│   ├── nginx-serve.conf                # nginx config for serving the SPA
│   ├── package.json
│   ├── vite.config.ts
│   └── src/
│       ├── App.tsx
│       ├── main.tsx
│       ├── api/                        # API client modules
│       ├── components/                 # reusable UI components
│       ├── hooks/                      # useApi, usePolling
│       ├── pages/                      # route-level page components
│       ├── test/                       # Vitest component tests
│       └── types/                      # TypeScript type definitions
├── gateway/
│   └── nginx.conf                      # reverse proxy routing all traffic
├── k8s/                                # Kubernetes manifests
│   ├── namespace.yaml
│   ├── configmap.yaml
│   ├── secret.yaml
│   ├── gateway/
│   ├── postgresql/
│   ├── production-service/
│   └── rabbitmq/
├── packages/
│   └── fp-events/                      # shared Python event schema library
│       └── fp_events/
│           ├── envelope.py             # EventEnvelope, build_envelope()
│           ├── machine.py              # machine event payload models
│           └── quality.py             # quality event payload models
├── scripts/
│   └── init-databases.sh               # Postgres init: creates 4 DBs + users
├── services/
│   ├── production-machine-service/     # S1
│   ├── quality-inspection-service/     # S2
│   ├── operations-intelligence-service/ # S3
│   └── incident-corrective-action-service/ # S4
└── tests/
    └── test_e2e.py                     # end-to-end integration tests
```

---

## 2. Service Responsibilities

### S1 — production-machine-service (port 8001)

**Responsibility:** Source of truth for the physical shop floor. Manages production lines, machines, and machine state events. The only service that accepts state-change events from operators or the simulator. Owns downtime period tracking.

| File | Responsibility |
|---|---|
| `services/production-machine-service/app/main.py` | FastAPI app factory, lifespan (starts outbox relay) |
| `services/production-machine-service/app/api/production.py` | CRUD for production lines and machines |
| `services/production-machine-service/app/api/machine_events.py` | Ingest state events, serve current state, serve downtime periods |
| `services/production-machine-service/app/api/health.py` | Liveness + readiness probes |
| `services/production-machine-service/app/models/machine_event.py` | `MachineEvent` SQLAlchemy model |
| `services/production-machine-service/app/models/production.py` | `ProductionLine`, `Machine`, `MachineState`, `DowntimePeriod`, `MachineSeverityConfig` models |
| `services/production-machine-service/app/models/outbox.py` | `OutboxEvent` SQLAlchemy model |
| `services/production-machine-service/app/messaging/relay.py` | Outbox relay: polls DB, publishes to RabbitMQ |
| `services/production-machine-service/app/messaging/topology.py` | Declares RabbitMQ exchanges and queues |
| `services/production-machine-service/app/config.py` | Config via pydantic-settings |
| `services/production-machine-service/app/database.py` | Async SQLAlchemy engine + `get_db()` dependency |
| `services/production-machine-service/alembic/versions/0001_initial.py` | Creates `outbox_events` table |
| `services/production-machine-service/alembic/versions/0002_business_tables.py` | Creates all business tables |

### S2 — quality-inspection-service (port 8002)

**Responsibility:** Records quality inspection work. Manages inspection batches (groupings of samples for a work order), individual inspection results, and nonconformance records with a disposition lifecycle.

| File | Responsibility |
|---|---|
| `services/quality-inspection-service/app/main.py` | FastAPI app factory, lifespan |
| `services/quality-inspection-service/app/api/inspection.py` | All inspection batch, result, and NC endpoints |
| `services/quality-inspection-service/app/api/health.py` | Liveness + readiness probes |
| `services/quality-inspection-service/app/models/inspection.py` | `InspectionBatch`, `InspectionRecord` SQLAlchemy models |
| `services/quality-inspection-service/app/models/nonconformance.py` | `NonconformanceRecord` SQLAlchemy model, `NC_VALID_TRANSITIONS` dict |
| `services/quality-inspection-service/app/models/outbox.py` | `OutboxEvent` SQLAlchemy model |
| `services/quality-inspection-service/app/messaging/relay.py` | Outbox relay for quality events |
| `services/quality-inspection-service/app/messaging/topology.py` | Declares RabbitMQ topology |
| `services/quality-inspection-service/app/schemas/__init__.py` | All Pydantic request/response schemas |
| `services/quality-inspection-service/alembic/versions/0001_initial.py` | Creates `outbox_events` table |
| `services/quality-inspection-service/alembic/versions/0002_business_tables.py` | Creates `inspection_batches`, `inspection_records`, `nonconformance_records` |
| `services/quality-inspection-service/alembic/versions/0003_disposition_constraint.py` | Adds DB CHECK for disposition_outcome |

### S3 — operations-intelligence-service (port 8003)

**Responsibility:** Read-side analytics. Consumes events from S1 and S2 to build projections (machine status snapshots, downtime records, production counts). Computes OEE on demand. Serves dashboards. It never writes to S1 or S2 — it is a pure event consumer.

| File | Responsibility |
|---|---|
| `services/operations-intelligence-service/app/main.py` | FastAPI app factory, lifespan (starts consumers) |
| `services/operations-intelligence-service/app/api/analytics.py` | Machine status, OEE, dashboard, downtime list endpoints |
| `services/operations-intelligence-service/app/api/health.py` | Liveness + readiness probes |
| `services/operations-intelligence-service/app/oee.py` | `compute_oee()` — pure OEE formula |
| `services/operations-intelligence-service/app/models/analytics.py` | `MachineStatusSnapshot`, `MachineDowntimeRecord`, `ProductionCount`, `ProcessedEvent` models |
| `services/operations-intelligence-service/app/messaging/consumer.py` | Consumer reconnect loop, per-queue coroutines, retry/DLQ routing |
| `services/operations-intelligence-service/app/messaging/handlers.py` | Event handlers: state changed, downtime started/ended, inspection completed |
| `services/operations-intelligence-service/app/messaging/topology.py` | Declares RabbitMQ topology |
| `services/operations-intelligence-service/alembic/versions/0001_initial.py` | Creates `processed_events` table |
| `services/operations-intelligence-service/alembic/versions/0002_analytics_tables.py` | Creates `machine_status_snapshots`, `machine_downtime_records`, `production_counts` |

### S4 — incident-corrective-action-service (port 8004)

**Responsibility:** Incident management. Consumes downtime and nonconformance events from the message bus and auto-creates incidents. Provides a workflow for humans to triage, investigate, resolve, and close incidents, attach corrective actions, and produce an audit trail.

| File | Responsibility |
|---|---|
| `services/incident-corrective-action-service/app/main.py` | FastAPI app factory, lifespan (starts consumers) |
| `services/incident-corrective-action-service/app/api/incidents.py` | All incident, corrective-action, audit-history endpoints |
| `services/incident-corrective-action-service/app/api/health.py` | Liveness + readiness probes |
| `services/incident-corrective-action-service/app/models/incident.py` | `Incident`, `CorrectiveAction`, `IncidentAuditHistory`, `ProcessedEvent` models |
| `services/incident-corrective-action-service/app/messaging/consumer.py` | Consumer reconnect loop, retry/DLQ routing |
| `services/incident-corrective-action-service/app/messaging/handlers.py` | `handle_machine_downtime_started`, `handle_quality_nonconformance_raised`, idempotency guard |
| `services/incident-corrective-action-service/app/messaging/topology.py` | Declares RabbitMQ topology |
| `services/incident-corrective-action-service/alembic/versions/0001_initial.py` | Creates `processed_events` table |
| `services/incident-corrective-action-service/alembic/versions/0002_incident_tables.py` | Creates `incidents`, `corrective_actions`, `incident_audit_history` |

---

## 3. Frontend Architecture

The frontend is a React 18 + TypeScript SPA built with Vite, served in production by NGINX on port 3000.

### Route Structure

All routes are nested under a single layout route that renders `<Shell>` (Sidebar + TopBar + Outlet):

```
/                               → Dashboard
/production                     → ProductionLines
/production/lines/:lineId       → MachineList
/production/machines/:machineId → MachineDetail
/quality                        → redirect → /quality/batches
/quality/batches                → InspectionBatches
/quality/batches/:batchId       → BatchDetail
/quality/nc                     → Nonconformances
/intelligence                   → redirect → /intelligence/oee
/intelligence/oee               → OEEDashboard
/intelligence/downtime          → DowntimeAnalytics
/incidents                      → IncidentList
/incidents/:incidentId          → IncidentDetail
/simulator                      → Simulator
```

### Component Tree

```
src/
├── App.tsx                         # Router + route definitions
├── components/
│   ├── common/
│   │   ├── KPICard.tsx             # metric tile (label/value/color/icon)
│   │   ├── DataTable.tsx           # generic typed table
│   │   ├── Modal.tsx               # accessible dialog, Escape + overlay close
│   │   ├── StatusBadge.tsx         # colored dot+label for enum values
│   │   ├── PageHeader.tsx          # title + breadcrumbs + action slot
│   │   ├── EmptyState.tsx          # centered empty content placeholder
│   │   ├── ErrorMessage.tsx        # alert banner with optional retry
│   │   └── LoadingSpinner.tsx      # SVG spinner
│   ├── charts/
│   │   ├── OEEGauge.tsx            # Recharts RadialBarChart for OEE
│   │   ├── TrendChart.tsx          # Recharts LineChart
│   │   └── DowntimeChart.tsx       # Recharts BarChart (horizontal, top 10 by duration)
│   └── layout/
│       ├── Shell.tsx               # root layout: Sidebar + TopBar + Outlet
│       ├── Sidebar.tsx             # fixed left nav, 6 nav items
│       └── TopBar.tsx              # header bar with page title + date
├── pages/
│   ├── Dashboard.tsx               # KPI cards + lines list + incidents list
│   ├── Simulator.tsx               # manual event sender for testing
│   ├── production/
│   │   ├── ProductionLines.tsx     # list + create production lines
│   │   ├── MachineList.tsx         # list + create machines for a line
│   │   └── MachineDetail.tsx       # live machine state + downtime chart
│   ├── quality/
│   │   ├── InspectionBatches.tsx   # list + create batches
│   │   ├── BatchDetail.tsx         # batch stats + result list + close action
│   │   └── Nonconformances.tsx     # list all NCs
│   ├── intelligence/
│   │   ├── OEEDashboard.tsx        # line OEE with gauge and KPI cards
│   │   └── DowntimeAnalytics.tsx   # per-machine downtime chart + table
│   └── incidents/
│       ├── IncidentList.tsx        # paginated incident list, auto-polls every 10s
│       └── IncidentDetail.tsx      # full incident workflow (transition/assign/CA)
└── hooks/
    └── useApi.ts                   # useApi<T> + usePolling<T>
```

### API Layer (`src/api/`)

All API modules are thin typed facades over the central `api` object from `src/api/client.ts`. All traffic goes through the NGINX gateway under `/api/{service}/`.

**`src/api/client.ts`**
- `ApiError` class: extends `Error` with `status: number`, `detail: string`, `raw?: unknown`
- `request<T>(method, url, body?)`: generic fetch wrapper; throws `ApiError` on non-2xx
- `api.get / post / put / patch / delete`: typed methods
- `qs(params)`: query string builder, omits null/undefined

**`src/api/production.ts`** — base path `/api/production`

| Function | Endpoint |
|---|---|
| `listLines(params?)` | GET `/production-lines?...` |
| `createLine(body)` | POST `/production-lines` |
| `getLine(id)` | GET `/production-lines/:id` |
| `listMachines(lineId, params?)` | GET `/machines?line_id=...` |
| `createMachine(body)` | POST `/machines` |
| `getMachine(id)` | GET `/machines/:id` |
| `ingestEvent(body)` | POST `/machine-events` |
| `getMachineState(machineId)` | GET `/machine-events/machines/:id/state` |
| `getDowntime(machineId, params?)` | GET `/machine-events/machines/:id/downtime?...` |

**`src/api/quality.ts`** — base path `/api/quality`

| Function | Endpoint |
|---|---|
| `listBatches(params?)` | GET `/inspection-batches?...` |
| `createBatch(body)` | POST `/inspection-batches` |
| `getBatch(id)` | GET `/inspection-batches/:id` |
| `closeBatch(id)` | POST `/inspection-batches/:id/close` |
| `submitResult(batchId, body)` | POST `/inspection-batches/:id/results` |
| `listResults(batchId)` | GET `/inspection-batches/:id/results` |
| `listNCs(params?)` | GET `/nonconformances?...` |
| `getNc(id)` | GET `/nonconformances/:id` |
| `raiseNc(recordId, body)` | POST `/nonconformances/inspection-records/:id` |
| `transitionNc(id, body)` | POST `/nonconformances/:id/transition` |

**`src/api/intelligence.ts`** — base path `/api/intelligence`

| Function | Endpoint |
|---|---|
| `getMachineStatus(machineId)` | GET `/analytics/machines/:id/status` |
| `getMachineOEE(machineId, params)` | GET `/analytics/machines/:id/oee?...` |
| `getLineOEE(lineId, params)` | GET `/analytics/lines/:id/oee?...` |
| `getLineDashboard(lineId, params)` | GET `/analytics/lines/:id/dashboard?...` |
| `getMachineDowntime(machineId, params?)` | GET `/analytics/machines/:id/downtime?...` |

**`src/api/incidents.ts`** — base path `/api/incidents`

| Function | Endpoint |
|---|---|
| `list(params?)` | GET `/incidents?...` |
| `get(id)` | GET `/incidents/:id` |
| `transition(id, targetStatus, actor?)` | POST `/incidents/:id/transition` |
| `assign(id, assignedTo, actor?)` | POST `/incidents/:id/assign` |
| `listCAs(incidentId)` | GET `/incidents/:id/corrective-actions` |
| `createCA(incidentId, body)` | POST `/incidents/:id/corrective-actions` |
| `completeCA(incidentId, caId, actor?)` | POST `/incidents/:id/corrective-actions/:caId/complete` |
| `getAuditHistory(incidentId)` | GET `/incidents/:id/audit-history` |

### Custom Hooks (`src/hooks/useApi.ts`)

Both hooks live in a single file.

**`useApi<T>(loader, deps)`**
- State: `{ data: T | null, loading: boolean, error: string | null }`
- Returns state + `refetch: () => void`
- Uses `loaderRef` so the latest loader closure is always current without recreating `refetch`
- `refetch` is a `useCallback` with `deps` as its dependency array — this is the trigger for re-running
- Error handling: unwraps `ApiError.detail` if available, otherwise `String(err)`
- Starts in `loading: true` state

**`usePolling<T>(loader, intervalMs, deps)`**
- Wraps `useApi<T>` — gets all the same state and `refetch`
- Adds a `setInterval` that calls `result.refetch()` every `intervalMs` milliseconds
- Clears interval on cleanup
- Used by `MachineDetail` (5000ms) and `IncidentList` (10000ms)

---

## 4. Database Architecture

Each service has its own isolated PostgreSQL database. There are no cross-service foreign keys anywhere in the system. Services share data only through the message bus.

### Database Isolation

| Database | User | Service |
|---|---|---|
| `production_db` | `production_user` | S1 |
| `quality_db` | `quality_user` | S2 |
| `intelligence_db` | `intelligence_user` | S3 |
| `incident_db` | `incident_user` | S4 |

Each user has `ALL PRIVILEGES` on their own database and schema, and `REVOKE CONNECT FROM PUBLIC` isolates each database from other roles.

---

### S1 — production_db

**`outbox_events`** (migration: `0001_initial.py`)

| Column | Type | Constraints |
|---|---|---|
| id | UUID | PK, `gen_random_uuid()` |
| event_id | UUID | NOT NULL, UNIQUE (`uq_outbox_events_event_id`) |
| aggregate_type | TEXT | NOT NULL |
| aggregate_id | UUID | NOT NULL |
| event_type | TEXT | NOT NULL |
| exchange | TEXT | NOT NULL |
| routing_key | TEXT | NOT NULL |
| payload | JSONB | NOT NULL |
| status | TEXT | NOT NULL, default `PENDING`, CHECK IN (`PENDING`, `PUBLISHED`, `FAILED`) |
| created_at | TIMESTAMPTZ | NOT NULL, `now()` |
| published_at | TIMESTAMPTZ | nullable |
| attempts | INTEGER | NOT NULL, default 0 |
| next_attempt_at | TIMESTAMPTZ | nullable |
| last_error | TEXT | nullable |

Partial index: `ix_outbox_events_pending` on `(status, next_attempt_at)` WHERE `status = 'PENDING'`

---

**`production_lines`** (migration: `0002_business_tables.py`)

| Column | Type | Constraints |
|---|---|---|
| id | UUID | PK, `gen_random_uuid()` |
| plant_id | UUID | NOT NULL, indexed |
| name | VARCHAR(255) | NOT NULL |
| description | TEXT | nullable |
| status | ENUM(`line_status_enum`) | NOT NULL, default `ACTIVE` — values: `ACTIVE`, `INACTIVE`, `MAINTENANCE` |
| ideal_cycle_time_seconds | INTEGER | nullable |
| created_at | TIMESTAMPTZ | NOT NULL, `now()` |
| updated_at | TIMESTAMPTZ | NOT NULL, `now()` |

Relationships: has_many `machines`, has_many `shifts`

---

**`machines`**

| Column | Type | Constraints |
|---|---|---|
| id | UUID | PK |
| line_id | UUID | NOT NULL, FK → `production_lines.id`, indexed |
| plant_id | UUID | NOT NULL, indexed |
| name | VARCHAR(255) | NOT NULL |
| machine_type | VARCHAR(100) | NOT NULL |
| serial_number | VARCHAR(255) | nullable |
| status | ENUM(`machine_status_enum`) | NOT NULL, default `ACTIVE` — values: `ACTIVE`, `INACTIVE`, `DECOMMISSIONED` |
| ideal_cycle_time_seconds | INTEGER | nullable |
| created_at | TIMESTAMPTZ | NOT NULL, `now()` |
| updated_at | TIMESTAMPTZ | NOT NULL, `now()` |

Relationships: belongs_to `production_line`, has_one `machine_state`, has_many `machine_events`, has_many `downtime_periods`

---

**`shifts`**

| Column | Type | Constraints |
|---|---|---|
| id | UUID | PK |
| line_id | UUID | NOT NULL, FK → `production_lines.id`, indexed |
| plant_id | UUID | NOT NULL, indexed |
| name | VARCHAR(100) | NOT NULL |
| shift_start | TIMESTAMPTZ | NOT NULL |
| shift_end | TIMESTAMPTZ | NOT NULL |
| scheduled_break_minutes | INTEGER | NOT NULL, default 0 |
| created_at | TIMESTAMPTZ | NOT NULL, `now()` |

---

**`machine_events`** (append-only, never mutated)

| Column | Type | Constraints |
|---|---|---|
| id | UUID | PK — this is also the idempotency key provided by the caller |
| machine_id | UUID | NOT NULL, FK → `machines.id`, indexed |
| line_id | UUID | NOT NULL, indexed |
| plant_id | UUID | NOT NULL, indexed |
| event_type | VARCHAR(50) | NOT NULL (always `STATE_CHANGE`) |
| new_state | VARCHAR(50) | nullable |
| previous_state | VARCHAR(50) | nullable |
| event_time | TIMESTAMPTZ | NOT NULL, indexed |
| operator_id | VARCHAR(255) | nullable |
| notes | TEXT | nullable |
| downtime_reason_code | VARCHAR(100) | nullable |
| downtime_category | VARCHAR(100) | nullable |
| created_at | TIMESTAMPTZ | NOT NULL, `now()` |

---

**`machine_states`** (one row per machine — current snapshot)

| Column | Type | Constraints |
|---|---|---|
| machine_id | UUID | PK, FK → `machines.id` |
| current_state | VARCHAR(50) | NOT NULL, default `IDLE`, CHECK IN (`RUNNING`, `IDLE`, `STOPPED`, `FAULT`) |
| last_applied_event_id | UUID | nullable |
| last_applied_event_time | TIMESTAMPTZ | nullable |
| last_applied_event_created_at | TIMESTAMPTZ | nullable |
| state_entered_at | TIMESTAMPTZ | nullable |
| updated_at | TIMESTAMPTZ | NOT NULL, `now()` |

---

**`downtime_periods`**

| Column | Type | Constraints |
|---|---|---|
| id | UUID | PK |
| machine_id | UUID | NOT NULL, FK → `machines.id`, indexed |
| line_id | UUID | NOT NULL |
| plant_id | UUID | NOT NULL |
| start_event_id | UUID | NOT NULL |
| end_event_id | UUID | nullable |
| started_at | TIMESTAMPTZ | NOT NULL |
| ended_at | TIMESTAMPTZ | nullable (NULL = period still open) |
| downtime_reason_code | VARCHAR(100) | nullable |
| downtime_category | VARCHAR(100) | nullable |
| severity | VARCHAR(50) | nullable |
| created_at | TIMESTAMPTZ | NOT NULL, `now()` |

Partial index: `ix_downtime_periods_open` on `(machine_id)` WHERE `ended_at IS NULL`

---

**`machine_severity_config`**

| Column | Type | Constraints |
|---|---|---|
| id | UUID | PK |
| reason_code | VARCHAR(100) | NOT NULL, UNIQUE |
| category | VARCHAR(100) | NOT NULL |
| severity | VARCHAR(50) | NOT NULL |
| description | TEXT | nullable |
| created_at | TIMESTAMPTZ | NOT NULL, `now()` |

---

### S2 — quality_db

**`outbox_events`** — identical schema to S1's `outbox_events` (same migration pattern, independent table)

---

**`inspection_batches`** (migration: `0002_business_tables.py`)

| Column | Type | Constraints |
|---|---|---|
| id | UUID | PK, `gen_random_uuid()` |
| work_order_id | UUID | NOT NULL, indexed |
| machine_id | UUID | NOT NULL, indexed |
| line_id | UUID | NOT NULL, indexed |
| plant_id | UUID | NOT NULL, indexed |
| status | VARCHAR(50) | NOT NULL, default `OPEN`, CHECK IN (`OPEN`, `CLOSED`) |
| total_inspected | INTEGER | NOT NULL, default 0 |
| total_conforming | INTEGER | NOT NULL, default 0 |
| total_nonconforming | INTEGER | NOT NULL, default 0 |
| notes | TEXT | nullable |
| opened_at | TIMESTAMPTZ | NOT NULL, `now()` |
| closed_at | TIMESTAMPTZ | nullable |
| created_at | TIMESTAMPTZ | NOT NULL, `now()` |
| updated_at | TIMESTAMPTZ | NOT NULL, `now()`, onupdate `now()` |

Relationships: one-to-many to `inspection_records`

---

**`inspection_records`**

| Column | Type | Constraints |
|---|---|---|
| id | UUID | PK, `gen_random_uuid()` |
| batch_id | UUID | NOT NULL, FK → `inspection_batches.id`, indexed |
| work_order_id | UUID | NOT NULL, indexed |
| machine_id | UUID | NOT NULL |
| line_id | UUID | NOT NULL |
| plant_id | UUID | NOT NULL |
| inspected_quantity | INTEGER | NOT NULL |
| conforming_quantity | INTEGER | NOT NULL |
| nonconforming_quantity | INTEGER | NOT NULL |
| inspection_time | TIMESTAMPTZ | NOT NULL |
| inspector_id | VARCHAR(255) | nullable |
| notes | TEXT | nullable |
| created_at | TIMESTAMPTZ | NOT NULL, `now()` |

CHECK constraint: `ck_inspection_records_quantity_sum` — `inspected_quantity = conforming_quantity + nonconforming_quantity`

Relationships: many-to-one to `inspection_batches`, one-to-many to `nonconformance_records`

---

**`nonconformance_records`**

| Column | Type | Constraints |
|---|---|---|
| id | UUID | PK, `gen_random_uuid()` |
| inspection_record_id | UUID | NOT NULL, FK → `inspection_records.id`, indexed |
| work_order_id | UUID | NOT NULL, indexed |
| machine_id | UUID | NOT NULL |
| line_id | UUID | NOT NULL |
| plant_id | UUID | NOT NULL |
| defect_code | VARCHAR(100) | NOT NULL |
| defect_category | VARCHAR(100) | NOT NULL |
| severity | VARCHAR(50) | NOT NULL, CHECK IN (`CRITICAL`, `MAJOR`, `MINOR`, `OBSERVATION`) |
| quantity_affected | INTEGER | NOT NULL |
| detected_at | TIMESTAMPTZ | NOT NULL |
| status | VARCHAR(50) | NOT NULL, default `OPEN`, CHECK IN (`OPEN`, `UNDER_REVIEW`, `DISPOSITIONED`) |
| disposition_outcome | VARCHAR(100) | nullable |
| disposition_notes | TEXT | nullable |
| reviewed_by | VARCHAR(255) | nullable |
| reviewed_at | TIMESTAMPTZ | nullable |
| dispositioned_by | VARCHAR(255) | nullable |
| dispositioned_at | TIMESTAMPTZ | nullable |
| created_at | TIMESTAMPTZ | NOT NULL, `now()` |
| updated_at | TIMESTAMPTZ | NOT NULL, `now()`, onupdate `now()` |

CHECK constraint (migration `0003_disposition_constraint.py`): `ck_nonconformance_disposition_outcome_required` — `status != 'DISPOSITIONED' OR disposition_outcome IS NOT NULL`

Partial index on `status` where `status != 'DISPOSITIONED'` (active NC index)

---

### S3 — intelligence_db

No foreign keys anywhere. This service holds only projections of events from other services.

**`processed_events`** (migration: `0001_initial.py`) — idempotency guard

| Column | Type | Constraints |
|---|---|---|
| event_id | TEXT | PRIMARY KEY |
| event_type | TEXT | NOT NULL |
| processed_at | TIMESTAMPTZ | NOT NULL, `now()` |

Index: `ix_processed_events_processed_at` on `processed_at`

---

**`machine_status_snapshots`** (migration: `0002_analytics_tables.py`) — one row per machine

| Column | Type | Constraints |
|---|---|---|
| machine_id | UUID | PRIMARY KEY |
| line_id | UUID | NOT NULL |
| plant_id | UUID | NOT NULL |
| current_state | TEXT | NOT NULL |
| state_entered_at | TIMESTAMPTZ | nullable |
| updated_at | TIMESTAMPTZ | NOT NULL, `now()` |

---

**`machine_downtime_records`** — one row per downtime period

| Column | Type | Constraints |
|---|---|---|
| id | UUID | PK, `gen_random_uuid()` |
| machine_id | UUID | NOT NULL, indexed |
| line_id | UUID | NOT NULL, indexed |
| plant_id | UUID | NOT NULL |
| source_event_id | TEXT | NOT NULL, UNIQUE (`uq_mdr_source_event_id`) |
| downtime_reason_code | TEXT | nullable |
| downtime_category | TEXT | nullable |
| started_at | TIMESTAMPTZ | NOT NULL |
| ended_at | TIMESTAMPTZ | nullable (NULL = open) |
| created_at | TIMESTAMPTZ | NOT NULL, `now()` |

Composite indexes: `ix_machine_downtime_machine_started` on `(machine_id, started_at)`, `ix_machine_downtime_line_started` on `(line_id, started_at)`

---

**`production_counts`** — one row per inspection batch event

| Column | Type | Constraints |
|---|---|---|
| id | UUID | PK, `gen_random_uuid()` |
| machine_id | UUID | NOT NULL, indexed |
| line_id | UUID | NOT NULL, indexed |
| plant_id | UUID | NOT NULL |
| source_batch_id | TEXT | NOT NULL |
| source_event_id | TEXT | NOT NULL, UNIQUE (`uq_pc_source_event_id`) |
| inspection_time | TIMESTAMPTZ | NOT NULL |
| total_inspected | BIGINT | NOT NULL, default 0 |
| total_conforming | BIGINT | NOT NULL, default 0 |
| total_nonconforming | BIGINT | NOT NULL, default 0 |
| created_at | TIMESTAMPTZ | NOT NULL, `now()` |

Composite indexes: `ix_production_counts_machine_time` on `(machine_id, inspection_time)`, `ix_production_counts_line_time` on `(line_id, inspection_time)`

---

### S4 — incident_db

**`processed_events`** — identical schema to S3's (independent table, same purpose)

---

**`incidents`** (migration: `0002_incident_tables.py`)

| Column | Type | Constraints |
|---|---|---|
| id | UUID | PK, `gen_random_uuid()` |
| idempotency_key | TEXT | NOT NULL, UNIQUE (`uq_incidents_idempotency_key`) |
| source_event_id | TEXT | NOT NULL |
| source_service | TEXT | NOT NULL |
| incident_type | TEXT | NOT NULL, CHECK IN (`MACHINE_DOWNTIME`, `QUALITY_NC`) |
| title | TEXT | NOT NULL |
| description | TEXT | nullable |
| severity | TEXT | NOT NULL, default `MINOR`, CHECK IN (`CRITICAL`, `MAJOR`, `MINOR`, `OBSERVATION`) |
| status | TEXT | NOT NULL, default `OPEN`, CHECK IN (`OPEN`, `INVESTIGATING`, `RESOLVED`, `CLOSED`) |
| machine_id | UUID | nullable, INDEX `ix_incidents_machine_id` |
| line_id | UUID | nullable, INDEX `ix_incidents_line_id` |
| plant_id | UUID | nullable |
| assigned_to | TEXT | nullable |
| opened_at | TIMESTAMPTZ | NOT NULL, `now()` |
| resolved_at | TIMESTAMPTZ | nullable |
| closed_at | TIMESTAMPTZ | nullable |
| created_at | TIMESTAMPTZ | NOT NULL, `now()` |
| updated_at | TIMESTAMPTZ | NOT NULL, `now()` |

Additional indexes: `ix_incidents_status`, `ix_incidents_machine_id`, `ix_incidents_line_id`

Relationships: one-to-many to `corrective_actions` (cascade delete-orphan), one-to-many to `incident_audit_history` (cascade delete-orphan, ordered by timestamp)

---

**`corrective_actions`**

| Column | Type | Constraints |
|---|---|---|
| id | UUID | PK, `gen_random_uuid()` |
| incident_id | UUID | NOT NULL, FK → `incidents.id` ON DELETE CASCADE, indexed |
| action_type | TEXT | NOT NULL |
| description | TEXT | NOT NULL |
| assigned_to | TEXT | nullable |
| due_date | TIMESTAMPTZ | nullable |
| status | TEXT | NOT NULL, default `OPEN`, CHECK IN (`OPEN`, `COMPLETED`, `CANCELLED`) |
| completed_at | TIMESTAMPTZ | nullable |
| created_at | TIMESTAMPTZ | NOT NULL, `now()` |
| updated_at | TIMESTAMPTZ | NOT NULL, `now()` |

---

**`incident_audit_history`**

| Column | Type | Constraints |
|---|---|---|
| id | UUID | PK, `gen_random_uuid()` |
| incident_id | UUID | NOT NULL, FK → `incidents.id` ON DELETE CASCADE, indexed |
| action | TEXT | NOT NULL |
| old_value | TEXT | nullable |
| new_value | TEXT | nullable |
| actor | TEXT | nullable |
| timestamp | TIMESTAMPTZ | NOT NULL, `now()` |

Audit rows are insert-only (never mutated). Valid `action` values: `STATUS_TRANSITION`, `NOTES`, `ASSIGNMENT`, `CORRECTIVE_ACTION_ADDED`, `CORRECTIVE_ACTION_COMPLETED`.

---

## 5. RabbitMQ Topology

### Exchanges

| Exchange | Type | Durable | Published by |
|---|---|---|---|
| `fp.machine.events` | TOPIC | yes | S1 outbox relay |
| `fp.quality.events` | TOPIC | yes | S2 outbox relay |
| `fp.dead.letter` | DIRECT | yes | consumer retry logic (all services) |

### Main Queues and Bindings

| Queue | Exchange | Binding Key | Consumed by |
|---|---|---|---|
| `fp.intelligence.machine` | `fp.machine.events` | `machine.#` | S3 |
| `fp.intelligence.quality` | `fp.quality.events` | `quality.#` | S3 |
| `fp.incident.downtime` | `fp.machine.events` | `machine.downtime.#` | S4 |
| `fp.incident.nc` | `fp.quality.events` | `quality.nonconformance.#` | S4 |

The topology is declared by **every service** at startup via `declare_topology(channel)` in each service's `app/messaging/topology.py`. Because RabbitMQ declarations are idempotent, this is safe and ensures the topology exists before any publish or consume operation.

### Retry Queues and DLQs (per main queue)

Each main queue has three retry queues and one dead-letter queue:

```
{queue}.retry.5s    — x-message-ttl: 5000ms,  x-dead-letter back to {queue}
{queue}.retry.30s   — x-message-ttl: 30000ms, x-dead-letter back to {queue}
{queue}.retry.120s  — x-message-ttl: 120000ms, x-dead-letter back to {queue}
{queue}.dead        — bound to fp.dead.letter exchange (DIRECT), routing key = {queue}
```

Retry policy (applied by consumers in `_route_to_retry_or_dead`):
- `MAX_RETRIES = 3`
- Attempt 1 → route to `{queue}.retry.5s`
- Attempt 2 → route to `{queue}.retry.30s`
- Attempt 3 → route to `{queue}.retry.120s`
- Attempt 4+ → route to `{queue}.dead`
- Retry count is tracked in the message header `x-retry-count`

### Routing Keys Published by S1

| Event | Routing Key | Exchange |
|---|---|---|
| Machine state changed | `machine.state.changed` | `fp.machine.events` |
| Downtime started | `machine.downtime.started` | `fp.machine.events` |
| Downtime ended | `machine.downtime.ended` | `fp.machine.events` |

### Routing Keys Published by S2

| Event | Routing Key | Exchange |
|---|---|---|
| Inspection completed | `quality.inspection.completed` | `fp.quality.events` |
| Nonconformance raised | `quality.nonconformance.raised` | `fp.quality.events` |
| Nonconformance transitioned | `quality.nonconformance.transitioned` | `fp.quality.events` |

### Message Envelope Format

All messages share the same envelope structure (the JSONB payload stored in `outbox_events.payload`):

```json
{
  "event_id": "<uuid>",
  "event_type": "machine.state.changed",
  "occurred_at": "<ISO8601>",
  "source_service": "production-machine-service",
  "schema_version": "1.0",
  "payload": { ... domain fields ... }
}
```

This envelope is defined in `packages/fp-events/fp_events/envelope.py` as the frozen Pydantic model `EventEnvelope`. The `build_envelope()` helper constructs it from a payload Pydantic model using `model_dump(mode="json")`.

### Consumer Subscription Matching

The binding key `machine.#` on `fp.intelligence.machine` means S3 receives ALL machine events (state changes plus downtime start/end). The binding key `machine.downtime.#` on `fp.incident.downtime` means S4 receives only downtime events (not state changes). This is intentional: S4 only needs to create incidents for downtime, not for every state change.

---

## 6. Transactional Outbox Pattern

### Why It Exists

The core problem: after writing business data to the database, the service needs to publish a message to RabbitMQ. If the publish happens in the same request handler after the DB commit, a crash between the commit and the publish means the message is lost forever. The transactional outbox solves this by writing the message intent into the same database transaction as the business data, then having a separate background worker (the relay) publish it to RabbitMQ.

### Implementation in S1

**File:** `services/production-machine-service/app/api/machine_events.py`
**Function:** `ingest_machine_event(body, db)`

All of the following writes happen in a single SQLAlchemy `AsyncSession` and are committed in a single call to `await db.commit()`:

1. INSERT into `machine_events` (the raw immutable event record)
2. UPSERT into `machine_states` (the current state snapshot)
3. INSERT/UPDATE `downtime_periods` rows as needed
4. INSERT 1–3 rows into `outbox_events`:
   - Always: `machine.state.changed`
   - If transitioning into STOPPED/FAULT: `machine.downtime.started`
   - If transitioning out of STOPPED/FAULT: `machine.downtime.ended`

Because all four write groups share the same transaction, either everything commits or nothing does. The outbox row is the durable record of "this message must be published."

**File:** `services/production-machine-service/app/messaging/relay.py`
**Function:** `run_relay(session_factory, rabbitmq_url)` → `_relay_inner(...)` → `_poll_once(...)` → `_publish_event(...)`

The relay is started as an `asyncio.Task` during the FastAPI lifespan in `services/production-machine-service/app/main.py` via the `lifespan(app)` function.

Relay loop behavior:
1. `run_relay` is the outer reconnect loop — catches any exception, waits 5s, reconnects. `CancelledError` propagates immediately for graceful shutdown.
2. `_relay_inner` establishes the AMQP connection, enables publisher confirms, declares topology, then loops on `_poll_once` with a 2-second poll interval (`POLL_INTERVAL=2`).
3. `_poll_once` opens a DB session and runs: `SELECT ... FROM outbox_events WHERE status='PENDING' AND (next_attempt_at IS NULL OR next_attempt_at <= now()) FOR UPDATE SKIP LOCKED LIMIT 10`. The `FOR UPDATE SKIP LOCKED` prevents two relay instances from processing the same batch simultaneously.
4. `_publish_event` publishes the event JSON to the exchange with `delivery_mode=PERSISTENT` and `mandatory=True`, waits for the broker ACK, then marks the row `PUBLISHED`. If the broker returns the message as unroutable (`MessageProcessError`), the row is immediately marked `FAILED`. On any other exception, `attempts` is incremented and `next_attempt_at` is set using the retry delay ladder (5s → 30s → 120s → FAILED permanently after attempt 4).

### Implementation in S2

**File:** `services/quality-inspection-service/app/api/inspection.py`

Three functions write to the outbox:
- `submit_inspection_result` — adds `InspectionRecord` + `OutboxEvent(event_type="quality.inspection.completed")`
- `raise_nonconformance` — adds `NonconformanceRecord` + `OutboxEvent(event_type="quality.nonconformance.raised")`
- `transition_nonconformance` — mutates NC status fields + adds `OutboxEvent(event_type="quality.nonconformance.transitioned")`

The relay in `services/quality-inspection-service/app/messaging/relay.py` has identical behavior to S1's relay, publishing to exchange `fp.quality.events`.

### Outbox Table Design Detail

The `outbox_events` table stores the full message envelope as JSONB in the `payload` column. The `exchange` and `routing_key` columns are stored separately so the relay does not need to interpret the event type — it reads them directly. The `event_id` unique constraint provides natural deduplication if a relay crash causes a re-read of an already-published row.

---

## 7. Event Consumer Implementation

### S3 Consumer

**Files:**
- `services/operations-intelligence-service/app/messaging/consumer.py`
- `services/operations-intelligence-service/app/messaging/handlers.py`

**Startup:** `run_consumers(session_factory, rabbitmq_url)` is started as an `asyncio.Task` in `services/operations-intelligence-service/app/main.py` via `lifespan(app)`.

**Queue subscriptions:**

| Queue | Handler function | Event types handled |
|---|---|---|
| `fp.intelligence.machine` | dispatched by `event_type` | `machine.state.changed`, `machine.downtime.started`, `machine.downtime.ended` |
| `fp.intelligence.quality` | dispatched by `event_type` | `quality.inspection.completed` |

**Dispatch flow:**
1. `_consumers_inner` connects, declares topology, then spawns two `_consume_queue` coroutines (one per queue) concurrently with `asyncio.gather`.
2. `_consume_queue` processes messages in a loop. For each message: JSON-decode the envelope, look up `envelope["event_type"]` in the `HANDLERS` dict, call the handler inside a `session.begin()` transaction block.
3. Unknown event types are silently acked and discarded.
4. On handler exception: `_route_to_retry_or_dead(channel, message, queue_name, retry_count)` routes to the appropriate retry queue or DLQ.
5. `prefetch_count=10`

**Handler details:**

`handle_machine_state_changed(session, envelope)` in `handlers.py`:
- Calls `_guard_idempotency(session, event_id, event_type)` — returns True (skip) if already processed
- PostgreSQL UPSERT into `machine_status_snapshots` on conflict `(machine_id)` DO UPDATE: sets `current_state`, `state_entered_at` (from `payload["event_time"]`), `updated_at`

`handle_machine_downtime_started(session, envelope)` in `handlers.py`:
- Calls `_guard_idempotency`
- Inserts new `MachineDowntimeRecord` with `ended_at=NULL`, using `source_event_id = envelope["event_id"]`
- Extracts `downtime_reason_code` and `downtime_category` from payload (both optional)

`handle_machine_downtime_ended(session, envelope)` in `handlers.py`:
- Calls `_guard_idempotency`
- Finds the most recent open `MachineDowntimeRecord` for `machine_id` (WHERE `ended_at IS NULL`, ORDER BY `started_at DESC`, LIMIT 1, FOR UPDATE SKIP LOCKED)
- Sets `ended_at` to close the period
- Logs a warning if no open record found (graceful out-of-order delivery handling)

`handle_quality_inspection_completed(session, envelope)` in `handlers.py`:
- Calls `_guard_idempotency`
- Inserts one `ProductionCount` row
- `inspection_time` resolved with fallback chain: `payload["closed_at"]` → `payload["inspection_time"]` → `envelope["occurred_at"]`

`_guard_idempotency(session, event_id, event_type)` in `handlers.py`:
- Uses `pg_insert(ProcessedEvent).on_conflict_do_nothing(index_elements=["event_id"])`
- Returns `True` (already processed, skip) if `rowcount == 0`
- Both the guard INSERT and all subsequent writes happen in the same `session.begin()` transaction

### S4 Consumer

**Files:**
- `services/incident-corrective-action-service/app/messaging/consumer.py`
- `services/incident-corrective-action-service/app/messaging/handlers.py`

**Startup:** `run_consumers(session_factory, rabbitmq_url)` started in `lifespan(app)` in `services/incident-corrective-action-service/app/main.py`.

**Queue subscriptions:**

| Queue | Handler function | Event type |
|---|---|---|
| `fp.incident.downtime` | `handle_machine_downtime_started` | `machine.downtime.started` |
| `fp.incident.nc` | `handle_quality_nonconformance_raised` | `quality.nonconformance.raised` |

**Handler details:**

`handle_machine_downtime_started(session, envelope)` in `handlers.py`:
- Calls `_guard_idempotency(session, event_id, event_type)` on `processed_events`
- Calls `_build_idempotency_key(source_event_id, source_service)` → `"{source_event_id}:production-machine-service"`
- Inserts `Incident` via `pg_insert(Incident).on_conflict_do_nothing(index_elements=["idempotency_key"])` — silently skips if the incident was already created
- Incident fields: `incident_type=MACHINE_DOWNTIME`, `title="Machine downtime: {reason_code}"`, `severity=MINOR` (default), `machine_id`, `line_id`, `plant_id` from payload

`handle_quality_nonconformance_raised(session, envelope)` in `handlers.py`:
- Same idempotency pattern
- `_build_idempotency_key(nc_id, "quality-inspection-service")`
- Incident fields: `incident_type=QUALITY_NC`, `title="Nonconformance: {defect_code}"`, `severity` mapped directly from payload (defaults to `MINOR`)

**Two-layer idempotency for S4:**
- Layer 1: `processed_events` table prevents re-processing the same `event_id` (guards against consumer crash-restart)
- Layer 2: `incidents.idempotency_key` unique constraint prevents creating duplicate incidents (guards against the rare case where Layer 1 commits but the incident insert fails and retries)

---

## 8. Docker Compose Architecture

### Service Graph

```
                      ┌──────────────┐
                      │   postgres   │ ← healthcheck: pg_isready
                      └──────┬───────┘
                             │ (healthy)
          ┌──────────────────┼──────────────────┐
          │                  │                  │
   ┌──────▼──────┐    ┌──────▼──────┐    ┌──────▼──────┐
   │ production  │    │   quality   │    │ intelligence │
   │  service    │    │   service   │    │   service    │
   │  :8001      │    │  :8002      │    │  :8003       │
   └──────┬──────┘    └──────┬──────┘    └──────┬───────┘
          │                  │                  │
          └──────────────────┼──────────────────┘
                             │ (healthy)
                      ┌──────▼───────┐          ┌─────────────┐
                      │  rabbitmq    │          │  incident   │
                      │  :5672       │◄─────────│  service    │
                      │  :15672(mgmt)│          │  :8004      │
                      └──────────────┘          └─────────────┘
                                                       │
                      ┌───────────────────────────────-┘
                      ▼
              ┌───────────────┐    ┌───────────┐
              │   frontend    │    │  gateway  │
              │   :3000       │◄───│  :80      │
              └───────────────┘    └───────────┘
```

### Port Mapping

| Container | Host Port | Container Port | Purpose |
|---|---|---|---|
| `fp_postgres` | 5432 | 5432 | PostgreSQL |
| `fp_rabbitmq` | 5672 | 5672 | AMQP |
| `fp_rabbitmq` | 15672 | 15672 | RabbitMQ management UI |
| `fp_production` | 8001 | 8001 | S1 API |
| `fp_quality` | 8002 | 8002 | S2 API |
| `fp_intelligence` | 8003 | 8003 | S3 API |
| `fp_incident` | 8004 | 8004 | S4 API |
| `fp_gateway` | 80 | 80 | NGINX reverse proxy |
| `fp_frontend` | (none) | 3000 | Served through gateway only |

### Healthchecks

| Service | Command | Interval | Timeout | Retries | Start Period |
|---|---|---|---|---|---|
| postgres | `pg_isready -U postgres` | 10s | 5s | 5 | 20s |
| rabbitmq | `rabbitmq-diagnostics ping` | 15s | 10s | 5 | 30s |
| production-service | `curl -sf http://localhost:8001/health` | 15s | 5s | 3 | 30s |
| quality-service | `curl -sf http://localhost:8002/health` | 15s | 5s | 3 | 30s |
| intelligence-service | `curl -sf http://localhost:8003/health` | 15s | 5s | 3 | 30s |
| incident-service | `curl -sf http://localhost:8004/health` | 15s | 5s | 3 | 30s |

All four application services declare `depends_on: postgres: condition: service_healthy` and `rabbitmq: condition: service_healthy`.

### Named Volumes

| Volume | Mounted in | Path |
|---|---|---|
| `postgres_data` | `fp_postgres` | `/var/lib/postgresql/data` |
| `rabbitmq_data` | `fp_rabbitmq` | `/var/lib/rabbitmq` |

### Dev Overrides (`docker-compose.override.yml`)

Each application service gets:
- Volume mount: `./services/<service-name>:/app` (hot-reload source)
- Volume mount: `./packages/fp-events:/tmp/fp-events` (shared package)
- Command override: `uvicorn app.main:app --reload --host 0.0.0.0 --port 800X`

### Database Init Script

`scripts/init-databases.sh` runs once on fresh volume via `docker-entrypoint-initdb.d`. It creates:
- Databases: `production_db`, `quality_db`, `intelligence_db`, `incident_db`
- Users with LOGIN: `production_user`, `quality_user`, `intelligence_user`, `incident_user`
- Grants: `ALL PRIVILEGES ON DATABASE <db>` to its user, `REVOKE CONNECT FROM PUBLIC` on each DB
- Schema grants per DB: `ALL ON SCHEMA public`, `ALTER DEFAULT PRIVILEGES` for tables and sequences

---

## 9. Kubernetes Architecture

### Namespace

All resources are in namespace `factorypulse` (`k8s/namespace.yaml`).

### Secrets and ConfigMap

**Secret** `factorypulse-secrets` (`k8s/secret.yaml`, type Opaque):
- `POSTGRES_ADMIN_PASSWORD`
- `PRODUCTION_DB_PASSWORD`
- `QUALITY_DB_PASSWORD`
- `INTELLIGENCE_DB_PASSWORD`
- `INCIDENT_DB_PASSWORD`
- `RABBITMQ_PASSWORD`

**ConfigMap** `factorypulse-config` (`k8s/configmap.yaml`):
- `RABBITMQ_HOST=rabbitmq`
- `RABBITMQ_PORT=5672`
- `RABBITMQ_USER=fp_rabbit`
- `POSTGRES_HOST=postgres`
- `POSTGRES_PORT=5432`
- `LOG_LEVEL=INFO`

### PVCs

| Name | File | Access Mode | Size |
|---|---|---|---|
| `postgres-pvc` | `k8s/postgresql/pvc.yaml` | ReadWriteOnce | 2Gi |
| `rabbitmq-pvc` | `k8s/rabbitmq/pvc.yaml` | ReadWriteOnce | 1Gi |

### Deployments and Services

| Component | Replicas | Strategy | Service Type | Ports | Manifests |
|---|---|---|---|---|---|
| postgres | 1 | Recreate | ClusterIP | 5432 | `k8s/postgresql/` |
| rabbitmq | 1 | RollingUpdate | NodePort | 5672 (AMQP), 15672 (nodePort 30672) | `k8s/rabbitmq/` |
| gateway | 1 | RollingUpdate | NodePort | 80 (nodePort 30080) | `k8s/gateway/` |
| production-service | 1 | RollingUpdate | ClusterIP | 8001 | `k8s/production-service/` |

Note: quality-service, intelligence-service, incident-service, and frontend do not have K8s manifests in the repo. Only production-service is fully manifested beyond the infrastructure components.

### Resource Limits and Probes

**postgres:**
- Requests: 100m CPU, 256Mi memory; Limits: 500m CPU, 512Mi memory
- Liveness: `pg_isready -U postgres`, initialDelay 30s, period 10s
- Readiness: `pg_isready -U postgres`, initialDelay 5s, period 5s

**rabbitmq:**
- Requests: 100m CPU, 256Mi memory; Limits: 500m CPU, 512Mi memory
- Liveness: `rabbitmq-diagnostics ping`, initialDelay 30s, period 30s
- Readiness: `rabbitmq-diagnostics check_port_connectivity`, initialDelay 10s, period 10s

**gateway:**
- Requests: 50m CPU, 64Mi memory; Limits: 200m CPU, 128Mi memory
- Liveness: HTTP GET `/gateway/health` port 80, initialDelay 5s, period 10s
- Readiness: HTTP GET `/gateway/health` port 80, initialDelay 2s, period 5s

**production-service:**
- Requests: 100m CPU, 128Mi memory; Limits: 500m CPU, 256Mi memory
- Liveness: HTTP GET `/health` port 8001, initialDelay 30s, period 15s, failureThreshold 3
- Readiness: HTTP GET `/ready` port 8001, initialDelay 10s, period 5s, failureThreshold 3
- `imagePullPolicy: Never` (expects locally built image `shopfloor-production-service:latest`)

---

## 10. NGINX Gateway Routing

### Docker Compose: `gateway/nginx.conf`

The gateway listens on port 80 with `server_name _` (catch-all). It uses Docker's embedded DNS resolver `127.0.0.11` with `valid=5s ipv6=off`. The `set $upstream` variable pattern forces nginx to re-resolve hostnames on each request via the resolver — this prevents stale IPs after service restarts (a common Docker Compose issue).

```
Proxy timeouts: connect 10s, read 30s, send 10s
Headers forwarded: Host, X-Real-IP, X-Forwarded-For, X-Forwarded-Proto
```

**Location blocks and rewrites:**

| Location prefix | Upstream | Rewrite rule |
|---|---|---|
| `/api/production/` | `http://production-service:8001` | strips `/api/production/` → `/$1` |
| `/api/quality/` | `http://quality-service:8002` | strips `/api/quality/` → `/$1` |
| `/api/intelligence/` | `http://intelligence-service:8003` | strips `/api/intelligence/` → `/$1` |
| `/api/incidents/` | `http://incident-service:8004` | strips `/api/incidents/` → `/$1` |
| `/gateway/health` | (local, no proxy) | returns `{"status":"alive","component":"nginx-gateway"}` 200 |
| `/` (catch-all) | `http://frontend:3000` | no rewrite |

### How a Browser Request Flows

Example: user opens `OEEDashboard`, which calls `intelligenceApi.getLineOEE(lineId, params)`:

```
Browser
  → GET http://localhost/api/intelligence/analytics/lines/{lineId}/oee?...
  → NGINX (port 80) matches /api/intelligence/
  → resolves intelligence-service:8003 via Docker DNS 127.0.0.11
  → proxy_pass http://intelligence-service:8003/analytics/lines/{lineId}/oee?...
     (the /api/intelligence/ prefix is stripped by the rewrite rule)
  → S3 FastAPI handler: get_line_oee() in app/api/analytics.py
  → queries intelligence_db
  → returns OEEResponse JSON
  → NGINX passes response back to browser
```

Example: user loads the frontend SPA for the first time:

```
Browser
  → GET http://localhost/
  → NGINX catch-all / matches
  → proxy_pass http://frontend:3000/
  → frontend NGINX (port 3000) serves /usr/share/nginx/html/index.html
  → browser receives index.html, loads main.js bundle
```

Example: browser navigates to `/incidents/abc-123` (client-side route, no server file):

```
Browser (after initial load)
  → React Router handles /incidents/abc-123 client-side
  → renders IncidentDetail page
  → page calls incidentsApi.get("abc-123")
  → GET http://localhost/api/incidents/incidents/abc-123
  → NGINX matches /api/incidents/
  → proxy_pass http://incident-service:8004/incidents/abc-123
  → S4 FastAPI handler: get_incident()
```

If the user refreshes at `/incidents/abc-123` (server round-trip):

```
Browser
  → GET http://localhost/incidents/abc-123
  → NGINX catch-all / (not matching any /api/ prefix)
  → proxy_pass http://frontend:3000/incidents/abc-123
  → frontend NGINX: try_files $uri $uri/ /index.html
  → no file exists at that path → serves index.html
  → React app boots, React Router reads /incidents/abc-123, renders IncidentDetail
```

### K8s Gateway Difference

`k8s/gateway/configmap.yaml` has the same location block structure but omits the `resolver` directive and uses direct `proxy_pass` with literal hostnames rather than the `set $upstream` variable pattern. This works in Kubernetes because kube-dns resolves service names at startup, and K8s restarts pods rather than changing IPs of existing ones.

---

## 11. Workflow Traces

### Workflow A: Machine Fault

**Scenario:** An operator uses the Simulator page to put a machine into FAULT state with a reason code.

---

**Step 1 — UI: Simulator page sends the event**

File: `frontend/src/pages/Simulator.tsx`
Function: `sendDowntimeStarted()` (which forces `new_state=FAULT`)

The Simulator calls:
```
frontend/src/api/production.ts → productionApi.ingestEvent(body)
```

HTTP request:
```
POST /api/production/machine-events
Body: {
  "event_id": "<uuid>",
  "machine_id": "<uuid>",
  "line_id": "<uuid>",
  "plant_id": "<uuid>",
  "new_state": "FAULT",
  "event_time": "<ISO8601>",
  "downtime_reason_code": "MECH-001",
  "downtime_category": "MECHANICAL"
}
```

NGINX strips `/api/production/` and forwards to `http://production-service:8001/machine-events`.

---

**Step 2 — S1: Ingest the event**

File: `services/production-machine-service/app/api/machine_events.py`
Function: `ingest_machine_event(body, db)`

Idempotency check (Layer 1):
- `INSERT INTO machine_events (id=body.event_id, ...) ON CONFLICT (id) DO NOTHING`
- If `rowcount == 0`: event already exists → return current state immediately

If new event (rowcount == 1):

Ordering check (Layer 2):
- `SELECT machine_states FOR UPDATE` where `machine_id = body.machine_id`
- Call `_is_newer(incoming, state, incoming_created_at)`:
  - Compare `event_time` (later wins)
  - Tiebreak: `created_at` (later wins)
  - Tiebreak: lexicographic `event_id` string (higher wins)
- If not newer: commit and return current state without further writes

If newer, within the **same transaction** (`await db.commit()` called once at the end):

**DB tables written (atomic transaction):**

| Table | Operation | Details |
|---|---|---|
| `machine_events` | INSERT | raw event record (already inserted above) |
| `machine_states` | UPSERT | sets `current_state=FAULT`, `last_applied_event_id`, `state_entered_at` |
| `downtime_periods` | SELECT FOR UPDATE | find open period (if any) for STOPPED→FAULT transition |
| `downtime_periods` | INSERT | new open period: `started_at=event_time`, `ended_at=NULL`, `start_event_id=body.event_id` |
| `machine_severity_config` | SELECT | lookup `reason_code=MECH-001` to get `severity` |
| `downtime_periods` | UPDATE | set `severity` on the new period (best-effort) |
| `outbox_events` | INSERT | `machine.state.changed` event |
| `outbox_events` | INSERT | `machine.downtime.started` event |

Response: HTTP 201 with `downtime_period_opened=True`, `current_state=FAULT`

---

**Step 3 — S1 Outbox Relay: publish to RabbitMQ**

File: `services/production-machine-service/app/messaging/relay.py`
Functions: `run_relay` → `_relay_inner` → `_poll_once` → `_publish_event`

Poll (every 2s):
```sql
SELECT * FROM outbox_events
WHERE status='PENDING'
  AND (next_attempt_at IS NULL OR next_attempt_at <= now())
FOR UPDATE SKIP LOCKED
LIMIT 10
```

For each outbox row, `_publish_event` publishes the JSONB payload to:

**Message 1:**
```
Exchange: fp.machine.events
Routing key: machine.state.changed
Payload envelope event_type: machine.state.changed
```

**Message 2:**
```
Exchange: fp.machine.events
Routing key: machine.downtime.started
Payload envelope event_type: machine.downtime.started
```

Both messages: `delivery_mode=PERSISTENT`, `mandatory=True`, publisher confirms enabled.
On broker ACK: row marked `PUBLISHED`.

---

**Step 4 — S3 Consumer: update analytics**

File: `services/operations-intelligence-service/app/messaging/consumer.py`
Queue: `fp.intelligence.machine` (binding key `machine.#` — receives both messages)

For `machine.state.changed`:
- File: `services/operations-intelligence-service/app/messaging/handlers.py`
- Function: `handle_machine_state_changed(session, envelope)`
- `_guard_idempotency(session, event_id, "machine.state.changed")` → inserts into `processed_events`
- UPSERT into `machine_status_snapshots`: sets `current_state=FAULT`, `state_entered_at`

For `machine.downtime.started`:
- Function: `handle_machine_downtime_started(session, envelope)`
- `_guard_idempotency(session, event_id, "machine.downtime.started")`
- INSERT into `machine_downtime_records`: `ended_at=NULL`, `source_event_id=envelope["event_id"]`

**DB tables written (S3):**

| Table | Operation |
|---|---|
| `processed_events` | INSERT (idempotency guard) |
| `machine_status_snapshots` | UPSERT (current_state=FAULT) |
| `processed_events` | INSERT (second event) |
| `machine_downtime_records` | INSERT (new open period) |

---

**Step 5 — S4 Consumer: create incident**

File: `services/incident-corrective-action-service/app/messaging/consumer.py`
Queue: `fp.incident.downtime` (binding key `machine.downtime.#` — receives `machine.downtime.started`)

Does NOT receive `machine.state.changed` (binding key doesn't match).

Function: `handle_machine_downtime_started(session, envelope)` in `services/incident-corrective-action-service/app/messaging/handlers.py`

- `_guard_idempotency(session, event_id, event_type)` → inserts into `processed_events`
- `_build_idempotency_key(source_event_id, "production-machine-service")` → `"{event_id}:production-machine-service"`
- `pg_insert(Incident).on_conflict_do_nothing(index_elements=["idempotency_key"])`
- If new: INSERT into `incidents` with `incident_type=MACHINE_DOWNTIME`, `title="Machine downtime: MECH-001"`, `severity=MINOR`, `status=OPEN`

**DB tables written (S4):**

| Table | Operation |
|---|---|
| `processed_events` | INSERT (idempotency guard) |
| `incidents` | INSERT (new OPEN incident) |

---

**Complete event flow summary for Workflow A:**

```
Simulator (browser)
  → productionApi.ingestEvent()
  → POST /api/production/machine-events
  → NGINX → production-service:8001
  → ingest_machine_event()
  → [DB transaction] machine_events INSERT
                     machine_states UPSERT
                     downtime_periods INSERT
                     outbox_events INSERT × 2
  ← HTTP 201 (downtime_period_opened=true)

[Background — S1 relay, every 2s]
  → _poll_once() reads outbox_events WHERE status=PENDING
  → _publish_event() → fp.machine.events / machine.state.changed
  → _publish_event() → fp.machine.events / machine.downtime.started
  → outbox_events rows marked PUBLISHED

[Async — S3 consumer, fp.intelligence.machine]
  → handle_machine_state_changed()
  → machine_status_snapshots UPSERT (current_state=FAULT)
  → handle_machine_downtime_started()
  → machine_downtime_records INSERT

[Async — S4 consumer, fp.incident.downtime]
  → handle_machine_downtime_started()
  → incidents INSERT (MACHINE_DOWNTIME, OPEN)
```

---

### Workflow B: Quality Inspection

**Scenario:** An operator creates an inspection batch, submits a result with nonconforming parts, raises a nonconformance, and S4 auto-creates an incident.

---

**Step 1 — UI: Create an inspection batch**

File: `frontend/src/pages/quality/InspectionBatches.tsx`
API call: `qualityApi.createBatch(body)` in `frontend/src/api/quality.ts`

```
POST /api/quality/inspection-batches
Body: { work_order_id, machine_id, line_id, plant_id }
```

NGINX: strips `/api/quality/` → `http://quality-service:8002/inspection-batches`

File: `services/quality-inspection-service/app/api/inspection.py`
Function: `create_inspection_batch(body, db)`

**DB table written:**
| Table | Operation |
|---|---|
| `inspection_batches` | INSERT (status=OPEN, total_inspected=0) |

Response: HTTP 201 with `InspectionBatchResponse`

---

**Step 2 — UI: Submit an inspection result**

File: `frontend/src/pages/quality/BatchDetail.tsx`
API call: `qualityApi.submitResult(batchId, body)` in `frontend/src/api/quality.ts`
(auto-injects `inspection_time = new Date().toISOString()`)

```
POST /api/quality/inspection-batches/{batch_id}/results
Body: { inspected_quantity: 100, conforming_quantity: 90, nonconforming_quantity: 10, inspection_time }
```

NGINX: `http://quality-service:8002/inspection-batches/{batch_id}/results`

File: `services/quality-inspection-service/app/api/inspection.py`
Function: `submit_inspection_result(batch_id, body, db)`

Pydantic validates: `inspected_quantity == conforming_quantity + nonconforming_quantity` (model_validator). DB enforces the same with `ck_inspection_records_quantity_sum`.

Checks: batch must be OPEN (409 if CLOSED).

Within the **same transaction**:

**DB tables written:**
| Table | Operation | Details |
|---|---|---|
| `inspection_records` | INSERT | quantities stored |
| `inspection_batches` | UPDATE | total_inspected += 100, total_conforming += 90, total_nonconforming += 10 |
| `outbox_events` | INSERT | event_type=`quality.inspection.completed` |

Response: HTTP 201 with `InspectionRecordResponse` (including the `inspection_record_id`)

---

**Step 3 — UI: Raise a nonconformance**

File: `frontend/src/pages/quality/BatchDetail.tsx` (or Simulator)
API call: `qualityApi.raiseNc(inspectionRecordId, body)` in `frontend/src/api/quality.ts`
(auto-injects `detected_at = new Date().toISOString()`)

```
POST /api/quality/nonconformances/inspection-records/{record_id}
Body: { defect_code: "DIM-001", defect_category: "DIMENSIONAL", severity: "MAJOR", quantity_affected: 5, detected_at }
```

NGINX: `http://quality-service:8002/nonconformances/inspection-records/{record_id}`

File: `services/quality-inspection-service/app/api/inspection.py`
Function: `raise_nonconformance(record_id, body, db)`

Checks: `inspection_record` must exist (404 if not).

Within the **same transaction**:

**DB tables written:**
| Table | Operation | Details |
|---|---|---|
| `nonconformance_records` | INSERT | defect_code, severity=MAJOR, status=OPEN |
| `outbox_events` | INSERT | event_type=`quality.nonconformance.raised` |

Response: HTTP 201 with `NonconformanceResponse`

---

**Step 4 — S2 Outbox Relay: publish to RabbitMQ**

File: `services/quality-inspection-service/app/messaging/relay.py`
Functions: `run_relay` → `_relay_inner` → `_poll_once` → `_publish_event`

Two messages published (from steps 2 and 3):

**Message 1:**
```
Exchange: fp.quality.events
Routing key: quality.inspection.completed
```

**Message 2:**
```
Exchange: fp.quality.events
Routing key: quality.nonconformance.raised
```

---

**Step 5 — S3 Consumer: record production count**

Queue: `fp.intelligence.quality` (binding key `quality.#` — receives both messages)

For `quality.inspection.completed`:
- Function: `handle_quality_inspection_completed(session, envelope)` in `services/operations-intelligence-service/app/messaging/handlers.py`
- `_guard_idempotency(session, event_id, event_type)`
- INSERT into `production_counts`
- `inspection_time` from `payload["inspection_time"]` (fallback chain)

S3 does NOT have a handler for `quality.nonconformance.raised` — it acks and discards it silently.

**DB tables written (S3):**
| Table | Operation |
|---|---|
| `processed_events` | INSERT (guard) |
| `production_counts` | INSERT |

---

**Step 6 — S4 Consumer: create NC incident**

Queue: `fp.incident.nc` (binding key `quality.nonconformance.#` — receives `quality.nonconformance.raised`)

Does NOT receive `quality.inspection.completed` (binding key doesn't match).

Function: `handle_quality_nonconformance_raised(session, envelope)` in `services/incident-corrective-action-service/app/messaging/handlers.py`

- `_guard_idempotency(session, event_id, event_type)`
- `_build_idempotency_key(nc_id, "quality-inspection-service")`
- INSERT into `incidents` with `incident_type=QUALITY_NC`, `title="Nonconformance: DIM-001"`, `severity=MAJOR`

**DB tables written (S4):**
| Table | Operation |
|---|---|
| `processed_events` | INSERT (guard) |
| `incidents` | INSERT (QUALITY_NC, OPEN, severity=MAJOR) |

---

**Complete event flow summary for Workflow B:**

```
InspectionBatches page (browser)
  → qualityApi.createBatch()
  → POST /api/quality/inspection-batches
  → create_inspection_batch()
  → inspection_batches INSERT

BatchDetail page (browser)
  → qualityApi.submitResult()
  → POST /api/quality/inspection-batches/{id}/results
  → submit_inspection_result()
  → [DB transaction] inspection_records INSERT
                     inspection_batches UPDATE (totals)
                     outbox_events INSERT (quality.inspection.completed)

  → qualityApi.raiseNc()
  → POST /api/quality/nonconformances/inspection-records/{id}
  → raise_nonconformance()
  → [DB transaction] nonconformance_records INSERT
                     outbox_events INSERT (quality.nonconformance.raised)

[Background — S2 relay]
  → fp.quality.events / quality.inspection.completed
  → fp.quality.events / quality.nonconformance.raised

[Async — S3 consumer, fp.intelligence.quality]
  → handle_quality_inspection_completed()
  → production_counts INSERT

[Async — S4 consumer, fp.incident.nc]
  → handle_quality_nonconformance_raised()
  → incidents INSERT (QUALITY_NC, OPEN, severity=MAJOR)
```

---

### Workflow C: Incident Resolution

**Scenario:** An incident (auto-created by Workflow A or B) is worked through the full lifecycle: assign → investigate → corrective action → complete CA → resolve → close.

---

**Step 1 — UI: View the incident list**

File: `frontend/src/pages/incidents/IncidentList.tsx`
API call: `incidentsApi.list(filterParams)` via `usePolling(10000)`

```
GET /api/incidents/incidents?status=OPEN&page=1&page_size=20
```

File: `services/incident-corrective-action-service/app/api/incidents.py`
Function: `list_incidents(status, incident_type, machine_id, line_id, page, page_size, db)`

**DB tables read (S4):**
| Table | Operation |
|---|---|
| `incidents` | SELECT with filters + pagination |

---

**Step 2 — UI: Open the incident detail**

File: `frontend/src/pages/incidents/IncidentDetail.tsx`
Three parallel API calls on mount:
- `incidentsApi.get(incidentId)` → `GET /api/incidents/incidents/{id}`
- `incidentsApi.listCAs(incidentId)` → `GET /api/incidents/incidents/{id}/corrective-actions`
- `incidentsApi.getAuditHistory(incidentId)` → `GET /api/incidents/incidents/{id}/audit-history`

Functions in `services/incident-corrective-action-service/app/api/incidents.py`:
- `get_incident(incident_id, db)` — reads `incidents`
- `list_corrective_actions(incident_id, db)` — reads `corrective_actions` ordered by `created_at`
- `get_audit_history(incident_id, db)` — reads `incident_audit_history` ordered by `timestamp ASC`

---

**Step 3 — UI: Assign the incident**

User clicks "Assign" in `IncidentDetail`, enters an assignee name, submits.

API call: `incidentsApi.assign(incidentId, assignedTo, actor)` in `frontend/src/api/incidents.ts`

```
POST /api/incidents/incidents/{id}/assign
Body: { assigned_to: "ops-lead", actor: "current-user" }
```

Function: `assign_incident(incident_id, body, db)` in `services/incident-corrective-action-service/app/api/incidents.py`

- Loads `Incident` by id (404 if not found)
- Sets `incident.assigned_to = body.assigned_to`
- Calls `_add_audit(session, incident, action="ASSIGNMENT", old_value=prev_assignee, new_value=body.assigned_to, actor=body.actor)`

**DB tables written (S4):**
| Table | Operation | Details |
|---|---|---|
| `incidents` | UPDATE | `assigned_to` set |
| `incident_audit_history` | INSERT | action=`ASSIGNMENT` |

---

**Step 4 — UI: Transition to INVESTIGATING**

API call: `incidentsApi.transition(incidentId, "INVESTIGATING", actor)` in `frontend/src/api/incidents.ts`

```
POST /api/incidents/incidents/{id}/transition
Body: { target_status: "INVESTIGATING", actor: "ops-lead" }
```

Function: `transition_incident(incident_id, body, db)` in `services/incident-corrective-action-service/app/api/incidents.py`

- Loads `Incident`
- Checks `INCIDENT_VALID_TRANSITIONS[incident.status]` — `OPEN` can transition to `INVESTIGATING` (422 otherwise)
- Sets `incident.status = "INVESTIGATING"`
- Does NOT set `resolved_at` or `closed_at` (those are set only on RESOLVED and CLOSED)
- Calls `_add_audit(session, incident, action="STATUS_TRANSITION", old_value="OPEN", new_value="INVESTIGATING", actor=body.actor)`
- If `body.notes` provided: calls `_add_audit(..., action="NOTES", new_value=notes)`

**DB tables written (S4):**
| Table | Operation | Details |
|---|---|---|
| `incidents` | UPDATE | `status=INVESTIGATING`, `updated_at=now()` |
| `incident_audit_history` | INSERT | action=`STATUS_TRANSITION`, old=`OPEN`, new=`INVESTIGATING` |

---

**Step 5 — UI: Add a corrective action**

API call: `incidentsApi.createCA(incidentId, body)` in `frontend/src/api/incidents.ts`

```
POST /api/incidents/incidents/{id}/corrective-actions
Body: { action_type: "REPAIR", description: "Replace hydraulic seal", assigned_to: "maint-tech" }
```

Function: `create_corrective_action(incident_id, body, db)` in `services/incident-corrective-action-service/app/api/incidents.py`

- Loads `Incident` (404 if not found)
- Checks `incident.status != 'CLOSED'` (409 if CLOSED)
- Creates `CorrectiveAction(incident_id=..., status="OPEN", ...)`
- Calls `_add_audit(session, incident, action="CORRECTIVE_ACTION_ADDED", new_value=str(ca.id))`

**DB tables written (S4):**
| Table | Operation | Details |
|---|---|---|
| `corrective_actions` | INSERT | status=OPEN |
| `incident_audit_history` | INSERT | action=`CORRECTIVE_ACTION_ADDED`, new_value=ca_id |

Response: HTTP 201 with `CorrectiveActionResponse`

---

**Step 6 — UI: Complete the corrective action**

API call: `incidentsApi.completeCA(incidentId, caId, actor)` in `frontend/src/api/incidents.ts`

```
POST /api/incidents/incidents/{id}/corrective-actions/{ca_id}/complete
Body: { actor: "maint-tech" }
```

Function: `complete_corrective_action(incident_id, ca_id, body, db)` in `services/incident-corrective-action-service/app/api/incidents.py`

- Loads `CorrectiveAction` by `(incident_id, ca_id)` (404 if not found)
- Checks `ca.status == "OPEN"` (409 if not OPEN, includes current status in message)
- Sets `ca.status = "COMPLETED"`, `ca.completed_at = now()`
- Calls `_add_audit(session, incident, action="CORRECTIVE_ACTION_COMPLETED", old_value="OPEN", new_value="COMPLETED", actor=body.actor)`

**DB tables written (S4):**
| Table | Operation | Details |
|---|---|---|
| `corrective_actions` | UPDATE | `status=COMPLETED`, `completed_at=now()` |
| `incident_audit_history` | INSERT | action=`CORRECTIVE_ACTION_COMPLETED` |

---

**Step 7 — UI: Transition to RESOLVED**

```
POST /api/incidents/incidents/{id}/transition
Body: { target_status: "RESOLVED", actor: "ops-lead" }
```

Function: `transition_incident(incident_id, body, db)`

- `INCIDENT_VALID_TRANSITIONS["INVESTIGATING"] == {"RESOLVED"}`
- Sets `incident.status = "RESOLVED"`, `incident.resolved_at = now()`
- Calls `_add_audit(..., action="STATUS_TRANSITION", old_value="INVESTIGATING", new_value="RESOLVED")`

**DB tables written (S4):**
| Table | Operation |
|---|---|
| `incidents` | UPDATE (status=RESOLVED, resolved_at=now()) |
| `incident_audit_history` | INSERT |

---

**Step 8 — UI: Transition to CLOSED**

```
POST /api/incidents/incidents/{id}/transition
Body: { target_status: "CLOSED", actor: "ops-lead" }
```

Function: `transition_incident(incident_id, body, db)`

- `INCIDENT_VALID_TRANSITIONS["RESOLVED"] == {"CLOSED"}`
- Sets `incident.status = "CLOSED"`, `incident.closed_at = now()`
- Calls `_add_audit(..., action="STATUS_TRANSITION", old_value="RESOLVED", new_value="CLOSED")`

After CLOSED: `INCIDENT_VALID_TRANSITIONS["CLOSED"] == {}` — no further transitions possible. Attempting one returns HTTP 422 with the detail "Cannot transition from CLOSED".

---

**Step 9 — UI: View audit history**

API call: `incidentsApi.getAuditHistory(incidentId)`

```
GET /api/incidents/incidents/{id}/audit-history
```

Function: `get_audit_history(incident_id, db)`

Returns all `incident_audit_history` rows for this incident, ordered by `timestamp ASC`.

For this workflow, the audit trail would contain (in order):
| action | old_value | new_value | actor |
|---|---|---|---|
| `ASSIGNMENT` | (previous or null) | `ops-lead` | current-user |
| `STATUS_TRANSITION` | `OPEN` | `INVESTIGATING` | ops-lead |
| `CORRECTIVE_ACTION_ADDED` | null | `{ca_uuid}` | null |
| `CORRECTIVE_ACTION_COMPLETED` | `OPEN` | `COMPLETED` | maint-tech |
| `STATUS_TRANSITION` | `INVESTIGATING` | `RESOLVED` | ops-lead |
| `STATUS_TRANSITION` | `RESOLVED` | `CLOSED` | ops-lead |

---

**Complete function call trace for Workflow C:**

```
IncidentList.tsx
  → usePolling(10000) → incidentsApi.list()
  → GET /api/incidents/incidents?...
  → list_incidents() [S4]
  → READ incidents

IncidentDetail.tsx (mount)
  → incidentsApi.get(id)         → get_incident()          → READ incidents
  → incidentsApi.listCAs(id)     → list_corrective_actions()→ READ corrective_actions
  → incidentsApi.getAuditHistory(id) → get_audit_history() → READ incident_audit_history

assign_incident() [S4]
  → WRITE incidents (assigned_to)
  → WRITE incident_audit_history (ASSIGNMENT)

transition_incident() OPEN→INVESTIGATING [S4]
  → WRITE incidents (status=INVESTIGATING)
  → WRITE incident_audit_history (STATUS_TRANSITION)

create_corrective_action() [S4]
  → WRITE corrective_actions (status=OPEN)
  → WRITE incident_audit_history (CORRECTIVE_ACTION_ADDED)

complete_corrective_action() [S4]
  → WRITE corrective_actions (status=COMPLETED, completed_at)
  → WRITE incident_audit_history (CORRECTIVE_ACTION_COMPLETED)

transition_incident() INVESTIGATING→RESOLVED [S4]
  → WRITE incidents (status=RESOLVED, resolved_at)
  → WRITE incident_audit_history (STATUS_TRANSITION)

transition_incident() RESOLVED→CLOSED [S4]
  → WRITE incidents (status=CLOSED, closed_at)
  → WRITE incident_audit_history (STATUS_TRANSITION)

get_audit_history() [S4]
  → READ incident_audit_history (all rows, ASC)
```

No RabbitMQ messages are published or consumed during Workflow C — it is entirely synchronous HTTP within S4.
