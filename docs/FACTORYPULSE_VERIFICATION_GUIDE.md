# FactoryPulse — Verification Guide

This guide covers every step needed to start, operate, and test the FactoryPulse stack.
Every command is copy-pasteable. Run all commands from the repo root unless stated otherwise.

---

## Section 1: Docker Compose — Start and Stop

**1.1 Copy environment file and start the stack**

```bash
cp .env.example .env
docker compose up --build -d
```

The build step compiles all four service images and the frontend. First build takes 3–5 minutes.
Subsequent starts (without `--build`) take 20–30 seconds.

**1.2 Check that all eight containers are running**

```bash
docker compose ps
```

Expected output: eight rows, all with `STATUS` = `running` and health = `healthy` for the six
services that have healthchecks (postgres, rabbitmq, production-service, quality-service,
intelligence-service, incident-service). The `gateway` and `frontend` containers show `running`
only (no healthcheck configured).

**1.3 Stop the stack (preserves data volumes)**

```bash
docker compose down
```

**1.4 Stop and wipe all data (full reset)**

```bash
docker compose down -v
```

The `-v` flag removes the named volumes `postgres_data` and `rabbitmq_data`. The next `up` will
re-run the database init script and start with empty databases.

---

## Section 2: Access the Application

**2.1 Frontend (React SPA)**

```
http://localhost
```

This is the NGINX gateway on port 80. It serves the React app and proxies API calls.

**2.2 Direct service URLs**

| Service | URL | Notes |
|---|---|---|
| Production & Machine (S1) | http://localhost:8001 | FastAPI, OpenAPI at /docs |
| Quality Inspection (S2) | http://localhost:8002 | FastAPI, OpenAPI at /docs |
| Operations Intelligence (S3) | http://localhost:8003 | FastAPI, OpenAPI at /docs |
| Incident & Corrective Action (S4) | http://localhost:8004 | FastAPI, OpenAPI at /docs |
| NGINX Gateway | http://localhost:80 | Proxies /api/* + serves frontend |

**2.3 Interactive API docs**

```
http://localhost:8001/docs   # S1 — production-machine-service
http://localhost:8002/docs   # S2 — quality-inspection-service
http://localhost:8003/docs   # S3 — operations-intelligence-service
http://localhost:8004/docs   # S4 — incident-corrective-action-service
```

**2.4 RabbitMQ management UI**

```
http://localhost:15672
Username: fp_rabbit
Password: fp_rabbit_pass
```

Credentials come from `RABBITMQ_USER` and `RABBITMQ_PASSWORD` in `.env` (defaults shown above).

**2.5 Gateway health endpoint**

```bash
curl -s http://localhost/gateway/health
```

Expected: `{"status":"alive","component":"nginx-gateway"}`

---

## Section 3: Check All Eight Containers

**3.1 List all containers with status**

```bash
docker compose ps
```

**3.2 Stream logs for a specific service**

```bash
docker compose logs -f production-service
docker compose logs -f quality-service
docker compose logs -f intelligence-service
docker compose logs -f incident-service
docker compose logs -f postgres
docker compose logs -f rabbitmq
docker compose logs -f frontend
docker compose logs -f gateway
```

Press `Ctrl+C` to stop following.

**3.3 Check a container's health state directly**

```bash
docker inspect --format='{{.State.Health.Status}}' fp_production
docker inspect --format='{{.State.Health.Status}}' fp_quality
docker inspect --format='{{.State.Health.Status}}' fp_intelligence
docker inspect --format='{{.State.Health.Status}}' fp_incident
docker inspect --format='{{.State.Health.Status}}' fp_postgres
docker inspect --format='{{.State.Health.Status}}' fp_rabbitmq
```

Expected output for each: `healthy`

**3.4 Expected healthy state per service**

