# FactoryPulse — Viva Preparation Guide

> This document is grounded entirely in the actual codebase. Every file path, function name, table name, and field name cited here exists in the implementation.

---

## Section 1: Project Description (60-second version)

FactoryPulse is a manufacturing operations platform built as four cooperating microservices. The first service, production-machine-service, tracks the state of factory machines — RUNNING, IDLE, STOPPED, or FAULT — and records every state change alongside downtime periods. The second service, quality-inspection-service, manages inspection batches and nonconformance records for products coming off the line. The third service, operations-intelligence-service, listens to events from the other two and computes real-time OEE metrics — Overall Equipment Effectiveness — which is the industry-standard measure of how productively a machine is running. The fourth service, incident-corrective-action-service, automatically opens an incident ticket whenever a machine goes into downtime or a nonconformance is raised, and tracks the corrective action workflow through to resolution. All four services talk through RabbitMQ using the transactional outbox pattern so that no message is ever lost. A React frontend served through an NGINX gateway ties everything together into a live dashboard. The entire stack runs locally with Docker Compose and has partial Kubernetes manifests for the production-machine-service deployment.

---

## Section 2: Architecture in One Minute

Imagine four independent programs, each with its own PostgreSQL database that no other program can touch. When something important happens in service S1 or S2 — a machine changes state, a nonconformance is raised — that service writes a row into an outbox table inside the same database transaction as the business data. A background worker in each service polls that outbox table and publishes the events to RabbitMQ. Services S3 and S4 sit on the other side, consuming those events, and each one updates its own private read model. This means S3 never queries S1's database to get machine state — it builds its own projection from the event stream. S4 does the same for incidents. The frontend never talks to the services directly; it goes through a single NGINX gateway on port 80, which rewrites the URL and proxies to the correct service. The result is that every component can be restarted, scaled, or replaced independently without breaking the others.

---

## Section 3: Technology Stack and Justification

### FastAPI (Python)
FastAPI is a Python web framework that uses Python type hints to generate OpenAPI documentation automatically and to validate request and response bodies via Pydantic.

Chosen because it is async-native (all route handlers are `async def`), which matters here because every handler awaits database calls and RabbitMQ calls. Its Pydantic integration means validation is defined once in the schema and enforced at the HTTP boundary, in the database layer, and in tests. It also generates interactive docs at `/docs` automatically, which is useful for demonstrating the API.

Alternative not chosen: Django REST Framework — synchronous by default, heavier for a microservice that doesn't need an admin interface.

### PostgreSQL
A relational database with strong ACID guarantees.

Chosen because the transactional outbox pattern depends entirely on the ability to write business data and an outbox row in a single atomic transaction. PostgreSQL's `INSERT ... ON CONFLICT DO NOTHING` with `RETURNING` is used for idempotency checks. Its `SELECT ... FOR UPDATE SKIP LOCKED` is used in both the outbox relay and the machine state handler to serialize concurrent writes safely. The partial index feature (`WHERE status = 'PENDING'`) keeps the outbox poll fast even as the table grows.

Alternative not chosen: MySQL — also supports transactions, but the SQLAlchemy async dialect for asyncpg (PostgreSQL) has better first-class support in the Python async ecosystem.

### SQLAlchemy (async, with asyncpg driver)
An ORM and SQL toolkit. Each service uses `AsyncSession` from `sqlalchemy.ext.asyncio`.

Chosen because it lets the codebase express database models as Python classes (see `app/models/` in each service) while keeping the SQL readable and testable. The async session integrates cleanly with FastAPI's dependency injection via `get_db()`.

Alternative not chosen: Tortoise ORM — async-first but less mature, smaller ecosystem.

### Alembic
Database migration tool. Each service has an `alembic/` directory with version files.

Chosen because it tracks schema changes as numbered scripts (`0001_initial.py`, `0002_business_tables.py`, etc.) that are applied in order and can be rolled back. The `env.py` in each service uses `run_async_migrations()` so migrations run with the same async driver as the application.

Alternative not chosen: manual SQL scripts — no rollback, no version tracking.

### RabbitMQ
A message broker implementing AMQP 0-9-1. Used as the event bus between services.

Chosen because it supports topic exchanges with routing keys, which maps naturally onto the event taxonomy (`machine.state.changed`, `machine.downtime.started`, `quality.nonconformance.raised`). Its per-message TTL feature is used directly for the retry queue ladder (5s, 30s, 120s). Publisher confirms provide at-least-once delivery guarantees from the relay.

Alternative not chosen: Apache Kafka — better for high-throughput log retention, but heavier to operate for a four-service academic project.

### aio-pika
An async Python client for RabbitMQ built on asyncio.

Chosen because it integrates with the same event loop as FastAPI and SQLAlchemy, allowing the outbox relay to be a single `asyncio.Task` running alongside the HTTP server.

Alternative not chosen: pika (synchronous) — would require a separate thread, complicating the lifecycle management.

### React (with TypeScript)
A component-based UI library. The frontend is built with React 18 and TypeScript strict mode.

Chosen because component reuse is valuable here — `KPICard`, `DataTable`, `StatusBadge`, and `Modal` are used across every page. TypeScript strict mode catches API contract mismatches at compile time (the types in `src/types/index.ts` mirror the backend Pydantic schemas exactly).

Alternative not chosen: Vue.js — equally capable, but React's ecosystem (Recharts, React Router) was selected.

### Vite
A build tool and development server for the frontend.

Chosen because it starts in milliseconds (ES module-native dev server), and its proxy configuration (`/api/*` → `http://localhost:80`) lets the dev server work without CORS issues. The production build produces a `dist/` directory served by nginx.

Alternative not chosen: Create React App (Webpack-based) — significantly slower hot reload.

### Recharts
A React charting library built on D3 primitives.

Chosen because it renders as SVG React components, so charts integrate with the same JSX tree as the rest of the UI. Used for `OEEGauge` (RadialBarChart), `TrendChart` (LineChart), and `DowntimeChart` (horizontal BarChart).

Alternative not chosen: Chart.js with react-chartjs-2 — Canvas-based, harder to style consistently with CSS modules.

### React Router (v6)
Client-side routing library.

Chosen because all routes share a single layout (Shell with Sidebar and TopBar) using the nested route / Outlet pattern. The `useParams` hook extracts IDs from paths like `/production/machines/:machineId`.

Alternative not chosen: TanStack Router — newer, type-safe, but less established.

### NGINX
A high-performance HTTP server and reverse proxy.

Used in two roles: as the API gateway (port 80, routes `/api/{service}/` paths to each backend service) and as the static file server inside the frontend container (port 3000, serves the Vite build output).

Chosen because it is lightweight, well-understood, and the routing rules required here are simple URL rewrites. The Docker Compose gateway uses `resolver 127.0.0.11` with `set $upstream` variables to force DNS re-resolution after service restarts — a common Docker Compose pattern.

Alternative not chosen: Traefik — dynamic auto-discovery is powerful but adds complexity that is not needed here.

### Docker and Docker Compose
Docker packages each service as an image. Docker Compose orchestrates all 8 services (postgres, rabbitmq, 4 app services, frontend, gateway) with a single `docker-compose up`.

Chosen because it reproduces the full stack on any developer machine without installing PostgreSQL or RabbitMQ locally. Named volumes persist data between restarts. Healthchecks (`pg_isready`, `rabbitmq-diagnostics ping`) ensure the dependency order is correct.

Alternative not chosen: Podman Compose — functionally similar but less tooling support.

### Kubernetes
Container orchestration. The `k8s/` directory contains Deployment, Service, PVC, ConfigMap, and Secret manifests.

Chosen as the target production runtime because it handles rolling updates, restarts failed pods, and manages secrets separately from application code. The production-machine-service deployment demonstrates resource limits (100m–500m CPU, 128–256Mi memory), liveness/readiness HTTP probes, and a PVC for PostgreSQL.

Alternative not chosen: AWS ECS — managed, but vendor-locked and not examined in the Scalable Services course.

---

## Section 4: Engineering Decisions and Trade-offs

### Transactional Outbox vs. Direct Publish

The problem: if a service writes to its database and then publishes to RabbitMQ, a crash between those two steps means the event is lost. The database is updated but no downstream service is notified.

The solution: in `ingest_machine_event` (`app/api/machine_events.py`), the handler writes the `MachineEvent` row, upserts `MachineState`, updates `DowntimePeriod`, and inserts 1–3 `OutboxEvent` rows, all in a single `await db.commit()`. The outbox relay (`app/messaging/relay.py`) then polls the `outbox_events` table every 2 seconds with `SELECT ... FOR UPDATE SKIP LOCKED`, publishes each row to RabbitMQ with publisher confirms enabled, and only marks the row `PUBLISHED` after receiving the broker ACK.

