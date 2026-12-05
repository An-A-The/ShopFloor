# Shop Floor — Technical Project Reference

**Course:** Scalable Services  
**Project type:** Solo academic project  
**Repository root:** `Shop Floor/`  
**Document status:** Based on verified codebase, running containers, and live database state as of 2026-11-23.

---

## 1. Problem Statement

Modern manufacturing facilities generate continuous streams of data from machines, inspection stations, and shift operators. Without structured tooling, this data lives in disconnected silos: machine faults are noticed late, quality defects lack traceable corrective action, and Overall Equipment Effectiveness (OEE) is computed manually from spreadsheets after the fact.

Shop Floor addresses four specific operational problems:

1. **Machine visibility** — no real-time view of which machines are running, idle, stopped, or in fault.
2. **Quality traceability** — inspection results and nonconformances are not linked to corrective actions.
3. **Reactive incident management** — downtime and quality failures do not automatically trigger an incident workflow.
4. **OEE blindness** — availability, performance, and quality losses are not measured continuously per machine and per line.

The system models a manufacturing plant with production lines, machines, inspection stations, and an operations control team. It provides HTTP APIs for all four domains and a React SPA for human operators.

---

## 2. Functional Requirements (Implemented)

Every item below is grounded in a deployed API route or rendered frontend page.

### Production and Machine Management (S1 — `production-machine-service`)

| Feature | Endpoint |
|---|---|
| Create / list / get production lines | `POST /production-lines`, `GET /production-lines`, `GET /production-lines/{id}` |
| Create / list / get machines | `POST /machines`, `GET /machines`, `GET /machines/{id}` |
| Ingest machine state-change event | `POST /machine-events` |
| Get current state of a machine | `GET /machine-events/machines/{id}/state` |
| List downtime periods for a machine | `GET /machine-events/machines/{id}/downtime` |

The machine state machine tracks these states: `RUNNING`, `IDLE`, `STOPPED`, `FAULT`. Events with states in `{STOPPED, FAULT}` open a `DowntimePeriod` record; events with states in `{RUNNING, IDLE}` close any open period.

Idempotency is enforced at ingestion: if the same `event_id` (UUID) is submitted twice, the second request returns HTTP 201 with the same response body, and no duplicate database row is created (`INSERT … ON CONFLICT DO NOTHING`).

### Quality Inspection Lifecycle (S2 — `quality-inspection-service`)

| Feature | Endpoint |
|---|---|
| Create / list / get inspection batches | `POST /inspection-batches`, `GET /inspection-batches`, `GET /inspection-batches/{id}` |
| Submit inspection result to a batch | `POST /inspection-batches/{id}/results` |
| Close an inspection batch | `POST /inspection-batches/{id}/close` |
| Raise a nonconformance against an inspection record | `POST /nonconformances/inspection-records/{id}` |
| Get a nonconformance | `GET /nonconformances/{id}` |
| Advance NC lifecycle | `POST /nonconformances/{id}/transition` |
| List nonconformances | `GET /nonconformances` |

Nonconformance lifecycle: `OPEN` → `UNDER_REVIEW` → `DISPOSITIONED`. Terminal state has no allowed transitions. Valid disposition outcomes: `USE_AS_IS`, `REWORK`, `SCRAP`, `RETURN_TO_SUPPLIER`, `CONCESSION`.

### OEE Calculation and Analytics (S3 — `operations-intelligence-service`)

| Feature | Endpoint |
|---|---|
| Get latest machine status snapshot | `GET /analytics/machines/{id}/status` |
| Compute OEE for a machine over a time window | `GET /analytics/machines/{id}/oee` |
| Compute OEE for a production line | `GET /analytics/lines/{id}/oee` |
| Line-level dashboard: statuses + OEE + downtime summary | `GET /analytics/lines/{id}/dashboard` |
| List downtime records for a machine | `GET /analytics/machines/{id}/downtime` |

### Incident and Corrective Action Management (S4 — `incident-corrective-action-service`)

| Feature | Endpoint |
|---|---|
| List incidents (filterable by status, type, machine, line) | `GET /incidents` |
| Get incident by ID | `GET /incidents/{id}` |
| Transition incident status | `POST /incidents/{id}/transition` |
| Assign incident to a person | `POST /incidents/{id}/assign` |
| List corrective actions for an incident | `GET /incidents/{id}/corrective-actions` |
| Add a corrective action | `POST /incidents/{id}/corrective-actions` |
| Mark a corrective action as completed | `POST /incidents/{id}/corrective-actions/{ca_id}/complete` |
| Get audit history for an incident | `GET /incidents/{id}/audit-history` |

Incidents are auto-created by S4's RabbitMQ consumers — no manual creation endpoint exists.

### Event-Driven Propagation

