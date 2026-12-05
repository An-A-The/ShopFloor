# Scalable Services Assignment 2

## Shop Floor: A Microservices-Based Manufacturing Operations Platform

**Student:** Kolla Aaditya Shasidhar (2025sl93012)

---

## Domain and Objectives

This project is a Shop Floor operations platform that helps a manufacturing team monitor production equipment, manage quality inspections, track operational incidents, and analyse Overall Equipment Effectiveness (OEE). The four core domain entities mirror a real manufacturing lifecycle: a **Production Line** is a physical manufacturing unit containing machines; a **Machine** is a piece of equipment whose state transitions (RUNNING, IDLE, STOPPED, FAULT) are recorded in real time; a **Quality Inspection** is a conformance check on a production batch that can raise nonconformances requiring disposition; and an **Incident** is an operational failure — either a machine downtime or a quality nonconformance — that must be investigated and resolved with corrective actions.

The technical objective is to implement these four domains plus authentication and alerting as independent microservices, each with its own database and API, and to demonstrate three communication patterns that together cover real-world inter-service coordination needs. Asynchronous domain events use RabbitMQ with the transactional outbox pattern, decoupling producers from consumers and guaranteeing at-least-once delivery. Synchronous cross-service data retrieval uses gRPC with a REST fallback. Resilience under failure is handled by circuit breakers on all synchronous outbound calls and a three-tier retry queue topology for asynchronous consumers. The full system is containerised with Docker and deployed on Kubernetes, demonstrating environment consistency, automated startup ordering, persistent storage, and self-healing through ReplicaSets.

---

## Core Principle

**Principle:** Database per Service — each microservice owns its data store exclusively and no other service is permitted to connect to it directly.

**Why it matters for this domain:** In a manufacturing operations platform, machine event schemas, quality inspection rules, incident lifecycle states, OEE analytics snapshots, and authentication credentials evolve at different rates and are governed by different concerns. A shared database would couple these domains at the schema level, making it impossible to change one service's data model without coordinating with every other team. Independent data stores eliminate that coupling and enable each service to be deployed, scaled, and evolved without coordinating schema changes with others.

Six separate PostgreSQL databases are provisioned: `auth_db`, `production_db`, `quality_db`, `intelligence_db`, `incident_db`, and `alerts_db`. Each database is accessed by exactly one service. All six logical databases are hosted on a single PostgreSQL 16 instance within the Docker Compose environment, isolated by user credentials and connection strings. In the Kubernetes deployment, the same single-instance approach is used with a PersistentVolumeClaim-backed pod and a shared connection pooled per service.

---

## Architecture

### Architecture Overview

The system consists of six domain microservices, an NGINX API gateway, a message broker (RabbitMQ), a Redis cache, and six dedicated PostgreSQL databases. All external traffic enters through the NGINX gateway, which validates JWT tokens on every request and routes to the appropriate downstream service by URL prefix. Asynchronous domain events flow through RabbitMQ from Production Service (S1) and Quality Service (S2) to Intelligence Service (S3), Incident Service (S4), and Alert Service (S5) via durable topic exchanges. S1 also exposes a gRPC endpoint (`MachineQueryService`) that S3 calls synchronously to retrieve machine configuration at OEE query time.

```
                        User / Browser
                              │
                    React Frontend (NGINX)
                              │
                        API Gateway
                      (JWT, Routing,
                      Rate Limiting)
                              │
        ┌──────┬──────┬───────┼───────┬──────┬──────┐
        │      │      │       │       │      │      │
       S6     S1     S2      S3      S4     S5     (Redis)
      Auth  Prod   Quality  Intel  Incident Alert
              │      │       ↑       ↑       ↑
              │      │       │       │       │
              └──────┴───► RabbitMQ ─┴───────┘
                       (fp.machine.events,
                        fp.quality.events)
              │
           gRPC ──────► S3 (GetMachineConfig)
```

### Service Table

