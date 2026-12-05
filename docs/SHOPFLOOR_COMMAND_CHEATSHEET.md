# Shop Floor Command Cheatsheet

> All `docker compose` commands run from `/Users/I578375/Shop Floor` unless noted.
> `docker-compose.override.yml` is picked up automatically — services run with `--reload` and source-mounted volumes in dev mode.

---

## Docker Compose — Essential

```bash
# START_ALL — start all services (dev mode with hot-reload via override)
docker compose up -d

# START_ALL — production mode (no hot-reload, no volume mounts)
docker compose -f docker-compose.yml up -d

# STOP_SAFE — stop containers, keep volumes
docker compose down

# ⚠️ WIPE_DATA — stop and delete all named volumes (shopfloor_postgres_data, shopfloor_rabbitmq_data)
docker compose down -v

# STATUS
docker compose ps

# LOGS — all services (follow)
docker compose logs -f

# LOGS — single service
docker compose logs -f production-service
docker compose logs -f quality-service
docker compose logs -f intelligence-service
docker compose logs -f incident-service
docker compose logs -f postgres
docker compose logs -f rabbitmq
docker compose logs -f frontend
docker compose logs -f gateway

# REBUILD — all images, no cache
docker compose build --no-cache

# REBUILD — single service
docker compose build --no-cache production-service
docker compose build --no-cache quality-service
docker compose build --no-cache intelligence-service
docker compose build --no-cache incident-service

# RESTART_ONE — cycle a single service without rebuilding
docker compose restart production-service
```

---

## Docker Compose — Diagnostics

```bash
# Resource usage snapshot
docker stats --no-stream

# Exec into containers
docker exec -it sf_postgres    bash
docker exec -it sf_rabbitmq    bash
docker exec -it sf_production  bash
docker exec -it sf_quality     bash
docker exec -it sf_intelligence bash
docker exec -it sf_incident    bash

# Check healthcheck state for each container
docker inspect --format='{{.Name}}  {{.State.Health.Status}}' \
  sf_production sf_quality sf_intelligence sf_incident sf_postgres sf_rabbitmq

# Follow logs for a service (Ctrl-C to stop)
docker compose logs -f intelligence-service

# Inspect network layout
docker network inspect shopfloor_default
```

---

## Database — PostgreSQL

All commands use the postgres admin user; substitute `-U production_user` etc. if you need role-scoped access.

```bash
# Connect interactively
docker exec -it sf_postgres psql -U postgres -d production_db
docker exec -it sf_postgres psql -U postgres -d quality_db
docker exec -it sf_postgres psql -U postgres -d intelligence_db
docker exec -it sf_postgres psql -U postgres -d incident_db

# List tables
docker exec sf_postgres psql -U postgres -d production_db    -c "\dt"
docker exec sf_postgres psql -U postgres -d quality_db       -c "\dt"
docker exec sf_postgres psql -U postgres -d intelligence_db  -c "\dt"
docker exec sf_postgres psql -U postgres -d incident_db      -c "\dt"

# Count key records — production_db
docker exec sf_postgres psql -U postgres -d production_db -c "
  SELECT 'production_lines'    AS table, count(*) FROM production_lines    UNION ALL
  SELECT 'machines',                      count(*) FROM machines            UNION ALL
  SELECT 'machine_events',                count(*) FROM machine_events      UNION ALL
  SELECT 'downtime_periods',              count(*) FROM downtime_periods    UNION ALL
  SELECT 'machine_states',                count(*) FROM machine_states;"

# Count key records — quality_db
docker exec sf_postgres psql -U postgres -d quality_db -c "
  SELECT 'inspection_batches'   AS table, count(*) FROM inspection_batches    UNION ALL
  SELECT 'inspection_records',             count(*) FROM inspection_records    UNION ALL
  SELECT 'nonconformance_records',         count(*) FROM nonconformance_records;"

# Count key records — intelligence_db
docker exec sf_postgres psql -U postgres -d intelligence_db -c "
  SELECT 'machine_status_snapshots'  AS table, count(*) FROM machine_status_snapshots  UNION ALL
  SELECT 'machine_downtime_records',            count(*) FROM machine_downtime_records  UNION ALL
  SELECT 'production_counts',                   count(*) FROM production_counts         UNION ALL
  SELECT 'processed_events',                    count(*) FROM processed_events;"

# Count key records — incident_db
docker exec sf_postgres psql -U postgres -d incident_db -c "
  SELECT 'incidents'           AS table, count(*) FROM incidents            UNION ALL
  SELECT 'corrective_actions',            count(*) FROM corrective_actions  UNION ALL
  SELECT 'incident_audit_history',        count(*) FROM incident_audit_history UNION ALL
  SELECT 'processed_events',              count(*) FROM processed_events;"

# Check outbox backlog — production_db (S1)
docker exec sf_postgres psql -U postgres -d production_db -c \
  "SELECT status, count(*) FROM outbox_events GROUP BY status ORDER BY status;"

# Check outbox backlog — quality_db (S2)
docker exec sf_postgres psql -U postgres -d quality_db -c \
  "SELECT status, count(*) FROM outbox_events GROUP BY status ORDER BY status;"

# Check database sizes
docker exec sf_postgres psql -U postgres -c "
  SELECT datname, pg_size_pretty(pg_database_size(datname)) AS size
  FROM   pg_database
  WHERE  datname IN ('production_db','quality_db','intelligence_db','incident_db')
  ORDER  BY datname;"

# Check alembic migration version per service
docker exec sf_postgres psql -U postgres -d production_db    -c "SELECT * FROM alembic_version;"
docker exec sf_postgres psql -U postgres -d quality_db       -c "SELECT * FROM alembic_version;"
docker exec sf_postgres psql -U postgres -d intelligence_db  -c "SELECT * FROM alembic_version;"
docker exec sf_postgres psql -U postgres -d incident_db      -c "SELECT * FROM alembic_version;"
```