The cost: events are delivered with a latency of up to 2 seconds (the poll interval). The relay adds two extra round-trips to PostgreSQL per batch. If the relay crashes after publishing but before marking `PUBLISHED`, the event will be re-published (at-least-once, not exactly-once), so consumers must be idempotent — which they are, via the `processed_events` table.

### Separate Databases per Service vs. Shared Database

Each service has its own PostgreSQL database (`production_db`, `quality_db`, `intelligence_db`, `incident_db`) with its own role and no cross-database foreign keys. The init script (`scripts/init-databases.sh`) runs `REVOKE CONNECT ON DATABASE <each_db> FROM PUBLIC` so the roles cannot even connect to other databases.

Chosen because it enforces the service boundary at the infrastructure level. S3's `machine_status_snapshots` table is a projection of S1's data, not a pointer into S1's tables. This means S1 can change its schema without breaking S3.

The cost: no JOINs across services. Any cross-service query requires either an HTTP call or rebuilding data from events. Operational complexity is higher — four databases to back up, migrate, and monitor.

### In-memory Circuit Breaker vs. Redis-backed

The outbox relay reconnect loop in `run_relay()` (`app/messaging/relay.py`) is a plain `while True` with a 5-second backoff on exception. If the relay crashes or RabbitMQ goes down, the relay restarts automatically. This is a soft circuit breaker.

No Redis or external state store is used. The circuit breaker state lives in the process.

The cost: if the pod restarts (e.g., during a Kubernetes rolling update), the in-flight state is lost. A Redis-backed circuit breaker would survive pod restarts and could share state across replicas.

### Single Replica in Kubernetes vs. High Availability

All Kubernetes Deployments are set to `replicas: 1`. PostgreSQL uses `strategy: Recreate` (stops the old pod before starting a new one) and a single `ReadWriteOnce` PVC.

Chosen because the K8s manifests are demonstrative, not production. A single replica is sufficient to prove the deployment concept for a course submission.

What breaks if the pod dies: PostgreSQL — all four services lose their databases until the pod restarts. RabbitMQ — all four services lose their message bus. Any messages in-flight are lost unless persistence is configured correctly (RabbitMQ uses a named volume, so data survives, but in-flight messages may be lost). For a production system, PostgreSQL would use a StatefulSet with streaming replication and RabbitMQ would run as a 3-node cluster.

### NGINX Gateway vs. a Service Mesh

NGINX is configured as a simple reverse proxy in `gateway/nginx.conf`. It rewrites URL prefixes and proxies to hardcoded service names (`production-service:8001`, etc.).

A service mesh (Istio, Linkerd) would add mTLS between services, distributed tracing, circuit breaking at the network layer, and traffic splitting for canary deployments.

NGINX is enough here because: the services trust each other (no mTLS needed in a single namespace), there is no distributed tracing requirement, and the routing rules are static. Adding Istio would add significant operational overhead for a four-service system.

---

## Section 5: Implementation Challenges

### Database Connection Startup Race

Services start in parallel with Docker Compose. Even with `depends_on: postgres: condition: service_healthy`, there is a gap between the healthcheck passing (`pg_isready` returns 0) and Alembic finishing migrations. During this gap, a service may attempt to run queries against tables that do not yet exist.

How it is handled: Docker Compose restart policies (`restart: always` in the override) cause the service to crash-loop harmlessly until the database is ready. The 30-second `start_period` on service healthchecks prevents the gateway from routing to them before they are ready.

### RabbitMQ Topology Setup

All four services declare the full RabbitMQ topology via `declare_topology(channel)` in their respective `app/messaging/topology.py` files. This includes the main topic exchanges (`fp.machine.events`, `fp.quality.events`), the consumer queues, the retry queues with `x-message-ttl` and `x-dead-letter-routing-key`, and the DLQ queues bound to `fp.dead.letter` (direct exchange).

The challenge is that all declarations must be idempotent — if two services declare the same queue simultaneously at startup, the second declaration must not fail. RabbitMQ handles this: declaring an existing exchange or queue with identical parameters is a no-op. The relay in S1 declares the topology once before starting the poll loop.

### Idempotency Across Services

The same event can arrive twice at a consumer for legitimate reasons: the relay may republish if it receives an ACK timeout, or a consumer may crash after processing but before ACKing.

Three distinct idempotency mechanisms are used:

1. S1 — `machine_events` table uses `INSERT ... ON CONFLICT (id) DO NOTHING` where `id` is the client-supplied `event_id`. If `rowcount == 0`, the handler returns immediately without touching `machine_states` or `outbox_events`.

2. S3 and S4 — the `processed_events` table uses `pg_insert(...).on_conflict_do_nothing(index_elements=["event_id"])`. If `rowcount == 0` (already processed), `_guard_idempotency()` returns `True` and the handler returns immediately.

3. S4 — a second guard: `incidents.idempotency_key` has a UNIQUE constraint. The key is `"{source_event_id}:{source_service}"`. Even if the `processed_events` guard fails (e.g., the guard insert committed but the handler crashed before the incident insert), the incident insert itself uses `ON CONFLICT DO NOTHING`.

### OEE Edge Cases

The `compute_oee` function in `app/oee.py` (S3) handles four edge cases:

- `ppt <= 0`: returns `data_quality = "UNAVAILABLE"` with all ratios as `None`. The planned production time cannot be zero or negative.
- `run_time <= 0` (downtime exceeds PPT): `run_time = max(0.0, ppt - total_downtime_seconds)` prevents negative values, but then the UNAVAILABLE guard fires.
- `ideal_cycle_time_seconds` is None: `performance` is `None`, `oee` is `None`, `data_quality = "PARTIAL"`. The API accepts the query without ICT and returns partial results.
- Performance > 100%: `performance = min(performance, 1.0)` clamps it. This signals an ICT misconfiguration (the theoretical cycle time is set too slow for the actual throughput).

The test `test_oee_performance_clamped_to_one` in `tests/test_analytics.py` specifically verifies this clamp.

### TypeScript Strict Mode

The frontend `tsconfig.json` enables `erasableSyntaxOnly` and `noUnusedLocals`. Two classes of issues arose:

- `noUnusedLocals` flagged imported types that were only used as type annotations in JSX props. These required either using them in a value position or importing them with `import type`.
- `erasableSyntaxOnly` prohibits constructs that are erased at runtime but have different semantics under TypeScript's `isolatedModules` mode (such as `const enum`). This forced use of plain string union types (e.g., `'RUNNING' | 'IDLE' | 'STOPPED' | 'FAULT'`) throughout `src/types/index.ts` instead of TypeScript enums.

### NGINX Docker vs. Kubernetes Resolver Difference

The Docker Compose gateway (`gateway/nginx.conf`) uses:
```
resolver 127.0.0.11 valid=5s ipv6=off;
set $upstream "http://production-service:8001";
proxy_pass $upstream;
```

This forces NGINX to re-resolve the DNS name every 5 seconds using Docker's embedded DNS (`127.0.0.11`), which is necessary because Docker Compose may recycle container IPs after a restart. Without this pattern, NGINX caches the IP at startup and routes to a stale address after a container restart.

The Kubernetes ConfigMap version (`k8s/gateway/configmap.yaml`) uses plain `proxy_pass http://production-service:8001` without the resolver directive, because kube-dns (CoreDNS) handles IP updates transparently via the Service object. Using the Docker pattern in Kubernetes would require knowing the kube-dns IP, which varies by cluster.

---

## Section 6: Technical Learning Guide

---

### Concept: Microservices and Service Boundaries

**Simple explanation:** A microservice is a small, independently deployable program that owns a specific business capability and its own data. Services talk to each other through well-defined interfaces (HTTP APIs or message queues), not by sharing a database. If one service crashes, the others keep running.

**Where it appears in FactoryPulse:** Each of the four services under `services/` has its own `Dockerfile`, its own Alembic migrations, its own PostgreSQL database, and its own `requirements.txt`. S3 (`operations-intelligence-service`) never imports from S1's code — it only reads messages that S1 publishes to RabbitMQ.

**Concrete code example:** The init script at `scripts/init-databases.sh` runs `REVOKE CONNECT ON DATABASE production_db FROM PUBLIC` after creating `quality_user`. This makes the boundary physical: even if a bug in the quality service tried to query `production_db`, the database would refuse the connection.