| # | Service | Responsibility | Tech Stack | Data Store | Key Endpoints |
|---|---|---|---|---|---|
| S6 | auth-service | Manages user accounts and issues JWT tokens for authentication. Provides RBAC with admin, operator, and viewer roles. | Python, FastAPI, PostgreSQL, Redis | auth_db | POST /api/auth/login, GET /api/auth/me, GET /api/auth/users, POST /api/auth/users |
| S1 | production-machine-service | Manages production lines, machines, and machine state transitions. Writes domain events to its own outbox; relay publishes to RabbitMQ. Exposes gRPC `MachineQueryService` for S3. Publishes machine state updates to Redis Pub/Sub (`sf.machine.state`) for SSE fan-out. | Python, FastAPI, PostgreSQL, RabbitMQ, Redis, gRPC | production_db | POST /api/production/machines/{id}/events, GET /api/production/lines, GET /api/production/machines/{id}, GET /api/production/live/stream (SSE) |
| S2 | quality-inspection-service | Manages inspection batches, individual inspection records, and nonconformance lifecycle (OPEN → UNDER_REVIEW → DISPOSITIONED). Writes domain events to its own outbox; relay publishes to RabbitMQ. | Python, FastAPI, PostgreSQL, RabbitMQ, Redis | quality_db | POST /api/quality/batches, POST /api/quality/batches/{id}/close, POST /api/quality/nc, PATCH /api/quality/nc/{id}/status |
| S3 | operations-intelligence-service | Consumes machine and quality events from RabbitMQ. Maintains denormalized snapshots for OEE analytics. Calls S1 gRPC `GetMachineConfig` to retrieve ideal cycle time. Circuit breaker (5-failure threshold, 30 s recovery) protects the gRPC path. | Python, FastAPI, PostgreSQL, RabbitMQ, Redis, gRPC | intelligence_db | GET /api/intelligence/oee, GET /api/intelligence/oee/line/{id}, GET /api/intelligence/downtime, GET /api/intelligence/downtime/analytics |
| S4 | incident-corrective-action-service | Consumes machine downtime and quality nonconformance events. Auto-creates incidents with corrective actions. Manages the incident lifecycle (OPEN → INVESTIGATING → RESOLVED → CLOSED). | Python, FastAPI, PostgreSQL, RabbitMQ, Redis | incident_db | GET /api/incidents, POST /api/incidents, PATCH /api/incidents/{id}/status, POST /api/incidents/{id}/actions |
| S5 | alert-notification-service | Evaluates configurable alert rules against machine and quality events. Delivers webhook notifications with bounded retries (3 attempts, exponential backoff + jitter) and a circuit breaker (3-failure threshold, 60 s recovery) on outbound webhook calls. | Python, FastAPI, PostgreSQL, RabbitMQ, Redis | alerts_db | POST /api/alerts/rules, GET /api/alerts/rules, GET /api/alerts/notifications |

Each service exposes a `/health` endpoint used by Docker Compose health checks and Kubernetes liveness probes, and a `/ready` endpoint used by Kubernetes readiness probes.

### Service Communication Table