| Container | Expected health | Healthcheck |
|---|---|---|
| fp_postgres | healthy | `pg_isready -U postgres` |
| fp_rabbitmq | healthy | `rabbitmq-diagnostics ping` |
| fp_production | healthy | `curl -sf http://localhost:8001/health` |
| fp_quality | healthy | `curl -sf http://localhost:8002/health` |
| fp_intelligence | healthy | `curl -sf http://localhost:8003/health` |
| fp_incident | healthy | `curl -sf http://localhost:8004/health` |
| fp_frontend | running (no healthcheck) | — |
| fp_gateway | running (no healthcheck) | — |

**3.5 Show last 50 log lines for a service**

```bash
docker compose logs --tail=50 production-service
```

---

## Section 4: Health and Readiness Endpoints

**4.1 Liveness probes — direct**

```bash
curl -s http://localhost:8001/health
curl -s http://localhost:8002/health
curl -s http://localhost:8003/health
curl -s http://localhost:8004/health
```

Expected response from each: `{"status":"alive"}`

**4.2 Readiness probes — direct**

```bash
curl -s http://localhost:8001/ready
curl -s http://localhost:8002/ready
curl -s http://localhost:8003/ready
curl -s http://localhost:8004/ready
```

Expected response from each: `{"status":"ready","database":"connected"}`

If the database is not reachable the response is HTTP 503 with:
`{"status":"not_ready","reason":"database_unreachable"}`

**4.3 Health probes — via gateway (proxied)**

```bash
curl -s http://localhost/api/production/health
curl -s http://localhost/api/quality/health
curl -s http://localhost/api/intelligence/health
curl -s http://localhost/api/incidents/health
```

Expected: `{"status":"alive"}` from each. This confirms the gateway routing is working.

**4.4 Readiness probes — via gateway**

```bash
curl -s http://localhost/api/production/ready
curl -s http://localhost/api/quality/ready
curl -s http://localhost/api/intelligence/ready
curl -s http://localhost/api/incidents/ready
```

---

## Section 5: Inspect PostgreSQL Databases

**5.1 Connect to each database**

```bash
# production_db — owned by production_user
docker exec -it fp_postgres psql -U production_user -d production_db

# quality_db — owned by quality_user
docker exec -it fp_postgres psql -U quality_user -d quality_db

# intelligence_db — owned by intelligence_user
docker exec -it fp_postgres psql -U intelligence_user -d intelligence_db

# incident_db — owned by incident_user
docker exec -it fp_postgres psql -U incident_user -d incident_db
```

Each role can only connect to its own database (PUBLIC connect is revoked on all four).

**5.2 List tables in each database**

Inside a psql session: `\dt`

Or non-interactively:

```bash
docker exec fp_postgres psql -U production_user -d production_db -c '\dt'
docker exec fp_postgres psql -U quality_user -d quality_db -c '\dt'
docker exec fp_postgres psql -U intelligence_user -d intelligence_db -c '\dt'
docker exec fp_postgres psql -U incident_user -d incident_db -c '\dt'
```

**5.3 Useful queries for production_db (S1)**

```bash
# List all production lines
docker exec fp_postgres psql -U production_user -d production_db \
  -c "SELECT id, name, plant_id, status FROM production_lines ORDER BY created_at DESC LIMIT 20;"

# List all machines
docker exec fp_postgres psql -U production_user -d production_db \
  -c "SELECT id, name, machine_type, status, line_id FROM machines ORDER BY created_at DESC LIMIT 20;"

# View current machine states
docker exec fp_postgres psql -U production_user -d production_db \
  -c "SELECT machine_id, current_state, state_entered_at, updated_at FROM machine_states ORDER BY updated_at DESC LIMIT 20;"

# View outbox events (should mostly be PUBLISHED after the relay runs)
docker exec fp_postgres psql -U production_user -d production_db \
  -c "SELECT event_type, routing_key, status, attempts, created_at FROM outbox_events ORDER BY created_at DESC LIMIT 20;"

# Count outbox events by status
docker exec fp_postgres psql -U production_user -d production_db \
  -c "SELECT status, count(*) FROM outbox_events GROUP BY status;"

# View open downtime periods
docker exec fp_postgres psql -U production_user -d production_db \
  -c "SELECT id, machine_id, downtime_reason_code, started_at FROM downtime_periods WHERE ended_at IS NULL;"
```