S1 publishes `machine.state.changed`, `machine.downtime.started`, and `machine.downtime.ended` events via its transactional outbox. S2 publishes `quality.inspection.completed`, `quality.nonconformance.raised`, and `quality.nonconformance.transitioned`. S3 and S4 consume these events asynchronously to maintain their own read models.

### React Frontend

The SPA has the following pages (each with its own CSS module):

| URL path | Page | Backend services used |
|---|---|---|
| `/` | Dashboard — plant overview with KPI tiles | S1, S4 |
| `/production` | Production Lines list | S1 |
| `/production/lines/:lineId` | Machine List for a line | S1 |
| `/production/machines/:machineId` | Machine Detail | S1, S3 |
| `/quality/batches` | Inspection Batches list | S2 |
| `/quality/batches/:batchId` | Batch Detail | S2 |
| `/quality/nc` | Nonconformances list | S2 |
| `/intelligence/oee` | OEE Dashboard | S3 |
| `/intelligence/downtime` | Downtime Analytics | S3 |
| `/incidents` | Incident List | S4 |
| `/incidents/:incidentId` | Incident Detail with CA management | S4 |
| `/simulator` | Machine State Simulator — test UI for event injection | S1, S2 |

The Simulator page allows manual selection of a machine and production line from live data, then sends state-change events, downtime events, and inspection results directly to the service APIs. It logs responses in a scrollable event log.

### Infrastructure

- NGINX reverse proxy (gateway) routes `/api/production/`, `/api/quality/`, `/api/intelligence/`, `/api/incidents/` to the respective services, and all other paths to the frontend SPA.
- All four application services expose `/health` (liveness) and `/ready` (readiness + database connectivity check) endpoints.

---

## 3. Architecture — Four Microservices

### Summary Table

| Service | Port | Database | Publishes to | Consumes from |
|---|---|---|---|---|
| S1 production-machine-service | 8001 | `production_db` | `fp.machine.events` | — |
| S2 quality-inspection-service | 8002 | `quality_db` | `fp.quality.events` | — |
| S3 operations-intelligence-service | 8003 | `intelligence_db` | — | `fp.intelligence.machine`, `fp.intelligence.quality` |
| S4 incident-corrective-action-service | 8004 | `incident_db` | — | `fp.incident.downtime`, `fp.incident.nc` |

### S1 — Production and Machine Event Service

S1 owns the production line, machine, and machine-event domain. It is a pure command service: clients POST events, S1 persists them and updates the machine state atomically, opens or closes downtime period records within the same transaction, and writes one or more outbox events (also in the same transaction). An in-process asyncio task (`relay.py`) polls the outbox table every 2 seconds and publishes to RabbitMQ using publisher confirms. S1 never reads from RabbitMQ.

### S2 — Quality and Inspection Service

S2 owns inspection batches and nonconformance records. Each `POST /inspection-batches/{id}/results` increments batch aggregate counters and writes a `quality.inspection.completed` outbox event. Each `POST /nonconformances/inspection-records/{id}` writes a `quality.nonconformance.raised` event. The same relay pattern used in S1 runs identically in S2.

### S3 — Operations Intelligence Service

S3 is a pure read-model service. It has no outbox and no write-path for external clients. Its asyncio consumer receives events from two queues and upserts into local read-model tables: `machine_status_snapshots` (latest machine state) and `machine_downtime_records` (open/closed downtime windows) from S1 events; `production_counts` (inspected/conforming/nonconforming quantities) from S2 events. Its OEE API queries these tables and runs the computation on-demand, never pre-caching OEE values.

S3 also holds a `PRODUCTION_SERVICE_URL` configuration variable pointing to S1 (`http://production-service:8001`), but the OEE API endpoints accept `planned_production_time_seconds` and `ideal_cycle_time_seconds` as caller-supplied query parameters rather than fetching shift data from S1.

### S4 — Incident and Corrective Action Service

S4 is the workflow service. Its consumers auto-create incidents from S1's `machine.downtime.started` events and S2's `quality.nonconformance.raised` events using an idempotency key of `{source_event_id}:{source_service}`. Human operators then advance incidents through their lifecycle via the REST API, attach corrective actions, and close them out.

---

## 4. Database Schema Summary

All four databases live in a single PostgreSQL 16 instance, each in its own logical database with a dedicated role. The `scripts/init-databases.sh` script creates roles and databases at first container boot. Each service runs `alembic upgrade head` at startup via the shared `docker-entrypoint.sh` script before accepting traffic.

### `production_db` (owned by `production_user`)