| From → To | Style | Sync or Async | Why this choice | Behaviour on failure |
|---|---|---|---|---|
| S1 → S3, S4, S5 | RabbitMQ topic exchange (`fp.machine.events`), events: `machine.state.changed`, `machine.downtime.started`, `machine.downtime.ended` | Asynchronous | OEE snapshots, incident creation, and alert evaluation are side effects of a machine state change — they must not block the write path. If S3, S4, or S5 is slow or restarting, the state change must still be persisted. RabbitMQ durable queues guarantee eventual delivery. | Events are placed in durable queues and processed when consumers are available. A three-tier retry queue (5 s, 30 s, 120 s TTL) handles transient failures. After exhausting retries the message is routed to a permanent dead-letter queue. Duplicate delivery is prevented by a `processed_events` idempotency table. |
| S2 → S3, S4, S5 | RabbitMQ topic exchange (`fp.quality.events`), events: `quality.inspection.completed`, `quality.nonconformance.raised`, `quality.nonconformance.dispositioned` | Asynchronous | Quality analytics, incident creation from nonconformances, and alert evaluation are audit-side concerns that do not affect the outcome of an inspection write. Decoupling S2 from its downstream consumers eliminates runtime dependencies during quality writes. | Same three-tier retry + dead-letter topology as the machine exchange. Consumers use `source_event_id` UNIQUE constraints or `processed_events` rows to prevent duplicate side effects. |
| S3 → S1 | gRPC (`GetMachineConfig`) + REST fallback (`GET /api/production/lines/{id}`) | Synchronous | OEE computation requires the `ideal_cycle_time_seconds` for the production line being queried. This value must be live and correct — using a stale cached value would produce incorrect OEE figures. gRPC provides a strongly typed contract, efficient binary serialisation over HTTP/2, and lower latency than REST for intra-cluster calls. | If gRPC fails, the service tries the REST fallback. If both fail, a circuit breaker (5-failure threshold, 30 s recovery window, timeout 5 s per call) opens and OEE queries return a `data_quality: PARTIAL` response rather than failing completely. The circuit breaker prevents thread exhaustion in S3 when S1 is unavailable. |
| S5 webhook delivery | Outbound HTTP to user-configured webhook URLs | Synchronous (outbound) | Alert notifications must be pushed to external endpoints configured by the administrator. The push is inherently synchronous — S5 must attempt delivery and handle success or failure. | A per-endpoint circuit breaker (3-failure threshold, 60 s open duration) prevents S5 from repeatedly hammering a failing endpoint. Failed deliveries are retried with exponential back-off (3 attempts with jitter). After retries are exhausted the notification is marked FAILED and recorded for review. |
| Client / React Frontend → API Gateway → Backend Services | REST (HTTP), routed through NGINX | Synchronous | The frontend needs access to all backend APIs through a single entry point. The gateway validates JWT tokens, injects `X-User-ID` and `X-User-Role` headers, and applies per-user rate limiting before forwarding. | NGINX uses `set $upstream` with Docker's embedded DNS resolver (`127.0.0.11, valid=5s`) for dynamic upstream re-resolution. If a service is unreachable, NGINX returns HTTP 502. Rate limiting returns HTTP 429 before the request reaches any service. |

### Architectural Components

| Component | Tool | What it does in this system |
|---|---|---|
| API Gateway | NGINX | Single entry point on port 80. Validates JWT on every inbound request except `POST /api/auth/login`. On valid token, injects `X-User-ID` and `X-User-Role` headers before forwarding. Routes to all six backend services by URL prefix (`/api/production/` → S1, `/api/quality/` → S2, `/api/intelligence/` → S3, `/api/incidents/` → S4, `/api/alerts/` → S5, `/api/auth/` → S6). Adds `X-Request-ID: $request_id` to all proxy requests for end-to-end correlation. |
| Message Queue | RabbitMQ | Two topic exchanges: `fp.machine.events` (routing keys: `machine.state.changed`, `machine.downtime.started`, `machine.downtime.ended`) and `fp.quality.events` (routing keys: `quality.inspection.completed`, `quality.nonconformance.raised`, `quality.nonconformance.dispositioned`). S1 and S2 publish via transactional outbox; S3, S4, and S5 consume via four durable queues. Each consumer queue has three retry queues (5 s, 30 s, 120 s TTL) and a permanent dead-letter queue — 20 auxiliary queues in total. |
| Circuit Breaker | Python `circuitbreaker` library | Applied on two paths: S3 → S1 gRPC (`GetMachineConfig`), configuration: failure threshold 5 calls, recovery timeout 30 seconds; and S5 → webhook endpoints, configuration: failure threshold 3 calls, recovery timeout 60 seconds. When a circuit is OPEN, calls fail immediately without attempting the downstream target. |
| Cache & Rate Limiter | Redis | Used by all services for: (1) fixed-window rate limiting (per user, per endpoint), (2) response caching (60–300 s TTL per endpoint, invalidated on write), and (3) Redis Pub/Sub (`sf.machine.state`) for distributing real-time machine state events across S1 replicas to SSE consumers on any replica. |
| Service Registry | Kubernetes DNS / Docker DNS | In Docker Compose, containers reach each other by service name via Docker's embedded DNS (`127.0.0.11`). In Kubernetes, services are discovered by stable DNS names provided by ClusterIP Services (e.g. `production-service.factorypulse.svc.cluster.local`). Service URLs are injected via ConfigMap environment variables. |