**5.4 Useful queries for quality_db (S2)**

```bash
# List inspection batches
docker exec fp_postgres psql -U quality_user -d quality_db \
  -c "SELECT id, work_order_id, status, total_inspected, total_nonconforming FROM inspection_batches ORDER BY created_at DESC LIMIT 10;"

# List nonconformance records
docker exec fp_postgres psql -U quality_user -d quality_db \
  -c "SELECT id, defect_code, severity, status, quantity_affected FROM nonconformance_records ORDER BY created_at DESC LIMIT 20;"

# Count outbox events by status
docker exec fp_postgres psql -U quality_user -d quality_db \
  -c "SELECT status, count(*) FROM outbox_events GROUP BY status;"
```

**5.5 Useful queries for intelligence_db (S3)**

```bash
# View machine status snapshots
docker exec fp_postgres psql -U intelligence_user -d intelligence_db \
  -c "SELECT machine_id, current_state, state_entered_at, updated_at FROM machine_status_snapshots ORDER BY updated_at DESC LIMIT 20;"

# View downtime records
docker exec fp_postgres psql -U intelligence_user -d intelligence_db \
  -c "SELECT id, machine_id, downtime_reason_code, started_at, ended_at FROM machine_downtime_records ORDER BY created_at DESC LIMIT 20;"

# View production counts (from quality inspection events)
docker exec fp_postgres psql -U intelligence_user -d intelligence_db \
  -c "SELECT machine_id, total_inspected, total_conforming, inspection_time FROM production_counts ORDER BY created_at DESC LIMIT 20;"
```

**5.6 Useful queries for incident_db (S4)**

```bash
# List incidents
docker exec fp_postgres psql -U incident_user -d incident_db \
  -c "SELECT id, incident_type, title, severity, status, machine_id FROM incidents ORDER BY created_at DESC LIMIT 20;"

# Count incidents by status
docker exec fp_postgres psql -U incident_user -d incident_db \
  -c "SELECT status, count(*) FROM incidents GROUP BY status;"

# View audit history for the most recent incident
docker exec fp_postgres psql -U incident_user -d incident_db \
  -c "SELECT action, old_value, new_value, actor, timestamp FROM incident_audit_history ORDER BY timestamp DESC LIMIT 20;"
```

---

## Section 6: Inspect RabbitMQ

**6.1 Access management UI**

```
http://localhost:15672
Username: fp_rabbit
Password: fp_rabbit_pass
```

**6.2 Check exchanges via management API**

```bash
curl -s -u fp_rabbit:fp_rabbit_pass \
  http://localhost:15672/api/exchanges/%2F \
  | python3 -I -c "import json,sys; [print(e['name'], e['type']) for e in json.load(sys.stdin) if e['name']]"
```

Expected exchanges (among others):
- `fp.machine.events` — topic, durable
- `fp.quality.events` — topic, durable
- `fp.dead.letter` — direct, durable

**6.3 List queues and their depths**

```bash
curl -s -u fp_rabbit:fp_rabbit_pass \
  "http://localhost:15672/api/queues/%2F" \
  | python3 -I -c "
import json, sys
queues = json.load(sys.stdin)
for q in sorted(queues, key=lambda x: x['name']):
    print(f\"{q['name']:50s}  ready={q.get('messages_ready',0):5d}  unacked={q.get('messages_unacknowledged',0):5d}\")
"
```

Expected queues:
- `fp.intelligence.machine` — receives `machine.#` events from S1
- `fp.intelligence.quality` — receives `quality.#` events from S2
- `fp.incident.downtime` — receives `machine.downtime.#` events
- `fp.incident.nc` — receives `quality.nonconformance.#` events
- Each queue has three retry queues (`.retry.5s`, `.retry.30s`, `.retry.120s`) and a DLQ (`.dead`)