| Table | Purpose |
|---|---|
| `production_lines` | Production line master records (name, plant_id, status, ideal_cycle_time_seconds) |
| `machines` | Machine master records (line_id, plant_id, type, serial_number, status) |
| `shifts` | Shift windows for a line (start/end time, break minutes) |
| `machine_events` | Append-only log of raw inbound state-change events — never mutated after insert |
| `machine_states` | Current state per machine (one row per machine, upserted on each event) |
| `downtime_periods` | Open/closed downtime windows derived from event pairs |
| `machine_severity_config` | Maps downtime reason codes to severity levels |
| `outbox_events` | Transactional outbox — PENDING events waiting to be relayed to RabbitMQ |
| `alembic_version` | Schema migration tracking |

**Key relationship:** `machines` → `production_lines` (FK). `machine_events` → `machines` (FK). `downtime_periods` → `machines` (FK), references `machine_events` by `start_event_id` / `end_event_id`.

### `quality_db` (owned by `quality_user`)

| Table | Purpose |
|---|---|
| `inspection_batches` | Batch container for one work order / machine (running totals of inspected/conforming/nonconforming counts) |
| `inspection_records` | Individual inspection result within a batch |
| `nonconformance_records` | A single nonconformance, with lifecycle status and disposition fields |
| `outbox_events` | Transactional outbox (identical schema to S1's outbox) |
| `alembic_version` | Schema migration tracking |

**Key relationship:** `inspection_records` → `inspection_batches` (FK). `nonconformance_records` → `inspection_records` (FK).

The quality service has a third migration (`0003_disposition_constraint.py`) adding a check constraint on `disposition_outcome` values.

### `intelligence_db` (owned by `intelligence_user`)

| Table | Purpose |
|---|---|
| `machine_status_snapshots` | Latest known state per machine (PK = machine_id, upserted on `machine.state.changed`) |
| `machine_downtime_records` | Mirrors downtime periods from `machine.downtime.started` / `machine.downtime.ended` events |
| `production_counts` | Per-event inspection quantity totals consumed from quality events |
| `processed_events` | Idempotency guard: event_ids already processed (prevents duplicate handling) |
| `alembic_version` | Schema migration tracking |

Composite indexes exist on `(machine_id, started_at)` and `(line_id, started_at)` for the downtime records, and on `(machine_id, inspection_time)` and `(line_id, inspection_time)` for production counts.

### `incident_db` (owned by `incident_user`)

| Table | Purpose |
|---|---|
| `incidents` | Incident master record with lifecycle status, source reference, and idempotency key |
| `corrective_actions` | Actions attached to an incident (CASCADE deleted with incident) |
| `incident_audit_history` | Immutable audit log of every status transition, assignment change, and CA action |
| `processed_events` | Idempotency guard (same pattern as S3) |
| `alembic_version` | Schema migration tracking |

The `incidents` table has a unique constraint on `idempotency_key` and check constraints on `status`, `severity`, and `incident_type` enforced at the database level.

---

## 5. Event-Driven Architecture

### Exchanges

| Exchange name | Type | Durable | Publisher |
|---|---|---|---|
| `fp.machine.events` | topic | yes | S1 |
| `fp.quality.events` | topic | yes | S2 |
| `fp.dead.letter` | direct | yes | system (via AMQP DLX) |

### Consumer Queues and Bindings

| Queue name | Bound to exchange | Routing key pattern | Consumed by |
|---|---|---|---|
| `fp.intelligence.machine` | `fp.machine.events` | `machine.#` | S3 |
| `fp.intelligence.quality` | `fp.quality.events` | `quality.#` | S3 |
| `fp.incident.downtime` | `fp.machine.events` | `machine.downtime.#` | S4 |
| `fp.incident.nc` | `fp.quality.events` | `quality.nonconformance.#` | S4 |

All queues are durable. Each queue has an `x-dead-letter-exchange` argument pointing to `fp.dead.letter` and an `x-dead-letter-routing-key` of `{queue_name}.dead`.

### Routing Keys Published

| Event type | Routing key | Published by |
|---|---|---|
| `machine.state.changed` | `machine.state.changed` | S1 |
| `machine.downtime.started` | `machine.downtime.started` | S1 |
| `machine.downtime.ended` | `machine.downtime.ended` | S1 |
| `quality.inspection.completed` | `quality.inspection.completed` | S2 |
| `quality.nonconformance.raised` | `quality.nonconformance.raised` | S2 |
| `quality.nonconformance.transitioned` | `quality.nonconformance.transitioned` | S2 |

### Retry Queue Pattern

For each consumer queue, three time-delayed retry queues are created at topology declaration time:

| Retry queue suffix | TTL | On expiry (dead-letter-routing-key) |
|---|---|---|
| `.retry.5s` | 5 000 ms | returns to main queue |
| `.retry.30s` | 30 000 ms | returns to main queue |
| `.retry.120s` | 120 000 ms | returns to main queue |

Each retry queue uses `x-message-ttl` for the delay and `x-dead-letter-routing-key` pointing back to the main queue name (routed via the default exchange). After 3 failed attempts, the message is forwarded to the `.dead` queue via `fp.dead.letter`.

**Example:** `fp.incident.downtime` has retry queues `fp.incident.downtime.retry.5s`, `fp.incident.downtime.retry.30s`, `fp.incident.downtime.retry.120s`, and dead queue `fp.incident.downtime.dead`.

The retry count is tracked in a custom AMQP message header `x-retry-count`. Routing decisions are made in the consumer's `_route_to_retry_or_dead()` function, not by RabbitMQ policy.

### Message Envelope Format

All events use the shared `fp-events` Pydantic package (installed as a local wheel in every service image):

```python
class EventEnvelope(BaseModel):
    event_id: UUID          # unique per event, used as AMQP message_id
    event_type: str         # e.g. "machine.state.changed"
    occurred_at: datetime   # UTC timestamp at time of creation
    source_service: str     # e.g. "production-machine-service"
    schema_version: str     # always "1.0" in this release
    payload: dict[str, Any] # domain-specific, varies by event_type
```

The envelope is serialised to JSON and published as the AMQP message body with `content_type: application/json` and `delivery_mode: PERSISTENT`. The `event_id` is set as the AMQP `message_id` property.

**Defined payload schemas** (in `fp_events` package):
- `MachineStateChangedPayload` — machine_id, line_id, plant_id, previous_state, new_state, event_time, operator_id
- `MachineDowntimeStartedPayload` — machine_id, line_id, plant_id, downtime_reason_code, downtime_category, event_time
- `MachineDowntimeEndedPayload` — machine_id, line_id, plant_id, downtime_start_event_id, event_time
- `QualityInspectionPayload` — inspection_id, work_order_id, machine_id, line_id, plant_id, quantities, inspection_time
- `NonconformanceRaisedPayload` — nc_id, inspection_id, work_order_id, machine_id, line_id, plant_id, defect_code, defect_category, severity, quantity_affected, detected_at

---

## 6. Transactional Outbox Pattern

### Which services use it

S1 and S2 each have an `outbox_events` table in their own database. S3 and S4 do not publish events; they consume and use a `processed_events` table as the consumer-side idempotency guard.

### How the outbox is written

The outbox write happens inside the same database transaction as the business operation. For example, in S1's `ingest_machine_event`:

1. The `MachineEvent` row is inserted.
2. The `MachineState` row is upserted.
3. If downtime opened or closed, the `DowntimePeriod` row is modified.
4. One `OutboxEvent` row for `machine.state.changed` is inserted.
5. If downtime was opened, a second `OutboxEvent` row for `machine.downtime.started` is inserted.
6. If downtime was closed, a second `OutboxEvent` row for `machine.downtime.ended` is inserted.
7. `await db.commit()` commits all of the above atomically.

If the commit fails, no outbox row exists and no event will be published. If the commit succeeds but the relay crashes before publishing, the PENDING row will be retried on next poll.

### Outbox table schema (`outbox_events`)

| Column | Type | Purpose |
|---|---|---|
| `id` | UUID PK | Row identifier |
| `event_id` | UUID UNIQUE | The business event UUID (used to deduplicate on re-publish) |
| `aggregate_type` | text | e.g. `"Machine"` |
| `aggregate_id` | UUID | e.g. the machine UUID |
| `event_type` | text | e.g. `"machine.state.changed"` |
| `exchange` | text | AMQP exchange name |
| `routing_key` | text | AMQP routing key |
| `payload` | JSONB | Full envelope JSON |
| `status` | text | `PENDING` / `PUBLISHED` / `FAILED` |
| `attempts` | integer | Retry counter |
| `next_attempt_at` | timestamptz | Null = eligible immediately |
| `published_at` | timestamptz | Set on success |
| `last_error` | text | Last exception message |

### Relay loop (`relay.py`)

The relay is an asyncio task launched at service startup via the FastAPI lifespan context. It runs a `while True` poll loop with:

- **Poll interval:** 2 seconds (`POLL_INTERVAL = 2`)
- **Batch size:** 10 rows per poll (`BATCH_SIZE = 10`)
- **Selection predicate:** `status = 'PENDING' AND (next_attempt_at IS NULL OR next_attempt_at <= now())`, ordered by `created_at`, with `SELECT … FOR UPDATE SKIP LOCKED` to avoid multiple relay instances competing (safe for future multi-process deployments).
- **Publishing:** uses aio-pika publisher confirms. A successful confirm sets `status = 'PUBLISHED'`.
- **Failure handling:** unroutable messages (no binding for the routing key) set `status = 'FAILED'` immediately. Transient errors increment `attempts` and set `next_attempt_at` to `now + delay` where the delay schedule is `{1: 5s, 2: 30s, 3: 120s}`. After 3 attempts, `status = 'FAILED'`.
- **Connection resilience:** an outer `while True` catches non-CancelledError exceptions and reconnects after 5 seconds.

### Consumer-side idempotency (`processed_events` in S3 and S4)

Before executing any handler logic, both S3 and S4 attempt an `INSERT INTO processed_events (event_id, event_type) … ON CONFLICT DO NOTHING`. If `rowcount == 0`, the event was already processed and the handler returns immediately. Because this insert is inside the same `session.begin()` transaction as the handler's writes, the idempotency record and the read-model update are committed atomically. Duplicate message delivery — which can occur during relay retries, service restarts, or RabbitMQ redelivery — is therefore safe.

---

## 7. OEE Calculation

OEE is computed on-demand in `services/operations-intelligence-service/app/oee.py`. No pre-aggregated OEE values are stored.

### Inputs

The OEE API endpoints accept these query parameters from the caller:

- `from_time`, `to_time` — the measurement window
- `planned_production_time_seconds` — the gross shift duration in seconds
- `break_time_seconds` (default 0) — scheduled break time to subtract
- `ideal_cycle_time_seconds` (optional) — ideal seconds per unit, required for performance calculation

Data is retrieved from the intelligence database:

- `total_downtime_seconds` — `SUM(EXTRACT(EPOCH FROM COALESCE(ended_at, NOW()) - started_at))` for downtime records with `started_at >= from_time AND started_at < to_time`
- `total_pieces` — `SUM(total_inspected)` from production counts in the window
- `good_pieces` — `SUM(total_conforming)` from production counts in the window

### Formula

```
planned_production_time (PPT) = planned_production_time_seconds - break_time_seconds
run_time = max(0, PPT - total_downtime_seconds)

Availability = run_time / PPT

Performance = min(1.0, (total_pieces × ideal_cycle_time_seconds) / run_time)
              — computed only if ideal_cycle_time_seconds is provided and total_pieces > 0

Quality = good_pieces / total_pieces
          — computed only if total_pieces > 0

OEE = Availability × Performance × Quality
      — computed only if Performance and Quality are both available
```

### `data_quality` field

| Value | Condition |
|---|---|
| `UNAVAILABLE` | `PPT <= 0` or `run_time <= 0` — no meaningful calculation possible |
| `PARTIAL` | Availability is calculated but Performance or Quality (or both) could not be calculated (missing `ideal_cycle_time_seconds` or zero `total_pieces`) |
| `FULL` | All three factors calculated; `oee` is a non-null float |

Line OEE (`GET /analytics/lines/{id}/oee`) aggregates quantities across all machines on the line before computing — it sums raw counts, it does not average individual machine OEE percentages.

---

## 8. Incident Lifecycle

### State Machine

```
OPEN → INVESTIGATING → RESOLVED → CLOSED
```

Defined in `app/models/incident.py`:

```python
INCIDENT_VALID_TRANSITIONS = {
    "OPEN":          {"INVESTIGATING"},
    "INVESTIGATING": {"RESOLVED"},
    "RESOLVED":      {"CLOSED"},
    "CLOSED":        set()          # terminal state
}
```

The API enforces these transitions with an HTTP 422 error if a caller attempts an invalid transition.

Side effects of transitions:
- `→ RESOLVED`: sets `resolved_at` timestamp
- `→ CLOSED`: sets `closed_at` timestamp

### Automatic Incident Creation

S4's RabbitMQ consumers create incidents without human intervention:

| Trigger event | Queue | Incident type | Default severity |
|---|---|---|---|
| `machine.downtime.started` | `fp.incident.downtime` | `MACHINE_DOWNTIME` | `MINOR` |
| `quality.nonconformance.raised` | `fp.incident.nc` | `QUALITY_NC` | Mapped from NC severity |

The idempotency key is `{source_event_id}:{source_service}`. The insert uses `ON CONFLICT DO NOTHING`, so if the same event arrives twice, only one incident is created.

For quality NCs, the severity from the `NonconformanceRaisedPayload` (`CRITICAL`, `MAJOR`, `MINOR`, `OBSERVATION`) is mapped directly to the incident severity.

### Corrective Actions

Corrective actions are attached to an incident. Valid statuses: `OPEN`, `COMPLETED`, `CANCELLED`. Actions cannot be added to a `CLOSED` incident (HTTP 409). The `complete` endpoint marks a CA as `COMPLETED` with a timestamp and writes an audit entry.

### Audit History

Every state transition (`STATUS_TRANSITION`), assignment change (`ASSIGNMENT`), corrective action addition (`CORRECTIVE_ACTION_ADDED`), corrective action completion (`CORRECTIVE_ACTION_COMPLETED`), and optional notes are recorded in `incident_audit_history` as immutable rows. The `GET /incidents/{id}/audit-history` endpoint returns these in timestamp order.

---

## 9. Technology Stack Justification

| Technology | Version | Justification |
|---|---|---|
| Python 3.12 | 3.12 | Native `asyncio` for concurrent I/O-bound workloads (DB + message broker simultaneously); type alias improvements and better dataclass ergonomics; standard choice for FastAPI ecosystem |
| FastAPI | ≥ 0.115 | Async-first HTTP framework; automatic OpenAPI schema generation from Pydantic models reduces manual documentation; Depends() injection makes database session handling clean |
| Pydantic v2 | ≥ 2.8 | Schema validation with Rust-compiled core; `model_validate(obj, from_attributes=True)` maps SQLAlchemy ORM objects to response schemas without manual field copying |
| PostgreSQL 16 | 16-alpine | ACID transactions required for the outbox pattern — the outbox row and business rows must commit together or not at all; `INSERT … ON CONFLICT DO NOTHING` natively supports idempotent upserts; `SELECT … FOR UPDATE SKIP LOCKED` enables batch polling without lock contention |
| SQLAlchemy 2 async + asyncpg | ≥ 2.0 / ≥ 0.29 | Async ORM with fully typed `Mapped[]` columns; asyncpg is a pure-Python async PostgreSQL driver with no synchronous fallbacks; `async_sessionmaker` integrates cleanly with FastAPI's `Depends()` |
| Alembic | ≥ 1.13 | Schema migration tool for SQLAlchemy; each service manages its own independent migration history; migrations run at container startup via the shared `docker-entrypoint.sh` before the application accepts traffic |
| RabbitMQ 3.13 | 3.13-management-alpine | AMQP protocol with durable queues and exchanges, publisher confirms, dead-letter exchanges, and per-queue TTL-based retry — all needed for the retry/DLQ pattern; built-in management UI on port 15672 for inspection during development |
| aio-pika | ≥ 9.4 | Fully async AMQP client for Python; `connect_robust()` handles reconnection automatically; publisher confirms ensure the relay knows whether a message was accepted; `queue.iterator()` async context manager integrates naturally with asyncio tasks |
| React 19 + TypeScript | React 19.3 / TS 7.0 | Component model maps cleanly to the per-domain page structure; TypeScript with `noUnusedLocals`, `noUnusedParameters`, and `erasableSyntaxOnly` enforces code quality at compile time |
| Vite 8 | 8.3 | Fast dev server with HMR; production build produces tree-shaken static assets served by NGINX |
| Recharts | 3.11 | Composable charting on top of React and SVG; used for OEE trend charts, downtime bar charts, and the OEE gauge in the intelligence pages |
| NGINX | 1.27-alpine | Reverse proxy for the gateway (URL-based routing to backend services) and static file server for the React SPA (with SPA fallback `try_files $uri /index.html`); two separate NGINX instances: one in `sf_gateway`, one in `sf_frontend` |
| Docker + Docker Compose | — | Reproducible multi-container environment with health-check-based startup ordering; `docker-compose.override.yml` provides hot-reload for all four Python services without rebuilding images |
| Kubernetes (Minikube) | — | Container orchestration layer for the academic submission; Deployments, Services, PersistentVolumeClaims, ConfigMaps, and Secrets are all defined; demonstrates production-deployment patterns even on a single-node cluster |

---

## 10. Non-Functional Characteristics (Implemented)

### Idempotent message processing

Both consumers (S3 and S4) insert a row into `processed_events` before executing handler logic. The insert uses `ON CONFLICT DO NOTHING`. If `rowcount == 0` the event is skipped. This guard is inside the same database transaction as the handler writes, making the idempotency check and the state change atomic.

S1's machine event ingestion is also idempotent at the HTTP level: `machine_events` uses `INSERT … ON CONFLICT DO NOTHING` on `id`. Duplicate event submissions return HTTP 201 with consistent response bodies.

### Restart tolerance

All services declare `restart: unless-stopped` in Docker Compose. The relay and consumer tasks each have a `while True` outer loop that catches non-CancelledError exceptions and sleeps 5 seconds before reconnecting, allowing services to recover from transient RabbitMQ or database unavailability without container restarts.

### Health and readiness endpoints

All four application services expose:
- `GET /health` → `{"status": "alive"}` — always returns 200 if the process is running (no I/O)
- `GET /ready` → `{"status": "ready", "database": "connected"}` — executes a lightweight database query; returns 503 if the database is unreachable

The gateway exposes `GET /gateway/health` → `{"status":"alive","component":"nginx-gateway"}` without proxying to any backend.

### Transactional atomicity

The outbox pattern ensures that either both the business state change and the event notification are committed to the database, or neither is. There is no code path where a machine state changes but no outbox event is written, or vice versa.

### TypeScript compilation strictness

`tsconfig.app.json` enables `noUnusedLocals`, `noUnusedParameters`, `erasableSyntaxOnly`, and `noFallthroughCasesInSwitch`. The build command is `tsc -b && vite build`, meaning TypeScript type errors fail the production build.

### Docker entrypoint migrations

The shared `scripts/docker-entrypoint.sh` runs `alembic upgrade head` before starting the application process. This ensures the database schema is always at the latest revision before the service begins accepting traffic.

---

## 11. Known Limitations

Based on the actual implementation — not aspirational statements.

| Limitation | Detail |
|---|---|
| No authentication or authorisation | All API endpoints are public. Any client can read or write any resource. |
| No Kubernetes init containers | Service pods crash-loop until PostgreSQL and RabbitMQ pass their readiness probes, then recover. The Docker Compose setup uses `depends_on: condition: service_healthy` which prevents this; Kubernetes does not. `kubectl get pods` shows 3 restarts for each application service after a fresh deployment. |
| Single-replica PostgreSQL | No streaming replication, no read replicas. A PostgreSQL pod crash causes data unavailability for all four services. |
| Single-replica RabbitMQ | No clustering. RabbitMQ has 22 restarts recorded in the Minikube deployment, and each restart causes all consumers to disconnect and reconnect. |
| In-process outbox polling | The relay polls the outbox table every 2 seconds inside the application process. PostgreSQL `LISTEN/NOTIFY` could reduce latency to near-zero without polling overhead. |
| No horizontal scaling tested | Multiple replicas of a service have not been tested. The `SELECT … FOR UPDATE SKIP LOCKED` in the relay is safe for horizontal scale-out in theory, but this has not been validated. |
| No HTTPS | All traffic is HTTP. The NGINX gateway does not terminate TLS. |
| No rate limiting | The gateway and service APIs have no rate limiting. |
| No mobile-optimised views | The React SPA uses CSS modules with fixed-width layouts. No responsive breakpoints for small screens. |
| No audit log export | The incident audit history is queryable via API but there is no export endpoint or pagination on the audit history endpoint. |
| `PRODUCTION_SERVICE_URL` unused in OEE | S3 is configured with `production_service_url` pointing to S1, but the OEE API accepts `planned_production_time_seconds` and `ideal_cycle_time_seconds` as caller-supplied parameters rather than fetching shift data from S1 automatically. |

---

## 12. Test Results

### Test counts (verified from source)

| Suite | File(s) | Test count | Framework |
|---|---|---|---|
| S1 unit — API | `production-machine-service/tests/test_api.py` | 16 | pytest-asyncio |
| S1 unit — schemas | `production-machine-service/tests/test_schemas.py` | 10 | pytest |
| S1 unit — health | `production-machine-service/tests/test_health.py` | 1 | pytest-asyncio |
| S2 unit — API | `quality-inspection-service/tests/test_api.py` | 9 | pytest-asyncio |
| S2 unit — schemas | `quality-inspection-service/tests/test_schemas.py` | 15 | pytest |
| S2 unit — health | `quality-inspection-service/tests/test_health.py` | 1 | pytest-asyncio |
| S3 unit — analytics | `operations-intelligence-service/tests/test_analytics.py` | 9 | pytest-asyncio |
| S3 unit — health | `operations-intelligence-service/tests/test_health.py` | 1 | pytest-asyncio |
| S4 unit — incidents | `incident-corrective-action-service/tests/test_incidents.py` | 9 | pytest-asyncio |
| S4 unit — health | `incident-corrective-action-service/tests/test_health.py` | 1 | pytest-asyncio |
| **Backend subtotal** | | **72** | |
| Frontend component | `frontend/src/test/components.test.tsx` | 14 | Vitest + Testing Library |
| E2E integration | `tests/test_e2e.py` | 7 | pytest-asyncio + httpx |
| **Total** | | **93** | |

### What each suite covers

**S1 unit tests** — schema validation for `MachineStateEventCreate` (valid/invalid inputs), API endpoint behaviour for production lines, machines, and machine events, idempotency on duplicate `event_id` submission, state machine logic (downtime opening/closing), error responses for missing resources.

**S2 unit tests** — schema validation for inspection and NC Pydantic models (all required fields, enum constraints, disposition outcome validation), API endpoint behaviour for batch creation, result submission, batch closure, NC creation and transition, error responses for closed batches and invalid lifecycle transitions.

**S3 unit tests** — OEE calculation logic via `compute_oee()` (FULL/PARTIAL/UNAVAILABLE paths, edge cases at zero pieces or zero runtime), analytics API responses, health endpoint.

**S4 unit tests** — incident transition validation (valid and invalid transitions), corrective action management, handler idempotency (`handle_machine_downtime_started` and `handle_quality_nonconformance_raised`), audit history creation, health endpoint.

**Frontend tests** — 5 common UI components: `StatusBadge` (machine states, incident statuses, severities, underscore replacement), `KPICard` (label/value rendering, icon, click handler), `ErrorMessage` (error display, retry button), `EmptyState` (default and custom titles), `LoadingSpinner` (default and custom labels).

**E2E tests** — 7 cross-service integration tests run against the live Docker Compose stack:
1. Machine state change propagates to S3 snapshot
2. FAULT event creates S3 downtime record and S4 incident (polls up to 20 seconds for async propagation)
3. Duplicate event delivery is idempotent (same `event_id` posted twice, single S3 record)
4. Quality NC creates S4 `QUALITY_NC` incident with correct severity
5. Incident full lifecycle: `OPEN → INVESTIGATING → RESOLVED → CLOSED` with corrective action and audit trail
6. S3 OEE API returns valid structure with correct `data_quality` field
7. S3 line dashboard returns machine statuses and OEE for a line

### Test suite limitations

- Backend unit tests use mocked `AsyncSession` objects — no real database is involved. Schema migration correctness is not tested by the unit suite.
- No frontend integration tests exist. The frontend tests cover only isolated component rendering.
- E2E tests require all 8 Docker Compose services to be running and healthy. They are not part of the per-service CI.
- No performance or load tests. The system has not been tested under sustained concurrent load.

---

## 13. Deployment Strategy

Two deployment modes are provided. Both use the same Docker images.

### Mode 1: Docker Compose (8-service stack)

```
docker compose up --build
```

Starts 8 containers on a single machine: `sf_postgres`, `sf_rabbitmq`, `sf_production`, `sf_quality`, `sf_intelligence`, `sf_incident`, `sf_frontend`, `sf_gateway`.

**Startup ordering** is enforced by `depends_on: condition: service_healthy` — application services wait for PostgreSQL and RabbitMQ to pass their health checks before starting. This prevents crash-loop restarts.

**Development overrides** (`docker-compose.override.yml`) are applied automatically. They mount the source tree as a volume and start services with `uvicorn --reload`, so Python file changes are picked up without rebuilding images. The `fp-events` package source is also mounted at `/tmp/fp-events` and reinstalled.

**Networking** — all containers share the `shopfloor_default` bridge network (172.20.0.0/16). The gateway NGINX uses the Docker embedded DNS resolver (`127.0.0.11 valid=5s`) with `set $upstream` variables to allow dynamic re-resolution when services restart — without this, NGINX caches upstream IPs at startup and returns 502 errors if a service container is replaced.

**Persistent storage** — `shopfloor_postgres_data` and `shopfloor_rabbitmq_data` Docker volumes survive container restarts.

**Port mappings:**

| Service | Host port |
|---|---|
| Gateway (NGINX, entry point) | 80 |
| Production service | 8001 |
| Quality service | 8002 |
| Intelligence service | 8003 |
| Incident service | 8004 |
| PostgreSQL | 5432 |
| RabbitMQ AMQP | 5672 |
| RabbitMQ management UI | 15672 |

This mode is suitable for development, local demonstration, and running the E2E test suite.

### Mode 2: Kubernetes on Minikube

```
kubectl apply -f k8s/ -R
```

Deploys the same containers into a single-node Minikube cluster in the `factorypulse` namespace. 

**Resource layout:**

| Kubernetes object | Count |
|---|---|
| Namespace | 1 (`factorypulse`) |
| Deployments | 8 (one per service) |
| Services | 8 (ClusterIP for most, NodePort for gateway and RabbitMQ) |
| PersistentVolumeClaims | 2 (postgres: 2 Gi, rabbitmq: 1 Gi) |
| ConfigMaps | 3 (global config, gateway nginx.conf, postgres init script) |
| Secret | 1 (all passwords base64-encoded) |

**Access:** the gateway is exposed as a NodePort service on port 30080 (`minikube ip`:30080). RabbitMQ management is on NodePort 30672.

**Images:** all application service deployments use `imagePullPolicy: Never`, meaning the locally-built Docker images must be loaded into the Minikube Docker daemon (`eval $(minikube docker-env)` before building).

**Key difference from Docker Compose:** the K8s NGINX gateway configmap does not use the dynamic DNS resolver (`resolver 127.0.0.11`) — Kubernetes DNS handles service discovery, so static `proxy_pass http://production-service:8001` works correctly and resolves through kube-dns. The Docker Compose version must use the variable-based approach to avoid caching stale IPs at startup.

**Why both modes are included:** Docker Compose is the developer experience layer — fast iteration, hot reload, familiar port mappings. Kubernetes demonstrates production deployment patterns: Deployments with health probes, resource requests and limits, Secrets for credential management, and PVC-backed persistent storage. Including both satisfies the course requirement to show scalable deployment while keeping the development workflow practical.