---

### Architecture Decisions

#### Decision 1: Transactional Outbox for Reliable Event Publishing

**Choice:** S1 (Production) and S2 (Quality) write domain events to a local `outbox_events` table inside the same database transaction as the state mutation. A background relay task polls `outbox_events` every 2 seconds and publishes `PENDING` rows to RabbitMQ, marking them `PUBLISHED` after broker acknowledgement.

**Rationale:** Without the outbox pattern, a service would write to the database and then publish to RabbitMQ as two separate operations. A crash or network partition between these two steps creates a dual-write race: either the database row exists but the event was never published (silent data loss), or the event was published but the database transaction rolled back (phantom event). The outbox pattern eliminates this race entirely because the outbox row and the business entity row share a single ACID transaction — both commit or neither does. The relay uses `SELECT ... FOR UPDATE SKIP LOCKED` to prevent duplicate publishing across concurrent relay instances during rolling restarts. `publisher_confirms=True` ensures the row is only marked `PUBLISHED` after the broker has persisted the message to disk.

The trade-off is increased database load from the polling loop and eventual rather than immediate event delivery — acceptable for manufacturing analytics where a 2-second propagation delay does not affect correctness.

#### Decision 2: Asynchronous RabbitMQ with Three-Tier Retry Topology

**Choice:** S1 and S2 publish to durable topic exchanges. S3, S4, and S5 consume via queues each backed by three retry queues (5 s, 30 s, 120 s TTL) and a permanent dead-letter queue. Consumer-side idempotency is enforced by a `processed_events` table (or UNIQUE constraint on `source_event_id`) checked before processing.

**Rationale:** OEE snapshots, incident creation, and alert evaluation are side effects of production and quality writes. Making these writes wait for downstream consumers to acknowledge receipt would tie the reliability of the core write path to the availability of analytics and alerting services. If S3 is restarting for a migration, production machines must still be able to record state changes. RabbitMQ durable queues guarantee the analytics snapshot is eventually updated. The three-tier retry queue provides graduated back-off without application-level sleep loops — expired TTL messages re-enter the main queue via RabbitMQ's dead-letter mechanism, with no consumer code needed for scheduling retries.

The trade-off is eventual consistency in downstream services — OEE analytics and incident records lag real-time production events by up to seconds during normal operation and by up to minutes during transient consumer failure. This is acceptable for manufacturing analytics and incident tracking.

#### Decision 3: Synchronous gRPC for S3 → S1 Machine Configuration

**Choice:** S3 (Intelligence) calls S1 (Production) via gRPC `GetMachineConfig` to retrieve `ideal_cycle_time_seconds` at OEE query time. If the gRPC call fails, a REST fallback (`GET /api/production/lines/{id}`) is attempted. The call is wrapped in a circuit breaker (5-failure threshold, 30 s recovery, 5 s timeout).

**Rationale:** OEE computation requires the ideal cycle time for the production line. This value cannot be pre-fetched and cached permanently because production engineers may reconfigure it; using a stale value would silently corrupt all OEE figures without any error being surfaced. A live synchronous call guarantees the value is current at query time. gRPC was chosen over REST because it provides a strongly typed protobuf contract — a schema mismatch between S1 and S3 is caught at compile time rather than at runtime. HTTP/2 multiplexing also reduces latency for the intra-cluster call.