---

## RabbitMQ — Inspection

Management UI: **http://localhost:15672** — credentials `fp_rabbit` / `fp_rabbit_pass`

```bash
# Queue depths with consumer count (CLI)
docker exec sf_rabbitmq rabbitmqctl list_queues name messages consumers

# Exchange list (CLI)
docker exec sf_rabbitmq rabbitmqctl list_exchanges name type

# DLQ check — dead-letter queues only
docker exec sf_rabbitmq rabbitmqctl list_queues name messages | grep '\.dead'

# Full queue list sorted by name (management API)
curl -s -u fp_rabbit:fp_rabbit_pass 'http://localhost:15672/api/queues/%2F' \
  | python3 -c "
import json, sys
qs = sorted(json.load(sys.stdin), key=lambda q: q['name'])
for q in qs: print(f'{q[\"messages\"]:>6}  {q[\"consumers\"]:>2} consumers  {q[\"name\"]}')
"

# Broker liveness (management API)
curl -s -u fp_rabbit:fp_rabbit_pass 'http://localhost:15672/api/health/checks/aliveness/%2F'

# Broker overview (version, object totals)
curl -s -u fp_rabbit:fp_rabbit_pass 'http://localhost:15672/api/overview' \
  | python3 -c "import json,sys; d=json.load(sys.stdin); print(d['rabbitmq_version'], d['object_totals'])"
```

---

## Health Checks — All Services

```bash
# Direct port — /health
curl -s http://localhost:8001/health   # S1  production-machine-service
curl -s http://localhost:8002/health   # S2  quality-inspection-service
curl -s http://localhost:8003/health   # S3  operations-intelligence-service
curl -s http://localhost:8004/health   # S4  incident-corrective-action-service

# Direct port — /ready (database connectivity)
curl -s http://localhost:8001/ready
curl -s http://localhost:8002/ready
curl -s http://localhost:8003/ready
curl -s http://localhost:8004/ready

# Via NGINX gateway (port 80) — /health
curl -s http://localhost/gateway/health           # gateway itself
curl -s http://localhost/api/production/health    # S1
curl -s http://localhost/api/quality/health       # S2
curl -s http://localhost/api/intelligence/health  # S3
curl -s http://localhost/api/incidents/health     # S4

# Via NGINX gateway — /ready
curl -s http://localhost/api/production/ready
curl -s http://localhost/api/quality/ready
curl -s http://localhost/api/intelligence/ready
curl -s http://localhost/api/incidents/ready

# RabbitMQ broker liveness
curl -s -u fp_rabbit:fp_rabbit_pass 'http://localhost:15672/api/health/checks/aliveness/%2F'
```

---

## Testing — All Suites

```bash
# E2E integration tests — requires all services running on localhost
cd /Users/I578375/Shop Floor/tests
pytest -v

# E2E with explicit base URL
BASE_URL=http://localhost pytest -v

# S1 unit tests (production-machine-service)
cd /Users/I578375/Shop Floor/services/production-machine-service
pytest -v

# Frontend unit tests (Vitest, single run)
cd /Users/I578375/Shop Floor/frontend
npm run test

# Frontend tests in watch mode
cd /Users/I578375/Shop Floor/frontend
npm run test:watch

# Frontend lint
cd /Users/I578375/Shop Floor/frontend
npm run lint
```

---

## Kubernetes — Minikube

Namespace: `factorypulse` — Gateway NodePort: **30080** — RabbitMQ management NodePort: **30672**

