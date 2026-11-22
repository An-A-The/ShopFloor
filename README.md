# FactoryPulse

A scalable manufacturing operations platform built for the Scalable Services course. FactoryPulse models a shop-floor operations system across four independent microservices, a React frontend, an NGINX gateway, PostgreSQL, and RabbitMQ.

---

## Table of Contents

1. [Architecture Overview](#architecture-overview)
2. [Prerequisites](#prerequisites)
3. [Quick Start — Docker Compose](#quick-start--docker-compose)
4. [Services and Ports](#services-and-ports)
5. [API Endpoints](#api-endpoints)
6. [Running Tests](#running-tests)
7. [Kubernetes Deployment (Minikube)](#kubernetes-deployment-minikube)
8. [Known Limitations](#known-limitations)

---

## Architecture Overview

```
Browser
  │
  ▼
NGINX Gateway (:80)
  ├── /api/production/*  ──▶  S1: production-machine-service (:8001)
  ├── /api/quality/*     ──▶  S2: quality-inspection-service (:8002)
  ├── /api/intelligence/*──▶  S3: operations-intelligence-service (:8003)
  └── /api/incidents/*   ──▶  S4: incident-corrective-action-service (:8004)

RabbitMQ event mesh (topic exchanges)
  S1 ──publishes──▶ fp.machine.events  ──▶ S3 (OEE analytics)
  S1 ──publishes──▶ fp.machine.events  ──▶ S4 (downtime incidents)
  S2 ──publishes──▶ fp.quality.events  ──▶ S3 (quality analytics)
  S2 ──publishes──▶ fp.quality.events  ──▶ S4 (nonconformance incidents)
```

### Key Design Decisions

| Concern | Mechanism |
|---|---|
| Reliable event publishing | Transactional outbox pattern — events are written to a local `outbox` table in the same DB transaction as the domain write; a background relay task polls and publishes to RabbitMQ |
| At-least-once delivery | Consumer-side idempotency keys; duplicate events are detected and silently skipped |
| Retry on consumer failure | Per-queue retry queues with exponential back-off (5 s / 30 s / 120 s); dead-letter queue after three attempts |
| OEE calculation | `OEE = Availability × Performance × Quality` where Availability = RunTime / PPT, Performance = (pieces × ideal_cycle_time) / RunTime, Quality = good_pieces / total_pieces |
| Isolation | One PostgreSQL database per service; services share no schema |

### Technology Stack

- **Services**: Python 3.12, FastAPI 0.115, SQLAlchemy 2 (async), asyncpg, Alembic
- **Messaging**: RabbitMQ 3 (aio-pika), two topic exchanges, per-consumer retry queues and DLQ
- **Frontend**: React 19, TypeScript, Vite, Recharts, React Router
- **Gateway**: NGINX (reverse proxy + static file serving)
- **Persistence**: PostgreSQL 16 (four databases: `fp_production`, `fp_quality`, `fp_intelligence`, `fp_incident`)
- **Deployment**: Docker Compose (local), Kubernetes / Minikube (staging)

---

## Prerequisites

| Tool | Minimum version |
|---|---|
| Docker | 24+ |
| docker compose (plugin) | 2.20+ |
| Node.js | 20+ |
| Python | 3.12+ |
| minikube | 1.32+ (Kubernetes deployment only) |
| kubectl | 1.28+ (Kubernetes deployment only) |

---

## Quick Start — Docker Compose

```bash
# 1. Clone the repo and enter the project root
git clone <repo-url> ShopFloor
cd ShopFloor

# 2. Create your local environment file
cp .env.example .env
# Edit .env if you need non-default passwords (optional for local dev)

# 3. Build images and start all services
docker compose up --build

# 4. Open the frontend
open http://localhost:80
```

The first `up --build` takes a few minutes while Python and Node dependencies are installed inside the images. Subsequent starts without `--build` are fast.

**Stopping:**
```bash
docker compose down          # stop containers, keep volumes
docker compose down -v       # stop containers AND wipe database volumes
```

---

## Services and Ports

| Service | Container | Host Port | Notes |
|---|---|---|---|
| production-machine-service | `fp_production` | 8001 | S1 — machines, production lines, machine events |
| quality-inspection-service | `fp_quality` | 8002 | S2 — inspection batches, nonconformances |
| operations-intelligence-service | `fp_intelligence` | 8003 | S3 — OEE analytics, dashboards |
| incident-corrective-action-service | `fp_incident` | 8004 | S4 — incidents, corrective actions |
| NGINX gateway | `fp_gateway` | **80** | Routes `/api/*` to services, serves frontend |
| React frontend (dev) | `fp_frontend` | 3000 | Hot-reload dev server |
| PostgreSQL | `fp_postgres` | 5432 | Four databases, one per service |
| RabbitMQ AMQP | `fp_rabbitmq` | 5672 | AMQP protocol |
| RabbitMQ Management UI | `fp_rabbitmq` | 15672 | `http://localhost:15672` (user: `fp_rabbit`) |

Interactive API docs (Swagger UI) are available at:
- `http://localhost:8001/docs` — S1
- `http://localhost:8002/docs` — S2
- `http://localhost:8003/docs` — S3
- `http://localhost:8004/docs` — S4

---

## API Endpoints

### S1 — Production & Machine Event Service (`:8001`)

| Method | Path | Description |
|---|---|---|
| POST | `/production-lines` | Create a production line |
| GET | `/production-lines` | List all production lines |
| GET | `/production-lines/{line_id}` | Get a production line |
| POST | `/machines` | Register a machine |
| GET | `/machines` | List machines |
| GET | `/machines/{machine_id}` | Get a machine |
| POST | `/machine-events` | Ingest a machine state event (triggers outbox publish) |
| GET | `/machine-events/{machine_id}/state` | Get current machine state |
| GET | `/machine-events/{machine_id}/downtime` | List downtime periods |
| GET | `/health` | Health check |

### S2 — Quality & Inspection Service (`:8002`)

| Method | Path | Description |
|---|---|---|
| POST | `/inspection-batches` | Create an inspection batch |
| GET | `/inspection-batches` | List inspection batches |
| GET | `/inspection-batches/{batch_id}` | Get an inspection batch |
| POST | `/inspection-batches/{batch_id}/results` | Submit an inspection result |
| POST | `/inspection-batches/{batch_id}/close` | Close an inspection batch |
| POST | `/nonconformances` | Raise a nonconformance |
| GET | `/nonconformances/{nc_id}` | Get a nonconformance |
| POST | `/nonconformances/{nc_id}/transition` | Transition NC status |
| GET | `/nonconformances` | List nonconformances |
| GET | `/health` | Health check |

### S3 — Operations Intelligence Service (`:8003`)

| Method | Path | Description |
|---|---|---|
| GET | `/analytics/machines/{machine_id}/status` | Machine current status |
| GET | `/analytics/machines/{machine_id}/oee` | OEE for a machine (time range) |
| GET | `/analytics/lines/{line_id}/oee` | Aggregate OEE for a production line |
| GET | `/analytics/lines/{line_id}/dashboard` | Full line dashboard (OEE + downtime + quality) |
| GET | `/analytics/machines/{machine_id}/downtime` | Downtime history for a machine |
| GET | `/health` | Health check |

### S4 — Incident & Corrective Action Service (`:8004`)

| Method | Path | Description |
|---|---|---|
| GET | `/incidents` | List incidents |
| GET | `/incidents/{incident_id}` | Get incident |
| POST | `/incidents/{incident_id}/transition` | Transition incident status |
| POST | `/incidents/{incident_id}/assign` | Assign incident |
| GET | `/incidents/{incident_id}/corrective-actions` | List corrective actions |
| POST | `/incidents/{incident_id}/corrective-actions` | Create corrective action |
| POST | `/incidents/{incident_id}/corrective-actions/{ca_id}/complete` | Complete a corrective action |
| GET | `/incidents/{incident_id}/audit-history` | Full audit trail |
| GET | `/health` | Health check |

---

## Running Tests

All service tests run inside Docker to ensure the same Python environment used in production. Make sure the stack is up (`docker compose up -d`) before running integration-dependent tests.

### Unit tests per service

```bash
# S1 — production-machine-service (27 tests)
docker exec fp_production python -m pytest tests/ -v

# S2 — quality-inspection-service (27 tests)
docker exec fp_quality python -m pytest tests/ -v

# S3 — operations-intelligence-service (10 tests)
docker exec fp_intelligence python -m pytest tests/ -v

# S4 — incident-corrective-action-service (10 tests)
docker exec fp_incident python -m pytest tests/ -v
```

### Frontend tests (14 tests)

```bash
cd frontend
npm test
```

### E2E integration tests (7 tests)

The E2E suite exercises cross-service event flows through the live stack.

```bash
# From the project root (requires the full stack to be running)
python -m pytest tests/test_e2e.py -v
```

E2E scenarios covered:

1. Machine state change propagates to S3 analytics
2. Machine downtime creates S3 record and triggers S4 incident
3. Duplicate event delivery is idempotent
4. Quality nonconformance creates S4 incident
5. Incident full lifecycle (open → assigned → resolved)
6. S3 OEE API returns computed data
7. S3 line dashboard returns aggregated data

### Test summary

| Scope | Count |
|---|---|
| S1 unit tests | 27 |
| S2 unit tests | 27 |
| S3 unit tests | 10 |
| S4 unit tests | 10 |
| Frontend component tests | 14 |
| E2E integration tests | 7 |
| **Total** | **95** |

---

## Kubernetes Deployment (Minikube)

### 1. Start Minikube and point Docker at its daemon

```bash
minikube start
eval $(minikube docker-env)
```

### 2. Build service images inside Minikube's Docker

```bash
docker compose build
```

### 3. Load images into Minikube

```bash
minikube image load fp_production:latest
minikube image load fp_quality:latest
minikube image load fp_intelligence:latest
minikube image load fp_incident:latest
minikube image load fp_frontend:latest
minikube image load fp_gateway:latest
```

### 4. Apply manifests

```bash
kubectl apply -f k8s/
```

This creates:
- `factorypulse` namespace
- PostgreSQL StatefulSet with PersistentVolumeClaim
- RabbitMQ Deployment
- One Deployment + Service per microservice
- Frontend Deployment
- NGINX gateway Deployment exposed as NodePort 30080
- ConfigMap and Secret for shared configuration

### 5. Verify pods are running

```bash
kubectl get pods -n factorypulse
```

All pods should reach `Running` status. PostgreSQL and RabbitMQ readiness probes gate the service start-up.

### 6. Access the application

```bash
# Option A — minikube tunnel URL (preferred)
minikube service gateway -n factorypulse --url

# Option B — fixed NodePort
# Retrieve the Minikube IP, then open http://<minikube-ip>:30080
minikube ip
```

### Teardown

```bash
kubectl delete namespace factorypulse
minikube stop
```

---

## Known Limitations

- **No authentication or authorisation.** All API endpoints are open. This is intentional for a course project; production use would require an auth layer at the gateway.
- **Single PostgreSQL instance.** Each service uses a separate database on the same PostgreSQL server. True service isolation would require one server per service.
- **RabbitMQ single node.** The RabbitMQ setup is not clustered. A node restart loses in-flight messages that have not yet been acked.
- **Outbox relay is polling-based.** The relay polls the outbox table every second. This introduces up to ~1 s of latency between a domain write and event publication.
- **Frontend is a development Vite server in Docker.** For production the frontend would be built to static files and served directly by NGINX.
- **Minikube image loading is manual.** A proper CI/CD pipeline would push images to a registry and reference them by tag.
- **No horizontal scaling configuration.** Kubernetes Deployments are set to `replicas: 1`. Scaling out the stateful outbox relay without coordination would require a distributed lock or a change to the relay strategy.
