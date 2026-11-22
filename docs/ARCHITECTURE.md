# FactoryPulse — Architecture Reference

**Project:** FactoryPulse  
**Course:** Scalable Services  
**Stack:** Python 3.12 / FastAPI / SQLAlchemy 2 async / PostgreSQL / RabbitMQ / NGINX / React / Docker Compose / Kubernetes  
**Milestone:** 3 (complete as of 2026-11-22)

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

---

## 1. System Overview

FactoryPulse is a manufacturing operations platform composed of four loosely-coupled microservices. Each service owns its own PostgreSQL database (database-per-service pattern) and communicates asynchronously through RabbitMQ. Services that produce domain events (S1, S2) write events to a local outbox table inside the same database transaction as their state mutation; a background relay then publishes those events to RabbitMQ with at-least-once delivery guarantees. Services that consume events (S3, S4) guard against duplicate delivery using a `processed_events` idempotency table.

An NGINX gateway routes all inbound HTTP traffic from the React frontend (or external clients) to the appropriate backend service by URL prefix. No service calls another service's HTTP API in the critical write path; the only synchronous cross-service call is S3 reading production line metadata from S1 at analytics query time.

**Design goals:**

- At-least-once delivery with idempotent consumers.
- Database-per-service isolation: no shared schemas, no cross-service foreign keys.
- All topology declarations are idempotent — every service declares the full RabbitMQ topology on startup; re-declarations are no-ops.
- Retry with exponential back-off for both outbox relay failures and consumer handler failures.
- Permanent dead-letter queues capture messages that exceed the retry budget without data loss.

---

## 2. Service Responsibilities

| ID | Service Name | Port | Role | Publishes To | Consumes From |
|----|---|---|---|---|---|
| S1 | production-machine-service | 8001 | Manages production lines, machines, machine state events, downtime periods, and shift records. Writes domain events to its own outbox; relay publishes to RabbitMQ. | `fp.machine.events` | — |
| S2 | quality-inspection-service | 8002 | Manages inspection batches, individual inspection records, and nonconformance lifecycle (OPEN → UNDER_REVIEW → DISPOSITIONED). Writes domain events to its own outbox; relay publishes to RabbitMQ. | `fp.quality.events` | — |
| S3 | operations-intelligence-service | 8003 | Consumes machine state and downtime events from S1 and inspection completion events from S2. Maintains denormalized snapshots for OEE analytics. Exposes the OEE calculation API. | — | `fp.intelligence.machine`, `fp.intelligence.quality` |
| S4 | incident-corrective-action-service | 8004 | Consumes machine downtime and quality nonconformance events. Auto-creates incidents with corrective actions. Manages the incident lifecycle (OPEN → INVESTIGATING → RESOLVED → CLOSED). | — | `fp.incident.downtime`, `fp.incident.nc` |

**Gateway (NGINX):** Reverse proxy on port 80. Routes `/api/production/` → S1, `/api/quality/` → S2, `/api/intelligence/` → S3, `/api/incidents/` → S4, everything else → React SPA. Strips the service prefix before proxying. Uses Docker's embedded DNS resolver (`127.0.0.11`) for dynamic upstream re-resolution.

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

## 8. Circuit Breaker and Retry Pattern for Messaging

FactoryPulse implements retry with dead-lettering at two distinct layers: the outbox relay (producer side) and the message consumer (consumer side).

### Producer Side: Outbox Relay Retry

The relay uses application-level retry with explicit back-off rather than broker-side retry, because the relay has access to the full outbox row state.

```
Attempt 1  → immediate
Attempt 2  → next_attempt_at = NOW() + 5s
Attempt 3  → next_attempt_at = NOW() + 30s
Attempt 4  → status = FAILED (permanent; human intervention required)
```

If the relay's RabbitMQ connection drops entirely, the relay loop catches the exception, waits 5 seconds, and reconnects. This outer reconnect loop acts as a crude connection-level circuit breaker: a persistent broker outage puts all relay cycles into a 5-second reconnect wait without hammering the broker.

### Consumer Side: Message-Level Retry via Broker TTL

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

### Consumer Reconnect Loop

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
  postgres        — postgres:16-alpine, single instance, four databases
                    init-databases.sh creates production_db, quality_db,
                    intelligence_db, incident_db with dedicated users
  rabbitmq        — rabbitmq:3.13-management-alpine
                    management UI on :15672
  production-service  — fp_production, :8001
  quality-service     — fp_quality, :8002
  intelligence-service— fp_intelligence, :8003
  incident-service    — fp_incident, :8004
  frontend            — React build served by NGINX, :3000 (internal)
  gateway             — nginx:1.27-alpine, :80 (host-exposed)

Volumes:
  postgres_data   — persists PostgreSQL data across restarts
  rabbitmq_data   — persists RabbitMQ definitions and messages

Dependency order:
  postgres + rabbitmq start first (health checks)
  S1–S4 start after both pass healthy
  gateway starts after S1–S4 and frontend
```

Each application service uses `restart: unless-stopped` and exposes a `/health` endpoint checked by Docker's health check (`curl -sf http://localhost:{PORT}/health`). S3 also exposes `/ready`.

### Kubernetes (Production)

Kubernetes manifests are in `k8s/` under the `factorypulse` namespace.

```
Namespace:  factorypulse

Per application service (production-service, quality-service,
intelligence-service, incident-service):
  Deployment  — 1 replica
                image: shopfloor-{service}:latest, imagePullPolicy: Never
                resources: requests 100m CPU / 128Mi RAM
                           limits   500m CPU / 256Mi RAM
                livenessProbe:  GET /health, initialDelay 30s, period 15s
                readinessProbe: GET /ready,  initialDelay 10s, period 5s
  Service     — ClusterIP exposing the service's container port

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

**Scaling note:** At the current milestone (Milestone 3), all application services run as single replicas. The `SELECT ... FOR UPDATE SKIP LOCKED` pattern in the outbox relay safely supports horizontal scaling of S1 or S2 to multiple replicas — each relay instance claims a disjoint batch of `PENDING` rows. Consumer services (S3, S4) can similarly be scaled horizontally because RabbitMQ distributes messages across competing consumers on the same queue; the `processed_events` idempotency guard prevents duplicates from redelivery.
