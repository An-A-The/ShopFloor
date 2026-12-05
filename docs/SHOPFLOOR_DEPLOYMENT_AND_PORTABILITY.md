# Shop Floor — Deployment and Portability Guide

Covers local Docker Compose setup, Kubernetes/Minikube deployment, local development workflow, and networking reference. Every command and configuration value in this document is derived directly from files in this repository.

---

## Table of Contents

1. [System Requirements](#1-system-requirements)
2. [Clean-Machine Setup: Docker Compose](#2-clean-machine-setup-docker-compose)
3. [Kubernetes / Minikube Deployment](#3-kubernetes--minikube-deployment)
4. [Local Development Without Docker](#4-local-development-without-docker)
5. [Running on Another Laptop](#5-running-on-another-laptop)
6. [Networking Reference](#6-networking-reference)
7. [Cloud / Remote VM Deployment](#7-cloud--remote-vm-deployment)

---

## 1. System Requirements

### Operating system

The repository paths and scripts are POSIX-compatible. `scripts/init-databases.sh` and `scripts/docker-entrypoint.sh` use `/bin/bash` and standard shell utilities. The guide assumes macOS or Linux. On Windows, Docker Desktop's WSL 2 backend provides a compatible environment.

### Software versions

| Tool | Minimum version | Source |
|---|---|---|
| Docker Engine | 24+ | Service Dockerfiles use multi-stage builds and BuildKit features |
| Docker Compose | V2 (plugin, `docker compose` not `docker-compose`) | `docker-compose.yml` uses Compose V2 health-condition `depends_on` syntax |
| Node.js (host, dev only) | 22 | `frontend/Dockerfile`: `FROM node:22-alpine AS build` |
| Python (host, dev only) | 3.12 | All service Dockerfiles: `FROM python:3.12-slim`; `packages/fp-events/pyproject.toml`: `requires-python = ">=3.12"` |
| minikube | 1.30+ | Required for Kubernetes deployment path only |
| kubectl | Matching your cluster version | Required for Kubernetes deployment path only |

Docker Desktop for macOS or Linux bundles Docker Engine, the Compose plugin, and (optionally) a Kubernetes cluster in one installation.

### RAM and disk

| Resource | Estimate | Basis |
|---|---|---|
| Container RSS (all 8 running) | ~590 MB | `docker stats --no-stream`: RabbitMQ 165 MB, four Python services ~90 MB each, Postgres 45 MB, gateway 2.5 MB, frontend 11 MB |
| Docker Desktop RAM allocation | 4 GB recommended | Leaves headroom above the ~590 MB steady state for build processes |
| Disk: built images | ~1.6 GB | `docker images`: four Python service images ~392 MB each; frontend image 77 MB |
| Disk: base images pulled | ~300 MB additional | `postgres:16-alpine`, `rabbitmq:3.13-management-alpine`, `nginx:1.27-alpine` |
| Named volumes | ~50 MB initial | `shopfloor_postgres_data` (schema + seed rows), `shopfloor_rabbitmq_data` (topology) |
| minikube VM (K8s path) | 4 GB RAM, 20 GB disk | `--memory=4096` flag; minikube measured at ~1.9 GB in `docker stats` |

---

## 2. Clean-Machine Setup: Docker Compose

### Step 1 — Install prerequisites

Install Docker Desktop from the official Docker documentation. Verify both the daemon and the Compose plugin are available:

```bash
docker version
docker compose version
```

### Step 2 — Obtain the repository

Clone or copy the repository to a local directory. All subsequent commands assume the working directory is the repository root (the directory containing `docker-compose.yml`).

### Step 3 — Create the environment file

```bash
cp .env.example .env
```

The file `.env` is gitignored and must never be committed. `docker-compose.yml` reads it automatically.

`.env.example` defines every required variable with safe local defaults:

| Variable | Default value | Purpose |
|---|---|---|
| `POSTGRES_ADMIN_PASSWORD` | `admin_password` | Password for the `postgres` superuser inside the `sf_postgres` container |
| `PRODUCTION_DB_PASSWORD` | `prod_pass` | Password for the `production_user` role; must match `scripts/init-databases.sh` |
| `QUALITY_DB_PASSWORD` | `quality_pass` | Password for the `quality_user` role |
| `INTELLIGENCE_DB_PASSWORD` | `intel_pass` | Password for the `intelligence_user` role |
| `INCIDENT_DB_PASSWORD` | `incident_pass` | Password for the `incident_user` role |
| `RABBITMQ_USER` | `fp_rabbit` | RabbitMQ default user |
| `RABBITMQ_PASSWORD` | `fp_rabbit_pass` | RabbitMQ default password |

The per-service DB passwords are injected into both the `postgres` container (which uses them in `init-databases.sh` to create roles) and each application service container (which builds its `DATABASE_URL` from them). Both sides must match; the defaults in `.env.example` are consistent.

### Step 4 — Build and start

```bash
docker compose up --build -d
```

This builds four Python service images, one Nginx+React frontend image, and pulls `postgres:16-alpine`, `rabbitmq:3.13-management-alpine`, and `nginx:1.27-alpine`. Initial build takes two to five minutes depending on network speed and CPU.

> `docker-compose.override.yml` is applied automatically by Docker Compose (no `-f` flag needed). In a plain `docker compose up --build -d`, the override adds volume mounts and replaces the service CMD with `uvicorn ... --reload` for hot-reload during development. If you want production-mode containers without hot-reload, explicitly exclude the override:
>
> ```bash
> docker compose -f docker-compose.yml up --build -d
> ```

### Step 5 — Wait for healthy status

`postgres` must pass its healthcheck before any application service starts (the `depends_on: condition: service_healthy` chain in `docker-compose.yml`). Expected timeline:

| Container | `start_period` | `interval` | `retries` | Worst-case ready time |
|---|---|---|---|---|
| `sf_postgres` | 20 s | 10 s | 5 | ~70 s |
| `sf_rabbitmq` | 30 s | 15 s | 5 | ~105 s |
| Application services (×4) | 30 s | 15 s | 3 | ~75 s after infra |

Total: allow up to three minutes for all containers to reach healthy status.

Poll status:

```bash
docker compose ps
```

All containers should show `(healthy)` or `Up`. Application containers start only after `sf_postgres` and `sf_rabbitmq` both report healthy.

### Step 6 — Verify each service

```bash
# Gateway liveness (served by nginx, no upstream required)
curl http://localhost:80/gateway/health

# Production & Machine Event Service (S1)
curl http://localhost:8001/health
curl http://localhost:8001/ready

# Quality & Inspection Service (S2)
curl http://localhost:8002/health

# Operations Intelligence Service (S3)
curl http://localhost:8003/health

# Incident & Corrective Action Service (S4)
curl http://localhost:8004/health
```

Expected responses:

| Endpoint | Expected response |
|---|---|
| `/gateway/health` | `{"status":"alive","component":"nginx-gateway"}` |
| `/health` (all four services) | `{"status":"alive"}` |
| `/ready` (S1) | `{"status":"ready","database":"connected"}` |

### Step 7 — Open the application

Navigate to `http://localhost:80` in a browser. The NGINX gateway (`sf_gateway`) serves the React SPA for all paths not matching `/api/*` or `/gateway/health`.

### Database initialisation on first start

`scripts/init-databases.sh` is bind-mounted into the `sf_postgres` container at `/docker-entrypoint-initdb.d/`. PostgreSQL's official entrypoint runs every script in that directory exactly once, on the first start of an empty volume. The script creates four databases (`production_db`, `quality_db`, `intelligence_db`, `incident_db`) and four dedicated roles, one per service, with the passwords from the environment variables above.

### Schema migrations on every start

`scripts/docker-entrypoint.sh` is used as the ENTRYPOINT for all four Python service images:

```bash
#!/bin/bash
set -e
echo "==> Running database migrations..."
alembic upgrade head
echo "==> Starting service..."
exec "$@"
```

On every container start, each service runs `alembic upgrade head` against its own database before the uvicorn process starts. This is idempotent: if the schema is already at head, it is a no-op.

Each service has its own Alembic history:

| Service | Migrations |
|---|---|
| production-machine-service | `0001_initial`, `0002_business_tables` |
| quality-inspection-service | `0001_initial`, `0002_business_tables`, `0003_disposition_constraint` |
| operations-intelligence-service | `0001_initial`, `0002_analytics_tables` |
| incident-corrective-action-service | `0001_initial`, `0002_incident_tables` |

### Demo data

There is no seed script. After first start, all four databases are empty except for schema structure. Data is created through the API or via `tests/test_e2e.py`.

---

## 3. Kubernetes / Minikube Deployment

The `k8s/` directory contains manifests for the `factorypulse` namespace. All service deployments use `imagePullPolicy: Never`, which means images must exist in the same Docker daemon that the minikube node uses. This is why the `eval $(minikube docker-env)` step is required before building.

### Step 1 — Start minikube

```bash
minikube start --driver=docker --memory=4096 --cpus=4
```

This creates a minikube node using Docker as the hypervisor backend, allocating 4 GB RAM and 4 vCPUs to the node. The `--driver=docker` flag is required on macOS because the Docker driver is the most compatible option.

### Step 2 — Point your shell at minikube's Docker daemon

```bash
eval $(minikube docker-env)
```

This sets `DOCKER_HOST`, `DOCKER_CERT_PATH`, and related variables in the current shell so that `docker` commands target the Docker daemon running inside the minikube node rather than your host Docker Desktop daemon. Any image you build while these variables are set is available to minikube pods. This setting is shell-local and does not persist across terminal sessions.

### Step 3 — Build all images into minikube's daemon

```bash
docker compose build
```

This builds all four service images and the frontend image. Because `eval $(minikube docker-env)` redirected the Docker socket, images land in minikube's local registry. All service deployments specify `imagePullPolicy: Never`, so Kubernetes will not attempt to pull from Docker Hub.

### Step 4 — Apply manifests in dependency order

```bash
# 1. Namespace (must exist before all other resources)
kubectl apply -f k8s/namespace.yaml

# 2. Cluster-wide config: secrets and configmap
kubectl apply -f k8s/secret.yaml
kubectl apply -f k8s/configmap.yaml

# 3. Infrastructure: PVCs, then PostgreSQL init configmap, then deployments and services
kubectl apply -f k8s/postgresql/
kubectl apply -f k8s/rabbitmq/

# 4. Application services
kubectl apply -f k8s/production-service/
kubectl apply -f k8s/quality-service/
kubectl apply -f k8s/intelligence-service/
kubectl apply -f k8s/incident-service/

# 5. Frontend and gateway
kubectl apply -f k8s/frontend/
kubectl apply -f k8s/gateway/
```

`k8s/postgresql/` contains `configmap.yaml` (the `postgres-init-config` ConfigMap that holds `init-databases.sh`), `pvc.yaml` (2 Gi `postgres-pvc`), `deployment.yaml`, and `service.yaml`. Applying the directory applies all four in one command.

### Step 5 — Wait for pods to become ready

```bash
kubectl wait --for=condition=Ready pod --all -n factorypulse --timeout=300s
```

Expect the same initialisation sequence as Docker Compose. The four application services will restart several times (`CrashLoopBackOff` → `Running`) while waiting for postgres and RabbitMQ to become ready, because K8s has no equivalent to `condition: service_healthy` depends\_on. This matches the observed state: `kubectl get pods -n factorypulse` shows three restarts on `production-service`, `quality-service`, `intelligence-service`, and `incident-service`.

Check all pods are running:

```bash
kubectl get pods -n factorypulse
```

Expected: all eight pods `1/1 Running`.

### Step 6 — Access the application

The gateway service is a NodePort on port `30080`:

```yaml
# k8s/gateway/service.yaml
spec:
  type: NodePort
  ports:
    - port: 80
      targetPort: 80
      nodePort: 30080
```

On macOS with the Docker driver, the minikube node's IP is not directly routable from the host. Use port-forwarding instead:

```bash
kubectl port-forward svc/gateway 8080:80 -n factorypulse
```

Then access the application at `http://localhost:8080`.

### Step 7 — Verify

```bash
curl http://localhost:8080/gateway/health
# Expected: {"status":"alive","component":"nginx-gateway"}
```

### Managing the K8s deployment

**Suspend (stop pods without deleting data):**

```bash
kubectl scale deployment --all --replicas=0 -n factorypulse
```

Data persists in the PVCs (`postgres-pvc` 2 Gi, `rabbitmq-pvc` 1 Gi).

**Resume:**

```bash
kubectl scale deployment --all --replicas=1 -n factorypulse
```

**Stop minikube (preserves cluster state):**

```bash
minikube stop
```

The minikube VM is suspended. All pods, PVCs, and data survive a `minikube stop` / `minikube start` cycle.

**Delete the entire namespace (removes all pods and PVCs):**

> ⚠️ DANGEROUS — This deletes all PVCs and their data. All database contents are lost.

```bash
kubectl delete namespace factorypulse
```

**Delete the minikube cluster entirely:**

> ⚠️ DANGEROUS — This deletes the minikube VM and all data inside it, including images loaded with `eval $(minikube docker-env)`.

```bash
minikube delete
```

**Restart minikube after a stop:**

```bash
minikube start --driver=docker --memory=4096 --cpus=4
```

If you have already built images into the minikube daemon in a previous session, run `eval $(minikube docker-env)` again (shell-local) and verify images are still present with `docker images`. If the minikube VM was recreated (not just stopped), rebuild images.

### The nginx resolver difference between Docker Compose and Kubernetes

The gateway nginx configuration differs between the two environments.

**Docker Compose** (`gateway/nginx.conf`):

```nginx
resolver 127.0.0.11 valid=5s ipv6=off;

location /api/production/ {
    set $upstream http://production-service:8001;
    rewrite ^/api/production/(.*)$ /$1 break;
    proxy_pass $upstream;
}
```

`127.0.0.11` is Docker's embedded DNS resolver. Without the `resolver` directive and the `set $upstream` variable, nginx resolves upstream hostnames once at startup and caches the result. If a service container restarts and receives a new IP, nginx serves 502s until it is reloaded. Assigning the URL to a variable (`set $upstream`) forces nginx to re-resolve the hostname on every request using the specified resolver.

**Kubernetes** (`k8s/gateway/configmap.yaml`):

```nginx
location /api/production/ {
    rewrite ^/api/production/(.*)$ /$1 break;
    proxy_pass http://production-service:8001;
}
```

There is no `resolver` directive, and no `set $upstream` variable. This works in Kubernetes because ClusterIP service IPs are stable — they do not change when a pod restarts. kube-dns resolves `production-service` to the ClusterIP address, which remains constant for the lifetime of the Service object. The Docker startup-caching problem does not apply, so the simpler direct `proxy_pass` is correct.

Using the Docker Compose nginx config in Kubernetes would not work because `127.0.0.11` does not exist inside a Kubernetes pod.

---

## 4. Local Development Without Docker

### Hot-reload for Python services

`docker-compose.override.yml` is applied automatically by `docker compose` (no `-f` flag). It replaces the production CMD for all four Python services with:

```
uvicorn app.main:app --host 0.0.0.0 --port <PORT> --reload
```

and bind-mounts the service source directory into `/app` inside the container. Any change to a `.py` file under the service directory is picked up immediately without rebuilding the image. The `fp-events` package is also mounted at `/tmp/fp-events`.

This is the supported local development path: Python source runs with hot-reload, but it still runs inside Docker containers connected to the same `shopfloor_default` network as PostgreSQL and RabbitMQ.

### Frontend development server

The React frontend can run entirely on the host outside Docker:

```bash
cd frontend
npm install
npm run dev
```

Vite starts on port `5173` (`server.port: 5173` in `frontend/vite.config.ts`). API calls to any path beginning with `/api` are proxied to `http://localhost:80`:

```typescript
// frontend/vite.config.ts
server: {
  port: 5173,
  proxy: {
    '/api': {
      target: 'http://localhost:80',
      changeOrigin: true,
    },
  },
},
```

This requires the Docker Compose stack to be running (at minimum the gateway and all four services), because `http://localhost:80` is the gateway container's host port. The frontend dev server itself does not need Docker.

### Running individual FastAPI services on the host

Each service reads its configuration from environment variables via `pydantic-settings`. The required variables are:

| Variable | Example value (local) |
|---|---|
| `DATABASE_URL` | `postgresql+asyncpg://production_user:prod_pass@localhost:5432/production_db` |
| `RABBITMQ_URL` | `amqp://fp_rabbit:fp_rabbit_pass@localhost:5672/` |
| `LOG_LEVEL` | `INFO` |
| `PORT` | `8001` (varies per service) |

S3 (`operations-intelligence-service`) requires an additional variable:

| Variable | Example value |
|---|---|
| `PRODUCTION_SERVICE_URL` | `http://localhost:8001` |

These services have a hard dependency on a live PostgreSQL database and a live RabbitMQ broker. Running them on the host while pointing at Dockerised infrastructure is supported:

```bash
# Start only the infrastructure containers
docker compose up -d postgres rabbitmq

# In a separate terminal, with the right env vars exported:
export DATABASE_URL="postgresql+asyncpg://production_user:prod_pass@localhost:5432/production_db"
export RABBITMQ_URL="amqp://fp_rabbit:fp_rabbit_pass@localhost:5672/"
cd services/production-machine-service
pip install -e /path/to/packages/fp-events
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --host 0.0.0.0 --port 8001 --reload
```

The `fp-events` package must be installed before the service (`pyproject.toml` lists it as a local dependency; the Dockerfile copies it to `/tmp/fp-events` and pip-installs it).

### Alembic migrations

Migrations run automatically on every container start via `scripts/docker-entrypoint.sh`. When running services on the host, run `alembic upgrade head` manually from each service directory before starting uvicorn (as shown above). The `alembic.ini` in each service directory references `script_location = alembic` (relative to the directory where alembic is invoked).

---

## 5. Running on Another Laptop

### Required software

Same list as §1: Docker Desktop (or Docker Engine + Compose plugin on Linux), minikube and kubectl only if using the K8s path.

### No pre-built images in a registry

The repository contains no references to a Docker Hub organisation or any container registry. All images are built locally using `docker compose build`. On a new machine, this is a full build from scratch.

### Environment file

```bash
cp .env.example .env
```

The defaults in `.env.example` work for a single-machine local deployment. No values need to change to run the application.

### Database and schema initialisation

`scripts/init-databases.sh` runs exactly once per empty `postgres_data` volume (PostgreSQL's entrypoint mechanism). It creates all four databases and roles. If the volume already exists (e.g., from a previous `docker compose up`), the script is skipped.

Schema migrations run automatically via `scripts/docker-entrypoint.sh` on every application container start, as described in §2.

### Demo data

The database is empty after first start. No seed fixtures are included.

### LAN access from another device

By default, `docker-compose.yml` binds ports to `0.0.0.0`:

```yaml
ports:
  - "80:80"      # gateway
  - "8001:8001"  # production-service
  # etc.
```

The `0.0.0.0` binding means Docker listens on all network interfaces on the host, including LAN-facing ones. Another device on the same network can reach the application at `http://<host-lan-ip>:80`.

On macOS, Docker Desktop manages port forwarding; no additional firewall configuration is required for the Docker-bound ports.

There are no hardcoded `localhost` references in `gateway/nginx.conf` or the service configuration files. All service-to-service references use Docker Compose service names (`production-service`, `postgres`, `rabbitmq`), which are resolved by Docker's internal DNS. These names work correctly regardless of the host machine's IP or hostname.

### Internet connectivity

Required on first run to pull base images:

- `postgres:16-alpine`
- `rabbitmq:3.13-management-alpine`
- `nginx:1.27-alpine`
- `python:3.12-slim` (service builds)
- `node:22-alpine` (frontend build)

After the first successful build, `docker compose up --build -d` on the same machine does not require internet access unless `docker compose pull` is run or the images are pruned.

---

## 6. Networking Reference

### Host-accessible endpoints (Docker Compose)

| URL | Service | Notes |
|---|---|---|
| `http://localhost:80` | Frontend SPA | Served by `sf_gateway` (nginx); all unmatched paths serve `index.html` |
| `http://localhost:80/gateway/health` | Gateway liveness | Returns `{"status":"alive","component":"nginx-gateway"}` |
| `http://localhost:80/api/production/*` | S1 (production-machine-service) | Gateway strips `/api/production/` prefix before proxying to port 8001 |
| `http://localhost:80/api/quality/*` | S2 (quality-inspection-service) | Proxied to port 8002 |
| `http://localhost:80/api/intelligence/*` | S3 (operations-intelligence-service) | Proxied to port 8003 |
| `http://localhost:80/api/incidents/*` | S4 (incident-corrective-action-service) | Proxied to port 8004 |
| `http://localhost:8001` | S1 direct | Bypasses gateway; useful for direct API testing |
| `http://localhost:8002` | S2 direct | |
| `http://localhost:8003` | S3 direct | |
| `http://localhost:8004` | S4 direct | |
| `http://localhost:15672` | RabbitMQ management UI | Username: `fp_rabbit` (or `RABBITMQ_USER` from `.env`), Password: `RABBITMQ_PASSWORD` from `.env` |
| `localhost:5432` | PostgreSQL | Admin user: `postgres`, password: `POSTGRES_ADMIN_PASSWORD` from `.env` |

### Kubernetes endpoints (minikube with port-forward)

After `kubectl port-forward svc/gateway 8080:80 -n factorypulse`:

| URL | Notes |
|---|---|
| `http://localhost:8080` | Frontend SPA |
| `http://localhost:8080/gateway/health` | Gateway liveness |
| `http://localhost:8080/api/production/*` | S1 via gateway |
| `http://localhost:8080/api/quality/*` | S2 via gateway |
| `http://localhost:8080/api/intelligence/*` | S3 via gateway |
| `http://localhost:8080/api/incidents/*` | S4 via gateway |

The gateway NodePort is `30080` (`k8s/gateway/service.yaml`). On macOS with the Docker driver, the minikube node is not directly routable from the host, so `http://$(minikube ip):30080` does not work without additional routing. Use `kubectl port-forward` as shown above.

The RabbitMQ management UI NodePort is `30672` (`k8s/rabbitmq/service.yaml`). Access with port-forward:

```bash
kubectl port-forward svc/rabbitmq 15672:15672 -n factorypulse
```

Then navigate to `http://localhost:15672`.

### Internal container hostnames (Docker Compose)

Inside the `shopfloor_default` bridge network (subnet `172.20.0.0/16`), containers communicate using service names as hostnames. These are resolved by Docker's embedded DNS at `127.0.0.11`:

| Hostname | Container | Port |
|---|---|---|
| `postgres` | `sf_postgres` | 5432 |
| `rabbitmq` | `sf_rabbitmq` | 5672 / 15672 |
| `production-service` | `sf_production` | 8001 |
| `quality-service` | `sf_quality` | 8002 |
| `intelligence-service` | `sf_intelligence` | 8003 |
| `incident-service` | `sf_incident` | 8004 |
| `frontend` | `sf_frontend` | 3000 |

`http://production-service:8001` resolves inside a Docker container because Docker creates DNS records for each service name in the network. This name does not resolve from your laptop's browser, which is not inside the Docker network.

### Internal service names (Kubernetes)

In the `factorypulse` namespace, kube-dns resolves service names. The same hostnames used in Docker Compose (`production-service`, `rabbitmq`, `postgres`, etc.) are used as Kubernetes Service names in `k8s/*/service.yaml`, so the application-level configuration (`DATABASE_URL`, `RABBITMQ_URL`) works without modification in both environments.

| K8s service | Type | Cluster IP (observed) | Port(s) |
|---|---|---|---|
| `postgres` | ClusterIP | 10.102.170.68 | 5432 |
| `rabbitmq` | NodePort | 10.102.251.240 | 5672 (NodePort 31558), 15672 (NodePort 30672) |
| `production-service` | ClusterIP | 10.102.129.200 | 8001 |
| `quality-service` | ClusterIP | 10.97.132.187 | 8002 |
| `intelligence-service` | ClusterIP | 10.99.138.49 | 8003 |
| `incident-service` | ClusterIP | 10.106.61.28 | 8004 |
| `frontend` | ClusterIP | 10.103.174.0 | 3000 |
| `gateway` | NodePort | 10.98.120.214 | 80 (NodePort 30080) |

### RabbitMQ topology

The topology is declared by all services on startup (idempotent). Two topic exchanges and four main consumer queues, each with three timed-retry queues and one dead-letter queue:

| Exchange | Type |
|---|---|
| `fp.machine.events` | topic |
| `fp.quality.events` | topic |
| `fp.dead.letter` | direct |

| Queue | Exchange | Binding key | Consumer service |
|---|---|---|---|
| `fp.intelligence.machine` | `fp.machine.events` | `machine.#` | S3 |
| `fp.intelligence.quality` | `fp.quality.events` | `quality.#` | S3 |
| `fp.incident.downtime` | `fp.machine.events` | `machine.downtime.#` | S4 |
| `fp.incident.nc` | `fp.quality.events` | `quality.nonconformance.#` | S4 |

Retry queues use `x-message-ttl` of 5 s, 30 s, and 120 s before returning messages to the main queue. After three attempts, messages are routed to the `.dead` queue via the `fp.dead.letter` direct exchange.

---

## 7. Cloud / Remote VM Deployment

No cloud deployment is included in the repository. The Docker Compose stack can run on any Linux VM with Docker and Docker Compose installed, with no code changes required.

### Conceptual steps

1. Provision a Linux VM with at least 4 GB RAM and 20 GB disk.
2. Install Docker Engine and the Docker Compose plugin (official Docker documentation).
3. Clone or copy the repository to the VM.
4. Create the environment file and change all passwords from their defaults:

```bash
cp .env.example .env
# Edit .env — replace all default values with strong passwords
```

5. Build and start:

```bash
docker compose -f docker-compose.yml up --build -d
```

The `-f docker-compose.yml` flag explicitly excludes `docker-compose.override.yml` (which enables hot-reload volume mounts suitable for development but not for a remote deployment).

6. Configure the VM firewall to allow inbound TCP on port 80.
7. Access the application at `http://<vm-public-ip>:80`.

### Security notes for remote deployments

- Change every password in `.env` from its default before deploying to any network-accessible machine. The defaults (`admin_password`, `prod_pass`, `fp_rabbit_pass`, etc.) are only appropriate for single-machine local development.
- Port 5432 (PostgreSQL) and port 15672 (RabbitMQ management UI) are bound to `0.0.0.0` by default. On a remote VM, restrict these to `127.0.0.1` by modifying the port bindings in `docker-compose.yml`, or block them at the firewall level, unless external database access is explicitly required.
- The NGINX gateway has no TLS configuration. For a production deployment, place a TLS-terminating proxy (such as Caddy or certbot with nginx) in front of the gateway container.

---

*Document generated from repository state at commit `5c930e7` and verified against the running container environment.*