**6.4 Check DLQ contents**

```bash
# Check if the main DLQs have any messages (should be 0 normally)
curl -s -u fp_rabbit:fp_rabbit_pass \
  "http://localhost:15672/api/queues/%2F" \
  | python3 -I -c "
import json, sys
queues = json.load(sys.stdin)
dlqs = [q for q in queues if q['name'].endswith('.dead')]
for q in dlqs:
    msgs = q.get('messages', 0)
    print(f\"{q['name']}: {msgs} messages\")
"
```

Any count above 0 means a consumer is persistently failing to process those events.

**6.5 Verify outbox relay is publishing**

After sending a machine event to S1, the outbox relay should publish it within 2 seconds.
Check in two ways:

```bash
# Check outbox_events table — status should be PUBLISHED, not stuck on PENDING
docker exec fp_postgres psql -U production_user -d production_db \
  -c "SELECT status, count(*), max(published_at) FROM outbox_events GROUP BY status;"
```

In the RabbitMQ UI: Connections tab should show a connection from `fp_production` (the relay).

---

## Section 7: Test the Machine Simulator

The Simulator page (`http://localhost/simulator`) provides a UI to inject machine state events
and quality events without writing any code.

**7.1 Navigate to the Simulator**

```
http://localhost/simulator
```

**7.2 Create a production line first**

Navigate to `http://localhost/production` and click "New Line".

Required fields:
- Name: any string, e.g. `Line-Alpha`
- Plant ID: any UUID, e.g. `00000000-0000-0000-0000-000000000001`
- Description: optional

Or via curl:

```bash
curl -s -X POST http://localhost:8001/production-lines \
  -H "Content-Type: application/json" \
  -d '{
    "plant_id": "00000000-0000-0000-0000-000000000001",
    "name": "Line-Alpha",
    "ideal_cycle_time_seconds": 30
  }' | python3 -I -m json.tool
```

Note the `id` field in the response — this is the `line_id`.

**7.3 Create a machine**

Navigate to `http://localhost/production/lines/<line_id>` and click "Add Machine".

Required fields:
- Name: e.g. `CNC-01`
- Machine Type: e.g. `CNC`
- Plant ID: same UUID used above

Or via curl (replace `<line_id>` and `<plant_id>`):

```bash
curl -s -X POST http://localhost:8001/machines \
  -H "Content-Type: application/json" \
  -d '{
    "line_id": "<line_id>",
    "plant_id": "00000000-0000-0000-0000-000000000001",
    "name": "CNC-01",
    "machine_type": "CNC",
    "ideal_cycle_time_seconds": 25
  }' | python3 -I -m json.tool
```

Note the `id` field — this is the `machine_id`.

**7.4 Send machine state events via Simulator**

In the Simulator page:
1. Select the production line from the dropdown
2. Select the machine
3. Choose state: `RUNNING`
4. Click "Send State Change"

Then change state to `FAULT` and optionally add a downtime reason code (e.g. `MECH-001`).

Then change state to `IDLE` to close the downtime period.

**7.5 Verify S3 updated the machine snapshot**

```bash
# Replace <machine_id> with the actual UUID
curl -s http://localhost:8003/analytics/machines/<machine_id>/status | python3 -I -m json.tool
```

Expected: `current_state` matches the last state you sent.

**7.6 Verify FAULT created an incident in S4**

```bash
# Replace <machine_id> with the actual UUID
curl -s "http://localhost:8004/incidents?machine_id=<machine_id>&incident_type=MACHINE_DOWNTIME" \
  | python3 -I -m json.tool
```

Expected: `total` >= 1, with an incident of `status=OPEN` and `incident_type=MACHINE_DOWNTIME`.

---

## Section 8: Test Inspection and NC Workflow

**8.1 Create an inspection batch**