**Why we chose it:** The Scalable Services course requires a system that can be scaled, updated, and deployed per component. A monolith cannot have its quality module restarted independently of its production module.

**Self-test question:** If the quality-inspection-service database goes down, which other services are affected? Answer: only S2. S3 and S4 have already consumed and stored the events they care about in their own databases.

---

### Concept: REST APIs and FastAPI

**Simple explanation:** A REST API is a web interface where clients send HTTP requests (GET, POST, etc.) to named paths (called routes), and the server responds with structured data (JSON). FastAPI is a Python framework that maps Python functions directly onto those routes, validates request bodies automatically, and generates documentation.

**Where it appears in FactoryPulse:** Every service has an `app/api/` directory. For example, `app/api/machine_events.py` in S1 defines the `POST /machine-events` endpoint as `async def ingest_machine_event(body: MachineStateEventCreate, db: AsyncSession = Depends(get_db))`. FastAPI reads the `MachineStateEventCreate` type annotation and validates the JSON body against it before calling the function. If validation fails, FastAPI returns HTTP 422 automatically.

**Concrete code example:** The `downtime_reason_code` field validator in `MachineStateEventCreate` (S1 schemas) uses a Pydantic `@field_validator`:
```python
@field_validator("downtime_reason_code")
def reason_code_only_on_downtime(cls, v, info):
    if v is not None and info.data.get("new_state") not in {"STOPPED", "FAULT"}:
        raise ValueError("downtime_reason_code can only be set when new_state is STOPPED or FAULT")
    return v
```
This runs before the route handler is called. The test `test_ingest_downtime_code_on_running_rejected` in `tests/test_api.py` confirms it returns 422.

**Why we chose it:** FastAPI's automatic validation removes boilerplate. Without it, every handler would need manual `if body.get("new_state") not in VALID_STATES: return 422`.

**Self-test question:** Where does FastAPI get the information to generate the `/docs` OpenAPI page? Answer: from the Python type annotations on route function parameters and return types, plus the Pydantic model field definitions.

---

### Concept: PostgreSQL and SQLAlchemy Async

**Simple explanation:** PostgreSQL stores data in tables with rows and columns, with strict rules about what data is valid (types, constraints, foreign keys). SQLAlchemy is a Python library that lets you write Python classes that map to those tables, and execute queries using Python rather than raw SQL strings. The async variant uses `await` so the Python event loop is not blocked while waiting for the database.

**Where it appears in FactoryPulse:** Each service defines its models in `app/models/`. For example, in S1, `app/models/machine_event.py` defines a `MachineEvent` SQLAlchemy class with `__tablename__ = "machine_events"`. The `app/database.py` in each service creates the `AsyncSession` factory using `create_async_engine` with the `postgresql+asyncpg` dialect.

**Concrete code example:** The machine state upsert in S1's `ingest_machine_event` uses a PostgreSQL-specific insert:
```python
stmt = pg_insert(MachineState).values(...).on_conflict_do_update(
    index_elements=["machine_id"],
    set_={...}
)
result = await db.execute(stmt)
```
This is a single SQL `INSERT ... ON CONFLICT (machine_id) DO UPDATE` statement — atomic at the database level.

**Why we chose it:** SQLAlchemy's async session integrates with FastAPI's dependency injection (`Depends(get_db)`), which automatically opens a session per request and closes it after the response. Using raw asyncpg would require writing connection management manually.

**Self-test question:** Why does each handler call `await db.commit()` exactly once at the end, rather than committing after each `db.add()`? Answer: to ensure all writes (business row + outbox row) are in the same atomic transaction. If the commit fails, nothing is written.

---

### Concept: Database Migrations with Alembic

**Simple explanation:** When you change your database schema (add a column, create a table), you need a controlled, versioned way to apply that change to every environment (dev, staging, production) without losing data. Alembic tracks each schema change as a numbered Python script with an `upgrade()` and a `downgrade()` function.

**Where it appears in FactoryPulse:** Each service has an `alembic/versions/` directory. S1 has `0001_initial.py` (creates `outbox_events`) and `0002_business_tables.py` (creates `production_lines`, `machines`, `shifts`, `machine_events`, `machine_states`, `downtime_periods`, `machine_severity_config`). S2 has a third migration, `0003_disposition_constraint.py`, which adds the check constraint `ck_nonconformance_disposition_outcome_required` after the initial tables were already created.

**Concrete code example:** `alembic/env.py` in each service defines `run_async_migrations()`:
```python
async def run_async_migrations():
    connectable = create_async_engine(settings.DATABASE_URL)
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
```
This uses the same `asyncpg` driver as the application, ensuring the migration connects through the same code path.

**Why we chose it:** Without Alembic, adding the `ck_nonconformance_disposition_outcome_required` check constraint in S2 (migration 0003) would require manually running SQL against each deployed database. With Alembic, `alembic upgrade head` applies all pending migrations.

**Self-test question:** What would happen if you ran `alembic upgrade head` on a database that already has all migrations applied? Answer: Alembic checks the `alembic_version` table, sees the current head is already applied, and does nothing.

---

### Concept: RabbitMQ and Async Messaging

**Simple explanation:** RabbitMQ is a message broker — a server that accepts messages from producers and routes them to queues where consumers can read them. A topic exchange routes messages by a pattern-matching routing key (like `machine.downtime.started`). A queue is a named buffer where messages wait until a consumer picks them up. Bindings connect exchanges to queues with a routing key pattern.

**Where it appears in FactoryPulse:** `app/messaging/topology.py` in S1 declares the full topology. The exchange `fp.machine.events` is a topic exchange. The queue `fp.intelligence.machine` is bound to it with routing key `machine.#` — the `#` wildcard matches any number of words, so it receives `machine.state.changed`, `machine.downtime.started`, and `machine.downtime.ended`.

**Concrete code example from topology.py (S1):** The retry queue pattern:
```python
await channel.declare_queue(
    "fp.intelligence.machine.retry.5s",
    durable=True,
    arguments={
        "x-message-ttl": 5000,
        "x-dead-letter-exchange": "fp.machine.events",
        "x-dead-letter-routing-key": "machine.#"
    }
)
```
When a message is nacked and routed here, it sits for 5 seconds (TTL), then RabbitMQ automatically republishes it back to `fp.machine.events` with routing key `machine.#`, where it enters the main queue again.

**Why we chose it:** Topic exchanges allow S3 to subscribe to `machine.#` (all machine events) and S4 to subscribe to `machine.downtime.#` (only downtime events) using the same exchange. No code change is needed in S1 to add a new subscriber.

**Self-test question:** What is the difference between a durable queue and a persistent message? Answer: A durable queue survives RabbitMQ restarts (the queue definition is stored on disk). A persistent message (delivery_mode=2) survives RabbitMQ restarts if it is in a durable queue. Both are needed for guaranteed delivery.

---

### Concept: Transactional Outbox Pattern

**Simple explanation:** The transactional outbox pattern solves the dual-write problem: you need to update your database AND send a message, but you cannot do both atomically. The solution is to write the message into a table in your own database (the outbox) as part of the same transaction as the business data. A separate worker then reads from that table and sends the message to the broker.

**Where it appears in FactoryPulse:** In S1's `ingest_machine_event` function (`app/api/machine_events.py`), every event that modifies state also inserts rows into `outbox_events` in the same `await db.commit()`. The relay worker is started as an `asyncio.Task` in `lifespan(app)` (`app/main.py`) via `asyncio.create_task(run_relay(...))`.

**Concrete code example:** The relay's poll function in `app/messaging/relay.py`:
```python
# SELECT ... FOR UPDATE SKIP LOCKED ensures concurrent relay instances
# don't pick up the same rows
result = await session.execute(
    select(OutboxEvent)
    .where(OutboxEvent.status == "PENDING")
    .where(or_(OutboxEvent.next_attempt_at.is_(None), OutboxEvent.next_attempt_at <= now))
    .order_by(OutboxEvent.created_at)
    .limit(BATCH_SIZE)
    .with_for_update(skip_locked=True)
)
```
After publishing with publisher confirms, the relay sets `status = "PUBLISHED"` and `published_at = now`.

**Why we chose it:** Without the outbox, if the service crashed after `db.commit()` but before `channel.publish()`, the event would be lost forever. With the outbox, the event stays in the database until the relay successfully delivers it.

**Self-test question:** If the relay publishes the message to RabbitMQ but then crashes before it marks the outbox row as PUBLISHED, what happens? Answer: On restart, the relay finds the row still in PENDING status, publishes it again. This is at-least-once delivery. The consumer's `processed_events` guard prevents the duplicate from causing a double-write.