```bash
# Start minikube (skip if 'minikube status' shows Running)
minikube start

# Switch current shell to minikube's Docker daemon (required before building images)
eval $(minikube docker-env)

# Revert to local Docker daemon
eval $(minikube docker-env -u)

# Build all service images inside minikube's Docker daemon
# Run from /Users/I578375/Shop Floor after eval $(minikube docker-env)
docker build -f services/production-machine-service/Dockerfile       -t shopfloor-production-service:latest    .
docker build -f services/quality-inspection-service/Dockerfile        -t shopfloor-quality-service:latest       .
docker build -f services/operations-intelligence-service/Dockerfile   -t shopfloor-intelligence-service:latest  .
docker build -f services/incident-corrective-action-service/Dockerfile -t shopfloor-incident-service:latest     .
docker build -f frontend/Dockerfile                                    -t shopfloor-frontend:latest              .

# Apply manifests in dependency order
kubectl apply -f /Users/I578375/Shop Floor/k8s/namespace.yaml
kubectl apply -f /Users/I578375/Shop Floor/k8s/secret.yaml
kubectl apply -f /Users/I578375/Shop Floor/k8s/configmap.yaml
kubectl apply -f /Users/I578375/Shop Floor/k8s/postgresql/
kubectl apply -f /Users/I578375/Shop Floor/k8s/rabbitmq/

# Wait for infrastructure to be ready before applying services
kubectl wait --for=condition=ready pod -l app=postgres  -n factorypulse --timeout=120s
kubectl wait --for=condition=ready pod -l app=rabbitmq  -n factorypulse --timeout=120s

# Apply application services and gateway
kubectl apply -f /Users/I578375/Shop Floor/k8s/production-service/
kubectl apply -f /Users/I578375/Shop Floor/k8s/quality-service/
kubectl apply -f /Users/I578375/Shop Floor/k8s/intelligence-service/
kubectl apply -f /Users/I578375/Shop Floor/k8s/incident-service/
kubectl apply -f /Users/I578375/Shop Floor/k8s/frontend/
kubectl apply -f /Users/I578375/Shop Floor/k8s/gateway/

# Wait for all pods
kubectl wait --for=condition=ready pod --all -n factorypulse --timeout=180s

# Status
kubectl get pods     -n factorypulse
kubectl get services -n factorypulse
kubectl get pvc      -n factorypulse

# Access gateway — NodePort URL
echo "http://$(minikube ip):30080"

# Access RabbitMQ management — NodePort URL
echo "http://$(minikube ip):30672"

# Port-forward gateway to localhost:8080
kubectl port-forward -n factorypulse svc/gateway 8080:80

# Service logs
kubectl logs -n factorypulse deploy/production-service    -f
kubectl logs -n factorypulse deploy/quality-service       -f
kubectl logs -n factorypulse deploy/intelligence-service  -f
kubectl logs -n factorypulse deploy/incident-service      -f
kubectl logs -n factorypulse deploy/postgres              -f
kubectl logs -n factorypulse deploy/rabbitmq              -f
kubectl logs -n factorypulse deploy/gateway               -f

# Stop minikube (keeps cluster data on disk)
minikube stop

# ⚠️ FULL TEARDOWN — deletes cluster, all PVCs, all data
minikube delete
```

---

## Git

```bash
# Standard workflow (from /Users/I578375/Shop Floor)
git status
git diff --stat

# Stage specific files
git add <file> [<file> ...]

# Commit
git commit -m "message"

# Push
git push origin main

# Recent log
git log --oneline -10
```

---

## Quick Sanity Check Script

Run from `/Users/I578375/Shop Floor`. Checks containers, all health endpoints, outbox backlogs, and DLQs in one pass.

```bash
#!/usr/bin/env bash
set -euo pipefail
cd /Users/I578375/Shop Floor

echo "=== Container status ==="
docker compose ps --format "table {{.Name}}\t{{.Status}}\t{{.Ports}}"

echo ""
echo "=== Direct health checks ==="
for port in 8001 8002 8003 8004; do
  result=$(curl -sf "http://localhost:${port}/health" 2>/dev/null || echo "UNREACHABLE")
  printf "  :%s  %s\n" "$port" "$result"
done

echo ""
echo "=== Gateway health checks ==="
printf "  /gateway/health  %s\n" \
  "$(curl -sf http://localhost/gateway/health 2>/dev/null || echo UNREACHABLE)"
for svc in production quality intelligence incidents; do
  result=$(curl -sf "http://localhost/api/${svc}/health" 2>/dev/null || echo "UNREACHABLE")
  printf "  /api/%s/health  %s\n" "$svc" "$result"
done

echo ""
echo "=== Outbox backlog ==="
for db in production_db quality_db; do
  echo "  $db:"
  docker exec sf_postgres psql -U postgres -d "$db" -t -c \
    "SELECT '    ' || status || ': ' || count(*) FROM outbox_events GROUP BY status ORDER BY status;" \
    2>/dev/null || echo "    (query failed)"
done

echo ""
echo "=== RabbitMQ DLQ check ==="
dlq=$(docker exec sf_rabbitmq rabbitmqctl list_queues name messages 2>/dev/null \
  | awk '/\.dead/ && $2 > 0 {print "  " $1 ": " $2 " messages"}')
if [ -z "$dlq" ]; then
  echo "  no DLQ messages"
else
  echo "$dlq"
fi

echo ""
echo "=== Done ==="
```