```bash
curl -s -X POST http://localhost:8002/inspection-batches \
  -H "Content-Type: application/json" \
  -d '{
    "work_order_id": "00000000-0000-0000-0000-000000000010",
    "machine_id": "<machine_id>",
    "line_id": "<line_id>",
    "plant_id": "00000000-0000-0000-0000-000000000001"
  }' | python3 -I -m json.tool
```

Note the `id` field — this is the `batch_id`.
The batch starts in `status=OPEN` with all quantity counters at 0.

**8.2 Submit an inspection result**

```bash
curl -s -X POST http://localhost:8002/inspection-batches/<batch_id>/results \
  -H "Content-Type: application/json" \
  -d '{
    "inspected_quantity": 100,
    "conforming_quantity": 90,
    "nonconforming_quantity": 10,
    "inspection_time": "2026-11-22T08:00:00Z"
  }' | python3 -I -m json.tool
```

Constraint: `inspected_quantity` must equal `conforming_quantity + nonconforming_quantity`.
Note the `id` field — this is the `inspection_record_id`.

**8.3 Raise a nonconformance**

```bash
curl -s -X POST http://localhost:8002/nonconformances/inspection-records/<inspection_record_id> \
  -H "Content-Type: application/json" \
  -d '{
    "defect_code": "DIM-001",
    "defect_category": "DIMENSIONAL",
    "severity": "MAJOR",
    "quantity_affected": 5,
    "detected_at": "2026-11-22T08:05:00Z"
  }' | python3 -I -m json.tool
```

Valid severity values: `CRITICAL`, `MAJOR`, `MINOR`, `OBSERVATION`

**8.4 Verify the NC appears in the nonconformances list**

```bash
curl -s http://localhost:8002/nonconformances | python3 -I -m json.tool
```

The new NC should appear with `status=OPEN`.

**8.5 Verify the incident was auto-created by S4**

S2 publishes a `quality.nonconformance.raised` event, which S4 consumes from the
`fp.incident.nc` queue to create a `QUALITY_NC` incident. Allow up to 20 seconds for propagation.

```bash
curl -s "http://localhost:8004/incidents?incident_type=QUALITY_NC" | python3 -I -m json.tool
```

Expected: an incident with `incident_type=QUALITY_NC` and `severity=MAJOR`.

---

## Section 9: Test Incident Lifecycle

**9.1 Find an open incident**

```bash
curl -s "http://localhost:8004/incidents?status=OPEN" | python3 -I -m json.tool
```

Note the `id` field of an incident — this is the `incident_id`. Use it for all steps below.

**9.2 Assign the incident**

```bash
curl -s -X POST http://localhost:8004/incidents/<incident_id>/assign \
  -H "Content-Type: application/json" \
  -d '{"assigned_to": "ops-lead", "actor": "supervisor"}' | python3 -I -m json.tool
```

**9.3 Transition to INVESTIGATING**

Valid transition chain: `OPEN -> INVESTIGATING -> RESOLVED -> CLOSED`

```bash
curl -s -X POST http://localhost:8004/incidents/<incident_id>/transition \
  -H "Content-Type: application/json" \
  -d '{"target_status": "INVESTIGATING", "actor": "ops-lead"}' | python3 -I -m json.tool
```

**9.4 Create a corrective action**

```bash
curl -s -X POST http://localhost:8004/incidents/<incident_id>/corrective-actions \
  -H "Content-Type: application/json" \
  -d '{
    "action_type": "REPAIR",
    "description": "Replace faulty electrical component",
    "assigned_to": "maint-tech"
  }' | python3 -I -m json.tool
```

Note the `id` field — this is the `ca_id`.

**9.5 Complete the corrective action**

```bash
curl -s -X POST http://localhost:8004/incidents/<incident_id>/corrective-actions/<ca_id>/complete \
  -H "Content-Type: application/json" \
  -d '{"actor": "maint-tech"}' | python3 -I -m json.tool
```

Expected: `status=COMPLETED` and `completed_at` is set.

**9.6 Transition to RESOLVED**

