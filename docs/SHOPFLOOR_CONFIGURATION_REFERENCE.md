# Shop Floor Configuration Reference

Complete configuration reference for all services, infrastructure, networking, storage, and Kubernetes manifests. Every statement is derived from verified repository files and running environment data.

---

## Table of Contents

1. [Service Inventory](#1-service-inventory)
2. [Network and Port Reference](#2-network-and-port-reference)
3. [Volume and Storage Reference](#3-volume-and-storage-reference)
4. [Environment Variable Reference](#4-environment-variable-reference)
5. [.env.example Reference](#5-envexample-reference)
6. [Docker Compose Configuration Details](#6-docker-compose-configuration-details)
7. [Background Processes](#7-background-processes)
8. [Kubernetes Configuration Reference](#8-kubernetes-configuration-reference)

---

## 1. Service Inventory

All eight services are defined in `docker-compose.yml`. The Docker Compose project name is `shopfloor` (derived from the working directory name; visible in volume and network names such as `shopfloor_postgres_data` and `shopfloor_default`).

| Service name | Container name | Docker image | Internal port | Host-exposed port(s) | Health check command | Restart policy | Depends on (condition) | Purpose |
|---|---|---|---|---|---|---|---|---|
| `postgres` | `sf_postgres` | `postgres:16-alpine` | 5432 | 5432 | `pg_isready -U postgres` | `unless-stopped` | — | Shared PostgreSQL 16 instance; hosts four logical databases, one per application service |
| `rabbitmq` | `sf_rabbitmq` | `rabbitmq:3.13-management-alpine` | 5672 (AMQP), 15672 (management UI) | 5672, 15672 | `rabbitmq-diagnostics ping` | `unless-stopped` | — | Message broker; carries machine and quality events between services |
| `production-service` (S1) | `sf_production` | Built from `services/production-machine-service/Dockerfile` | 8001 | 8001 | `curl -sf http://localhost:8001/health \|\| exit 1` | `unless-stopped` | `postgres` (healthy), `rabbitmq` (healthy) | Manages production lines, machines, shifts, machine state events, and downtime; publishes outbox events to `fp.machine.events` |
| `quality-service` (S2) | `sf_quality` | Built from `services/quality-inspection-service/Dockerfile` | 8002 | 8002 | `curl -sf http://localhost:8002/health \|\| exit 1` | `unless-stopped` | `postgres` (healthy), `rabbitmq` (healthy) | Manages inspection batches, inspection records, and nonconformance lifecycle; publishes outbox events to `fp.quality.events` |
| `intelligence-service` (S3) | `sf_intelligence` | Built from `services/operations-intelligence-service/Dockerfile` | 8003 | 8003 | `curl -sf http://localhost:8003/health \|\| exit 1` | `unless-stopped` | `postgres` (healthy), `rabbitmq` (healthy) | Consumes machine and quality events; computes OEE; exposes analytics and dashboard APIs |
| `incident-service` (S4) | `sf_incident` | Built from `services/incident-corrective-action-service/Dockerfile` | 8004 | 8004 | `curl -sf http://localhost:8004/health \|\| exit 1` | `unless-stopped` | `postgres` (healthy), `rabbitmq` (healthy) | Consumes downtime and nonconformance events; auto-creates incidents; manages corrective actions and audit history |
| `frontend` | `sf_frontend` | Built from `frontend/Dockerfile` | 3000 (nginx-serve) | None | None defined | `unless-stopped` | — | React SPA built by Vite and served by nginx on port 3000; not directly reachable from the host |
| `gateway` | `sf_gateway` | `nginx:1.27-alpine` | 80 | 80 | None in Compose (K8s uses `/gateway/health`) | `unless-stopped` | `production-service`, `quality-service`, `intelligence-service`, `incident-service`, `frontend` (all `service_started`) | NGINX reverse proxy; routes `/api/production/`, `/api/quality/`, `/api/intelligence/`, `/api/incidents/` to the respective services; all other paths fall through to the frontend |

> **Restart policy note.** `restart: unless-stopped` means Docker will restart the container automatically after any exit (crash, OOM kill, non-zero exit code) except when the container was explicitly stopped with `docker stop` or `docker compose stop`.

> **Frontend host binding.** The `frontend` service has no `ports:` mapping in `docker-compose.yml`. It is only reachable internally via the `gateway` service, which proxies all non-API requests to `http://frontend:3000`.

---

## 2. Network and Port Reference

### 2A. Ports accessible from the host machine (localhost)

| Host port | Protocol | Container | Service | Purpose | Notes |
|---|---|---|---|---|---|
| 80 | TCP/HTTP | `sf_gateway` | gateway | Public entry point for the entire application | Routes to services and frontend via path prefix |
| 5432 | TCP | `sf_postgres` | postgres | PostgreSQL direct access | Useful for local tooling (psql, DBeaver); normally only needed during development |
| 5672 | TCP/AMQP | `sf_rabbitmq` | rabbitmq | AMQP message broker | Required if publishing or consuming messages from outside Docker |
| 8001 | TCP/HTTP | `sf_production` | production-service | Production & Machine Event Service REST API | Direct access, bypasses gateway |
| 8002 | TCP/HTTP | `sf_quality` | quality-service | Quality & Inspection Service REST API | Direct access, bypasses gateway |
| 8003 | TCP/HTTP | `sf_intelligence` | intelligence-service | Operations Intelligence Service REST API | Direct access, bypasses gateway |
| 8004 | TCP/HTTP | `sf_incident` | incident-service | Incident & Corrective Action Service REST API | Direct access, bypasses gateway |
| 15672 | TCP/HTTP | `sf_rabbitmq` | rabbitmq | RabbitMQ management UI | Browser access at `http://localhost:15672`; default credentials are `fp_rabbit` / `[REDACTED]` |

### 2B. Internal Docker network ports (service-to-service, not reachable from host)

The Docker Compose network is `shopfloor_default` (bridge driver, subnet `172.20.0.0/16`, gateway `172.20.0.1`). Within this network containers reach each other by service name as the DNS hostname.

| Internal hostname | Port | Service | Used by |
|---|---|---|---|
| `postgres` | 5432 | postgres | All four application services (via `DATABASE_URL`) |
| `rabbitmq` | 5672 | rabbitmq | All four application services (via `RABBITMQ_URL`); AMQP protocol |
| `rabbitmq` | 15672 | rabbitmq | Not consumed programmatically; management UI only |
| `production-service` | 8001 | production-service | gateway (reverse proxy); intelligence-service (via `PRODUCTION_SERVICE_URL`) |
| `quality-service` | 8002 | quality-service | gateway (reverse proxy) |
| `intelligence-service` | 8003 | intelligence-service | gateway (reverse proxy) |
| `incident-service` | 8004 | incident-service | gateway (reverse proxy) |
| `frontend` | 3000 | frontend | gateway (reverse proxy catch-all) |

### 2C. NGINX gateway URL routing (docker-compose and K8s shared logic)

| Public path prefix | Rewrites to | Upstream | Strip prefix? |
|---|---|---|---|
| `/api/production/` | `/` | `http://production-service:8001` | Yes — `^/api/production/(.*)$` → `/$1` |
| `/api/quality/` | `/` | `http://quality-service:8002` | Yes — `^/api/quality/(.*)$` → `/$1` |
| `/api/intelligence/` | `/` | `http://intelligence-service:8003` | Yes — `^/api/intelligence/(.*)$` → `/$1` |
| `/api/incidents/` | `/` | `http://incident-service:8004` | Yes — `^/api/incidents/(.*)$` → `/$1` |
| `/gateway/health` | (inline 200 response) | — | N/A — served by NGINX directly |
| `/` (catch-all) | `/` | `http://frontend:3000` | No |

> **Dynamic re-resolution (Compose only).** `gateway/nginx.conf` sets `resolver 127.0.0.11 valid=5s ipv6=off` and assigns upstreams to `$upstream` variables. This forces NGINX to re-resolve hostnames via Docker's embedded DNS on each request rather than caching IPs at startup. The K8s ConfigMap nginx config does not include this resolver directive because Kubernetes' kube-dns handles service IP stability differently.

---

## 3. Volume and Storage Reference

### Named volumes

| Volume name (Compose) | Docker volume name (actual) | Type | Mount path in container | Service | Purpose | What it stores | Survives `docker compose down`? |
|---|---|---|---|---|---|---|---|
| `postgres_data` | `shopfloor_postgres_data` | Named volume (local driver) | `/var/lib/postgresql/data` | postgres | Persistent PostgreSQL data directory | All four logical databases, WAL, pg_hba.conf | Yes — only removed by `docker compose down -v` |
| `rabbitmq_data` | `shopfloor_rabbitmq_data` | Named volume (local driver) | `/var/lib/rabbitmq` | rabbitmq | Persistent RabbitMQ node data | Durable queues, exchanges, bindings, messages | Yes — only removed by `docker compose down -v` |

### Bind mounts (Compose)

| Host path (relative to project root) | Container path | Service | Mode | Purpose |
|---|---|---|---|---|
| `./scripts/init-databases.sh` | `/docker-entrypoint-initdb.d/init-databases.sh` | postgres | read-only | Runs once on first start of an empty volume; creates four databases and four roles |
| `./gateway/nginx.conf` | `/etc/nginx/nginx.conf` | gateway | read-only | NGINX reverse proxy configuration |

### Bind mounts (development override only — `docker-compose.override.yml`)

These are applied automatically when running `docker compose up` in the project root (Compose merges the override file automatically). They are **not present in production or K8s**.

| Host path | Container path | Service | Purpose |
|---|---|---|---|
| `./services/production-machine-service` | `/app` | production-service | Hot-reload: code changes reflected without rebuilding |
| `./services/quality-inspection-service` | `/app` | quality-service | Hot-reload |
| `./services/operations-intelligence-service` | `/app` | intelligence-service | Hot-reload |
| `./services/incident-corrective-action-service` | `/app` | incident-service | Hot-reload |
| `./packages/fp-events` | `/tmp/fp-events` | All four app services | Live shared package without reinstall |

---

## 4. Environment Variable Reference

Variables are grouped by the service that declares them. Sensitive variables are marked; default values shown here are the `.env.example` / `docker-compose.yml` defaults, not production values.

### 4.1 `postgres` service

| Variable | Purpose | Default (from compose) | Sensitive | Required | Restart needed? | In Compose? | In K8s? |
|---|---|---|---|---|---|---|---|
| `POSTGRES_USER` | PostgreSQL superuser username | `postgres` (hardcoded) | No | Yes | Yes | Yes | Yes (hardcoded in deployment) |
| `POSTGRES_PASSWORD` | PostgreSQL superuser password; maps to `${POSTGRES_ADMIN_PASSWORD}` | `admin_password` | **Yes** | Yes | Yes | Yes | Yes (from Secret `POSTGRES_ADMIN_PASSWORD`) |
| `POSTGRES_DB` | Default database created on startup | `postgres` (hardcoded) | No | Yes | Yes | Yes | Yes (hardcoded) |
| `PRODUCTION_DB_PASSWORD` | Password for `production_user` role; read by `init-databases.sh` | `prod_pass` | **Yes** | Yes | Yes (re-init would require volume wipe) | Yes | Yes (from Secret) |
| `QUALITY_DB_PASSWORD` | Password for `quality_user` role; read by `init-databases.sh` | `quality_pass` | **Yes** | Yes | Yes (re-init would require volume wipe) | Yes | Yes (from Secret) |
| `INTELLIGENCE_DB_PASSWORD` | Password for `intelligence_user` role; read by `init-databases.sh` | `intel_pass` | **Yes** | Yes | Yes (re-init would require volume wipe) | Yes | Yes (from Secret) |
| `INCIDENT_DB_PASSWORD` | Password for `incident_user` role; read by `init-databases.sh` | `incident_pass` | **Yes** | Yes | Yes (re-init would require volume wipe) | Yes | Yes (from Secret) |

> `init-databases.sh` only runs when the PostgreSQL data volume is empty (first start). Changing the `*_DB_PASSWORD` variables after the volume is initialised has no effect until the volume is destroyed and recreated.

### 4.2 `rabbitmq` service

| Variable | Purpose | Default (from compose) | Sensitive | Required | Restart needed? | In Compose? | In K8s? |
|---|---|---|---|---|---|---|---|
| `RABBITMQ_DEFAULT_USER` | RabbitMQ default vhost username; maps to `${RABBITMQ_USER}` | `fp_rabbit` | No | Yes | Yes | Yes | Yes (from ConfigMap `RABBITMQ_USER`) |
| `RABBITMQ_DEFAULT_PASS` | RabbitMQ default vhost password; maps to `${RABBITMQ_PASSWORD}` | `fp_rabbit_pass` | **Yes** | Yes | Yes | Yes | Yes (from Secret `RABBITMQ_PASSWORD`) |

### 4.3 `production-service` (S1)

| Variable | Purpose | Default (from compose/config.py) | Sensitive | Required | Restart needed? | In Compose? | In K8s? |
|---|---|---|---|---|---|---|---|
| `PORT` | TCP port uvicorn listens on | `8001` | No | Yes | Yes | Yes | Yes (hardcoded `"8001"`) |
| `DATABASE_URL` | Async SQLAlchemy connection URL for `production_db` | `postgresql+asyncpg://production_user:[REDACTED]@postgres:5432/production_db` | **Yes** (contains password) | Yes | Yes | Yes (constructed inline) | Yes (constructed inline using `$(PRODUCTION_DB_PASSWORD)`) |
| `RABBITMQ_URL` | AMQP connection URL for the outbox relay | `amqp://fp_rabbit:[REDACTED]@rabbitmq:5672/` | **Yes** (contains password) | Yes | Yes | Yes (constructed inline) | Yes (constructed inline using `$(RABBITMQ_PASSWORD)`) |
| `LOG_LEVEL` | Python logging level passed to uvicorn and application loggers | `INFO` | No | No | Yes | Yes | Yes (hardcoded `INFO`) |

### 4.4 `quality-service` (S2)

| Variable | Purpose | Default | Sensitive | Required | Restart needed? | In Compose? | In K8s? |
|---|---|---|---|---|---|---|---|
| `PORT` | TCP port uvicorn listens on | `8002` | No | Yes | Yes | Yes | Yes |
| `DATABASE_URL` | Async SQLAlchemy connection URL for `quality_db` | `postgresql+asyncpg://quality_user:[REDACTED]@postgres:5432/quality_db` | **Yes** | Yes | Yes | Yes | Yes |
| `RABBITMQ_URL` | AMQP connection URL for the outbox relay | `amqp://fp_rabbit:[REDACTED]@rabbitmq:5672/` | **Yes** | Yes | Yes | Yes | Yes |
| `LOG_LEVEL` | Python logging level | `INFO` | No | No | Yes | Yes | Yes |

### 4.5 `intelligence-service` (S3)

| Variable | Purpose | Default | Sensitive | Required | Restart needed? | In Compose? | In K8s? |
|---|---|---|---|---|---|---|---|
| `PORT` | TCP port uvicorn listens on | `8003` | No | Yes | Yes | Yes | Yes |
| `DATABASE_URL` | Async SQLAlchemy connection URL for `intelligence_db` | `postgresql+asyncpg://intelligence_user:[REDACTED]@postgres:5432/intelligence_db` | **Yes** | Yes | Yes | Yes | Yes |
| `RABBITMQ_URL` | AMQP connection URL for the consumer | `amqp://fp_rabbit:[REDACTED]@rabbitmq:5672/` | **Yes** | Yes | Yes | Yes | Yes |
| `PRODUCTION_SERVICE_URL` | Base URL for HTTP calls to S1 (used for enrichment lookups) | `http://production-service:8001` | No | Yes | Yes | Yes | Yes (hardcoded in deployment) |
| `LOG_LEVEL` | Python logging level | `INFO` | No | No | Yes | Yes | Yes |

### 4.6 `incident-service` (S4)

| Variable | Purpose | Default | Sensitive | Required | Restart needed? | In Compose? | In K8s? |
|---|---|---|---|---|---|---|---|
| `PORT` | TCP port uvicorn listens on | `8004` | No | Yes | Yes | Yes | Yes |
| `DATABASE_URL` | Async SQLAlchemy connection URL for `incident_db` | `postgresql+asyncpg://incident_user:[REDACTED]@postgres:5432/incident_db` | **Yes** | Yes | Yes | Yes | Yes |
| `RABBITMQ_URL` | AMQP connection URL for the consumer | `amqp://fp_rabbit:[REDACTED]@rabbitmq:5672/` | **Yes** | Yes | Yes | Yes | Yes |
| `LOG_LEVEL` | Python logging level | `INFO` | No | No | Yes | Yes | Yes |

### 4.7 Kubernetes ConfigMap keys (`factorypulse-config`)

These keys are defined in `k8s/configmap.yaml`. They are not consumed directly by the application services as environment variables via the ConfigMap; services construct their `DATABASE_URL` and `RABBITMQ_URL` inline from individual secret values. The ConfigMap documents the topology for reference and is used for `RABBITMQ_DEFAULT_USER` in the RabbitMQ deployment.

| Key | Value | Used by |
|---|---|---|
| `RABBITMQ_HOST` | `rabbitmq` | Documents the RabbitMQ service hostname |
| `RABBITMQ_PORT` | `5672` | Documents the AMQP port |
| `RABBITMQ_USER` | `fp_rabbit` | rabbitmq deployment (`RABBITMQ_DEFAULT_USER`) |
| `POSTGRES_HOST` | `postgres` | Documents the PostgreSQL service hostname |
| `POSTGRES_PORT` | `5432` | Documents the PostgreSQL port |
| `LOG_LEVEL` | `INFO` | Documents the default log level |

### 4.8 Kubernetes Secret keys (`factorypulse-secrets`)

Defined in `k8s/secret.yaml`. Values are base64-encoded in the manifest. Never store production values in the repository.

| Key | Used by | Purpose |
|---|---|---|
| `POSTGRES_ADMIN_PASSWORD` | postgres deployment | PostgreSQL superuser password |
| `PRODUCTION_DB_PASSWORD` | postgres deployment, production-service deployment | `production_user` role password |
| `QUALITY_DB_PASSWORD` | postgres deployment, quality-service deployment | `quality_user` role password |
| `INTELLIGENCE_DB_PASSWORD` | postgres deployment, intelligence-service deployment | `intelligence_user` role password |
| `INCIDENT_DB_PASSWORD` | postgres deployment, incident-service deployment | `incident_user` role password |
| `RABBITMQ_PASSWORD` | rabbitmq deployment, all four app service deployments | RabbitMQ default user password |

> The secret manifest in `k8s/secret.yaml` currently contains the same default values from `.env.example`, base64-encoded. These are **not production-safe** and must be replaced before any real deployment.

---

## 5. .env.example Reference

File: `/.env.example`. Copy to `.env` before running `docker compose up`. `.env` is listed in `.gitignore` and must never be committed.

| Variable | Controls | Default value | Which services use it | Safe for production? |
|---|---|---|---|---|
| `POSTGRES_ADMIN_PASSWORD` | PostgreSQL superuser password (`POSTGRES_PASSWORD` inside the container) | `admin_password` | postgres | **No** — change before any deployment |
| `PRODUCTION_DB_PASSWORD` | Password for the `production_user` PostgreSQL role | `prod_pass` | postgres (init script), production-service (`DATABASE_URL`) | **No** — change before any deployment |
| `QUALITY_DB_PASSWORD` | Password for the `quality_user` PostgreSQL role | `quality_pass` | postgres (init script), quality-service (`DATABASE_URL`) | **No** — change before any deployment |
| `INTELLIGENCE_DB_PASSWORD` | Password for the `intelligence_user` PostgreSQL role | `intel_pass` | postgres (init script), intelligence-service (`DATABASE_URL`) | **No** — change before any deployment |
| `INCIDENT_DB_PASSWORD` | Password for the `incident_user` PostgreSQL role | `incident_pass` | postgres (init script), incident-service (`DATABASE_URL`) | **No** — change before any deployment |
| `RABBITMQ_USER` | RabbitMQ default vhost username (`RABBITMQ_DEFAULT_USER`) | `fp_rabbit` | rabbitmq, all four app services (`RABBITMQ_URL`) | Acceptable for local dev; consider changing for production |
| `RABBITMQ_PASSWORD` | RabbitMQ default vhost password (`RABBITMQ_DEFAULT_PASS`) | `fp_rabbit_pass` | rabbitmq, all four app services (`RABBITMQ_URL`) | **No** — change before any deployment |

> When running without a `.env` file, Docker Compose falls back to the inline defaults in `docker-compose.yml` (e.g., `${POSTGRES_ADMIN_PASSWORD:-admin_password}`). This means the stack will start, but with the same weak defaults. The `.env.example` values and the compose defaults are identical.

---

## 6. Docker Compose Configuration Details

### 6.1 Compose file format

No explicit `version:` key is present in `docker-compose.yml`. This uses the current Compose Specification format (Compose V2 / plugin), which does not require a version field.

### 6.2 Health check details per service

| Service | Command | Interval | Timeout | Retries | Start period |
|---|---|---|---|---|---|
| postgres | `pg_isready -U postgres` | 10s | 5s | 5 | 20s |
| rabbitmq | `rabbitmq-diagnostics ping` | 15s | 10s | 5 | 30s |
| production-service | `curl -sf http://localhost:8001/health \|\| exit 1` | 15s | 5s | 3 | 30s |
| quality-service | `curl -sf http://localhost:8002/health \|\| exit 1` | 15s | 5s | 3 | 30s |
| intelligence-service | `curl -sf http://localhost:8003/health \|\| exit 1` | 15s | 5s | 3 | 30s |
| incident-service | `curl -sf http://localhost:8004/health \|\| exit 1` | 15s | 5s | 3 | 30s |
| frontend | None defined | — | — | — | — |
| gateway | None defined in Compose | — | — | — | — |

> `start_period` means Docker does not count health check failures toward the retry limit during this initial grace period. The container is considered starting rather than unhealthy.

### 6.3 Restart policy

All services declare `restart: unless-stopped`. Behaviour:

- Restarts automatically on crash, non-zero exit, or OOM kill.
- Does **not** restart if the container was stopped explicitly with `docker stop` or `docker compose stop`.
- Restarts after a Docker daemon restart (unlike `on-failure`).

### 6.4 `depends_on` conditions

| Service | Depends on | Condition |
|---|---|---|
| production-service | postgres, rabbitmq | `service_healthy` — waits for passing health check |
| quality-service | postgres, rabbitmq | `service_healthy` |
| intelligence-service | postgres, rabbitmq | `service_healthy` |
| incident-service | postgres, rabbitmq | `service_healthy` |
| gateway | production-service, quality-service, intelligence-service, incident-service, frontend | `service_started` — waits only for the container to be running, not healthy |

> The gateway waits for `service_started` on the application services, not `service_healthy`. If a service crashes immediately after starting, the gateway will be up before it can proxy to a live service.

### 6.5 Build contexts and Dockerfile paths

All service images are built with the **project root** (`/Users/I578375/Shop Floor`) as the build context. This is required because the Dockerfiles copy from `packages/fp-events` and `scripts/docker-entrypoint.sh`, which live outside the service directories.

| Service | Build context | Dockerfile |
|---|---|---|
| production-service | `.` (project root) | `services/production-machine-service/Dockerfile` |
| quality-service | `.` (project root) | `services/quality-inspection-service/Dockerfile` |
| intelligence-service | `.` (project root) | `services/operations-intelligence-service/Dockerfile` |
| incident-service | `.` (project root) | `services/incident-corrective-action-service/Dockerfile` |
| frontend | `.` (project root) | `frontend/Dockerfile` |
| gateway | — | Uses `nginx:1.27-alpine` directly; no build |
| postgres | — | Uses `postgres:16-alpine` directly; no build |
| rabbitmq | — | Uses `rabbitmq:3.13-management-alpine` directly; no build |

### 6.6 Development override (`docker-compose.override.yml`)

Applied automatically by `docker compose` without any `-f` flag. It replaces the default `CMD` with a `--reload` uvicorn invocation and mounts the source tree into `/app` so code edits take effect without an image rebuild.

```
command: ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "<PORT>", "--reload"]
```

This override applies to all four application services. The frontend and gateway are not affected.

---

## 7. Background Processes

Each application service runs multiple concurrent processes within a single container. The pattern is consistent across all services: uvicorn runs the FastAPI application and spawns an `asyncio` background task during the lifespan context.

### 7.1 Startup sequence (all four app services)

1. `scripts/docker-entrypoint.sh` runs `alembic upgrade head` before starting the server. This applies any pending database migrations to head on every container start.
2. After migrations succeed, the entrypoint `exec`s the CMD, which starts uvicorn.
3. uvicorn starts FastAPI, which calls the `lifespan` context manager.
4. The lifespan function spawns a named `asyncio.Task` for the background worker (relay or consumer).
5. The FastAPI application is then ready to serve requests.

### 7.2 Per-service background tasks

#### production-service (S1)

| Component | Type | Started in | Defined in | Purpose |
|---|---|---|---|---|
| uvicorn + FastAPI application | Main process | `docker-entrypoint.sh` → CMD | `app/main.py` | Serves REST API on port 8001 |
| Outbox relay | `asyncio.Task` named `outbox-relay` | `app/main.py` lifespan | `app/messaging/relay.py::run_relay` | Polls `outbox_events` table every 2 seconds (batch size 10), publishes PENDING events to RabbitMQ with publisher confirms, updates status to PUBLISHED or FAILED |
| SQLAlchemy async connection pool | Implicit (created at import time) | `app/database.py` | `app/database.py` | `create_async_engine` with `pool_pre_ping=True` |
| Alembic migration | One-shot subprocess (pre-start) | `scripts/docker-entrypoint.sh` | `alembic/` | Runs `alembic upgrade head` before uvicorn starts |

#### quality-service (S2)

| Component | Type | Started in | Defined in | Purpose |
|---|---|---|---|---|
| uvicorn + FastAPI application | Main process | `docker-entrypoint.sh` → CMD | `app/main.py` | Serves REST API on port 8002 |
| Outbox relay | `asyncio.Task` named `outbox-relay` | `app/main.py` lifespan | `app/messaging/relay.py::run_relay` | Identical relay loop to S1; publishes from `quality_db.outbox_events` to RabbitMQ |
| SQLAlchemy async connection pool | Implicit | `app/database.py` | `app/database.py` | `create_async_engine` with `pool_pre_ping=True` |
| Alembic migration | One-shot subprocess (pre-start) | `scripts/docker-entrypoint.sh` | `alembic/` | Runs `alembic upgrade head` |

#### intelligence-service (S3)

| Component | Type | Started in | Defined in | Purpose |
|---|---|---|---|---|
| uvicorn + FastAPI application | Main process | `docker-entrypoint.sh` → CMD | `app/main.py` | Serves analytics and OEE REST API on port 8003 |
| Analytics consumer | `asyncio.Task` named `analytics-consumer` | `app/main.py` lifespan | `app/messaging/consumer.py::run_consumers` | Concurrently consumes `fp.intelligence.machine` and `fp.intelligence.quality` queues; prefetch 10; routes failed messages to per-queue retry queues (5 s, 30 s, 120 s TTL) then to dead-letter queues after 3 attempts |
| SQLAlchemy async connection pool | Implicit | `app/database.py` | `app/database.py` | `create_async_engine` with `pool_pre_ping=True` |
| Alembic migration | One-shot subprocess (pre-start) | `scripts/docker-entrypoint.sh` | `alembic/` | Runs `alembic upgrade head` |

#### incident-service (S4)

| Component | Type | Started in | Defined in | Purpose |
|---|---|---|---|---|
| uvicorn + FastAPI application | Main process | `docker-entrypoint.sh` → CMD | `app/main.py` | Serves incidents and corrective actions REST API on port 8004 |
| Incident consumer | `asyncio.Task` named `incident-consumer` | `app/main.py` lifespan | `app/messaging/consumer.py::run_consumers` | Concurrently consumes `fp.incident.downtime` and `fp.incident.nc` queues; prefetch 10; same retry/dead-letter logic as S3 |
| SQLAlchemy async connection pool | Implicit | `app/database.py` | `app/database.py` | `create_async_engine` with `pool_pre_ping=True` |
| Alembic migration | One-shot subprocess (pre-start) | `scripts/docker-entrypoint.sh` | `alembic/` | Runs `alembic upgrade head` |

### 7.3 Outbox relay internals (S1, S2)

Defined in `app/messaging/relay.py` in both S1 and S2 (identical implementation):

| Parameter | Value | Location |
|---|---|---|
| Poll interval | 2 seconds | `POLL_INTERVAL = 2` |
| Batch size | 10 events per poll | `BATCH_SIZE = 10` |
| Max delivery attempts | 3 | `MAX_ATTEMPTS = 3` |
| Retry delay after attempt 1 | 5 seconds | `RETRY_DELAYS = {1: 5, ...}` |
| Retry delay after attempt 2 | 30 seconds | `RETRY_DELAYS = {..., 2: 30, ...}` |
| Retry delay after attempt 3 | 120 seconds | `RETRY_DELAYS = {..., 3: 120}` |
| Row locking | `SELECT ... FOR UPDATE SKIP LOCKED` | Prevents duplicate publish under concurrent relay instances |
| Delivery guarantee | Publisher confirms enabled (`publisher_confirms=True`) | Ensures RabbitMQ has accepted the message before marking PUBLISHED |

### 7.4 Consumer retry/dead-letter internals (S3, S4)

Defined in `app/messaging/consumer.py` in both S3 and S4 (identical implementation):

| Parameter | Value |
|---|---|
| Max retries before dead-letter | 3 (`MAX_RETRIES = 3`) |
| Retry queue TTL — attempt 1 | 5 s (`fp.<queue>.retry.5s`) |
| Retry queue TTL — attempt 2 | 30 s (`fp.<queue>.retry.30s`) |
| Retry queue TTL — attempt 3 | 120 s (`fp.<queue>.retry.120s`) |
| Dead-letter queue | `fp.<queue>.dead` (bound to `fp.dead.letter` exchange) |
| Prefetch count | 10 per channel |
| Idempotency guard | `ProcessedEvent` table, `INSERT ... ON CONFLICT DO NOTHING` on `event_id` |

---

## 8. Kubernetes Configuration Reference

The K8s manifests are in `k8s/`. All resources are deployed to the `factorypulse` namespace (defined in `k8s/namespace.yaml`).

### 8.1 Namespace

```
Name: factorypulse
File: k8s/namespace.yaml
```

### 8.2 Secret

| Secret name | Namespace | Type | Keys |
|---|---|---|---|
| `factorypulse-secrets` | `factorypulse` | `Opaque` | `POSTGRES_ADMIN_PASSWORD`, `PRODUCTION_DB_PASSWORD`, `QUALITY_DB_PASSWORD`, `INTELLIGENCE_DB_PASSWORD`, `INCIDENT_DB_PASSWORD`, `RABBITMQ_PASSWORD` |

File: `k8s/secret.yaml`. Values must be base64-encoded. The manifest currently contains the same defaults as `.env.example` encoded in base64 and must be replaced before production use.

### 8.3 ConfigMap

| ConfigMap name | Namespace | Keys and values |
|---|---|---|
| `factorypulse-config` | `factorypulse` | `RABBITMQ_HOST=rabbitmq`, `RABBITMQ_PORT=5672`, `RABBITMQ_USER=fp_rabbit`, `POSTGRES_HOST=postgres`, `POSTGRES_PORT=5432`, `LOG_LEVEL=INFO` |

File: `k8s/configmap.yaml`. `RABBITMQ_USER` from this ConfigMap is consumed by the rabbitmq deployment as `RABBITMQ_DEFAULT_USER`.

A second ConfigMap, `gateway-config` (defined in `k8s/gateway/configmap.yaml`), holds the full nginx.conf for the gateway. Unlike the Docker Compose version, this nginx config does not include the `resolver 127.0.0.11` directive; it uses direct `proxy_pass` with static hostnames resolved by kube-dns.

A third ConfigMap, `postgres-init-config`, holds the `init-databases.sh` script (not shown as a separate file in the k8s directory; it is referenced by the postgres deployment as a volume mount).

### 8.4 PersistentVolumeClaims

| PVC name | Namespace | Requested capacity | Access mode | Bound to | Used by |
|---|---|---|---|---|---|
| `postgres-pvc` | `factorypulse` | 2 Gi | `ReadWriteOnce` | `pvc-87f0958f-8294-4bf6-8edf-acf256a8a6c4` | postgres deployment |
| `rabbitmq-pvc` | `factorypulse` | 1 Gi | `ReadWriteOnce` | `pvc-3d83beef-7915-4e24-99cc-249603b3f02d` | rabbitmq deployment |

Files: `k8s/postgresql/pvc.yaml`, `k8s/rabbitmq/pvc.yaml`. StorageClass is `standard` (minikube default).

### 8.5 Service types and ports

| Service name | Namespace | Type | Cluster IP | Port(s) | NodePort(s) | Notes |
|---|---|---|---|---|---|---|
| `frontend` | `factorypulse` | ClusterIP | 10.103.174.0 | 3000/TCP | — | Reachable only within cluster, via gateway |
| `gateway` | `factorypulse` | NodePort | 10.98.120.214 | 80/TCP | 30080 | Public entry point; `kubectl port-forward` or `minikube service` also work |
| `production-service` | `factorypulse` | ClusterIP | 10.102.129.200 | 8001/TCP | — | Internal only |
| `quality-service` | `factorypulse` | ClusterIP | 10.97.132.187 | 8002/TCP | — | Internal only |
| `intelligence-service` | `factorypulse` | ClusterIP | 10.99.138.49 | 8003/TCP | — | Internal only |
| `incident-service` | `factorypulse` | ClusterIP | 10.106.61.28 | 8004/TCP | — | Internal only |
| `postgres` | `factorypulse` | ClusterIP | 10.102.170.68 | 5432/TCP | — | Internal only; not exposed outside cluster |
| `rabbitmq` | `factorypulse` | NodePort | 10.102.251.240 | 5672/TCP, 15672/TCP | 31558 (AMQP), 30672 (management UI) | Management UI reachable via node IP:30672 |

### 8.6 Deployment resource limits

All application service deployments use `imagePullPolicy: Never`, which means images must already be loaded into the minikube node's image cache (e.g., via `minikube image load shopfloor-production-service:latest`). They will not be pulled from a registry.

| Deployment | Image | CPU request | CPU limit | Memory request | Memory limit |
|---|---|---|---|---|---|
| `postgres` | `postgres:16-alpine` | 100m | 500m | 256 Mi | 512 Mi |
| `rabbitmq` | `rabbitmq:3.13-management-alpine` | 100m | 500m | 256 Mi | 512 Mi |
| `production-service` | `shopfloor-production-service:latest` | 100m | 500m | 128 Mi | 256 Mi |
| `quality-service` | `shopfloor-quality-service:latest` | 100m | 500m | 128 Mi | 256 Mi |
| `intelligence-service` | `shopfloor-intelligence-service:latest` | 100m | 500m | 128 Mi | 256 Mi |
| `incident-service` | `shopfloor-incident-service:latest` | 100m | 500m | 128 Mi | 256 Mi |
| `frontend` | `shopfloor-frontend:latest` | 50m | 200m | 64 Mi | 128 Mi |
| `gateway` | `nginx:1.27-alpine` | 50m | 200m | 64 Mi | 128 Mi |

All deployments use `replicas: 1`. The postgres deployment uses `strategy: Recreate` (required for `ReadWriteOnce` PVCs); all others use the default `RollingUpdate`.

### 8.7 Probe configurations

#### Infrastructure (postgres, rabbitmq)

| Deployment | Probe type | Method | Command | Initial delay | Period | Timeout | Failure threshold |
|---|---|---|---|---|---|---|---|
| postgres | Liveness | exec | `pg_isready -U postgres` | 30s | 10s | 5s | 3 |
| postgres | Readiness | exec | `pg_isready -U postgres` | 5s | 5s | 3s | 3 |
| rabbitmq | Liveness | exec | `rabbitmq-diagnostics ping` | 30s | 30s | — | — |
| rabbitmq | Readiness | exec | `rabbitmq-diagnostics check_port_connectivity` | 10s | 10s | — | — |

#### Application services (production, quality, intelligence, incident)

All four application service deployments have identical probe structure:

| Probe type | Method | Path | Port | Initial delay | Period | Failure threshold |
|---|---|---|---|---|---|---|
| Liveness | HTTP GET | `/health` | service port | 30s | 15s | 3 |
| Readiness | HTTP GET | `/ready` | service port | 10s | 5s | 3 |

> The `/health` endpoint returns `{"status":"alive"}`. The `/ready` endpoint returns `{"status":"ready","database":"connected"}` (verified live: S1 at port 8001 returns this response). Readiness failing removes the pod from Service endpoints; liveness failing triggers a container restart.

#### Frontend and gateway

| Deployment | Probe type | Method | Path | Port | Initial delay | Period |
|---|---|---|---|---|---|---|
| frontend | Liveness | HTTP GET | `/` | 3000 | 5s | 15s |
| frontend | Readiness | HTTP GET | `/` | 3000 | 2s | 5s |
| gateway | Liveness | HTTP GET | `/gateway/health` | 80 | 5s | 10s |
| gateway | Readiness | HTTP GET | `/gateway/health` | 80 | 2s | 5s |

### 8.8 imagePullPolicy: Never

Every application service deployment (`production-service`, `quality-service`, `intelligence-service`, `incident-service`, `frontend`) sets `imagePullPolicy: Never`. This is required for local minikube development where images are not pushed to a remote registry.

Before applying K8s manifests, images must be loaded into minikube:

```
minikube image load shopfloor-production-service:latest
minikube image load shopfloor-quality-service:latest
minikube image load shopfloor-intelligence-service:latest
minikube image load shopfloor-incident-service:latest
minikube image load shopfloor-frontend:latest
```

Infrastructure images (`postgres:16-alpine`, `rabbitmq:3.13-management-alpine`, `nginx:1.27-alpine`) do not set `imagePullPolicy: Never` and will be pulled from Docker Hub if not already cached.

---

## Appendix: RabbitMQ Topology

Declared at startup by all four services (via `app/messaging/topology.py`). All declarations are idempotent.

### Exchanges

| Exchange name | Type | Durable | Published by |
|---|---|---|---|
| `fp.machine.events` | topic | Yes | S1 (production-service) outbox relay |
| `fp.quality.events` | topic | Yes | S2 (quality-service) outbox relay |
| `fp.dead.letter` | direct | Yes | Retry infrastructure (after 3 failed attempts) |

### Consumer queues

| Queue name | Bound exchange | Routing key pattern | Consumed by | Dead-letter queue |
|---|---|---|---|---|
| `fp.intelligence.machine` | `fp.machine.events` | `machine.#` | S3 intelligence-service | `fp.intelligence.machine.dead` |
| `fp.intelligence.quality` | `fp.quality.events` | `quality.#` | S3 intelligence-service | `fp.intelligence.quality.dead` |
| `fp.incident.downtime` | `fp.machine.events` | `machine.downtime.#` | S4 incident-service | `fp.incident.downtime.dead` |
| `fp.incident.nc` | `fp.quality.events` | `quality.nonconformance.#` | S4 incident-service | `fp.incident.nc.dead` |

### Retry queues (per consumer queue, TTL-based)

Each consumer queue has three retry queues with increasing TTLs. After TTL expiry, messages are returned to the original queue via `x-dead-letter-routing-key`.

| Retry queue suffix | TTL | Attempt |
|---|---|---|
| `.retry.5s` | 5 000 ms | 1st retry |
| `.retry.30s` | 30 000 ms | 2nd retry |
| `.retry.120s` | 120 000 ms | 3rd retry |

After the third retry, messages are routed to `<queue>.dead` via the `fp.dead.letter` exchange.

---

## Appendix: Database Schema Summary

Each service owns exactly one PostgreSQL database and one role. The role is the owner of all tables in that database. Cross-database access is prohibited: `REVOKE CONNECT ON DATABASE ... FROM PUBLIC` is applied to all four service databases by `scripts/init-databases.sh`.

| Database | Owner role | Tables (from live `\dt`) |
|---|---|---|
| `production_db` | `production_user` | `alembic_version`, `downtime_periods`, `machine_events`, `machine_severity_config`, `machine_states`, `machines`, `outbox_events`, `production_lines`, `shifts` |
| `quality_db` | `quality_user` | `alembic_version`, `inspection_batches`, `inspection_records`, `nonconformance_records`, `outbox_events` |
| `intelligence_db` | `intelligence_user` | `alembic_version`, `machine_downtime_records`, `machine_status_snapshots`, `processed_events`, `production_counts` |
| `incident_db` | `incident_user` | `alembic_version`, `corrective_actions`, `incident_audit_history`, `incidents`, `processed_events` |

### Alembic migration files per service

| Service | Migration files |
|---|---|
| production-machine-service | `0001_initial.py` (outbox_events), `0002_business_tables.py` (all other tables) |
| quality-inspection-service | `0001_initial.py` (outbox_events), `0002_business_tables.py`, `0003_disposition_constraint.py` |
| operations-intelligence-service | `0001_initial.py` (outbox_events), `0002_analytics_tables.py` |
| incident-corrective-action-service | `0001_initial.py` (outbox_events), `0002_incident_tables.py` |