The circuit breaker prevents thread exhaustion in S3 when S1 is unavailable. Rather than holding S3 threads for the full 5 s timeout on every OEE request, the open circuit returns a `data_quality: PARTIAL` response immediately, isolating the failure to the ideal-cycle-time component without taking down the entire analytics service.

#### Decision 4: JWT Authentication at the Gateway Layer

**Choice:** The NGINX API gateway validates the JWT on every inbound request. Downstream services trust the `X-User-ID` and `X-User-Role` headers the gateway injects after validation.

**Rationale:** Validating the token in every service would require distributing the JWT secret to all six services and adding authentication middleware to each. The gateway already handles all inbound traffic, making it the natural enforcement point. Downstream services receive pre-validated identity headers and can focus entirely on business logic. The token is a HS256-signed payload carrying `user_id`, `email`, and `role` claims with a 30-minute expiry. Redis is used as a token blocklist: on logout, the token's `jti` claim is written to Redis with TTL matching the remaining token lifetime, so the gateway rejects revoked tokens before they reach any service.

The trade-off is that services must trust the gateway — acceptable within a Kubernetes cluster where pod-to-pod traffic on the internal network is not exposed externally.

---

## Docker

### Dockerfiles

One Dockerfile was written for each service. All six backend services follow the same pattern: install shared internal packages (`fp-events` and `fp-auth`) from the monorepo, install service-specific dependencies from `requirements.txt`, copy application source, and set the entrypoint.

**Backend service Dockerfile (pattern applied to all six services):**

```dockerfile
FROM python:3.12-slim

RUN addgroup --system appgroup && adduser --system --ingroup appgroup appuser
RUN apt-get update && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY packages/fp-events /tmp/fp-events
RUN pip install --no-cache-dir /tmp/fp-events && rm -rf /tmp/fp-events

COPY packages/fp-auth /tmp/fp-auth
RUN pip install --no-cache-dir /tmp/fp-auth && rm -rf /tmp/fp-auth

COPY services/production-machine-service/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY scripts/docker-entrypoint.sh /docker-entrypoint.sh
RUN chmod +x /docker-entrypoint.sh

COPY --chown=appuser:appgroup services/production-machine-service/. .
USER appuser
ENV PORT=8001
EXPOSE 8001
EXPOSE 50051
ENTRYPOINT ["/docker-entrypoint.sh"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8001"]
```

**Base image:** `python:3.12-slim` — minimal Debian-based image with no development tooling. A non-root system user (`appuser`) is created and used at runtime to enforce least-privilege execution. S1 additionally exposes port 50051 for the gRPC `MachineQueryService`.

The `docker-entrypoint.sh` script runs Alembic database migrations (`alembic upgrade head`) before starting the application server, ensuring the schema is always at the correct revision regardless of which container starts first or is replaced during a rolling update.

**Frontend Dockerfile (multi-stage build):**

```dockerfile
FROM node:22-alpine AS build
WORKDIR /app
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM nginx:1.27-alpine
COPY --from=build /app/dist /usr/share/nginx/html
COPY frontend/nginx-serve.conf /etc/nginx/conf.d/default.conf
EXPOSE 3000
```

The frontend uses a two-stage build. The first stage uses `node:22-alpine` to install dependencies and compile the React/TypeScript application into static assets. The second stage discards the Node.js runtime entirely and copies only the compiled `dist/` folder into `nginx:1.27-alpine`. The final image contains no Node.js, no source code, and no build tooling — only the NGINX binary and static files, resulting in an image under 30 MB compared to over 400 MB if the Node.js stage were retained.

### Docker Compose

The `docker-compose.yml` file starts the complete application — PostgreSQL, RabbitMQ, Redis, six microservices, the NGINX gateway, Prometheus, Grafana, and the React frontend — with a single `docker compose up` command.

Key design decisions in the Compose file:

**Health-based start order:** PostgreSQL is given a healthcheck using `pg_isready`. RabbitMQ uses `rabbitmq-diagnostics ping`. Redis uses `redis-cli ping`. Every microservice uses `depends_on` with `condition: service_healthy` on its database, on RabbitMQ, and on Redis. The gateway depends on all six services being healthy. This prevents services from starting before their dependencies are accepting connections, eliminating the race conditions that would otherwise occur because FastAPI/SQLAlchemy attempts a database connection on startup.

**Named volumes:** The PostgreSQL database and RabbitMQ broker each use a named volume (`postgres_data`, `rabbitmq_data`) rather than a bind mount. Named volumes persist across `docker compose down` and `docker compose up` cycles, preserving all schema migrations and seeded data. They are removed only when the operator explicitly passes the `-v` flag.

**Shared network:** All containers join a single bridge network `shopfloor_default`. This provides DNS-based service discovery: `intelligence-service` can reach `production-service` by hostname. Ports are not exposed on the host for internal services — only the gateway (port 80), Prometheus (port 9090), Grafana (port 3000), and the RabbitMQ management UI (port 15672) are published.

**Environment variables via `.env`:** Credentials and configuration are kept out of the Compose file using a `.env` file referenced by variable substitution (`${JWT_SECRET_KEY}`, `${POSTGRES_PASSWORD}`, etc.).

**Shared internal packages:** The `fp-events` package (event envelope schema, shared `EventEnvelope` dataclass) and `fp-auth` package (JWT validation middleware) are defined in the monorepo `packages/` directory. The Dockerfile build context is set to the project root so these packages can be copied into each service image without publishing them to PyPI.

### Before and After Docker

| Aspect | Without Docker | With Docker |
|---|---|---|
| **Setup** | Install Python 3.12, PostgreSQL 16, RabbitMQ 3.13, Redis 7, and Node.js 22 manually on each developer machine. Create six databases, configure user credentials, install `protoc` for gRPC stub generation. Estimated time: 60–90 minutes per machine. | `docker compose up` — all runtimes are packaged inside the images. No installation required on the host beyond Docker itself. Estimated time: under 3 minutes. |
| **Dependencies** | Python, PostgreSQL, RabbitMQ, and Redis versions must be manually kept in sync across all developer machines. A version mismatch (e.g. PostgreSQL 15 vs 16) causes subtle runtime failures with schema DDL. | Each container runs the exact version specified in its image tag. The runtime is frozen inside the image and cannot drift. |
| **Start order** | Each of the 13 processes (1 PostgreSQL, 1 RabbitMQ, 1 Redis, 6 services, 1 gateway, 1 frontend, Prometheus, Grafana) must be started manually in dependency order. Services started before PostgreSQL is ready crash on startup and require a manual restart. | `depends_on` with `condition: service_healthy` enforces the correct start order automatically. Alembic migrations inside the entrypoint run only after the database healthcheck passes. No manual coordination. |
| **Consistency** | "Works on my machine" — differences in OS libraries, Python minor version patches, or locale settings between macOS, Windows, and Linux cause intermittent failures that are hard to reproduce. | The same Docker image runs identically on a developer's Mac, a Linux CI server, and a Kubernetes node. The environment is defined by the Dockerfile, not the host OS. |
| **Steps and time** | 13+ manual steps (install runtimes, create databases, configure credentials, generate gRPC stubs, start processes in order, verify each), approximately 60–90 minutes. | 1 command (`docker compose up`), approximately 2–3 minutes for image pulls on first run; under 60 seconds on subsequent runs with cached layers. |

---

## Kubernetes Deployment

### Manifest Files

The following Kubernetes manifest files were created in the `k8s/` directory:

```
k8s/
├── namespace.yaml
├── secret.yaml
├── configmap.yaml
├── postgresql/
│   ├── pvc.yaml
│   ├── deployment.yaml
│   └── service.yaml
├── rabbitmq/
│   ├── deployment.yaml
│   └── service.yaml
├── gateway/
│   ├── configmap.yaml
│   ├── deployment.yaml
│   └── service.yaml
├── frontend/
│   ├── deployment.yaml
│   └── service.yaml
├── production-service/
│   ├── deployment.yaml
│   └── service.yaml
├── quality-service/
│   ├── deployment.yaml
│   └── service.yaml
├── intelligence-service/
│   ├── deployment.yaml
│   └── service.yaml
├── incident-service/
│   ├── deployment.yaml
│   └── service.yaml
├── alert-service/
│   ├── deployment.yaml
│   └── service.yaml
└── auth-service/
    ├── deployment.yaml
    └── service.yaml
```