---

### Concept: Event-Driven Architecture

**Simple explanation:** In an event-driven system, services communicate by emitting events ("something happened") rather than by calling each other directly. A service that cares about an event subscribes to it and reacts when it arrives. The emitting service does not know or care who is listening.

**Where it appears in FactoryPulse:** S1 never calls S3's API when a machine changes state. Instead, S1 publishes a `machine.state.changed` event to `fp.machine.events`. S3 consumes `fp.intelligence.machine` (bound to `machine.#`), and its handler `handle_machine_state_changed` upserts the `machine_status_snapshots` table. S4 consumes `fp.incident.downtime` (bound to `machine.downtime.#`), and its handler `handle_machine_downtime_started` creates an `Incident` row.

**Concrete code example:** S3's `handlers.py` dispatch table:
```python
HANDLERS = {
    "machine.state.changed": handle_machine_state_changed,
    "machine.downtime.started": handle_machine_downtime_started,
    "machine.downtime.ended": handle_machine_downtime_ended,
    "quality.inspection.completed": handle_quality_inspection_completed,
}
```
In `_consume_queue`, the envelope's `event_type` field is used as the key. Unknown event types are silently acked and discarded.

**Why we chose it:** If S3 polled S1's API instead of consuming events, it would add load to S1 proportional to the number of consumers. With events, S1's load is constant regardless of how many services subscribe. It also means S3 can be added or removed without touching S1's code.

**Self-test question:** What happens to S3's `machine_status_snapshots` data if S1's outbox relay is stopped for one hour and then restarted? Answer: The events accumulate in S1's `outbox_events` table with status PENDING. When the relay restarts, it processes them in order. S3 eventually receives all events and its snapshots catch up. No data is lost.

---

### Concept: Idempotency

**Simple explanation:** An operation is idempotent if performing it multiple times has the same effect as performing it once. In distributed systems, messages can be delivered more than once (network retries, broker restarts), so handlers must be designed so that processing a duplicate message does not cause duplicate side effects.

**Where it appears in FactoryPulse:** Three places:

1. S1's HTTP layer: `machine_events` table uses `INSERT INTO machine_events ... ON CONFLICT (id) DO NOTHING`. The `id` is the client-supplied `event_id`. If `rowcount == 0`, the handler in `ingest_machine_event` returns immediately.

2. S3 and S4's consumer layer: `_guard_idempotency(session, event_id, event_type)` in each service's `handlers.py` inserts into `processed_events` with `on_conflict_do_nothing`. Returns `True` if already processed.

3. S4's incident layer: `_build_idempotency_key(source_event_id, source_service)` creates a composite key `"{source_event_id}:{source_service}"` stored in `incidents.idempotency_key` (UNIQUE). The incident insert uses `ON CONFLICT DO NOTHING` on this column.

**Concrete code example from S4 `handlers.py`:**
```python
async def _guard_idempotency(session, event_id: str, event_type: str) -> bool:
    stmt = pg_insert(ProcessedEvent).values(
        event_id=event_id, event_type=event_type
    ).on_conflict_do_nothing(index_elements=["event_id"])
    result = await session.execute(stmt)
    return result.rowcount == 0  # True = already processed, skip
```

**Why we chose it:** At-least-once delivery from the outbox relay is a guarantee, not a risk. The consumer must be robust to duplicates. Without the guard, a duplicate `machine.downtime.started` event would open a second incident for the same downtime period.

**Self-test question:** Why are there two idempotency layers in S4 (processed_events AND incidents.idempotency_key)? Answer: The first layer (processed_events) is fast and prevents the handler logic from running at all. The second layer (incidents.idempotency_key) is a safety net: if the processed_events insert commits but the handler crashes before the incident insert, the next delivery of the same event will be caught at the incident insert rather than creating a duplicate.

---

### Concept: Retries, DLQs, and Publisher Confirms

**Simple explanation:** When a consumer fails to process a message, it should be retried after a delay rather than lost or immediately retried in a tight loop. A Dead Letter Queue (DLQ) is a final destination for messages that have exhausted all retries. Publisher confirms are a protocol feature where the broker ACKs each message once it is safely stored, so the publisher knows delivery succeeded.

**Where it appears in FactoryPulse:** Each main consumer queue has three retry queues: `.retry.5s`, `.retry.30s`, `.retry.120s`, each with an `x-message-ttl` and an `x-dead-letter-routing-key` pointing back to the main queue. After `MAX_RETRIES = 3`, `_route_to_retry_or_dead` routes to the `.dead` queue bound to the `fp.dead.letter` direct exchange.

The outbox relay in S1 and S2 enables publisher confirms on the channel. After calling `await channel.basic_publish(...)`, it awaits the broker ACK. If RabbitMQ returns a nack (message unroutable), the relay catches `MessageProcessError` and immediately marks the outbox row `FAILED`.

**Concrete code example from S3/S4 `consumer.py`:**
```python
async def _route_to_retry_or_dead(channel, message, queue_name, retry_count):
    if retry_count < MAX_RETRIES:
        delays = [5, 30, 120]
        delay = delays[min(retry_count, len(delays) - 1)]
        retry_queue = f"{queue_name}.retry.{delay}s"
        await channel.default_exchange.publish(
            Message(message.body, headers={...}),
            routing_key=retry_queue
        )
    else:
        await channel.default_exchange.publish(
            Message(message.body, ...),
            routing_key=f"{queue_name}.dead"
        )
    await message.ack()
```

**Why we chose it:** Without retries, a transient database error during event handling would cause the message to be nacked and potentially lost. The delay ladder (5s, 30s, 120s) gives the database time to recover. The DLQ preserves messages for manual inspection rather than silently dropping them.

**Self-test question:** Why does the consumer call `await message.ack()` even when routing to the DLQ? Answer: Because RabbitMQ's nack would cause the message to be requeued and processed again. Acking it and publishing to the DLQ manually gives the system control over the routing rather than triggering an infinite nack loop.

---

### Concept: OEE Calculation

**Simple explanation:** OEE (Overall Equipment Effectiveness) is a manufacturing KPI that measures how effectively a machine is used. It is the product of three ratios: Availability (how much of the planned time was the machine actually running), Performance (how fast the machine ran compared to its theoretical maximum speed), and Quality (what fraction of output was good). A perfect OEE is 100%, meaning the machine ran all planned time, at full speed, with no defects. A world-class OEE is typically 85%.

**Where it appears in FactoryPulse:** `app/oee.py` in S3 contains the `compute_oee` function. The analytics API in `app/api/analytics.py` calls it in `get_machine_oee` and `get_line_oee`.

**Concrete code example (exact formulas):**
```
ppt      = planned_production_time_seconds  # caller subtracts break_time first
run_time = max(0.0, ppt - total_downtime_seconds)

availability = run_time / ppt

performance  = (total_pieces * ideal_cycle_time_seconds) / run_time
performance  = min(performance, 1.0)   # clamp: >100% means ICT is misconfigured

quality      = good_pieces / total_pieces

oee          = availability * performance * quality
```

**Why we chose it:** OEE is the standard KPI for discrete manufacturing. It is dimensionless (a ratio), so it is comparable across machines and shifts without needing to know the machine's design specs. The three-component structure makes it diagnostic: a low Availability points to downtime issues, low Performance points to slow running, low Quality points to defects.

**Self-test question:** A machine has PPT of 8 hours, total downtime of 2 hours, produces 1000 parts at an ideal cycle time of 20 seconds, and 50 parts are defective. Calculate OEE. Answer: run_time = 21600s. Availability = 21600/28800 = 0.75. Performance = (1000 × 20) / 21600 = 0.926, clamped at 0.926. Quality = 950/1000 = 0.95. OEE = 0.75 × 0.926 × 0.95 = 0.659 (65.9%).

---

### Concept: Docker and Docker Compose

**Simple explanation:** Docker packages an application and all its dependencies into an image — a snapshot that can run identically on any machine. A container is a running instance of an image. Docker Compose is a tool that runs multiple containers together, connecting them through a shared virtual network, and manages their startup order.

**Where it appears in FactoryPulse:** `docker-compose.yml` defines 8 services. The `postgres` service uses `image: postgres:16-alpine` and mounts `./scripts/init-databases.sh` as an init script. The application services use `build: context: .` with a `Dockerfile` path. The `gateway` service uses `image: nginx:1.27-alpine` and mounts `./gateway/nginx.conf` as a read-only volume.

