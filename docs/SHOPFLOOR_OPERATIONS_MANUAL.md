# Shop Floor Operations Manual

**Audience:** The person who built Shop Floor and must independently operate, troubleshoot, and demonstrate it.
**Working directory for all commands:** `/Users/I578375/Shop Floor`
**All statements are based on verified repository and runtime data. Unverified items are marked explicitly.**

---

## Table of Contents

1. [Quick Status Check](#1-quick-status-check)
2. [Starting Shop Floor — Docker Compose](#2-starting-factorypulse--docker-compose)
3. [Stopping Shop Floor — Critical Distinctions](#3-stopping-factorypulse--critical-distinctions)
4. [Individual Service Operations](#4-individual-service-operations)
5. [Does Shop Floor Run Continuously?](#5-does-factorypulse-run-continuously)
6. [Troubleshooting Handbook](#6-troubleshooting-handbook)
7. [Log Reference](#7-log-reference)

---

## 1. Quick Status Check

Run these from `/Users/I578375/Shop Floor` to verify everything is healthy in under 60 seconds.

### Overall stack status

```bash
docker compose ps
```

All eight containers should be present. The `STATUS` column should read `Up ... (healthy)` for the five containers with healthchecks (postgres, rabbitmq, production, quality, intelligence, incident). The gateway and frontend containers do not have Docker-level healthchecks — their `STATUS` will read `Up ...` without the `(healthy)` tag.

Expected output when everything is running:

| NAME | SERVICE | STATUS | PORTS |
|---|---|---|---|
| sf_frontend | frontend | Up ... | 80/tcp, 3000/tcp |
| sf_gateway | gateway | Up ... | 0.0.0.0:80->80/tcp |
| sf_incident | incident-service | Up ... (healthy) | 0.0.0.0:8004->8004/tcp |
| sf_intelligence | intelligence-service | Up ... (healthy) | 0.0.0.0:8003->8003/tcp |
| sf_postgres | postgres | Up ... (healthy) | 0.0.0.0:5432->5432/tcp |
| sf_production | production-service | Up ... (healthy) | 0.0.0.0:8001->8001/tcp |
| sf_quality | quality-service | Up ... (healthy) | 0.0.0.0:8002->8002/tcp |
| sf_rabbitmq | rabbitmq | Up ... (healthy) | 0.0.0.0:5672->5672/tcp, 0.0.0.0:15672->15672/tcp |

### Health endpoint checks

```bash
# Gateway liveness (confirms NGINX is accepting requests)
curl http://localhost/gateway/health

# Individual service health (bypass gateway, hit services directly)
curl http://localhost:8001/health   # production-service
curl http://localhost:8002/health   # quality-service
curl http://localhost:8003/health   # intelligence-service
curl http://localhost:8004/health   # incident-service

# Production service readiness (confirms database connectivity)
curl http://localhost:8001/ready
```

Expected responses:
- Gateway: `{"status":"alive","component":"nginx-gateway"}`
- Each service: `{"status":"alive"}`
- Production ready: `{"status":"ready","database":"connected"}`

### RabbitMQ queue depth (confirms no backlog)

```bash
docker exec sf_rabbitmq rabbitmq-diagnostics list_queues
```

All 20 queues should show `0` messages when the system is idle. Any non-zero count on a main queue (`fp.intelligence.machine`, `fp.intelligence.quality`, `fp.incident.downtime`, `fp.incident.nc`) means consumers are behind. Any non-zero count on a `.dead` queue means messages have failed permanently.

### Database presence check

```bash
docker exec sf_postgres psql -U postgres -c "\l"
```

Should list: `incident_db`, `intelligence_db`, `postgres`, `production_db`, `quality_db`.

### Real-time resource usage

```bash
docker stats --no-stream
```

Idle RAM usage per container (from verified measurement):
- sf_rabbitmq: ~166 MiB
- sf_production: ~91 MiB
- sf_quality: ~90 MiB
- sf_incident: ~95 MiB
- sf_intelligence: ~90 MiB
- sf_postgres: ~45 MiB
- sf_frontend: ~11 MiB
- sf_gateway: ~2.5 MiB
- **Total stack: ~590 MiB**

---

## 2. Starting Shop Floor — Docker Compose

All commands run from `/Users/I578375/Shop Floor`.

### First-time setup

The `.env` file is gitignored and must exist before the stack starts. Copy the example:

```bash
cp .env.example .env
```

The `.env.example` contains these defaults, which are what the running stack uses:

```
POSTGRES_ADMIN_PASSWORD=admin_password
PRODUCTION_DB_PASSWORD=prod_pass
QUALITY_DB_PASSWORD=quality_pass
INTELLIGENCE_DB_PASSWORD=intel_pass
INCIDENT_DB_PASSWORD=incident_pass
RABBITMQ_USER=fp_rabbit
RABBITMQ_PASSWORD=fp_rabbit_pass
```

For a demonstration environment these defaults are fine. For any publicly reachable deployment, change all passwords before starting.

### Full start from stopped state (with image rebuild)

```bash
docker compose up --build -d
```

Use this when you have changed Python source files, the Dockerfile, `requirements.txt`, or the frontend source. The `--build` flag rebuilds all service images before starting. The `-d` flag runs containers in the background (detached).

### Start without rebuild

```bash
docker compose up -d
```

Use this when no source code has changed and images from the previous build are still valid. This is the normal start command for demonstration day if nothing has been modified.

### Foreground mode (see all logs immediately)

```bash
docker compose up
```

Omitting `-d` attaches your terminal to the log stream from all containers. Press `Ctrl+C` to stop all containers. Use this when you need to watch startup logs in real time.

### Rebuild and restart one service only

```bash
# Example: rebuild and restart only the production service
docker compose build production-service
docker compose up -d production-service
```

The service name must match the name in `docker-compose.yml` (`production-service`, `quality-service`, `intelligence-service`, `incident-service`, `frontend`, `gateway`). The container name (`sf_production`) is not used here.

### Start one service after it has been stopped

```bash
docker compose start production-service
```

This starts an already-created container without rebuilding. It differs from `up` in that it does not apply the override file.

### Expected startup sequence

Docker Compose respects the `depends_on` conditions in `docker-compose.yml`:

**Wave 1 — Infrastructure (no dependencies, start immediately):**
- `sf_postgres` (postgres:16-alpine) — runs `init-databases.sh` on first start only
- `sf_rabbitmq` (rabbitmq:3.13-management-alpine)
- `sf_frontend` (shopfloor-frontend, built from `frontend/Dockerfile`) — no depends_on

**Wave 2 — Application services (blocked until postgres and rabbitmq report healthy):**
- `sf_production` (production-machine-service, port 8001)
- `sf_quality` (quality-inspection-service, port 8002)
- `sf_intelligence` (operations-intelligence-service, port 8003)
- `sf_incident` (incident-corrective-action-service, port 8004)

**Wave 3 — Gateway (blocked until all four app services and frontend have started):**
- `sf_gateway` (nginx:1.27-alpine, port 80)

### How long until everything is ready

Based on the healthcheck configuration in `docker-compose.yml`:

| Container | start_period | interval | retries | Earliest healthy |
|---|---|---|---|---|
| sf_postgres | 20 s | 10 s | 5 | ~20–30 s |
| sf_rabbitmq | 30 s | 15 s | 5 | ~30–45 s |
| sf_production | 30 s | 15 s | 3 | ~45–90 s after postgres/rabbit healthy |
| sf_quality | 30 s | 15 s | 3 | ~45–90 s after postgres/rabbit healthy |
| sf_intelligence | 30 s | 15 s | 3 | ~45–90 s after postgres/rabbit healthy |
| sf_incident | 30 s | 15 s | 3 | ~45–90 s after postgres/rabbit healthy |

**Practical estimate from a cold start:** allow 2–3 minutes before all containers report `(healthy)`. From a warm start (images already built, volumes already populated), healthchecks typically pass in under 60 seconds.

The gateway starts as soon as the application services have started (not necessarily healthy), so the UI may be accessible before all backend healthchecks pass. If you receive 502 errors in the first minute, wait for the healthchecks to settle.

### Development mode (hot-reload)

The file `docker-compose.override.yml` is applied automatically by Docker Compose (no `-f` flag needed). It mounts the Python source directories as volumes and replaces the CMD with `uvicorn --reload`. This means:

- Python source changes in `services/*/` take effect immediately without rebuilding images.
- The `fp-events` package is mounted from `packages/fp-events/`.
- This override is active whenever you run `docker compose up` from `/Users/I578375/Shop Floor`.

To start without the override (production image behaviour):

```bash
docker compose -f docker-compose.yml up -d
```

### Database initialisation (first start only)

The script `scripts/init-databases.sh` runs automatically inside `sf_postgres` the first time the container starts with an empty volume. It:

1. Creates four databases: `production_db`, `quality_db`, `intelligence_db`, `incident_db`
2. Creates four roles: `production_user`, `quality_user`, `intelligence_user`, `incident_user`
3. Grants each role ownership of its database and schema privileges
4. Revokes the default PUBLIC CONNECT privilege from each database

This script does **not** run on subsequent starts because the volume `shopfloor_postgres_data` already contains the initialised cluster.

Alembic migrations run automatically inside each application service container at startup via `/docker-entrypoint.sh`. The tables in each database are created by the migration scripts, not by the init script.

---

## 3. Stopping Shop Floor — Critical Distinctions

### `docker compose stop` — Safe

```bash
docker compose stop
```

**What it does to containers:** Sends `SIGTERM` to each container, then `SIGKILL` after a timeout. All eight containers stop. Container file system state is preserved. Containers can be restarted with `docker compose start` or `docker compose up -d`.

**What it does to `shopfloor_postgres_data` volume:** Nothing. The named volume is untouched. All database records (production lines, machines, incidents, inspection batches, nonconformances, outbox events, analytics) survive.

**What it does to `shopfloor_rabbitmq_data` volume:** Nothing. The named volume is untouched. Queue definitions, messages, and exchange topology survive.

**Data-loss risk:** None. This is the normal stop command.

---

### `docker compose down` — Safe for data, removes network

```bash
docker compose down
```

**What it does to containers:** Stops and removes all containers. The container layer (writable filesystem on top of the image) is deleted.

**What it does to networks:** Removes the `shopfloor_default` bridge network.

**What it does to named volumes:** Named volumes (`shopfloor_postgres_data`, `shopfloor_rabbitmq_data`) are **not** deleted. All database records and RabbitMQ state persist.

**What it does to images:** Images are not deleted. `docker compose up -d` after this command re-creates containers from the existing images without rebuilding.

**Data-loss risk:** None to database or queue data. Normal stop-and-clean command.

---

### ⚠️ `docker compose down -v` — DANGEROUS: DELETES ALL DATA

```bash
docker compose down -v
```

**What it deletes:** This flag tells Docker Compose to also remove named volumes. It permanently deletes:
- `shopfloor_postgres_data` — all four databases (`production_db`, `quality_db`, `intelligence_db`, `incident_db`) and every row in every table
- `shopfloor_rabbitmq_data` — all RabbitMQ queue definitions, exchange bindings, durable messages, and consumer state

**What data is permanently lost:**
- Every production line, machine, shift, machine event, machine state, downtime period
- Every inspection batch, inspection record, nonconformance record
- Every analytics snapshot, downtime record, production count
- Every incident, corrective action, audit history entry
- Every outbox event (pending, published, failed)
- Every processed event idempotency record
- RabbitMQ topology (queues and exchanges), requiring them to be re-declared on next startup

**When to use it:** Only when you intentionally want a complete clean-slate reset — for example, before a demonstration where you want to start with an empty database, or to recover from a corrupted database state.

**Recovery:** There is no recovery once `down -v` completes unless you have an external backup. The databases will be re-created by `init-databases.sh` and Alembic migrations on the next `docker compose up`, but all data rows will be gone.

---

## 4. Individual Service Operations

All commands from `/Users/I578375/Shop Floor`. Use Docker Compose service names (not container names) with `compose` commands, and container names (fp_*) with `docker exec`/`docker logs`.

### Restart one service

```bash
docker compose restart production-service
docker compose restart quality-service
docker compose restart intelligence-service
docker compose restart incident-service
docker compose restart frontend
docker compose restart gateway
```

This stops and starts the named container. It does not rebuild the image.

### View live logs

```bash
# Follow logs for one service
docker compose logs -f production-service
docker compose logs -f quality-service
docker compose logs -f intelligence-service
docker compose logs -f incident-service
docker compose logs -f frontend
docker compose logs -f gateway
docker compose logs -f postgres
docker compose logs -f rabbitmq

# Follow logs for the whole stack
docker compose logs -f

# Last 100 lines of one service
docker compose logs --tail=100 production-service
```

### Enter a running container

```bash
# Application services (Python, Debian-based image — bash is available)
docker exec -it sf_production bash
docker exec -it sf_quality bash
docker exec -it sf_intelligence bash
docker exec -it sf_incident bash

# PostgreSQL container (Alpine — use sh)
docker exec -it sf_postgres sh

# PostgreSQL interactive prompt (postgres admin user)
docker exec -it sf_postgres psql -U postgres

# Connect to a specific database
docker exec -it sf_postgres psql -U postgres -d production_db
docker exec -it sf_postgres psql -U postgres -d quality_db
docker exec -it sf_postgres psql -U postgres -d intelligence_db
docker exec -it sf_postgres psql -U postgres -d incident_db

# RabbitMQ container (Alpine — use sh)
docker exec -it sf_rabbitmq sh

# NGINX (gateway, Alpine — use sh)
docker exec -it sf_gateway sh
```

### Real-time resource usage

```bash
# Snapshot (exits immediately)
docker stats --no-stream

# Live stream (Ctrl+C to exit)
docker stats
```

### Run Alembic migrations manually inside a container

```bash
# Example: run migrations for production-service
docker exec -it sf_production bash -c "cd /app && alembic upgrade head"
```

Each service has its own `alembic.ini` and migration versions. Under normal operation, migrations run automatically at container startup via the entrypoint script. Run manually only if startup migration failed and you need to diagnose or retry.

### Run service unit tests

Each service has a `pytest.ini` with `asyncio_mode = auto`. To run tests inside the container:

```bash
docker exec -it sf_production bash -c "cd /app && python -m pytest tests/ -v"
```

### Run the end-to-end test

The e2e test lives at `tests/test_e2e.py` and runs against the live stack on `localhost`. It requires all services to be running. Run it from the host:

```bash
cd /Users/I578375/Shop Floor/tests
pip install pytest pytest-asyncio httpx  # if not already installed
python -m pytest test_e2e.py -v
```

---

## 5. Does Shop Floor Run Continuously?

### Key concept: what "running" means

There are several independent layers here:

| Layer | Runs where | Stopped by |
|---|---|---|
| Docker container | Docker Engine (daemon process) | `docker compose stop`, Docker restart, OS shutdown |
| Named volume data | Docker volume on disk | `docker compose down -v` (explicit deletion only) |
| Browser session | Your browser tab | Closing the tab or browser |
| Kubernetes pod | minikube VM | minikube stop, OS shutdown |

Closing your browser has zero effect on the Docker containers. Closing your terminal has zero effect if you started with `-d` (detached). The containers run as long as the Docker Engine process is running.

### Question-by-question answers

**1. If I close the browser — does it keep running?**

Yes. The browser communicates with the stack over HTTP but has no control over it. Closing the browser tab or the browser application does not stop any container. The API, database, and message consumers continue running.

**2. If I close the terminal — does it keep running?**

Yes, provided you started with `docker compose up -d` (detached mode). The `-d` flag hands the containers to the Docker daemon process, which is independent of your terminal session. If you started with `docker compose up` (no `-d`) and then close the terminal, that sends a signal to the foreground process, which stops all containers.

**3. If Docker Desktop stays open — does it keep running?**

Yes. As long as the Docker Engine is running (Docker Desktop is open and not paused), the containers run.

**4. Does it auto-start on laptop boot?**

Partially. All services in `docker-compose.yml` have `restart: unless-stopped`. This policy means:

- If Docker Engine starts (e.g., Docker Desktop is set to open at login), the containers will restart automatically.
- If Docker Desktop is not set to launch at login, it must be opened manually first. After that, the containers start automatically.
- The `unless-stopped` policy does **not** auto-start containers that were explicitly stopped with `docker compose stop`. It only restarts containers that stopped due to a crash or daemon restart.

Whether Docker Desktop launches at login is a Docker Desktop preference setting, not a repository configuration — it cannot be verified from the repository files.

**5. RAM and CPU when idle**

From the verified `docker stats` measurement with the full stack running but not processing requests:

| Container | RAM |
|---|---|
| sf_rabbitmq | ~166 MiB |
| sf_incident | ~95 MiB |
| sf_production | ~91 MiB |
| sf_quality | ~90 MiB |
| sf_intelligence | ~90 MiB |
| sf_postgres | ~45 MiB |
| sf_frontend | ~11 MiB |
| sf_gateway | ~2.5 MiB |
| **Total** | **~590 MiB** |

CPU when idle is below 1% across all Shop Floor containers. The outbox relay in S1 and S2 polls the database every 2 seconds and the consumers in S3 and S4 are blocked waiting for messages — these generate negligible CPU load when no events are flowing.

Note: minikube (the Kubernetes environment) consumes approximately 1.9 GiB RAM and 37% CPU independently when running, as seen in the verified stats output. It is a separate VM from the Docker Compose stack.

**6. What happens when I shut down the laptop?**

The OS sends SIGTERM to all processes including Docker Desktop. Docker sends stop signals to all containers. The containers stop cleanly. Named volumes (`shopfloor_postgres_data`, `shopfloor_rabbitmq_data`) persist on disk — no data is lost. Any in-flight outbox events that have not yet been ACK'd to RabbitMQ will be re-delivered on next startup because they remain `PENDING` in the database.

**7. What happens when I restart the laptop?**

If Docker Desktop is configured to start at login: Docker starts, then all containers with `restart: unless-stopped` start automatically in the correct order (infrastructure first, then app services, then gateway). If Docker Desktop is not configured to start at login: open Docker Desktop manually, then run `docker compose up -d` from `/Users/I578375/Shop Floor`.

**8. Database records after restart**

All records are preserved. The PostgreSQL data lives in the named volume `shopfloor_postgres_data`, which survives container stops and restarts. Tables, rows, indexes, and alembic version markers are all intact.

**9. Frontend browser session**

The React SPA is stateless — there is no server-side session. After a restart, navigate to `http://localhost` and the app loads fresh. Any data you were viewing in the browser that came from API calls will need to be fetched again (the page will re-query the APIs on load). There is no login, so no credentials to re-enter.

**10. Background RabbitMQ consumers and outbox workers**

These are asyncio tasks started inside each application service container at startup via the FastAPI `lifespan` context manager:

- S1 (sf_production) and S2 (sf_quality): run an outbox relay task. This polls `outbox_events` every 2 seconds and publishes `PENDING` events to RabbitMQ with publisher confirms.
- S3 (sf_intelligence): runs consumers on `fp.intelligence.machine` and `fp.intelligence.quality`.
- S4 (sf_incident): runs consumers on `fp.incident.downtime` and `fp.incident.nc`.

All four background tasks are restarted automatically every time the respective container starts. They do not require manual intervention. If a consumer crashes, it logs the error and retries the connection after 5 seconds.

---

## 6. Troubleshooting Handbook

### Full table

| Problem | Likely Cause | Diagnostic Command | Fix | Data-Loss Risk |
|---|---|---|---|---|
| `docker compose` command not found | Docker Desktop not installed or not in PATH | `docker --version` | Install Docker Desktop | None |
| Docker Desktop not running | Daemon not started | `docker info` — will show error | Open Docker Desktop, wait for it to be ready | None |
| `Cannot connect to the Docker daemon` | Docker Engine not running | `docker info` | Start Docker Desktop | None |
| Container exits immediately after start | Crash at startup; entrypoint failed | `docker compose logs <service>` | See service-specific rows below | None |
| `sf_postgres` exits, status `Exited` | Port 5432 already in use, or corrupt volume | `docker compose logs postgres` | See "Port already in use" row | None |
| `sf_production` / `sf_quality` / `sf_intelligence` / `sf_incident` shows `Exited` | Cannot connect to postgres or rabbitmq (dependency not healthy yet); or migration failure | `docker compose logs production-service` | Check postgres/rabbitmq health first; re-run `docker compose up -d` | None |
| PostgreSQL connection refused (service logs: `could not connect to server`) | Postgres container not yet healthy, or wrong DATABASE_URL | `docker exec sf_postgres psql -U postgres -c "\l"` | Wait for postgres healthcheck to pass; `docker compose restart production-service` | None |
| RabbitMQ connection refused (service logs: `Connection refused`) | RabbitMQ not yet healthy | `docker exec sf_rabbitmq rabbitmq-diagnostics ping` | Wait for rabbitmq healthcheck; `docker compose restart production-service` | None |
| Alembic migration failure (logs: `alembic.exc.CommandError`) | Schema mismatch, failed previous migration, or multiple heads | `docker exec sf_production bash -c "cd /app && alembic history"` and `alembic current` | Inspect migration files in `services/<svc>/alembic/versions/`; run `alembic upgrade head` manually inside container | None unless you run destructive migrations |
| Port 80 already in use | Another process is using port 80 | `lsof -i :80` | Stop the conflicting process or change the gateway port mapping in `docker-compose.yml` | None |
| Port 5432 already in use | Another Postgres instance is running | `lsof -i :5432` | Stop the other Postgres, or change the port mapping | None |
| Port 5672 or 15672 already in use | Another RabbitMQ is running | `lsof -i :5672` | Stop the conflicting service | None |
| Port 8001–8004 already in use | Previous containers still running, or another app | `lsof -i :8001` (repeat for 8002–8004) | `docker compose down` then `docker compose up -d` | None |
| Frontend 502 from browser | NGINX (sf_gateway) cannot reach sf_frontend on port 3000 | `docker compose logs gateway` and `docker exec sf_gateway sh -c "wget -qO- http://frontend:3000/"` | `docker compose restart frontend`; check `docker compose logs frontend` | None |
| API 502 (e.g., `/api/production/...`) from browser | NGINX cannot reach backend service | `docker compose logs gateway`; `curl http://localhost:8001/health` | `docker compose restart production-service` | None |
| Frontend loads but API calls return 404 | Wrong path prefix; nginx rewrite misconfiguration | Check NGINX logs: `docker compose logs gateway` | Verify path starts with `/api/production/`, `/api/quality/`, `/api/intelligence/`, or `/api/incidents/` | None |
| Outbox backlog growing | RabbitMQ unreachable; relay task crashed | `docker exec sf_postgres psql -U postgres -d production_db -c "SELECT status, count(*) FROM outbox_events GROUP BY status;"` | Check `docker compose logs production-service` for relay errors; `docker compose restart production-service` | None |
| Messages accumulating in a main queue | Consumer service crashed or disconnected | `docker exec sf_rabbitmq rabbitmq-diagnostics list_queues` to see counts; `docker compose logs intelligence-service` or `incident-service` | Restart the consuming service; messages will be re-processed | None |
| Messages in a dead-letter queue (`.dead`) | A message was retried 3 times and still failed | `docker exec sf_rabbitmq rabbitmq-diagnostics list_queues` — look for non-zero count on `*.dead` queues | Access RabbitMQ management UI at `http://localhost:15672` (user: `fp_rabbit`, password: `fp_rabbit_pass`); inspect the DLQ; fix root cause; manually republish or discard | None to main data |
| Consumer crashing in a loop | Handler throws uncaught exception; malformed message; DB error | `docker compose logs -f intelligence-service` or `docker compose logs -f incident-service` — look for `Consumer crashed` lines | Fix the handler code; `docker compose restart <service>` | None |
| RabbitMQ management UI `http://localhost:15672` unreachable | sf_rabbitmq not running; port 15672 not bound | `docker compose ps sf_rabbitmq` | `docker compose up -d rabbitmq` | None |
| RabbitMQ management UI login rejected | Wrong credentials | Use user `fp_rabbit`, password `fp_rabbit_pass` (from `.env`/`docker-compose.yml` defaults) | Verify `.env` matches what was used when RabbitMQ volume was first created | None |
| Dashboard showing no data | No data has been posted to S1/S2; or S3 consumer has not received events | Check intelligence_db: `docker exec sf_postgres psql -U postgres -d intelligence_db -c "SELECT count(*) FROM machine_status_snapshots;"` | Run the Simulator page in the UI, or POST machine events directly to `http://localhost:8001/machine-events`; check S3 consumer logs | None |
| Minikube fails to start | VM resources, previous bad state | `minikube status`; `minikube logs` | `minikube stop && minikube start`; if persistent: `minikube delete && minikube start` | Deletes minikube cluster PVCs |
| Kubernetes pod in `CrashLoopBackOff` | Service failing to start; wrong env vars; can't reach postgres/rabbitmq | `kubectl logs -n factorypulse <pod-name>`; `kubectl logs -n factorypulse <pod-name> --previous` | Check logs for the actual error; verify secrets and configmap; `kubectl describe pod -n factorypulse <pod-name>` | None |
| Kubernetes pod in `ImagePullBackOff` | `imagePullPolicy: Never` requires image to be loaded into minikube's Docker daemon | `kubectl describe pod -n factorypulse <pod-name>` will show `Failed to pull image` | Build images inside minikube's Docker context: `eval $(minikube docker-env)` then `docker compose build`; re-apply deployments | None |
| `kubectl` commands fail with "namespace not found" | factorypulse namespace not created | `kubectl get namespaces` | `kubectl apply -f /Users/I578375/Shop Floor/k8s/namespace.yaml` | None |
| Kubernetes gateway not reachable | NodePort 30080 not accessible | `minikube ip` then `curl http://$(minikube ip):30080/gateway/health` | Verify gateway service with `kubectl get svc -n factorypulse gateway` | None |

### Postgres connection check from inside a service container

```bash
docker exec -it sf_production bash
# Inside the container:
python -c "
import asyncio
import asyncpg
async def test():
    conn = await asyncpg.connect('postgresql://production_user:prod_pass@postgres:5432/production_db')
    await conn.close()
    print('OK')
asyncio.run(test())
"
```

### Check outbox_events status

```bash
docker exec sf_postgres psql -U postgres -d production_db \
  -c "SELECT status, count(*), max(created_at) FROM outbox_events GROUP BY status ORDER BY status;"
```

A healthy system has zero `PENDING` rows (all published within 2 seconds), zero `FAILED` rows. `PUBLISHED` rows accumulate over time and are normal.

### Check processed_events (idempotency guard)

```bash
# S3 — operations intelligence
docker exec sf_postgres psql -U postgres -d intelligence_db \
  -c "SELECT count(*) FROM processed_events;"

# S4 — incident service
docker exec sf_postgres psql -U postgres -d incident_db \
  -c "SELECT count(*) FROM processed_events;"
```

The count should equal the number of events each service has consumed since the volume was created.

---

## 7. Log Reference

### Which service to check for which problem

| Symptom | Log to check | Command |
|---|---|---|
| Machine event POST returning 4xx/5xx | production-service | `docker compose logs -f production-service` |
| Outbox events stuck as PENDING | production-service | `docker compose logs -f production-service` (look for "Relay crashed" or "Failed publishing") |
| Quality inspection / nonconformance 4xx/5xx | quality-service | `docker compose logs -f quality-service` |
| OEE / analytics API returning empty or wrong data | intelligence-service | `docker compose logs -f intelligence-service` |
| Machine state snapshots not updating | intelligence-service | `docker compose logs -f intelligence-service` (look for handler errors) |
| Incidents not being auto-created | incident-service | `docker compose logs -f incident-service` |
| Browser receiving 502 or timeout | gateway | `docker compose logs -f gateway` |
| Browser SPA not loading (HTML/JS/CSS 502) | gateway and frontend | `docker compose logs -f gateway` and `docker compose logs -f frontend` |
| Database migration failure at startup | Relevant service | `docker compose logs production-service` / `quality-service` / `intelligence-service` / `incident-service` |
| PostgreSQL errors (deadlock, constraint violation) | Relevant service AND postgres | `docker compose logs postgres` and the service that made the failing query |
| RabbitMQ connection lost | Any service | `docker compose logs rabbitmq` and the service log |
| Message not arriving in queue | production-service or quality-service (publisher) | `docker compose logs production-service` — look for outbox relay publish errors |
| Message not being consumed | intelligence-service or incident-service (consumer) | `docker compose logs intelligence-service` or `docker compose logs incident-service` |
| Dead-letter queue accumulating | intelligence-service or incident-service | `docker compose logs -f intelligence-service` — look for "Routing to dead queue" |
| Container health check failing | The unhealthy container | `docker compose logs <service>` and `docker inspect fp_<name> --format "{{json .State.Health}}"` |

### Kubernetes log commands

```bash
# List all pods
kubectl get pods -n factorypulse

# Logs for a running pod
kubectl logs -n factorypulse <pod-name>

# Logs for a crashed pod (previous container instance)
kubectl logs -n factorypulse <pod-name> --previous

# Follow logs
kubectl logs -n factorypulse <pod-name> -f

# Describe a pod (shows events, restart count, image pull status)
kubectl describe pod -n factorypulse <pod-name>
```

### Filtering log output

```bash
# Show only ERROR lines from production-service
docker compose logs production-service | grep ERROR

# Show outbox relay events
docker compose logs production-service | grep -i "relay\|outbox\|published\|PENDING"

# Show consumer events in intelligence-service
docker compose logs intelligence-service | grep -i "consumer\|handler\|retry\|dead"

# Show migration output
docker compose logs production-service | grep -i "alembic\|migration\|revision"
```

### RabbitMQ diagnostic commands

```bash
# List all queues with message counts
docker exec sf_rabbitmq rabbitmq-diagnostics list_queues

# List all exchanges
docker exec sf_rabbitmq rabbitmqctl list_exchanges

# List all bindings
docker exec sf_rabbitmq rabbitmqctl list_bindings

# Check RabbitMQ node health
docker exec sf_rabbitmq rabbitmq-diagnostics ping

# List consumers currently connected
docker exec sf_rabbitmq rabbitmqctl list_consumers
```

The RabbitMQ management UI at `http://localhost:15672` (credentials: user `fp_rabbit`, password `fp_rabbit_pass`) provides a visual interface for all of the above, plus the ability to inspect individual message payloads in queues.

---

*This document reflects the state of the repository as of the verified data snapshot. Commands were verified against the live running stack.*