```bash
curl -s -X POST http://localhost:8004/incidents/<incident_id>/transition \
  -H "Content-Type: application/json" \
  -d '{"target_status": "RESOLVED", "actor": "ops-lead"}' | python3 -I -m json.tool
```

Expected: `resolved_at` is set.

**9.7 Transition to CLOSED**

```bash
curl -s -X POST http://localhost:8004/incidents/<incident_id>/transition \
  -H "Content-Type: application/json" \
  -d '{"target_status": "CLOSED", "actor": "ops-lead"}' | python3 -I -m json.tool
```

Expected: `status=CLOSED` and `closed_at` is set.

**9.8 View audit history**

```bash
curl -s http://localhost:8004/incidents/<incident_id>/audit-history | python3 -I -m json.tool
```

Expected: a list of audit entries in chronological order. The `action` field values include
`STATUS_TRANSITION`, `ASSIGNMENT`, `CORRECTIVE_ACTION_ADDED`, `CORRECTIVE_ACTION_COMPLETED`.

---

## Section 10: Logs

**10.1 Stream logs in Docker Compose**

```bash
docker compose logs -f production-service
docker compose logs -f quality-service
docker compose logs -f intelligence-service
docker compose logs -f incident-service
```

**10.2 Filter for errors only**

```bash
docker compose logs production-service 2>&1 | grep -i "error\|exception\|traceback"
docker compose logs quality-service 2>&1 | grep -i "error\|exception\|traceback"
docker compose logs intelligence-service 2>&1 | grep -i "error\|exception\|traceback"
docker compose logs incident-service 2>&1 | grep -i "error\|exception\|traceback"
```

**10.3 View outbox relay activity**

```bash
docker compose logs production-service 2>&1 | grep -i "relay\|publish\|outbox"
docker compose logs quality-service 2>&1 | grep -i "relay\|publish\|outbox"
```

**10.4 View consumer activity (S3 and S4)**

```bash
docker compose logs intelligence-service 2>&1 | grep -i "consumer\|handler\|processed"
docker compose logs incident-service 2>&1 | grep -i "consumer\|handler\|processed"
```

**10.5 Kubernetes logs (if deployed to K8s)**

```bash
kubectl logs -f deployment/production-service -n factorypulse
kubectl logs -f deployment/quality-service -n factorypulse
kubectl logs -f deployment/intelligence-service -n factorypulse
kubectl logs -f deployment/incident-service -n factorypulse
```

Filter for errors in K8s:

```bash
kubectl logs deployment/production-service -n factorypulse | grep -i "error\|exception"
```

---

## Section 11: Run All Automated Tests

All backend tests use `pytest` with `asyncio_mode = auto`. Run each service from its own
directory because `pytest.ini` sets `testpaths = tests`.

**11.1 Production Machine Service (S1) — 27 tests**

```bash
cd services/production-machine-service
pip install -r requirements.txt
pytest -v
```

Expected: 27 passed (1 health + 10 schema + 16 API tests)

**11.2 Quality Inspection Service (S2) — 25 tests**

```bash
cd services/quality-inspection-service
pip install -r requirements.txt
pytest -v
```

Expected: 25 passed (1 health + 15 schema + 9 API tests)

**11.3 Operations Intelligence Service (S3) — 10 tests**

```bash
cd services/operations-intelligence-service
pip install -r requirements.txt
pytest -v
```

Expected: 10 passed (1 health + 9 analytics tests)

**11.4 Incident Corrective Action Service (S4) — 10 tests**

```bash
cd services/incident-corrective-action-service
pip install -r requirements.txt
pytest -v
```

Expected: 10 passed (1 health + 9 incident tests)

**11.5 Frontend — 14 tests**

```bash
cd frontend
npm ci
npm test
```

Expected: 14 passed (5 StatusBadge + 3 KPICard + 2 ErrorMessage + 2 EmptyState + 2 LoadingSpinner)

**11.6 End-to-end tests — 7 tests**