**Concrete code example from `docker-compose.yml` (S1 healthcheck):**
```yaml
healthcheck:
  test: ["CMD", "curl", "-sf", "http://localhost:8001/health"]
  interval: 15s
  timeout: 5s
  retries: 3
  start_period: 30s
```
The `start_period: 30s` means Docker Compose does not count failed healthchecks against the retry limit for the first 30 seconds, giving the service time to run Alembic migrations before accepting traffic.

The dev override file `docker-compose.override.yml` volume-mounts `./services/production-machine-service:/app` so that code changes are reflected immediately without rebuilding the image, and runs uvicorn with `--reload`.

**Why we chose it:** Docker Compose eliminates the "works on my machine" problem. Any developer can run `docker compose up` and get an identical environment with all four services, PostgreSQL, RabbitMQ, the gateway, and the frontend.

**Self-test question:** Why does the `gateway` service not have a `condition: service_healthy` dependency on the application services? Answer: Looking at the compose file, `depends_on` for the gateway has no condition — it is order-only. This means the gateway may start before the services are ready. NGINX will return 502 for those requests until the services pass their healthchecks, which is acceptable because NGINX will retry the upstream connection on the next request.

---

### Concept: Kubernetes

**Simple explanation:** Kubernetes (K8s) is a container orchestration platform. It runs containers (grouped into Pods), restarts them if they crash (Deployments), exposes them on a stable network address (Services), stores credentials securely (Secrets), provides non-secret configuration (ConfigMaps), and attaches persistent storage (PersistentVolumeClaims).

**Where it appears in FactoryPulse:** The `k8s/` directory contains manifests for postgres, rabbitmq, gateway, and production-service. The `k8s/namespace.yaml` creates the `factorypulse` namespace. The `k8s/secret.yaml` stores the five database passwords and the RabbitMQ password as opaque secrets (base64-encoded). The `k8s/configmap.yaml` stores non-sensitive config like `RABBITMQ_HOST=rabbitmq` and `LOG_LEVEL=INFO`.

**Concrete code example from the production-service Deployment:**
```yaml
livenessProbe:
  httpGet:
    path: /health
    port: 8001
  initialDelaySeconds: 30
  periodSeconds: 15
  failureThreshold: 3
readinessProbe:
  httpGet:
    path: /ready
    port: 8001
  initialDelaySeconds: 10
  periodSeconds: 5
  failureThreshold: 3
```
The liveness probe calls `/health` (always returns 200 if the process is alive). The readiness probe calls `/ready` (runs `SELECT 1` against the database) — if the database is unreachable, the pod is removed from the Service's endpoint list and traffic stops routing to it.

**Why we chose it:** Kubernetes enables zero-downtime rolling updates, automatic pod restart on crash, and horizontal scaling (increase `replicas`). For a Scalable Services course, demonstrating a K8s deployment proves the system is designed for production, not just for local development.

**Self-test question:** What is the difference between a liveness probe and a readiness probe? Answer: A failing liveness probe causes Kubernetes to kill and restart the pod. A failing readiness probe removes the pod from the Service endpoints (stops routing traffic to it) but does not restart it. The readiness probe is used when the application is temporarily unhealthy (e.g., database connection lost) but should not be killed.

---

### Concept: React, TypeScript, and API Integration

**Simple explanation:** React is a JavaScript library for building user interfaces as a tree of components. Each component is a function that returns HTML-like JSX. TypeScript adds static types to JavaScript, so the editor and compiler catch type errors before the code runs. The frontend fetches data from the backend APIs using the browser's `fetch` API, wrapped in custom hooks.

**Where it appears in FactoryPulse:** `src/api/client.ts` defines the `request<T>` function that wraps `fetch`, parses errors, and returns typed responses. `src/hooks/useApi.ts` defines `useApi<T>(loader, deps)` which manages loading/error/data state for any API call, and `usePolling<T>(loader, intervalMs, deps)` which re-calls the loader on a timer.

**Concrete code example from `src/hooks/useApi.ts`:**
```typescript
export function useApi<T>(loader: () => Promise<T>, deps: unknown[]) {
  const [state, setState] = useState<{ data: T | null; loading: boolean; error: string | null }>({
    data: null, loading: true, error: null
  });
  const loaderRef = useRef(loader);
  loaderRef.current = loader;

  const refetch = useCallback(async () => {
    setState(s => ({ ...s, loading: true, error: null }));
    try {
      const data = await loaderRef.current();
      setState({ data, loading: false, error: null });
    } catch (err) {
      const msg = err instanceof ApiError ? err.detail : String(err);
      setState({ data: null, loading: false, error: msg });
    }
  }, deps); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { refetch(); }, [refetch]);
  return { ...state, refetch };
}
```

**Why we chose it:** The `useApi` hook centralises all loading/error/data state management. Without it, every page would repeat the same `useEffect` + `useState` boilerplate. The generic `<T>` type parameter means TypeScript knows the exact shape of `state.data` based on what the loader returns — for example, `useApi(() => productionApi.listLines(), [])` gives `data: ProductionLine[] | null`.

**Self-test question:** Why does `usePolling` add a `setInterval` on top of `useApi` rather than implementing polling from scratch? Answer: `useApi` already handles loading/error/data state and the refetch function. `usePolling` only needs to call `refetch()` on a timer. Code reuse keeps both hooks consistent in their state shape.

---

## Section 7: Known Limitations and Future Improvements

### No Init Containers for Database Readiness

**Current behaviour:** Services crash-loop on startup until their database and RabbitMQ are ready. Docker Compose restart policies absorb this. In Kubernetes, the pod restarts with exponential backoff (`CrashLoopBackOff`), which can take minutes to recover.

**Improvement:** Add an init container to each service pod that runs `until pg_isready -h postgres; do sleep 1; done` before the main container starts. This prevents the CrashLoopBackOff penalty. Alternatively, use a startup probe with a generous `failureThreshold` to give Alembic time to complete.

### Single Replica PostgreSQL and RabbitMQ

**Current behaviour:** Both run as single instances. If either pod dies, all four application services lose their backend until the pod restarts. Data on the PVC survives pod restarts but not node failures.

**Improvement:** PostgreSQL — use a managed cloud database (AWS RDS, GCP Cloud SQL) or a Kubernetes operator (CloudNativePG, Zalando Postgres Operator) for automatic failover. RabbitMQ — deploy as a 3-node cluster using the RabbitMQ Cluster Operator. Both require `ReadWriteMany` PVCs or network storage.

### No Authentication or Authorisation

**Current behaviour:** All API endpoints are unauthenticated. Any client on the network can create incidents, transition machines to FAULT, or close inspection batches.

**Improvement:** Add OAuth 2.0 / JWT authentication at the gateway layer. NGINX can validate JWT tokens using the `ngx_http_auth_jwt_module` or proxy to an auth service. Each service would then receive a validated `X-User-ID` header. Role-based access control (RBAC) could be enforced per endpoint.

### In-memory Circuit Breaker

**Current behaviour:** The relay reconnect loop in `run_relay()` is a simple try/except with 5-second backoff. This state is lost on pod restart.

**Improvement:** Use a Redis-backed circuit breaker (e.g., the `circuitbreaker` Python library with a Redis state backend). This would allow multiple relay replicas to share circuit state, and the circuit would remain open across restarts if the downstream is known to be down.

### Polling Outbox vs. LISTEN/NOTIFY

**Current behaviour:** The relay polls `outbox_events` every 2 seconds (`POLL_INTERVAL = 2`). Under low load, this means up to 2 seconds of unnecessary latency for every event.

**Improvement:** Replace the polling loop with PostgreSQL's `LISTEN/NOTIFY`. After each `INSERT INTO outbox_events`, the application issues `NOTIFY outbox_new`. The relay connects with a persistent `LISTEN outbox_new` and wakes immediately when new rows appear. This reduces latency from ~2s to ~1ms and eliminates the constant polling load.

### No Horizontal Scaling Tested

**Current behaviour:** All services run as single containers. The outbox relay uses `SELECT ... FOR UPDATE SKIP LOCKED` which does support multiple relay instances, but this has not been tested with more than one replica.

**Improvement:** Increase `replicas: 2` for each application service in the K8s Deployment. The relay's `SKIP LOCKED` pattern should handle concurrent publishers correctly. The HTTP servers are stateless and should scale transparently. Load test with k6 or Locust to verify correctness under concurrent load.

### Only One K8s Service Has Full Manifests

**Current behaviour:** Only `production-machine-service` has a complete K8s manifest set. The other three services and the frontend do not have K8s manifests.