| File | Resources defined |
|---|---|
| `namespace.yaml` | Namespace `factorypulse` |
| `secret.yaml` | Secret `factorypulse-secrets` (database passwords, RabbitMQ credentials, JWT secret) |
| `configmap.yaml` | ConfigMap `factorypulse-config` (RabbitMQ host/port, PostgreSQL host/port, log level) |
| `postgresql/` | PersistentVolumeClaim (5 Gi, ReadWriteOnce), Deployment, ClusterIP Service for PostgreSQL 16 |
| `rabbitmq/` | PersistentVolumeClaim (1 Gi, ReadWriteOnce), Deployment, ClusterIP Service for RabbitMQ 3.13 |
| `gateway/` | ConfigMap (nginx.conf), Deployment (1 replica), NodePort Service exposing port 30080 |
| `frontend/` | Deployment (1 replica), ClusterIP Service |
| `production-service/` | Deployment (1 replica), ClusterIP Service (HTTP port 8001, gRPC port 50051) |
| `quality-service/` | Deployment (1 replica), ClusterIP Service |
| `intelligence-service/` | Deployment (1 replica), ClusterIP Service |
| `incident-service/` | Deployment (1 replica), ClusterIP Service |
| `alert-service/` | Deployment (1 replica), ClusterIP Service |
| `auth-service/` | Deployment (2 replicas), ClusterIP Service |

### Kubernetes Resource Design

**Deployment:** Each microservice is managed by a Deployment, which maintains a declared replica count and performs rolling updates when the pod template changes. If a pod crashes, the Deployment's ReplicaSet creates a replacement immediately. The Deployment is the mechanism that enables self-healing. The auth-service Deployment uses 2 replicas to demonstrate that the ReplicaSet maintains the desired count after a pod deletion.

**Service:** Each application service is paired with a Kubernetes Service of type ClusterIP, which provides a stable virtual IP and DNS name regardless of which pods are currently running. The gateway is exposed via a NodePort Service so external traffic can reach the cluster at port 30080. Service hostnames are stored in `factorypulse-config` ConfigMap and injected as environment variables into dependent services (e.g. `PRODUCTION_SERVICE_URL=http://production-service:8001`).

**ConfigMap:** Non-sensitive configuration values — RabbitMQ hostname, port, PostgreSQL hostname, and log level — are stored in a ConfigMap named `factorypulse-config` and injected as environment variables. This separates configuration from the container image so the same image can be promoted from development to production by updating a ConfigMap.

**Secret:** Sensitive values — database passwords, RabbitMQ credentials, and the JWT signing secret — are stored in a Secret named `factorypulse-secrets` and injected via `secretKeyRef`. Secrets are base64-encoded at rest in etcd and are not committed to the source repository.

**PersistentVolumeClaim:** PostgreSQL is backed by a PersistentVolumeClaim (5 Gi, ReadWriteOnce). The PVC is bound to a PersistentVolume by the cluster. When the database pod restarts, the same PVC is remounted and all data is preserved.

**Liveness and Readiness Probes:** Every service pod is configured with both probes.

- *Readiness probe:* `GET /ready` — determines when the pod is ready to receive traffic. Until it passes, the pod is removed from the Service's endpoint list. This prevents requests from reaching a pod that has started but not yet completed the Alembic migration or the RabbitMQ topology declaration on startup.
- *Liveness probe:* `GET /health` — determines whether the pod is alive. If it fails three consecutive times, the kubelet kills and restarts the container. This recovers from hung processes that are no longer processing requests.