Requires the full Docker Compose stack to be running (all services healthy).

```bash
# From repo root
pip install httpx pytest pytest-asyncio
pytest tests/test_e2e.py -v
```

Expected: 7 passed. Each test creates its own data and polls with a 20-second timeout for
async event propagation across the message bus.

**11.7 Total expected pass counts**

| Suite | Tests |
|---|---|
| S1 production-machine-service | 27 |
| S2 quality-inspection-service | 25 |
| S3 operations-intelligence-service | 10 |
| S4 incident-corrective-action-service | 10 |
| Frontend (Vitest) | 14 |
| E2E (requires running stack) | 7 |
| **Total** | **93** |

---

## Section 12: Kubernetes Deployment

Only production-service has a complete K8s manifest set at this time. The steps below cover
deploying the available manifests with Minikube.

**12.1 Start Minikube**

```bash
minikube start --driver=docker --memory=4096 --cpus=2
```

**12.2 Point your shell's Docker client to Minikube's daemon**

This lets you build images directly into Minikube's registry without a push/pull step.

```bash
eval $(minikube docker-env)
```

**12.3 Build service images inside Minikube**

```bash
docker build -t shopfloor-production-service:latest \
  -f services/production-machine-service/Dockerfile .
```

The production-service K8s deployment uses `imagePullPolicy: Never`, which requires the image
to exist in Minikube's local registry.

**12.4 Apply namespace, secrets, and config**

```bash
kubectl apply -f k8s/namespace.yaml
kubectl apply -f k8s/secret.yaml
kubectl apply -f k8s/configmap.yaml
```

**12.5 Deploy infrastructure**

```bash
kubectl apply -f k8s/postgresql/pvc.yaml
kubectl apply -f k8s/postgresql/deployment.yaml
kubectl apply -f k8s/postgresql/service.yaml

kubectl apply -f k8s/rabbitmq/pvc.yaml
kubectl apply -f k8s/rabbitmq/deployment.yaml
kubectl apply -f k8s/rabbitmq/service.yaml
```

**12.6 Deploy gateway**

```bash
kubectl apply -f k8s/gateway/configmap.yaml
kubectl apply -f k8s/gateway/deployment.yaml
kubectl apply -f k8s/gateway/service.yaml
```

**12.7 Deploy production-service**

```bash
kubectl apply -f k8s/production-service/deployment.yaml
kubectl apply -f k8s/production-service/service.yaml
```

**12.8 Wait for all pods to be ready**

```bash
kubectl get pods -n factorypulse -w
```

Press `Ctrl+C` once all pods show `Running` and `1/1` ready.

Or wait with a timeout:

```bash
kubectl wait --for=condition=ready pod --all -n factorypulse --timeout=120s
```

**12.9 Access services via port-forward**

```bash
# Production service
kubectl port-forward service/production-service 8001:8001 -n factorypulse &

# Gateway (NodePort 30080 is also available directly on the Minikube IP)
kubectl port-forward service/gateway 8080:80 -n factorypulse &
```

Or get the Minikube IP and access via NodePort:

```bash
minikube ip
# Then access http://<minikube-ip>:30080 for the gateway
# And http://<minikube-ip>:30672 for the RabbitMQ management UI
```

**12.10 Check pod and service status**

```bash
kubectl get pods -n factorypulse
kubectl get services -n factorypulse
kubectl get deployments -n factorypulse
```

**12.11 Check K8s health probes**

```bash
kubectl describe pod -l app=production-service -n factorypulse
```

Look for `Liveness` and `Readiness` probe results in the Events section.

**12.12 K8s logs**

```bash
# Stream logs
kubectl logs -f deployment/production-service -n factorypulse

# Previous container logs (after a crash restart)
kubectl logs deployment/production-service -n factorypulse --previous

# Filter for errors
kubectl logs deployment/production-service -n factorypulse | grep -i error
```

**12.13 Tear down**

```bash
kubectl delete namespace factorypulse
minikube stop
```