**Improvement:** Create Deployment, Service, and ConfigMap manifests for quality, intelligence, incident, and frontend services following the same pattern as the production-service manifests. Add a Helm chart to template the repeated patterns (most values differ only by service name and port number).

---

## Section 8: 30 Viva Questions with Answers

### Overall Architecture (5 Questions)

**Q1. Why do you have four separate services rather than one? What is the boundary between them?**

The four services correspond to four distinct business capabilities with different scaling, availability, and change characteristics. S1 (production-machine-service) is on the write path for every machine state change — it needs high write throughput and low latency. S3 (operations-intelligence-service) is on the read path for analytics — it needs to aggregate data without impacting the write path. Keeping them separate means S3 can be scaled independently or even rebuilt from scratch by replaying the event log. The boundary is enforced at three levels: separate databases (the init script revokes cross-database connect), separate processes (separate containers), and no shared code imports across services at runtime.

**Q2. How does data flow from a machine state change in S1 to an incident being created in S4?**

1. A machine state change is POSTed to S1's `POST /machine-events`. If the new state is STOPPED or FAULT, `ingest_machine_event` creates a `DowntimePeriod` row and writes a `machine.downtime.started` outbox event into `outbox_events`, all in the same database transaction.
2. S1's relay worker (`run_relay`) polls `outbox_events` and publishes the event to RabbitMQ exchange `fp.machine.events` with routing key `machine.downtime.started`.
3. RabbitMQ routes the message to `fp.incident.downtime` (bound with `machine.downtime.#`).
4. S4's consumer (`_consume_queue`) reads the message, calls `handle_machine_downtime_started`, which calls `_guard_idempotency` and then inserts a new `Incident` row with `incident_type = MACHINE_DOWNTIME`.
5. The incident is now queryable via `GET S4/incidents`.

**Q3. What guarantees that an event published by S1 is never lost, even if S4 crashes immediately after receiving it?**

Three mechanisms together:
- S1's outbox relay uses publisher confirms. The message is not marked `PUBLISHED` in the outbox until RabbitMQ ACKs it. If RabbitMQ is down, the row stays `PENDING` and the relay retries.
- RabbitMQ queues are declared as durable and messages are sent with delivery mode PERSISTENT. If RabbitMQ restarts, the message survives on disk.
- S4's consumer does not ACK the message until after it has successfully committed the incident row to its database. If S4 crashes before ACKing, RabbitMQ redelivers the message when S4 reconnects. S4's `_guard_idempotency` prevents the redelivered message from creating a duplicate incident.

**Q4. The operations-intelligence-service has no foreign keys to any other service's tables. How does it know which machine a downtime record belongs to?**

The event envelope published by S1 contains `machine_id`, `line_id`, and `plant_id` in the payload (from `MachineDowntimeStartedPayload` in `packages/fp-events/fp_events/machine.py`). S3's `handle_machine_downtime_started` reads these directly from the envelope payload and stores them in its own `machine_downtime_records` table. No cross-service foreign key is needed because the IDs are UUIDs generated once at creation time in S1 and carried in every event.

**Q5. If you were to add a fifth service — say, a reporting service that sends daily email summaries — how would you add it without changing any existing service?**

The only change needed is to declare a new queue (e.g., `fp.reporting.daily`) and bind it to `fp.machine.events` with routing key `machine.#` and to `fp.quality.events` with routing key `quality.#`. The topology declaration is idempotent, so the existing services can declare the new queue at startup without breaking anything. The reporting service consumes this queue and builds its summaries. S1, S2, S3, and S4 do not need to know the reporting service exists — they just publish to the same exchanges they already use.

---

### Specific Service Implementation (5 Questions)

**Q6. Walk me through exactly what happens in S1 when a duplicate machine event arrives — same event_id submitted twice.**

The first submission: `ingest_machine_event` executes `INSERT INTO machine_events (id, ...) VALUES (...) ON CONFLICT (id) DO NOTHING`. `rowcount == 1`, so it proceeds to upsert `machine_states`, update `downtime_periods`, and insert `outbox_events` rows, then commits.

The second submission with the same `event_id`: the same INSERT executes but `rowcount == 0` because the row already exists. The handler immediately calls `await db.commit()` (to release the `SELECT machine_states FOR UPDATE` lock that was taken earlier) and returns a response with the current machine state and `downtime_period_opened=False, downtime_period_closed=False`. No outbox event is written, no machine state is changed.

This is tested in `test_ingest_duplicate_event_id_returns_idempotent_response` in `tests/test_api.py`.

**Q7. The machine_states table has a row per machine rather than storing history. How do you detect a stale event — an event that arrives out of order?**

The `_is_newer(incoming, state, incoming_created_at)` function in `app/api/machine_events.py` applies a three-level tiebreaker:
1. `event_time` (the wall-clock time the event represents): later wins.
2. If `event_time` is equal: `created_at` (the application-side timestamp captured just before the INSERT): later wins.
3. If both are equal: lexicographic comparison of the UUID string of `event_id`: higher wins.

This tiebreaker is deterministic — given the same two events, the result is always the same regardless of which arrives first. The raw `machine_events` row is still persisted (the INSERT had `rowcount == 1`), so the event is not lost, but the state machine and outbox are not updated.

**Q8. How does the nonconformance state machine in S2 prevent an illegal transition?**

In `app/api/inspection.py`, `transition_nonconformance` checks `NC_VALID_TRANSITIONS[nc.status]` (defined in `app/models/nonconformance.py`). The valid transitions are `OPEN → UNDER_REVIEW → DISPOSITIONED`. `DISPOSITIONED` maps to an empty set (terminal state). If `target_status` is not in the allowed set, the handler returns HTTP 422 with the message "Cannot transition from {status} to {target_status}. Allowed: {allowed}".

A second guard exists at the database level: `migration 0003_disposition_constraint.py` adds a PostgreSQL CHECK constraint `ck_nonconformance_disposition_outcome_required`: `status != 'DISPOSITIONED' OR disposition_outcome IS NOT NULL`. This means even if the application bug bypassed the transition check, the database would reject the row.

**Q9. How does the OEE line aggregation avoid the common mistake of averaging percentages?**

The `get_line_oee` function in S3's `app/api/analytics.py` queries `machine_downtime_records` and `production_counts` for all machines on the line, sums `total_downtime_seconds`, `total_pieces`, and `good_pieces` across all machines, then calls `compute_oee` once on those totals. It never computes per-machine OEE and averages them. Averaging percentages is incorrect because a machine that ran for 10 minutes contributes equally to the average as one that ran for 10 hours, distorting the line-level metric.

**Q10. How does the incident service ensure that a corrective action cannot be added to a closed incident?**

In `create_corrective_action` (`app/api/incidents.py`), after fetching the incident, the handler checks:
```python
if incident.status == "CLOSED":
    raise HTTPException(status_code=409, detail="Cannot add corrective action to a CLOSED incident")
```
This is tested in `test_add_corrective_action_to_closed_incident` in `tests/test_incidents.py`. Note that this is an application-level check, not a database constraint — the trade-off is that the database alone would not prevent it if accessed directly.

---

### Messaging, RabbitMQ, and Outbox (5 Questions)

**Q11. What is a topic exchange and how is it used here?**

A topic exchange routes messages based on a routing key that uses dot-separated words. The key can contain wildcards: `*` matches exactly one word, `#` matches zero or more words. In FactoryPulse, the exchange `fp.machine.events` receives messages with keys like `machine.state.changed`, `machine.downtime.started`, `machine.downtime.ended`. S3's queue `fp.intelligence.machine` is bound with `machine.#` — it receives all three. S4's queue `fp.incident.downtime` is bound with `machine.downtime.#` — it receives only the two downtime events, not `machine.state.changed`.

**Q12. Why is `SELECT ... FOR UPDATE SKIP LOCKED` used in the outbox relay?**

If two relay instances run simultaneously (e.g., during a rolling deployment, two pods overlap briefly), both might select the same batch of PENDING rows. Without locking, both would publish the same events, causing duplicates. `FOR UPDATE` locks the selected rows so the second relay instance cannot select them. `SKIP LOCKED` means the second instance skips already-locked rows rather than waiting — it picks the next unlocked batch. This allows two relay instances to work in parallel on different rows without blocking each other.

**Q13. What happens to a message that fails all three retries?**