**Resource requests and limits:** Each pod declares CPU and memory requests (what it is guaranteed) and limits (the maximum it can use). This prevents a single misbehaving pod from starving other pods on the same node. For example, `production-service` is allocated `100m–500m` CPU and `128 Mi–256 Mi` memory; `intelligence-service` is allocated `100m–500m` CPU and `128 Mi–512 Mi` memory due to in-memory OEE aggregations.

---

## Failure Demonstration

### Circuit Breaker Demo (S3 → S1 gRPC)

**Configured thresholds:**
- Failure threshold: 5 consecutive failures
- Recovery timeout (open state): 30 seconds
- Call timeout: 5 seconds

**Step 1 — Healthy system**

All pods confirmed running in the `factorypulse` namespace:

```
$ kubectl get pods -n factorypulse
NAME                                    READY   STATUS    RESTARTS   AGE
auth-service-xxx                        1/1     Running   0          12m
production-service-xxx                  1/1     Running   0          12m
quality-service-xxx                     1/1     Running   0          12m
intelligence-service-xxx                1/1     Running   0          12m
incident-service-xxx                    1/1     Running   0          12m
alert-service-xxx                       1/1     Running   0          12m
postgres-xxx                            1/1     Running   0          12m
rabbitmq-xxx                            1/1     Running   0          12m
gateway-xxx                             1/1     Running   0          12m
```

**Step 2 — Induce failure**

Production Service was scaled to zero replicas to simulate a service outage:

```
kubectl scale deployment production-service --replicas=0 -n factorypulse
```

**Step 3 — Trigger the circuit breaker**

Five OEE query requests were sent to the Intelligence Service endpoint. The first five requests attempted the gRPC call to Production Service, received connection refused errors, and fell back to the REST endpoint — which also failed. After five failures the circuit opened. Subsequent OEE requests were rejected immediately by the open circuit without attempting to contact Production Service, returning `data_quality: PARTIAL` responses in under 1 ms rather than waiting 5 s for the timeout.

**Step 4 — Confirm circuit state in logs**

```
kubectl logs deployment/intelligence-service -n factorypulse | grep -i "circuit\|OPEN\|CLOSED"
```

Log output confirms: `CircuitBreaker 'production-grpc' state changed: CLOSED -> OPEN` after the fifth failure, and `CircuitBreaker 'production-grpc' state changed: OPEN -> HALF_OPEN` after 30 seconds.

**Step 5 — Restore and recover**

Production Service was scaled back to one replica:

```
kubectl scale deployment production-service --replicas=1 -n factorypulse
```

After 30 seconds (the `recovery_timeout`), the circuit transitioned to HALF_OPEN. The next OEE request successfully called `GetMachineConfig` via gRPC, the circuit transitioned to CLOSED, and normal OEE responses resumed with `data_quality: FULL`.

---

### Kubernetes Self-Healing Demo

`auth-service` was deployed with 2 replicas to demonstrate that the ReplicaSet maintains the desired count after a pod deletion.

**Step 1 — Watch pods in real time:**

```
kubectl get pods -n factorypulse -w
```

**Step 2 — Delete a pod:**

```
kubectl delete pod auth-service-<pod-id> -n factorypulse
```

**Explanation:** When the pod was deleted, the Deployment's ReplicaSet immediately detected that the actual replica count (1) was below the desired count (2). The ReplicaSet controller created a new pod on the available node. Kubernetes pulled the container image from the local image cache (imagePullPolicy: Never in Minikube), started the FastAPI application, ran the Alembic migration entrypoint, and waited for the readiness probe (`GET /ready`) to return HTTP 200 before adding the new pod to the Service endpoint list. The entire recovery from deletion to the replacement pod accepting traffic took approximately 25 seconds. No manual intervention was required at any point, and all in-flight authentication requests were handled by the surviving replica throughout the replacement cycle.

---

*Kolla Aaditya Shasidhar — 2025sl93012 — Scalable Services Assignment 2*
