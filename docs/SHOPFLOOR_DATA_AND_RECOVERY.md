# Shop Floor — Data Persistence, Backup and Recovery

## Table of Contents

1. [Database Architecture Overview](#1-database-architecture-overview)
2. [Physical Storage Locations](#2-physical-storage-locations)
3. [Data Survival Matrix](#3-data-survival-matrix)
4. [RabbitMQ Message Persistence](#4-rabbitmq-message-persistence)
5. [Outbox Pattern and Data Integrity](#5-outbox-pattern-and-data-integrity)
6. [Database Inspection Commands](#6-database-inspection-commands)
7. [Backup Commands](#7-backup-commands)
8. [Restore Commands](#8-restore-commands)
9. [Database Size Inspection](#9-database-size-inspection)
10. [RabbitMQ Inspection](#10-rabbitmq-inspection)
11. [Alembic Migrations](#11-alembic-migrations)
12. [Demo Data](#12-demo-data)

---

## 1. Database Architecture Overview

All four logical databases run inside a single PostgreSQL 16 container (`sf_postgres`, image `postgres:16-alpine`). They are separated at the database level, not the container level. Each service has a dedicated PostgreSQL role with no cross-database access.

### 1.1 `production_db`

| Property | Value |
|---|---|
| PostgreSQL user | `production_user` |
| Docker service | `production-service` (S1) |

**Tables** (confirmed via `\dt` on the live container):

| Table | Description |
|---|---|
| `production_lines` | Manufacturing lines, each with a status (ACTIVE/INACTIVE/MAINTENANCE) and optional ideal cycle time |
| `machines` | Individual machines belonging to a production line |
| `shifts` | Shift windows (start/end time, break minutes) linked to a production line |
| `machine_events` | Append-only log of raw inbound state-change events from machines — never mutated |
| `machine_states` | Current state of each machine (one row per machine, upserted on each event) |
| `downtime_periods` | Open/closed downtime windows; closed when a RUNNING/IDLE event follows a STOPPED/FAULT |
| `machine_severity_config` | Maps downtime reason codes to severity levels |
| `outbox_events` | Transactional outbox — events pending publication to RabbitMQ |
| `alembic_version` | Alembic migration tracking |

### 1.2 `quality_db`

| Property | Value |
|---|---|
| PostgreSQL user | `quality_user` |
| Docker service | `quality-service` (S2) |

**Tables**:

| Table | Description |
|---|---|
| `inspection_batches` | Groups one or more inspection records for a single work order / shift |
| `inspection_records` | Individual inspection results within a batch (quantities inspected, conforming, nonconforming) |
| `nonconformance_records` | Nonconformances raised during inspection; follows OPEN → UNDER_REVIEW → DISPOSITIONED |
| `outbox_events` | Transactional outbox — identical schema to S1's outbox |
| `alembic_version` | Alembic migration tracking |

### 1.3 `intelligence_db`

| Property | Value |
|---|---|
| PostgreSQL user | `intelligence_user` |
| Docker service | `intelligence-service` (S3) |

**Tables**:

| Table | Description |
|---|---|
| `machine_status_snapshots` | Latest known state per machine; upserted on every `machine.state.changed` event consumed from RabbitMQ |
| `machine_downtime_records` | Mirrors downtime periods from `machine.downtime.started` / `machine.downtime.ended` events |
| `production_counts` | Accumulates inspection quantities from `quality.inspection.completed` events; feeds OEE computation |
| `processed_events` | Idempotency guard: stores event IDs already successfully handled to prevent double-processing |
| `alembic_version` | Alembic migration tracking |

### 1.4 `incident_db`

| Property | Value |
|---|---|
| PostgreSQL user | `incident_user` |
| Docker service | `incident-service` (S4) |

**Tables**:

| Table | Description |
|---|---|
| `incidents` | Incident records raised automatically from machine downtime and quality nonconformance events |
| `corrective_actions` | Actions linked to an incident (each can be OPEN, COMPLETED, or CANCELLED) |
| `incident_audit_history` | Full audit trail of status transitions, assignments, and notes on each incident |
| `processed_events` | Idempotency guard: same purpose as in `intelligence_db` |
| `alembic_version` | Alembic migration tracking |

### 1.5 Database User Permissions

The `scripts/init-databases.sh` script runs once when the postgres container is first started against an empty volume. It creates four roles and applies the following permissions:

- Each role is granted `ALL PRIVILEGES ON DATABASE` for its own database only.
- `CONNECT` on every database is revoked from `PUBLIC`, so roles can only reach their own database.
- Inside each database, each role receives `ALL ON SCHEMA public`, plus default privileges on all future tables and sequences.
- Cross-service database access is not possible at the PostgreSQL level.

---

## 2. Physical Storage Locations

### 2.1 Docker Compose (local development)

| Volume name | Mounted at (inside container) | Host location |
|---|---|---|
| `shopfloor_postgres_data` | `/var/lib/postgresql/data` (sf_postgres) | Docker-managed — see note below |
| `shopfloor_rabbitmq_data` | `/var/lib/rabbitmq` (sf_rabbitmq) | Docker-managed — see note below |

**Host path note:** On Linux, Docker volumes are stored at `/var/lib/docker/volumes/<volume-name>/_data` and are directly accessible from the host. The confirmed mountpoint for `shopfloor_postgres_data` is `/var/lib/docker/volumes/shopfloor_postgres_data/_data`. On macOS (Docker Desktop), the volumes live inside the Docker Desktop Linux VM and are **not** accessible from the macOS filesystem — the path `/var/lib/docker/volumes/` does not exist on the host. Use `docker exec` or `docker cp` to access volume contents from macOS.

Volume creation timestamps (from `docker volume inspect`):
- `shopfloor_postgres_data`: created 2026-11-21T14:04:41Z
- `shopfloor_rabbitmq_data`: created 2026-11-21T13:59:05Z

### 2.2 Kubernetes (factorypulse namespace)

| PVC name | Capacity | Access mode | Storage class | PV name |
|---|---|---|---|---|
| `postgres-pvc` | 2 Gi | ReadWriteOnce | standard (minikube) | `pvc-87f0958f-8294-4bf6-8edf-acf256a8a6c4` |
| `rabbitmq-pvc` | 1 Gi | ReadWriteOnce | standard (minikube) | `pvc-3d83beef-7915-4e24-99cc-249603b3f02d` |

Both PVCs are in `Bound` status. The postgres deployment uses `strategy: Recreate` to prevent two pods from mounting the same RWO volume simultaneously.

---

## 3. Data Survival Matrix

| Scenario | `postgres_data` volume | `rabbitmq_data` volume | In-flight messages | Kubernetes PVC data |
|---|---|---|---|---|
| `docker compose stop` | Survives | Survives | Survives (persisted to disk) | n/a |
| `docker compose down` | Survives | Survives | Survives | n/a |
| ⚠️ `docker compose down -v` | **DELETED** | **DELETED** | **DELETED** | n/a |
| `docker compose restart` | Survives | Survives | Survives | n/a |
| Container crash / automatic restart | Survives | Survives | Depends on RabbitMQ persistence (see section 4) | n/a |
| Host machine shutdown (graceful) | Survives | Survives | Survives | Survives |
| Host machine restart (graceful) | Survives | Survives | Survives | Survives |
| `minikube stop` | n/a | n/a | n/a | Survives |
| `minikube start` (after stop) | n/a | n/a | n/a | Survives |
| ⚠️ `minikube delete` | n/a | n/a | n/a | **DELETED** |
| ⚠️ `kubectl delete namespace factorypulse` | n/a | n/a | n/a | **DELETED** |

**Key point:** `docker compose down` without `-v` is safe. The `-v` flag is the only Docker Compose command that deletes named volumes. Never use it on a running production database.

---

## 4. RabbitMQ Message Persistence

### 4.1 Durable queues and persistent messages

All queues declared in `topology.py` (shared identically across all four services) use `durable=True`:

- `fp.intelligence.machine` — binds to `fp.machine.events` exchange, routing key `machine.#`
- `fp.intelligence.quality` — binds to `fp.quality.events` exchange, routing key `quality.#`
- `fp.incident.downtime` — binds to `fp.machine.events` exchange, routing key `machine.downtime.#`
- `fp.incident.nc` — binds to `fp.quality.events` exchange, routing key `quality.nonconformance.#`

All three exchanges (`fp.machine.events`, `fp.quality.events`, `fp.dead.letter`) are also declared `durable=True`.

Messages published by the outbox relay (`relay.py`) use `DeliveryMode.PERSISTENT`. Combined with durable queues, messages survive a RabbitMQ broker restart.

The relay also uses `publisher_confirms=True` on the channel, meaning the broker acknowledges each message before the relay marks the outbox row as `PUBLISHED`.

### 4.2 Retry queues and dead-letter pattern

For each consumer queue, `topology.py` declares three retry queues and one dead-letter queue:

| Queue | TTL | Purpose |
|---|---|---|
| `<queue>.retry.5s` | 5 000 ms | First retry after handler failure |
| `<queue>.retry.30s` | 30 000 ms | Second retry |
| `<queue>.retry.120s` | 120 000 ms | Third retry |
| `<queue>.dead` | — | Permanent failures after 3 retries |

Retry queues use `x-message-ttl` and `x-dead-letter-routing-key` to route expired messages back to the main queue. After 3 failed delivery attempts the message is routed to `fp.dead.letter` exchange and lands in `<queue>.dead` for manual inspection.

### 4.3 In-flight messages on consumer crash

If a consumer crashes while processing a message (between `ack` and commit), the message will be re-delivered when the consumer reconnects. Consumers in S3 and S4 acknowledge only after the database transaction commits (`await message.ack()` follows `session.begin()`). The idempotency guard (`processed_events` table, INSERT ON CONFLICT DO NOTHING) prevents the re-delivered message from creating a duplicate record.

If routing to a retry queue itself fails, the consumer falls back to `message.nack(requeue=False)`, which routes the message to the dead-letter exchange via the queue's `x-dead-letter-exchange` argument.

---

## 5. Outbox Pattern and Data Integrity

### 5.1 What the outbox_events table does

S1 (`production_db`) and S2 (`quality_db`) each contain an `outbox_events` table. Its purpose is to guarantee that domain events are never lost, even if RabbitMQ is unavailable at the moment a business operation completes.

Schema (identical in both databases):

| Column | Type | Description |
|---|---|---|
| `id` | UUID (PK) | Row identifier |
| `event_id` | UUID (unique) | Idempotency key for the event envelope |
| `aggregate_type` | text | e.g. `Machine`, `InspectionBatch`, `NonconformanceRecord` |
| `aggregate_id` | UUID | ID of the entity that produced the event |
| `event_type` | text | e.g. `machine.state.changed`, `quality.nonconformance.raised` |
| `exchange` | text | RabbitMQ exchange to publish to |
| `routing_key` | text | RabbitMQ routing key |
| `payload` | JSONB | Full event envelope as JSON |
| `status` | text | `PENDING`, `PUBLISHED`, or `FAILED` |
| `created_at` | timestamptz | Row creation time |
| `published_at` | timestamptz | Null until successfully published |
| `attempts` | integer | Publish attempt count (starts at 0) |
| `next_attempt_at` | timestamptz | Null means eligible immediately |
| `last_error` | text | Last publish error message, if any |

### 5.2 Write path

When a business operation completes (e.g. a machine event is ingested, an NC is raised), the handler opens a single database transaction that writes both the business row and one or more `OutboxEvent` rows atomically. If the transaction rolls back, neither the business data nor the outbox row is persisted. This eliminates the dual-write problem.

### 5.3 Relay publish loop

The outbox relay (`messaging/relay.py`) runs as a background asyncio task inside each of S1 and S2. It polls every 2 seconds (`POLL_INTERVAL = 2`) for `PENDING` events whose `next_attempt_at` is null or in the past, selecting up to 10 at a time (`BATCH_SIZE = 10`) with `SELECT ... FOR UPDATE SKIP LOCKED` to allow multiple relay instances to coexist safely.

For each event it publishes to RabbitMQ using publisher confirms. On success it sets `status = 'PUBLISHED'` and `published_at`. On transient failure it increments `attempts` and schedules a retry after 5 s / 30 s / 120 s. After 3 failed attempts (`MAX_ATTEMPTS = 3`) it sets `status = 'FAILED'` and stops retrying.

### 5.4 If the relay crashes mid-publish

If the service crashes after publishing to RabbitMQ but before committing the `PUBLISHED` status to the database, the outbox row remains `PENDING`. On the next poll the relay will re-publish the same event. The consumer-side `processed_events` table (in S3 and S4) prevents this duplicate from being applied twice.

If the service crashes after committing `PUBLISHED` but before RabbitMQ has confirmed delivery, the event may be lost. The use of `publisher_confirms=True` makes this window very small: the relay awaits the broker's confirm before it marks the row `PUBLISHED`.

### 5.5 Inspecting outbox state

**Count pending outbox events (S1):**
```sql
docker exec sf_postgres psql -U postgres -d production_db -c \
  "SELECT status, COUNT(*) FROM outbox_events GROUP BY status;"
```

**Find stale unprocessed events older than 5 minutes (S1):**
```sql
docker exec sf_postgres psql -U postgres -d production_db -c \
  "SELECT id, event_type, attempts, last_error, created_at
   FROM outbox_events
   WHERE status = 'PENDING'
     AND created_at < NOW() - INTERVAL '5 minutes'
   ORDER BY created_at;"
```

**Find permanently failed events (S1):**
```sql
docker exec sf_postgres psql -U postgres -d production_db -c \
  "SELECT id, event_type, attempts, last_error, created_at
   FROM outbox_events
   WHERE status = 'FAILED'
   ORDER BY created_at DESC;"
```

Run the same queries on `quality_db` to inspect S2's outbox.

**Check idempotency guard (S3 or S4):**
```sql
docker exec sf_postgres psql -U postgres -d intelligence_db -c \
  "SELECT event_type, COUNT(*) FROM processed_events GROUP BY event_type ORDER BY COUNT(*) DESC;"
```

---

## 6. Database Inspection Commands

### 6.1 Connecting

Connect to any database as the `postgres` superuser (no password prompt — the postgres container trusts local connections from the postgres user):

```bash
docker exec -it sf_postgres psql -U postgres -d production_db
docker exec -it sf_postgres psql -U postgres -d quality_db
docker exec -it sf_postgres psql -U postgres -d intelligence_db
docker exec -it sf_postgres psql -U postgres -d incident_db
```

List all databases:
```bash
docker exec sf_postgres psql -U postgres -c "\l"
```

### 6.2 `production_db` inspection

```bash
# List tables
docker exec sf_postgres psql -U postgres -d production_db -c "\dt"

# Count rows in each table
docker exec sf_postgres psql -U postgres -d production_db -c \
  "SELECT 'production_lines' AS t, COUNT(*) FROM production_lines
   UNION ALL SELECT 'machines', COUNT(*) FROM machines
   UNION ALL SELECT 'machine_events', COUNT(*) FROM machine_events
   UNION ALL SELECT 'downtime_periods', COUNT(*) FROM downtime_periods
   UNION ALL SELECT 'outbox_events', COUNT(*) FROM outbox_events;"

# Most recent machine events
docker exec sf_postgres psql -U postgres -d production_db -c \
  "SELECT machine_id, event_type, new_state, event_time
   FROM machine_events
   ORDER BY created_at DESC LIMIT 20;"

# Currently open downtime periods
docker exec sf_postgres psql -U postgres -d production_db -c \
  "SELECT machine_id, started_at, downtime_reason_code, downtime_category
   FROM downtime_periods
   WHERE ended_at IS NULL
   ORDER BY started_at;"

# Current machine states
docker exec sf_postgres psql -U postgres -d production_db -c \
  "SELECT machine_id, current_state, state_entered_at, updated_at
   FROM machine_states
   ORDER BY updated_at DESC;"

# Outbox backlog by status
docker exec sf_postgres psql -U postgres -d production_db -c \
  "SELECT status, COUNT(*), MAX(created_at) AS most_recent
   FROM outbox_events
   GROUP BY status;"
```

### 6.3 `quality_db` inspection

```bash
# List tables
docker exec sf_postgres psql -U postgres -d quality_db -c "\dt"

# Recent inspection batches
docker exec sf_postgres psql -U postgres -d quality_db -c \
  "SELECT id, work_order_id, status, total_inspected, total_nonconforming, opened_at
   FROM inspection_batches
   ORDER BY created_at DESC LIMIT 20;"

# Open nonconformances
docker exec sf_postgres psql -U postgres -d quality_db -c \
  "SELECT id, defect_code, severity, status, quantity_affected, detected_at
   FROM nonconformance_records
   WHERE status != 'DISPOSITIONED'
   ORDER BY created_at DESC LIMIT 20;"

# Outbox backlog
docker exec sf_postgres psql -U postgres -d quality_db -c \
  "SELECT status, COUNT(*) FROM outbox_events GROUP BY status;"
```

### 6.4 `intelligence_db` inspection

```bash
# List tables
docker exec sf_postgres psql -U postgres -d intelligence_db -c "\dt"

# Current machine status snapshots
docker exec sf_postgres psql -U postgres -d intelligence_db -c \
  "SELECT machine_id, current_state, state_entered_at, updated_at
   FROM machine_status_snapshots
   ORDER BY updated_at DESC LIMIT 20;"

# Open downtime records
docker exec sf_postgres psql -U postgres -d intelligence_db -c \
  "SELECT machine_id, started_at, downtime_reason_code
   FROM machine_downtime_records
   WHERE ended_at IS NULL
   ORDER BY started_at;"

# Production count totals per machine
docker exec sf_postgres psql -U postgres -d intelligence_db -c \
  "SELECT machine_id,
          SUM(total_inspected) AS inspected,
          SUM(total_conforming) AS conforming,
          SUM(total_nonconforming) AS nonconforming
   FROM production_counts
   GROUP BY machine_id
   ORDER BY inspected DESC;"

# Idempotency guard event counts
docker exec sf_postgres psql -U postgres -d intelligence_db -c \
  "SELECT event_type, COUNT(*) FROM processed_events GROUP BY event_type ORDER BY COUNT(*) DESC;"
```

### 6.5 `incident_db` inspection

```bash
# List tables
docker exec sf_postgres psql -U postgres -d incident_db -c "\dt"

# Open incidents
docker exec sf_postgres psql -U postgres -d incident_db -c \
  "SELECT id, incident_type, severity, status, title, opened_at
   FROM incidents
   WHERE status NOT IN ('RESOLVED', 'CLOSED')
   ORDER BY opened_at DESC LIMIT 20;"

# Incident counts by status and type
docker exec sf_postgres psql -U postgres -d incident_db -c \
  "SELECT incident_type, status, COUNT(*)
   FROM incidents
   GROUP BY incident_type, status
   ORDER BY incident_type, status;"

# Recent corrective actions
docker exec sf_postgres psql -U postgres -d incident_db -c \
  "SELECT ca.id, ca.incident_id, ca.action_type, ca.status, ca.created_at
   FROM corrective_actions ca
   ORDER BY ca.created_at DESC LIMIT 20;"
```

---

## 7. Backup Commands

The commands below are documented for reference. Do not execute them while the database is under heavy write load in production unless you understand the implications of a non-consistent logical dump.

### 7.1 Per-database logical backup (pg_dump)

```bash
# production_db
docker exec sf_postgres pg_dump -U postgres -d production_db > production_db_backup.sql

# quality_db
docker exec sf_postgres pg_dump -U postgres -d quality_db > quality_db_backup.sql

# intelligence_db
docker exec sf_postgres pg_dump -U postgres -d intelligence_db > intelligence_db_backup.sql

# incident_db
docker exec sf_postgres pg_dump -U postgres -d incident_db > incident_db_backup.sql
```

For compressed backups:

```bash
docker exec sf_postgres pg_dump -U postgres -Fc -d production_db > production_db_backup.dump
```

### 7.2 Full cluster backup (pg_dumpall)

Dumps all databases, roles, and tablespaces. This is the safest single-command approach for a full backup:

```bash
docker exec sf_postgres pg_dumpall -U postgres > factorypulse_all_databases.sql
```

### 7.3 Volume-level backup (Docker Compose)

Stop the postgres container first (if consistency is required), copy the volume contents using a temporary container, then restart:

```bash
# Spin up a temporary container that mounts the volume and tarballs it
docker run --rm \
  -v shopfloor_postgres_data:/data:ro \
  -v "$(pwd)":/backup \
  alpine \
  tar czf /backup/postgres_data_backup.tar.gz -C /data .
```

### 7.4 Kubernetes backup

For the K8s deployment, use `kubectl exec` against the postgres pod:

```bash
# Get the postgres pod name
kubectl get pods -n factorypulse -l app=postgres

# Dump all databases
kubectl exec -n factorypulse <postgres-pod-name> -- \
  pg_dumpall -U postgres > factorypulse_k8s_backup.sql
```

---

## 8. Restore Commands

> ⚠️ **DANGEROUS** — All restore commands below will overwrite existing data. Stop application services before restoring to prevent write conflicts. These commands are documented for reference only and must not be run against a live system without a maintenance window.

### 8.1 Restore a single database

```bash
# ⚠️ DANGEROUS: overwrites existing data in production_db
docker exec -i sf_postgres psql -U postgres -d production_db < production_db_backup.sql
```

Repeat with the appropriate database name and backup file for `quality_db`, `intelligence_db`, and `incident_db`.

For custom-format dumps created with `-Fc`:

```bash
# ⚠️ DANGEROUS
docker exec -i sf_postgres pg_restore -U postgres -d production_db -c production_db_backup.dump
```

### 8.2 Restore from a full pg_dumpall backup

```bash
# ⚠️ DANGEROUS: restores all databases, roles, and global objects
docker exec -i sf_postgres psql -U postgres < factorypulse_all_databases.sql
```

### 8.3 Volume-level restore (Docker Compose)

```bash
# ⚠️ DANGEROUS: destroys and replaces the entire postgres volume

# Stop all services
docker compose down

# Restore volume contents from tarball
docker run --rm \
  -v shopfloor_postgres_data:/data \
  -v "$(pwd)":/backup \
  alpine \
  sh -c "rm -rf /data/* && tar xzf /backup/postgres_data_backup.tar.gz -C /data"

# Restart
docker compose up -d
```

---

## 9. Database Size Inspection

```bash
# Size of all databases
docker exec sf_postgres psql -U postgres -c \
  "SELECT datname, pg_size_pretty(pg_database_size(datname)) AS size
   FROM pg_database
   ORDER BY pg_database_size(datname) DESC;"

# Table sizes within production_db
docker exec sf_postgres psql -U postgres -d production_db -c \
  "SELECT relname AS table,
          pg_size_pretty(pg_total_relation_size(relid)) AS total_size,
          pg_size_pretty(pg_relation_size(relid)) AS table_size,
          pg_size_pretty(pg_total_relation_size(relid) - pg_relation_size(relid)) AS index_size
   FROM pg_catalog.pg_statio_user_tables
   ORDER BY pg_total_relation_size(relid) DESC;"
```

Replace `production_db` with any other database name in the second query.

---

## 10. RabbitMQ Inspection

### 10.1 Via RabbitMQ CLI (from container)

```bash
# List all queues with message counts and consumer counts
docker exec sf_rabbitmq rabbitmqctl list_queues name messages consumers

# List exchanges
docker exec sf_rabbitmq rabbitmqctl list_exchanges name type durable

# List bindings
docker exec sf_rabbitmq rabbitmqctl list_bindings

# Check dead-letter queues for stranded messages
docker exec sf_rabbitmq rabbitmqctl list_queues name messages \
  | grep "\.dead"
```

**Expected dead-letter queues (all should show 0 messages in a healthy system):**

| Queue | Receives messages from |
|---|---|
| `fp.intelligence.machine.dead` | Unprocessable `machine.*` events for S3 |
| `fp.intelligence.quality.dead` | Unprocessable `quality.*` events for S3 |
| `fp.incident.downtime.dead` | Unprocessable `machine.downtime.*` events for S4 |
| `fp.incident.nc.dead` | Unprocessable `quality.nonconformance.*` events for S4 |

### 10.2 Via management HTTP API (from host)

The management UI is available at `http://localhost:15672`. Default credentials are `fp_rabbit` / `fp_rabbit_pass` (or whatever was set in `.env`).

```bash
# List all queues as JSON (replace [PASSWORD] with the actual value from .env)
curl -s -u fp_rabbit:[PASSWORD] http://localhost:15672/api/queues | python3 -m json.tool

# List exchanges
curl -s -u fp_rabbit:[PASSWORD] http://localhost:15672/api/exchanges | python3 -m json.tool

# Check a specific queue
curl -s -u fp_rabbit:[PASSWORD] \
  'http://localhost:15672/api/queues/%2F/fp.intelligence.machine' | python3 -m json.tool
```

Do not embed passwords in scripts or shell history. The management API is not exposed outside localhost.

---

## 11. Alembic Migrations

### 11.1 Migration file locations

Each service has its own independent Alembic environment:

| Service | Migration directory | Current migration chain |
|---|---|---|
| production-machine-service | `services/production-machine-service/alembic/versions/` | `0001_initial` → `0002_business_tables` |
| quality-inspection-service | `services/quality-inspection-service/alembic/versions/` | `0001_initial` → `0002_business_tables` → `0003_disposition_constraint` |
| operations-intelligence-service | `services/operations-intelligence-service/alembic/versions/` | `0001_initial` → `0002_analytics_tables` |
| incident-corrective-action-service | `services/incident-corrective-action-service/alembic/versions/` | `0001_initial` → `0002_incident_tables` |

### 11.2 Automatic migration on startup

The shared `scripts/docker-entrypoint.sh` runs `alembic upgrade head` before starting the uvicorn process:

```bash
echo "==> Running database migrations..."
alembic upgrade head
echo "==> Starting service..."
exec "$@"
```

This means every time a service container starts (including after an image rebuild or a `docker compose up`), it automatically applies any pending migrations. The `alembic_version` table in each database tracks the current revision.

### 11.3 Checking current migration state

```bash
# Check migration state for the production service
docker exec sf_production alembic current

# Check migration state for the quality service
docker exec sf_quality alembic current

# Check migration state for the intelligence service
docker exec sf_intelligence alembic current

# Check migration state for the incident service
docker exec sf_incident alembic current
```

You can also query the `alembic_version` table directly:

```bash
docker exec sf_postgres psql -U postgres -d production_db -c \
  "SELECT version_num FROM alembic_version;"
```

### 11.4 Running migrations manually

If a service crashed before migrations completed, trigger them manually:

```bash
docker exec sf_production alembic upgrade head
docker exec sf_quality alembic upgrade head
docker exec sf_intelligence alembic upgrade head
docker exec sf_incident alembic upgrade head
```

### 11.5 Viewing migration history

```bash
docker exec sf_production alembic history --verbose
```

---

## 12. Demo Data

No seed scripts exist in the repository. The `scripts/` directory contains only `init-databases.sh` (schema/role setup) and `docker-entrypoint.sh` (entrypoint wrapper). There are no fixture files or population scripts.

**All four databases start completely empty.** Every row is created through the application:

- Production lines and machines: via the UI or directly via the production service API (`POST /production-lines`, `POST /machines`).
- Machine events: via `POST /machine-events` (also driven by the Simulator page in the frontend).
- Inspection batches and results: via the quality service API (`POST /inspection-batches`, `POST /inspection-batches/{id}/results`).
- Incidents: created automatically by S4 when it consumes `machine.downtime.started` and `quality.nonconformance.raised` events from RabbitMQ — they are never created by direct API call.
- Intelligence snapshots and OEE data: populated by S3 as it consumes events from RabbitMQ — there are no direct write endpoints.

The end-to-end test suite (`tests/test_e2e.py`) creates a complete data set covering the full event flow and can be used to populate a development database with representative data.