`_route_to_retry_or_dead` in the consumer routes it to `{queue_name}.dead` (e.g., `fp.intelligence.machine.dead`). This queue is bound to the `fp.dead.letter` direct exchange. The message is ACKed from the main queue (so it is not redelivered) and placed in the DLQ. From there, an operator can inspect the message, fix the underlying issue, and requeue it manually. The DLQ is durable and persists across RabbitMQ restarts.

**Q14. What is the retry delay ladder and why is it exponential?**

Attempt 1 fails → route to `.retry.5s` (5 second TTL) → requeued after 5s.
Attempt 2 fails → route to `.retry.30s` (30 second TTL) → requeued after 30s.
Attempt 3 fails → route to `.retry.120s` (120 second TTL) → requeued after 120s.
Attempt 4 fails → route to `.dead` (no more retries).

The delays are exponential (5, 30, 120) rather than fixed because most transient failures (database connection reset, brief network blip) resolve within seconds. A short first retry catches these quickly. The longer subsequent delays prevent a malfunctioning service from flooding the broker with rapid retries — a form of backpressure.

**Q15. The outbox relay marks events FAILED permanently after three attempts. What condition triggers this, and is there any way to recover?**

In S1's relay: `MessageProcessError` (the message was unroutable — no binding matched the routing key) triggers immediate permanent FAILED status. Any other exception increments `attempts`. After `attempts >= 3`, the event is marked FAILED permanently.

Recovery options: since the row is in PostgreSQL, an operator can manually reset `status = 'PENDING'`, `attempts = 0`, `next_attempt_at = NULL` and the relay will pick it up on the next poll. Alternatively, if the routing key was wrong (misconfigured exchange/binding), fix the topology first, then reset the rows.

---

### Database Design (5 Questions)

**Q16. Why does machine_events use an append-only design rather than updating a single row per machine?**

An append-only event log is the authoritative history of everything that happened to a machine. It allows:
- Replaying history to rebuild derived state (like `machine_states`) from scratch.
- Time-range queries ("how many times did this machine go to FAULT between 9am and 5pm?").
- Idempotency: the `id` (event_id) unique constraint prevents duplicates without requiring a lookup-then-insert.

If only `machine_states` existed (one row per machine, updated in-place), you would lose history on every update. The `downtime_periods` table is a derived view over the event log — it is built from `machine_events` rows but stored separately for query efficiency.

**Q17. What is the purpose of the partial index ix_outbox_events_pending?**

```sql
CREATE INDEX ix_outbox_events_pending ON outbox_events(status, next_attempt_at)
WHERE status = 'PENDING';
```

The relay only ever queries rows where `status = 'PENDING'`. Without the partial index, the relay's `SELECT ... WHERE status = 'PENDING' AND next_attempt_at <= now` would scan all rows in the table, including millions of `PUBLISHED` rows. The partial index includes only PENDING rows, so the index is small and the query is fast regardless of total table size. As rows transition to PUBLISHED, they fall out of the index automatically.

**Q18. Why does downtime_periods have a partial index on (machine_id) WHERE ended_at IS NULL?**

The relay and event handler frequently query for open downtime periods for a given machine — specifically in `handle_machine_downtime_ended` in S3, which finds the most recent open record to close. Without the partial index, this query would scan all downtime periods for the machine, including historical closed ones. The partial index (`WHERE ended_at IS NULL`) contains only open periods, making the query fast. At any given time there is at most one open period per machine, so this index typically returns one or zero rows instantly.

**Q19. The quality service has a CHECK constraint enforcing inspected_quantity = conforming_quantity + nonconforming_quantity at both the Pydantic and database level. Why both?**

Pydantic catches the error at the API boundary and returns a user-friendly 422 response with a descriptive message before any SQL is executed — this is fast and informative. The database CHECK constraint (`ck_inspection_records_quantity_sum`) is a safety net: if a future code path (batch import, direct DB script, bug) bypasses the API layer, the database still refuses the inconsistent row. Having the constraint in both places follows the principle of defence in depth — the API validation is for usability, the DB constraint is for data integrity.

**Q20. How does the intelligence service avoid foreign key constraints to other services' tables, and what problem does this create?**

S3 stores `machine_id`, `line_id`, `plant_id` in its `machine_status_snapshots` and `machine_downtime_records` tables as plain UUID columns with no foreign keys. This is intentional: a foreign key to S1's `machines` table would require cross-database references, which PostgreSQL does not support between separate databases.

The problem this creates: if a machine is deleted in S1 (hypothetically — no delete endpoint exists, but conceptually), S3's snapshot row for that machine becomes an orphan. There is no referential integrity enforcement across services. Consistency is maintained by ensuring all services receive and process the same events from the message bus.

---

### Deployment and Kubernetes (5 Questions)

**Q21. How does the NGINX gateway know which service to route a request to?**

The gateway's `nginx.conf` matches URL prefixes. A request to `/api/production/machines` matches the location block `location ~ ^/api/production/(.*)$`, which rewrites it to `/$1` (stripping the prefix) and proxies to `http://production-service:8001`. Each service has its own prefix: `/api/production/` → port 8001, `/api/quality/` → port 8002, `/api/intelligence/` → port 8003, `/api/incidents/` → port 8004. The catch-all `/` proxies to `http://frontend:3000`.

**Q22. The Docker Compose gateway uses `resolver 127.0.0.11` and `set $upstream`. The Kubernetes gateway does not. Why?**

In Docker Compose, container IPs can change when a container restarts. NGINX caches DNS lookups by default. If NGINX resolves `production-service` to `172.18.0.5` at startup and that container is recreated at `172.18.0.6`, NGINX would continue sending requests to the dead IP. Using `resolver 127.0.0.11 valid=5s` forces NGINX to re-resolve every 5 seconds using Docker's embedded DNS. The `set $upstream` variable pattern is required to make NGINX use the resolver at request time rather than at config parse time.

In Kubernetes, the Service object maintains a stable virtual IP (ClusterIP) that kube-proxy keeps up to date with pod IPs automatically. NGINX can safely cache the DNS name because the Service IP never changes, so the Docker Compose trick is unnecessary.

**Q23. How would you roll out a code change to production-machine-service in Kubernetes without downtime?**

1. Build a new image with a new tag (e.g., `shopfloor-production-service:v2`).
2. Update `k8s/production-service/deployment.yaml` to use the new image tag.
3. Apply with `kubectl apply -f k8s/production-service/deployment.yaml`.
4. Kubernetes performs a rolling update: starts the new pod, waits for its readiness probe (`GET /ready`) to pass, then terminates the old pod. With `replicas: 1` there is a brief window where neither pod serves traffic. With `replicas: 2` or more, one pod is always healthy. The `minReadySeconds` and `maxUnavailable` settings in the deployment strategy control this.

**Q24. The PostgreSQL deployment uses strategy Recreate rather than RollingUpdate. Why?**

PostgreSQL uses a `ReadWriteOnce` PVC, which can only be mounted by one pod at a time. With `RollingUpdate`, Kubernetes would try to start the new pod before terminating the old one — but the new pod cannot mount the PVC while the old pod holds it. The result is the new pod stuck in `ContainerCreating` indefinitely. `Recreate` terminates the old pod first, releases the PVC, then starts the new pod. The trade-off is a brief downtime during upgrades.

**Q25. How are database passwords kept out of the application container environment in a secure way?**

Kubernetes Secrets (`k8s/secret.yaml`) store the passwords as opaque base64-encoded values. The Deployment manifest references the secret via `env.valueFrom.secretKeyRef` rather than embedding the password in the manifest or the image. The Secret is stored in the Kubernetes control plane (etcd), optionally with encryption at rest enabled. The password never appears in the application code or the Docker image. In a production cluster, secrets would be managed by a secrets manager (AWS Secrets Manager, HashiCorp Vault) with rotation support.

---

### Frontend and API Integration (5 Questions)

**Q26. How does the frontend handle an API error? Walk through the code path.**

A failing API call in `src/api/client.ts` goes through `request<T>()`. If the HTTP status is not 2xx, it attempts to parse the response body as JSON, extracts the `detail` field (or joins an array of `{msg}` objects), and throws an `ApiError` with that message. In `useApi`, the `catch` block checks `err instanceof ApiError` and uses `err.detail` as the error string; otherwise it uses `String(err)`. The hook sets `state.error` to this string. The page component receives `{ error: "..." }` from `useApi` and renders `<ErrorMessage message={error} onRetry={refetch} />`, which displays an alert banner with a Retry button.

**Q27. How does usePolling work and where is it used?**

