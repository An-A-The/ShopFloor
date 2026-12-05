# Shop Floor — Architecture Reference

**Project:** Shop Floor  
**Course:** Scalable Services  
**Stack:** Python 3.12 / FastAPI / SQLAlchemy 2 async / PostgreSQL / RabbitMQ / Redis / NGINX / React / Docker Compose / Kubernetes  
**Milestone:** 3 — Phase 3: Horizontal Scaling, Resilience & Observability (2026-11-28)

---

## Table of Contents

1. [System Overview](#1-system-overview)
2. [Service Responsibilities](#2-service-responsibilities)
3. [Database Schema Summary](#3-database-schema-summary)
4. [Event Flow: RabbitMQ Topology](#4-event-flow-rabbitmq-topology)
5. [Transactional Outbox Pattern](#5-transactional-outbox-pattern)
6. [OEE Calculation](#6-oee-calculation)
7. [Architecture Diagram](#7-architecture-diagram)
8. [Circuit Breaker and Retry Pattern](#8-circuit-breaker-and-retry-pattern)
9. [Idempotency via processed_events](#9-idempotency-via-processed_events)
10. [Deployment Architecture](#10-deployment-architecture)
11. [SSE Multi-Replica Fan-Out via Redis Pub/Sub](#11-sse-multi-replica-fan-out-via-redis-pubsub)
12. [Structured JSON Logging and Request-ID Propagation](#12-structured-json-logging-and-request-id-propagation)
13. [Observability: Prometheus and Grafana](#13-observability-prometheus-and-grafana)
14. [Known Limitations](#14-known-limitations)

---

## 1. System Overview

Shop Floor is a manufacturing operations platform composed of six loosely-coupled microservices. Each service owns its own PostgreSQL database (database-per-service pattern) and communicates asynchronously through RabbitMQ. Services that produce domain events (S1, S2) write events to a local outbox table inside the same database transaction as their state mutation; a background relay then publishes those events to RabbitMQ with at-least-once delivery guarantees. Services that consume events (S3, S4, S5) guard against duplicate delivery using a `processed_events` idempotency table or unique constraints.

An NGINX gateway routes all inbound HTTP traffic from the React frontend (or external clients) to the appropriate backend service by URL prefix. No service calls another service's HTTP API in the critical write path; the only synchronous cross-service call is S3 reading machine configuration from S1 via gRPC at analytics query time. S5 (alert service) makes outbound HTTP calls to user-configured webhook URLs for alert delivery.

Redis is used by all services for: (1) rate limiting (fixed-window counters per user), (2) response caching (60s–300s TTL per endpoint), and (3) Redis Pub/Sub for distributing SSE machine-state events across S1 replicas.

**Design goals:**

- At-least-once delivery with idempotent consumers.
- Database-per-service isolation: no shared schemas, no cross-service foreign keys.
- All topology declarations are idempotent — every service declares the full RabbitMQ topology on startup; re-declarations are no-ops.
- Retry with exponential back-off for both outbox relay failures and consumer handler failures.
- Permanent dead-letter queues capture messages that exceed the retry budget without data loss.
- Circuit breakers on the two synchronous cross-service paths (S3→S1 gRPC, S5 webhook) prevent cascading failures.
- Structured JSON logging with per-request correlation IDs propagated end-to-end from NGINX through all services.

---

## 2. Service Responsibilities

| ID | Service Name | Port | Role | Publishes To | Consumes From |
|----|---|---|---|---|---|
| S1 | production-machine-service | 8001 | Manages production lines, machines, machine state events, downtime periods, and shift records. Writes domain events to its own outbox; relay publishes to RabbitMQ. Exposes gRPC `MachineQueryService` for S3. Publishes machine state updates to Redis Pub/Sub (`sf.machine.state`) for SSE fan-out. | `fp.machine.events`, Redis `sf.machine.state` | — |
| S2 | quality-inspection-service | 8002 | Manages inspection batches, individual inspection records, and nonconformance lifecycle (OPEN → UNDER_REVIEW → DISPOSITIONED). Writes domain events to its own outbox; relay publishes to RabbitMQ. | `fp.quality.events` | — |
| S3 | operations-intelligence-service | 8003 | Consumes machine state and downtime events from S1 and inspection completion events from S2. Maintains denormalized snapshots for OEE analytics. Exposes the OEE calculation API. Calls S1 gRPC `GetMachineConfig` to retrieve ideal cycle time. Circuit breaker (5-failure threshold, 30 s recovery) protects the gRPC path. | — | `fp.intelligence.machine`, `fp.intelligence.quality` |
| S4 | incident-corrective-action-service | 8004 | Consumes machine downtime and quality nonconformance events. Auto-creates incidents with corrective actions. Manages the incident lifecycle (OPEN → INVESTIGATING → RESOLVED → CLOSED). | — | `fp.incident.downtime`, `fp.incident.nc` |
| S5 | alert-notification-service | 8005 | Evaluates configurable alert rules against machine and quality events. Delivers webhook notifications with bounded retries (3 attempts, exponential backoff + jitter) and a circuit breaker (3-failure threshold, 60 s recovery) to avoid hammering failing endpoints. | — | `fp.intelligence.machine`, `fp.intelligence.quality` |
| S6 | auth-service | 8006 | JWT authentication, user management, and RBAC. Issues HS256 access tokens with scope claims. Provides `/login`, `/me`, `/users` endpoints. | — | — |

**Gateway (NGINX):** Reverse proxy on port 80. Routes `/api/production/` → S1, `/api/quality/` → S2, `/api/intelligence/` → S3, `/api/incidents/` → S4, `/api/alerts/` → S5, `/api/auth/` → S6, everything else → React SPA. Strips the service prefix before proxying. Uses Docker's embedded DNS resolver (`127.0.0.11`, `valid=5s`) for dynamic upstream re-resolution when replicas are added or removed. Adds `X-Request-ID: $request_id` to all proxy requests and responses.

**Frontend (React SPA):** Static build served by NGINX. Communicates exclusively through the gateway.

---

## 3. Database Schema Summary

Each service has its own isolated PostgreSQL database. No cross-database foreign keys exist.

### S1 — `production_db`

| Table | Key Columns | Notes |
|---|---|---|
| `production_lines` | `id UUID PK`, `plant_id`, `name`, `status` (ACTIVE/INACTIVE/MAINTENANCE), `ideal_cycle_time_seconds` | Root aggregate for a manufacturing line. |
| `machines` | `id UUID PK`, `line_id FK→production_lines`, `plant_id`, `name`, `machine_type`, `serial_number`, `status` (ACTIVE/INACTIVE/DECOMMISSIONED), `ideal_cycle_time_seconds` | Belongs to a production line. |
| `shifts` | `id UUID PK`, `line_id FK→production_lines`, `shift_start`, `shift_end`, `scheduled_break_minutes` | Records scheduled shift windows for a line. |
| `machine_events` | `id UUID PK`, `machine_id FK→machines`, `event_type`, `new_state`, `previous_state`, `event_time`, `downtime_reason_code`, `downtime_category` | Append-only event log. Never mutated after insert. |
| `machine_states` | `machine_id PK FK→machines`, `current_state`, `last_applied_event_id`, `state_entered_at` | One row per machine; upserted on each state-change event. |
| `downtime_periods` | `id UUID PK`, `machine_id FK→machines`, `start_event_id`, `end_event_id` (nullable), `started_at`, `ended_at` (nullable), `downtime_reason_code`, `severity` | Open/closed downtime windows. `ended_at` set when a RUNNING/IDLE event follows a STOPPED/FAULT. |
| `machine_severity_config` | `id UUID PK`, `reason_code UNIQUE`, `category`, `severity` | Maps downtime reason codes to severity levels. |
| `outbox_events` | `id UUID PK`, `event_id UUID UNIQUE`, `aggregate_type`, `aggregate_id`, `event_type`, `exchange`, `routing_key`, `payload JSONB`, `status` (PENDING/PUBLISHED/FAILED), `attempts`, `next_attempt_at`, `last_error` | Transactional outbox. Relay polls and publishes. |

### S2 — `quality_db`

| Table | Key Columns | Notes |
|---|---|---|
| `inspection_batches` | `id UUID PK`, `work_order_id`, `machine_id`, `line_id`, `plant_id`, `status` (OPEN/CLOSED), `total_inspected`, `total_conforming`, `total_nonconforming`, `opened_at`, `closed_at` | Groups inspection records for one work order/shift. |
| `inspection_records` | `id UUID PK`, `batch_id FK→inspection_batches`, `work_order_id`, `machine_id`, `inspected_quantity`, `conforming_quantity`, `nonconforming_quantity`, `inspection_time`, `inspector_id` | Single inspection result within a batch. |
| `nonconformance_records` | `id UUID PK`, `inspection_record_id FK→inspection_records`, `defect_code`, `defect_category`, `severity` (CRITICAL/MAJOR/MINOR/OBSERVATION), `quantity_affected`, `status` (OPEN/UNDER_REVIEW/DISPOSITIONED), `disposition_outcome`, `reviewed_by`, `dispositioned_by` | NC lifecycle with valid disposition outcomes: USE_AS_IS, REWORK, SCRAP, RETURN_TO_SUPPLIER, CONCESSION. |
| `outbox_events` | Same schema as S1's outbox | S2's own outbox for quality domain events. |

### S3 — `intelligence_db`

| Table | Key Columns | Notes |
|---|---|---|
| `machine_status_snapshots` | `machine_id PK`, `line_id`, `plant_id`, `current_state`, `state_entered_at`, `updated_at` | Latest known state per machine; upserted on `machine.state.changed` events. |
| `machine_downtime_records` | `id UUID PK`, `machine_id`, `line_id`, `source_event_id UNIQUE`, `downtime_reason_code`, `started_at`, `ended_at` (nullable). Index on `(machine_id, started_at)`, `(line_id, started_at)`. | Mirrors downtime periods from machine events. `source_event_id` enforces deduplication. |
| `production_counts` | `id UUID PK`, `machine_id`, `line_id`, `source_batch_id`, `source_event_id UNIQUE`, `inspection_time`, `total_inspected`, `total_conforming`, `total_nonconforming`. Index on `(machine_id, inspection_time)`, `(line_id, inspection_time)`. | Accumulates inspection data from quality events. `source_event_id` enforces deduplication. |
| `processed_events` | `event_id TEXT PK`, `event_type`, `processed_at` | Idempotency guard; checked before processing any event. |

### S4 — `incident_db`

| Table | Key Columns | Notes |
|---|---|---|
| `incidents` | `id UUID PK`, `idempotency_key TEXT UNIQUE` (`{source_event_id}:{source_service}`), `source_event_id`, `source_service`, `incident_type` (MACHINE_DOWNTIME/QUALITY_NC), `title`, `severity`, `status` (OPEN/INVESTIGATING/RESOLVED/CLOSED), `machine_id`, `line_id`, `plant_id`, `assigned_to`, `opened_at`, `resolved_at`, `closed_at`. Index on `status`, `machine_id`, `line_id`. | Auto-created from consumed events. The `idempotency_key` unique constraint prevents duplicate incidents from redelivered messages. |
| `corrective_actions` | `id UUID PK`, `incident_id FK→incidents CASCADE`, `action_type`, `description`, `assigned_to`, `due_date`, `status` (OPEN/COMPLETED/CANCELLED) | Child actions attached to an incident; cascade-deleted with the parent. |
| `incident_audit_history` | `id UUID PK`, `incident_id FK→incidents CASCADE`, `action`, `old_value`, `new_value`, `actor`, `timestamp` | Immutable audit trail for all lifecycle transitions. |
| `processed_events` | `event_id TEXT PK`, `event_type`, `processed_at` | Idempotency guard. |

---

## 4. Event Flow: RabbitMQ Topology

### Exchanges

| Exchange | Type | Purpose |
|---|---|---|
| `fp.machine.events` | topic (durable) | All machine domain events from S1. |
| `fp.quality.events` | topic (durable) | All quality domain events from S2. |
| `fp.dead.letter` | direct (durable) | Receives permanently-failed messages after the retry budget is exhausted. |

There is no separate `fp.retry` exchange; retry queues use the RabbitMQ default exchange (empty string) with the main queue name as the routing key so that expired TTL messages re-enter the main queue directly.

### Consumer Queues

| Queue | Bound Exchange | Routing Key Pattern | Subscriber |
|---|---|---|---|
| `fp.intelligence.machine` | `fp.machine.events` | `machine.#` | S3 |
| `fp.intelligence.quality` | `fp.quality.events` | `quality.#` | S3 |
| `fp.incident.downtime` | `fp.machine.events` | `machine.downtime.#` | S4 |
| `fp.incident.nc` | `fp.quality.events` | `quality.nonconformance.#` | S4 |

### Routing Keys (published by S1)

| Event | Routing Key |
|---|---|
| Machine state transition | `machine.state.changed` |
| Downtime window opened | `machine.downtime.started` |
| Downtime window closed | `machine.downtime.ended` |

### Routing Keys (published by S2)

| Event | Routing Key |
|---|---|
| Inspection batch closed | `quality.inspection.completed` |
| Nonconformance raised | `quality.nonconformance.raised` |
| Nonconformance dispositioned | `quality.nonconformance.dispositioned` |

### Retry Queue Topology Per Consumer Queue

For each consumer queue `Q`, three retry queues and one permanent DLQ are declared:

```
Q                          — main consumer queue
                             x-dead-letter-exchange: fp.dead.letter
                             x-dead-letter-routing-key: Q.dead

Q.retry.5s                 — TTL 5 000 ms
                             x-dead-letter-exchange: "" (default)
                             x-dead-letter-routing-key: Q  (re-enters main queue)

Q.retry.30s                — TTL 30 000 ms
                             x-dead-letter-exchange: "" (default)
                             x-dead-letter-routing-key: Q

Q.retry.120s               — TTL 120 000 ms
                             x-dead-letter-exchange: "" (default)
                             x-dead-letter-routing-key: Q

Q.dead                     — permanent DLQ, bound to fp.dead.letter / Q.dead
                             no TTL, no further dead-lettering
```

This gives the full set of 20 auxiliary queues (4 consumer queues × 5 supporting queues each).

### Complete Queue Inventory

```
fp.intelligence.machine
fp.intelligence.machine.retry.5s
fp.intelligence.machine.retry.30s
fp.intelligence.machine.retry.120s
fp.intelligence.machine.dead

fp.intelligence.quality
fp.intelligence.quality.retry.5s
fp.intelligence.quality.retry.30s
fp.intelligence.quality.retry.120s
fp.intelligence.quality.dead

fp.incident.downtime
fp.incident.downtime.retry.5s
fp.incident.downtime.retry.30s
fp.incident.downtime.retry.120s
fp.incident.downtime.dead

fp.incident.nc
fp.incident.nc.retry.5s
fp.incident.nc.retry.30s
fp.incident.nc.retry.120s
fp.incident.nc.dead
```

All declarations are idempotent — every service calls `declare_topology()` on startup, so the topology converges correctly regardless of which service starts first.

---

## 5. Transactional Outbox Pattern

S1 and S2 must publish domain events to RabbitMQ without risking the classic dual-write problem: if a service writes to the database and then publishes to the broker, a crash between the two steps leaves either an orphan DB row or a lost event.

The outbox pattern solves this by making the event write part of the same database transaction as the state mutation.

### Write Phase (application code, within transaction)

1. The API handler receives a request (e.g., record a machine state transition).
2. Inside a single `BEGIN` / `COMMIT` block:
   a. The domain state change is written (e.g., insert into `machine_events`, upsert `machine_states`, open/close a `downtime_periods` row).
   b. A row is inserted into `outbox_events` with `status = PENDING`, including the target `exchange`, `routing_key`, and `payload`.
3. If either write fails, the transaction rolls back and neither is committed — no inconsistency.

### Relay Phase (background asyncio task, runs for the lifetime of the service)

```
loop every 2 seconds:
    BEGIN
    SELECT * FROM outbox_events
        WHERE status = 'PENDING'
          AND (next_attempt_at IS NULL OR next_attempt_at <= NOW())
        ORDER BY created_at
        LIMIT 10
        FOR UPDATE SKIP LOCKED;

    for each event:
        publish to RabbitMQ exchange with routing_key
        (publisher_confirms=True, mandatory=True, delivery_mode=PERSISTENT)

        on broker ACK:
            event.status = 'PUBLISHED'
            event.published_at = NOW()

        on unroutable (MessageProcessError):
            event.status = 'FAILED'
            event.last_error = "Unroutable: ..."

        on transient error:
            event.attempts += 1
            if attempts >= 3:
                event.status = 'FAILED'
            else:
                event.next_attempt_at = NOW() + RETRY_DELAYS[attempts]
                (5s / 30s / 120s for attempts 1 / 2 / 3)
    COMMIT
```

**Key properties:**

- `SELECT ... FOR UPDATE SKIP LOCKED` prevents multiple relay instances (e.g., during a rolling restart) from double-publishing the same batch.
- `publisher_confirms=True` means the relay only marks an event `PUBLISHED` after the broker has persisted it to disk.
- `mandatory=True` raises `MessageProcessError` immediately for unroutable messages (no bound queue), which are marked `FAILED` permanently rather than silently dropped.
- The retry budget for outbox relay failures is 3 attempts (delays 5s, 30s, 120s). After that the row is marked `FAILED` and requires manual intervention or a monitoring alert.
- The relay task is registered as a FastAPI `lifespan` background task and is cancelled cleanly on shutdown.

---

## 6. OEE Calculation

Overall Equipment Effectiveness (OEE) is computed by S3's `compute_oee()` function in `app/oee.py`. The API endpoint aggregates raw data from `machine_downtime_records` and `production_counts` and then passes totals to this function.

### Formulas

```
PPT  = planned_production_time_seconds - break_time_seconds
       (both caller-supplied; PPT represents net schedulable production time)

RunTime = max(0, PPT - total_downtime_seconds)

Availability  = RunTime / PPT

Performance   = min(1.0, (total_pieces × ideal_cycle_time_seconds) / RunTime)
                (capped at 1.0 — a value >1 indicates ICT misconfiguration)

Quality       = good_pieces / total_pieces

OEE           = Availability × Performance × Quality
```

Where:
- `total_pieces` = `SUM(total_inspected)` from `production_counts` for the query window
- `good_pieces` = `SUM(total_conforming)` from `production_counts` for the query window
- `total_downtime_seconds` = `SUM(ended_at - started_at)` from `machine_downtime_records` for the query window (open periods excluded or treated as still running depending on the query)
- `ideal_cycle_time_seconds` = from `production_lines.ideal_cycle_time_seconds` (fetched from S1 via HTTP at query time)

### data_quality Field

The response includes a `data_quality` discriminator:

| Value | Condition |
|---|---|
| `UNAVAILABLE` | `PPT <= 0` or `RunTime <= 0` (cannot compute any component) |
| `PARTIAL` | `RunTime > 0` but `Performance` or `Quality` cannot be computed (missing ICT, no pieces inspected, or `total_pieces = 0`) |
| `FULL` | All three components (`Availability`, `Performance`, `Quality`) are computable |

When `data_quality = PARTIAL`, `oee` is `null` in the response; `availability` is still populated.

### Line-Level Aggregation

When computing OEE across multiple machines on a line, quantities are summed at the raw level first:

```
total_downtime_seconds = SUM over machines
total_pieces           = SUM over machines
good_pieces            = SUM over machines
```

`compute_oee()` is then called once on the aggregated values. Averaging the per-machine OEE percentages directly would produce a mathematically incorrect result.

---

## 7. Architecture Diagram

```
                        ┌──────────────────────────────────────────────┐
                        │                   Browser                     │
                        └──────────────────────┬───────────────────────┘
                                               │  HTTP :80
                        ┌──────────────────────▼───────────────────────┐
                        │           NGINX Gateway (:80)                 │
                        │  /api/production/  → S1                       │
                        │  /api/quality/     → S2                       │
                        │  /api/intelligence/→ S3                       │
                        │  /api/incidents/   → S4                       │
                        │  /                 → Frontend                 │
                        └──┬────────┬────────┬────────┬────────────────┘
                           │        │        │        │
              ┌────────────▼─┐  ┌───▼────┐  │   ┌────▼───────┐
              │  Frontend    │  │        │  │   │            │
              │  React SPA   │  │  S1    │  │   │   S3       │
              │  (NGINX :3000│  │  prod  │  │   │   intel    │
              └──────────────┘  │  :8001 │  │   │   :8003    │
                                │        │  │   │            │
                                │   DB   │  │   │   DB       │
                                │ prod_db│  │   │ intel_db   │
                                └───┬────┘  │   └──────┬─────┘
                                    │       │          │
                           ┌────────▼──┐    │    ┌─────▼─────────────────┐
                           │  S2       │    │    │      RabbitMQ         │
                           │  quality  │    │    │                       │
                           │  :8002    │    │    │ Exchanges:            │
                           │           │    │    │  fp.machine.events    │
                           │  DB       │    │    │  fp.quality.events    │
                           │ quality_db│    │    │  fp.dead.letter       │
                           └─────┬─────┘    │    │                       │
                                 │          │    │ Consumer Queues:      │
                                 │          │    │  fp.intelligence.*    │
                 Outbox relay    │          │    │  fp.incident.*        │
                 (S1 publishes)  │          │    │  + retry + dead queues│
                 ────────────────┼──────────┼───►│                       │
                 (S2 publishes)  │          │    └──────────┬────────────┘
                                 │          │               │
                                 │  ┌───────▼───┐          │  Consumers
                                 │  │  S4       │◄─────────┘
                                 │  │  incident │
                                 │  │  :8004    │
                                 │  │           │
                                 │  │   DB      │
                                 │  │ incident_d│
                                 │  └───────────┘
                                 │
     S1 → fp.machine.events ─────┘
     S2 → fp.quality.events

     S3 consumes: fp.intelligence.machine, fp.intelligence.quality
     S4 consumes: fp.incident.downtime, fp.incident.nc
```

### Simplified Layered View

```
┌────────────────────────────────────────────────────────────────┐
│  Client Layer                                                  │
│  Browser → React SPA                                           │
└───────────────────────────────┬────────────────────────────────┘
                                │
┌───────────────────────────────▼────────────────────────────────┐
│  Gateway Layer                                                 │
│  NGINX (port 80) — path-based routing + prefix stripping       │
└──────┬──────────┬─────────────┬───────────────┬───────────────┘
       │          │             │               │
┌──────▼──┐  ┌───▼──┐  ┌───────▼──┐  ┌────────▼──┐
│   S1    │  │  S2  │  │    S3    │  │    S4     │
│ prod    │  │ qual │  │ intel    │  │ incident  │
│ :8001   │  │:8002 │  │ :8003    │  │ :8004     │
└──┬──────┘  └──┬───┘  └────┬─────┘  └─────┬─────┘
   │            │           │               │
┌──▼──┐    ┌───▼──┐    ┌────▼──┐       ┌───▼──┐
│prod │    │qual  │    │intel  │       │inc   │
│ _db │    │ _db  │    │ _db   │       │ _db  │
└─────┘    └──────┘    └───────┘       └──────┘

Async event bus (RabbitMQ):
  S1 ─── outbox relay ──► fp.machine.events ──────► fp.intelligence.machine (S3)
                                                 └──► fp.incident.downtime   (S4)

  S2 ─── outbox relay ──► fp.quality.events ──────► fp.intelligence.quality (S3)
                                                 └──► fp.incident.nc         (S4)
```

---

## 8. Circuit Breaker and Retry Pattern

### 8.1 Synchronous Cross-Service Calls

Two synchronous cross-service paths in Phase 3 are protected with circuit breakers and bounded retries.

#### S3 → S1 gRPC (`GetMachineConfig` / `ListMachineConfigs`)

```
Circuit breaker: CircuitBreaker(failure_threshold=5, recovery_timeout=30s, name="S1_gRPC")
Retry: 2 total attempts, exponential backoff (0.5s base, 5s max)
Retry predicate: gRPC UNAVAILABLE status only — not PERMISSION_DENIED, NOT_FOUND, etc.

Degradation path:
  CircuitOpenError → return None immediately (OEE computed without ideal cycle time)
  gRPC error after retries → return None
  None ideal_cycle_time → data_quality = PARTIAL in OEE response
```

The circuit opens after 5 consecutive gRPC failures and stays open for 30 s. During this window all calls to `get_machine_ideal_cycle_time` and `list_machine_ideal_cycle_times` return `None`/`{}` immediately without touching the network. After 30 s, one probe is allowed (half-open state); if it succeeds the circuit closes; if it fails the circuit re-opens.

#### S5 Webhook Delivery

```
Circuit breaker: CircuitBreaker(failure_threshold=3, recovery_timeout=60s, name="webhook")
Retry: 3 total attempts, exponential backoff (1s–30s) + random jitter (0–2s)
Retryable: HTTP 429, 500, 502, 503, 504 and transport/timeout errors
Not retried: HTTP 400, 401, 403, 404 — misconfigured URLs

Degradation path:
  CircuitOpenError → deliver_webhook returns (False, "Circuit open: webhook delivery suspended")
  Delivery failure recorded in alert delivery log
```

Non-retried status codes (4xx) indicate a misconfigured webhook URL. Retrying a 400/401 would waste resources without any chance of success.

### 8.2 Messaging Retries (Outbox Relay and Consumer Side)

Shop Floor implements retry with dead-lettering at two distinct layers: the outbox relay (producer side) and the message consumer (consumer side).

##### Producer Side: Outbox Relay Retry

The relay uses application-level retry with explicit back-off rather than broker-side retry, because the relay has access to the full outbox row state.

```
Attempt 1  → immediate
Attempt 2  → next_attempt_at = NOW() + 5s
Attempt 3  → next_attempt_at = NOW() + 30s
Attempt 4  → status = FAILED (permanent; human intervention required)
```

If the relay's RabbitMQ connection drops entirely, the relay loop catches the exception, waits 5 seconds, and reconnects. This outer reconnect loop acts as a crude connection-level circuit breaker: a persistent broker outage puts all relay cycles into a 5-second reconnect wait without hammering the broker.

#### Consumer Side: Message-Level Retry via Broker TTL

When a consumer handler raises an exception processing a message, the consumer's `_route_to_retry_or_dead()` function takes over:

```
On handler failure:
  read x-retry-count header (default 0)
  retry_count = header_value + 1

  if retry_count <= 3:
      publish to Q.retry.{delay}s
        where delay = 5s (attempt 1), 30s (attempt 2), 120s (attempt 3)
      set x-retry-count = retry_count in headers
      ack original message

  if retry_count > 3:
      publish to Q.dead   (via default exchange, routing_key = Q.dead)
      ack original message
```

The retry queues use `x-message-ttl` to expire messages after the delay period; when the TTL expires, the message is dead-lettered back to the main queue (`x-dead-letter-exchange = ""`, `x-dead-letter-routing-key = Q`), where it is consumed again on the next iteration.

This design ensures:
- The original message is always acked (never requeued directly), preventing infinite fast-loop retries.
- Messages that exceed 3 retries land in `Q.dead` for operator inspection rather than being dropped.
- If the routing-to-retry step itself fails, the consumer falls back to `nack(requeue=False)`, which triggers the main queue's `x-dead-letter-exchange` binding and routes the message to the DLQ via the broker.

#### Consumer Reconnect Loop

Both S3 and S4 wrap their consumer task in a reconnect loop identical to the relay:

```python
while True:
    try:
        await _consumers_inner(...)
    except asyncio.CancelledError:
        raise
    except Exception:
        await asyncio.sleep(5)
        # reconnect
```

This handles transient broker disconnects without crashing the service process.

---

## 9. Idempotency via processed_events

RabbitMQ provides at-least-once delivery: a message may be redelivered if the consumer crashes after processing but before acking. Without protection, redelivery would create duplicate records (duplicate `MachineDowntimeRecord`, duplicate `Incident`, etc.).

Both S3 and S4 protect every handler with a `processed_events` table check inside the same database transaction as the handler's writes.

### Schema

```sql
CREATE TABLE processed_events (
    event_id    TEXT PRIMARY KEY,
    event_type  TEXT NOT NULL,
    processed_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

### Processing Protocol

```
BEGIN

SELECT 1 FROM processed_events WHERE event_id = :event_id;

if row exists:
    COMMIT (or just return — no-op; this is a duplicate delivery)
    ack message

else:
    -- perform domain writes (upsert snapshot, insert downtime record, etc.)
    INSERT INTO processed_events (event_id, event_type) VALUES (:event_id, :event_type);
    COMMIT
    ack message
```

Because the check and the domain write are in the same transaction, there is no window where a concurrent delivery could slip through: the `PRIMARY KEY` constraint on `event_id` causes the second concurrent `INSERT` to fail with a unique-violation, rolling back the second transaction and preventing a duplicate.

### S4 Idempotency Key

S4 uses a composite idempotency key on the `incidents` table in addition to `processed_events`:

```
idempotency_key = "{source_event_id}:{source_service}"
```

The `UNIQUE` constraint on `idempotency_key` means that even if the `processed_events` check is bypassed (e.g., the first delivery was processed but the `processed_events` insert failed due to a race), the `incidents` insert would fail with a unique-violation rather than creating a duplicate incident.

---

## 10. Deployment Architecture

### Docker Compose (Development / Integration)

The Docker Compose file at the repository root defines all services in a single network with health-checked service dependencies.

```
Services:
  postgres        — postgres:16-alpine, single instance, six databases
                    init-databases.sh creates production_db, quality_db,
                    intelligence_db, incident_db, alerts_db, auth_db
                    with dedicated users
  rabbitmq        — rabbitmq:3.13-management-alpine
                    management UI on :15672
                    Prometheus exporter plugin on :15692
  redis           — redis:7.4-alpine, maxmemory 256 MB allkeys-lru
  production-service  — :8001 (HTTP), gRPC internal only (no host port)
  quality-service     — :8002
  intelligence-service— :8003
  incident-service    — :8004
  alert-service       — :8005
  auth-service        — :8006
  prometheus          — prom/prometheus:v2.55.0, :9090
  grafana             — grafana/grafana:11.3.0, :3001 (host)
  frontend            — React build served by NGINX, :3000 (internal)
  gateway             — nginx:1.27-alpine, :80 (host-exposed)

Volumes:
  postgres_data   — persists PostgreSQL data across restarts
  rabbitmq_data   — persists RabbitMQ definitions and messages
  grafana_data    — persists Grafana configuration

Dependency order:
  postgres + rabbitmq + redis start first (health checks)
  S1–S6 start after infra passes healthy
  gateway starts after S1–S6 and frontend
  prometheus/grafana start after app services
```

Application services do NOT use `container_name`. Without a fixed container name, Docker Compose assigns names `{project}_{service}_{n}`, and all replicas of a service register under the same DNS name. NGINX uses the Docker resolver (`127.0.0.11`, `valid=5s`) to pick up new IPs as `--scale` adds or removes replicas.

The gRPC port 50051 is NOT host-exposed. It is internal only — `intelligence-service` connects to `production-service:50051` within the Docker network. Only one process can bind a host port, so removing the mapping is required before `--scale production-service=2`.

### Kubernetes (Production)

Kubernetes manifests are in `k8s/` under the `factorypulse` namespace.

```
Namespace:  factorypulse

Per application service (production-service, quality-service,
intelligence-service, incident-service, alert-service, auth-service):
  Deployment  — 1 replica
                image: shopfloor-{service}:latest, imagePullPolicy: Never
                resources: requests 100m CPU / 128Mi RAM
                           limits   500m CPU / 256Mi RAM
                livenessProbe:  GET /health, initialDelay 30s, period 15s
                readinessProbe: GET /ready,  initialDelay 10s, period 5s
  Service     — ClusterIP exposing the service's container port

production-service additionally exposes:
  containerPort: 50051 (gRPC)
  Service port: 50051 (ClusterIP, for S3 → S1 gRPC)

Shared infrastructure:
  postgresql/     — StatefulSet or Deployment + PersistentVolumeClaim
  rabbitmq/       — StatefulSet or Deployment + PersistentVolumeClaim
  gateway/        — NGINX Deployment + Service (LoadBalancer or NodePort)
  frontend/       — NGINX Deployment + Service

Configuration:
  configmap.yaml  — non-secret environment variables
  secret.yaml     — DB passwords, RabbitMQ credentials
                    consumed via secretKeyRef in container env
  namespace.yaml  — factorypulse namespace definition
```

Secrets are mounted via `secretKeyRef` references in each `Deployment`; passwords never appear as plain-text environment values in the manifest files.

**Rolling update strategy:** The default `RollingUpdate` strategy (25% max unavailable, 25% max surge) is used. Because both outbox relay and consumers are designed to reconnect on failures, a rolling pod replacement causes at most a brief reconnect delay, not message loss.

**Scaling note:** At the current milestone, all application services run as single replicas. The `SELECT ... FOR UPDATE SKIP LOCKED` pattern in the outbox relay safely supports horizontal scaling of S1 or S2 to multiple replicas — each relay instance claims a disjoint batch of `PENDING` rows. Consumer services (S3, S4, S5) can similarly be scaled horizontally because RabbitMQ distributes messages across competing consumers on the same queue; the `processed_events` idempotency guard prevents duplicates from redelivery.

---

## 11. SSE Multi-Replica Fan-Out via Redis Pub/Sub

**Problem:** The original `BroadcastHub` is an in-process `asyncio.Queue` set. When S1 runs as multiple replicas, an event ingested by replica A is only delivered to SSE clients connected to replica A. Clients on other replicas never see the event.

**Solution (dual-publish):**

```
ingest_machine_event()
  │
  ├─► hub.publish(update)        # sync, in-process
  │       └── gRPC StreamMachineStatus subscribers on THIS replica
  │
  └─► await publish_machine_event(update)  # async, Redis Pub/Sub
          └── Redis channel: sf.machine.state
                  └── SSE /stream on ALL replicas
```

The SSE endpoint (`/machine-events/stream`) subscribes to the Redis channel `sf.machine.state` using `aioredis.pubsub`. It polls every 1 s via `get_message(timeout=1.0)`:
- If a message arrives, it is forwarded as an SSE event.
- If no message arrives for 25 s, a heartbeat event (`{"type":"heartbeat"}`) is sent to keep the connection alive through proxies.
- If Redis becomes unavailable, the subscribe call fails, the generator exits, and the SSE connection closes cleanly. The client receives a final `connected` event and then no more events until it reconnects (at which point Redis availability is retried).

The `BroadcastHub` and its gRPC usage are unchanged. Only the SSE delivery path is affected.

**Scaling demo:**

```bash
docker compose up --scale production-service=2 -d
# NGINX re-resolves the DNS every 5s and distributes requests across both replicas.
# SSE clients on either replica receive events ingested by either replica.
```

**Known limitation:** The gRPC `StreamMachineStatus` RPC uses the in-process hub only. With multiple replicas, a gRPC streaming client only sees events processed by the replica it connected to. There is no current caller of this RPC in any service; this limitation is noted for completeness.

---

## 12. Structured JSON Logging and Request-ID Propagation

### JSON Logging

Each service calls `configure_json_logging(service_name)` (from `fp_auth.middleware`) at startup. This installs a root-level `logging.Handler` with a `_JSONFormatter` that emits one JSON object per log record:

```json
{"ts":"2026-11-28T10:00:00.000000+00:00","level":"INFO","service":"production-service","request_id":"a1b2c3d4...","logger":"app.api.machine_events","msg":"Ingested machine state change"}
```

All fields except `msg` are structured and queryable by log aggregation tools (e.g. `jq`, Loki, CloudWatch).

### Request-ID Propagation

A correlation ID flows end-to-end through every request:

```
Browser → NGINX ($request_id built-in variable)
       → proxy_set_header X-Request-ID $request_id
       → FastAPI (fp_auth attach_request_id middleware)
           reads X-Request-ID header
           stores in ContextVar[str] _request_id_var
           every log record includes request_id from ContextVar
           response header: X-Request-ID: {id}
       → client sees X-Request-ID response header
```

NGINX's `$request_id` is a 32-character lowercase hex UUID4 generated per connection. If a client sends its own `X-Request-ID` header, NGINX overwrites it (via `proxy_set_header`), so the gateway is authoritative. If a request bypasses the gateway (direct service access), the FastAPI middleware generates a `req-{uuid4}` ID locally.

The ContextVar is set in a `try/finally` block so it is always reset after the response, preventing ID leakage across requests in the asyncio event loop.

---

## 13. Observability: Prometheus and Grafana

### Metrics Collection

Each service exposes a `/metrics` endpoint (unauthenticated, Prometheus text format) via `prometheus-fastapi-instrumentator`. The endpoint is on the service's internal port (not proxied through NGINX) so it is accessible only from within the Docker network.

Standard metrics exposed:
- `http_requests_total{method, status, handler}` — request counter
- `http_request_duration_seconds` — latency histogram (P50/P95/P99 computable)

Additional metric from `fp_auth.circuit_breaker`:
- `factoryPulse_circuit_breaker_state{name}` — 0=closed, 1=half-open, 2=open (requires `prometheus_client` import, present as a transitive dependency)

RabbitMQ exposes its built-in Prometheus endpoint at `:15692/metrics` via the `rabbitmq_prometheus` plugin:
- `rabbitmq_queue_messages_ready{queue, vhost}` — queue depth
- `rabbitmq_queue_messages_unacknowledged{queue, vhost}` — in-flight count

### Scrape Configuration

`monitoring/prometheus.yml` scrapes all 6 services and RabbitMQ on a 15 s interval. In Docker Compose, service names resolve via Docker DNS (e.g. `production-service:8001`).

### Grafana Dashboard

Pre-provisioned dashboard (`monitoring/grafana/dashboards/factoryPulse.json`) includes panels for:
- Request rate per service
- 5xx error rate per service
- P95 / P50 latency per service
- Circuit breaker state gauge (closed/half-open/open per breaker name)
- RabbitMQ queue depth per queue

Access at `http://localhost:3001` (anonymous read-only, admin login: `admin` / value of `GRAFANA_ADMIN_PASSWORD` env var, default `admin`).

---

## 14. Known Limitations

| Limitation | Mitigation / Note |
|---|---|
| gRPC `StreamMachineStatus` is single-replica only | No current caller; documented; fix: subscribe gRPC streaming to Redis Pub/Sub |
| SSE requires Redis (stream ends if Redis unavailable) | Redis already required for rate limiting; logs warning; acceptable |
| PostgreSQL is single-primary | PgBouncer + read replicas are production concerns; out of scope |
| Connection pool × replicas may exhaust PG's `max_connections` | PgBouncer is the solution; documented |
| Circuit breaker state is per-process | With multiple replicas, each has an independent circuit breaker; acceptable for academic demo |
| RabbitMQ is single-node | Clustering is a production concern; out of scope |
| At-least-once delivery, not exactly-once | Consumer idempotency guards (`processed_events` table, unique constraints) provide partial protection; documented intentionally |
| Grafana and Prometheus have no authentication configured | Internal demo only; production deployments must enable Grafana auth and restrict Prometheus access |