`usePolling<T>(loader, intervalMs, deps)` in `src/hooks/useApi.ts` calls `useApi<T>(loader, deps)` to get the standard `{ data, loading, error, refetch }` state. It then adds a `useEffect` that calls `setInterval(() => refetch(), intervalMs)` and returns a cleanup function that calls `clearInterval`. The interval restarts whenever `intervalMs` or `deps` change.

It is used in `MachineDetail` for the live machine state poll (`usePolling(5000)` → `getMachineState`) and the intelligence snapshot poll (`usePolling(5000)` → `getMachineStatus`), and in `IncidentList` for the incident list poll (`usePolling(10000)` → `incidentsApi.list`).

**Q28. How does the OEEGauge component decide what color to render?**

`OEEGauge` in `src/components/charts/OEEGauge.tsx` receives `data: OEEResult` as a prop. The main ring color is determined by the `oee` value: `oee >= 0.85` → green (`#22c55e`), `oee >= 0.65` → yellow (`#eab308`), otherwise → red (`#ef4444`). The three sub-rings for Availability, Performance, and Quality use fixed colors (blue, green, yellow respectively). If `oee` is null (data_quality is PARTIAL or UNAVAILABLE), the component renders a placeholder state rather than a gauge ring.

**Q29. How does the Simulator page send a machine FAULT event and what fields does it send?**

The `sendMachineStateChange` function in `src/pages/Simulator.tsx` calls `productionApi.ingestEvent(body)` where `body` is:
```
{
  machine_id: selectedMachine,
  line_id: (from the selected line),
  plant_id: (from the selected machine's plant_id),
  new_state: state,  // e.g., "FAULT"
  event_time: new Date().toISOString(),
  downtime_reason_code: downReason || undefined,
  downtime_category: downCategory || undefined
}
```
The `sendDowntimeStarted` helper forces `new_state = "FAULT"` before calling this. The result is appended to the in-memory `logs` array (capped at 30 entries) and displayed as `<pre>` blocks.

**Q30. The Nonconformances page has `onClick` navigation to `/quality/nc/:id` but that route is not defined in the router. What happens if a user clicks a row?**

React Router's catch-all handling would display a blank page or a 404 state depending on how the router is configured. Looking at `src/App.tsx`, there is no explicit 404 route — the unmatched route would render nothing inside the `<Outlet>`. The `/quality` redirect goes to `/quality/batches`, but there is no route for `/quality/nc/:ncId`. This is a known limitation of the current implementation — the nonconformance detail page exists as a navigation target in the NC list but the route and page component (`NonconformanceDetail`) have not been implemented. The fix would be to add a route `/quality/nc/:ncId` with a detail component in the router definition.

---

## Section 9: 5–7 Minute Demo Script

> **Setup:** Docker Desktop running, `docker compose up` has completed, all 8 containers healthy. Browser open at `http://localhost`.

---

### Step 1: Show Running Stack (30 seconds)

**What to do:** Switch to terminal, run:
```
docker compose ps
```

**What to say:** "Here are all eight containers running: postgres on 5432, rabbitmq on 5672 with the management UI on 15672, the four application services on ports 8001 through 8004, the frontend on 3000, and the NGINX gateway on port 80. The gateway is the only port the browser talks to — all API traffic goes through it and gets proxied to the right service."

---

### Step 2: Open Dashboard (30 seconds)

**What to do:** Switch to browser at `http://localhost`. The Dashboard page loads.

**What to say:** "This is the main dashboard. The four KPI cards at the top show the total number of production lines, open incidents, incidents currently being investigated, and critical incidents. Below that is the production lines list and the most recent incidents. Everything here is live — these are real API calls to the backend services."

---

### Step 3: Create a Line, Machine, and Send a FAULT Event (90 seconds)

**What to do:**
1. Click "Simulator" in the left sidebar.
2. Under Machine Events, click "New Line." Set name to "Assembly Line Alpha", plant ID to any UUID (the page has a placeholder). Submit.
3. The line appears in the Line dropdown. Select it.
4. Click "New Machine." Set name "CNC-001", type "CNC". Submit.
5. The machine appears in the Machine dropdown. Select it.
6. Set State to "RUNNING". Click "Send Event." Watch the log panel: a green entry confirms HTTP 201.
7. Set State to "FAULT". Set Downtime Reason to "MECH-001", Category to "MECHANICAL". Click "Send Event."

**What to say (at step 7):** "I am sending a state change event with new_state FAULT and a downtime reason code. This hits the POST /machine-events endpoint on the production-machine-service. Inside that handler, the service writes the machine event record, upserts the machine state to FAULT, opens a downtime period, and writes three outbox events — a state changed event, a downtime started event — all in a single database transaction. The outbox relay, which polls every two seconds, will now publish those events to RabbitMQ."

---

### Step 4: Show OEE Dashboard Update (60 seconds)

**What to do:**
1. Click "Intelligence" in the sidebar, then "OEE Dashboard".
2. Select "Assembly Line Alpha" from the Line dropdown.
3. Leave PPT at 28800 seconds (8 hours), break time at 1800, ICT at 30.
4. The OEE gauge renders.

**What to say:** "The operations-intelligence-service has consumed the machine state changed event from RabbitMQ and updated its machine_status_snapshots table. The OEE calculation calls GET /analytics/lines/{id}/oee on S3. The gauge shows Availability — the fraction of planned time the machine was running. Because we just sent a FAULT event, the machine has non-zero downtime. The data_quality field tells us whether we have full OEE, partial (missing cycle time), or unavailable. Notice it never averages per-machine OEE — it sums raw downtime and production counts across all machines on the line, then computes the ratios."

---

### Step 5: Show Auto-Created Incident (60 seconds)

**What to do:**
1. Click "Incidents" in the sidebar.
2. An incident with title "Machine downtime: MECH-001" and status OPEN appears.
3. Click on the incident row to open the detail page.

**What to say:** "The incident-corrective-action-service consumed the machine.downtime.started event from RabbitMQ and automatically created this incident — no human had to log it. The incident type is MACHINE_DOWNTIME, severity is MINOR by default. The machine_id and line_id are carried in the event payload so the incident is linked to the right machine."

---

### Step 6: Resolve the Incident (90 seconds)

**What to do:**
1. On the incident detail page, click "Move to Investigating". Enter actor "ops-lead". Confirm. Status changes to INVESTIGATING.
2. Click "Add Corrective Action". Action type: REPAIR, description: "Replace worn bearing". Assign to "maint-tech". Submit.
3. Click "Complete" next to the corrective action. Actor: "maint-tech". Status changes to COMPLETED.
4. Click "Move to Resolved". Actor: "ops-lead". Status changes to RESOLVED.
5. Click "Move to Closed". Status changes to CLOSED, closed_at is set.
6. Scroll to the Audit History section.

**What to say (at audit history):** "The audit history is immutable — every status transition, assignment change, and corrective action event is recorded with the actor and timestamp. This is built from the incident_audit_history table in S4, which uses a simple append-only insert pattern. OPEN → INVESTIGATING → RESOLVED → CLOSED is the only valid path; trying to skip a step would return HTTP 422."

---

### Step 7: Quality Workflow (60 seconds)

**What to do:**
1. Click "Quality" in the sidebar, then "Inspection Batches".
2. Click "New Batch". Fill in work order ID (any UUID), machine ID (use the CNC-001 machine ID from earlier), line ID, plant ID. Submit.
3. The batch appears with status OPEN, 0 inspected.
4. Click the batch row to open it.
5. Click "Add Result". 100 inspected, 85 conforming, 15 nonconforming. Submit.
6. The batch counters update. Total nonconforming is 15.

**What to say:** "Each inspection result submission fires a quality.inspection.completed event through the outbox to RabbitMQ. S3 picks this up and stores it as a production_count row, which feeds into OEE quality calculations. If we raised a nonconformance here, S4 would automatically open a QUALITY_NC incident."

---

### Step 8: Show Test Results (30 seconds)

**What to do:** Switch to terminal. Run:
```
docker compose exec production-service pytest tests/ -q 2>&1 | tail -20
```

**What to say:** "The test suite covers schema validation, business logic, and API behaviour with mocked databases. S1 has 16 tests covering the idempotency logic, the stale event detection tiebreaker, and the downtime state machine. The frontend has 14 component tests in Vitest. The end-to-end tests in `tests/test_e2e.py` run against all four live services and poll with a 20-second timeout to allow for event propagation through RabbitMQ."

---

> **Total estimated time:** 6.5 minutes at a comfortable pace.
> **Buffer:** Step 3 may take longer if the browser is slow to render. Skip the corrective action "Complete" step in Step 6 if running short on time — the status transitions alone demonstrate the state machine clearly.
