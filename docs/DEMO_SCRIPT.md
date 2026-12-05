# Shop Floor — Demonstration Script
**Kolla Aaditya Shasidhar · 2025sl93012 · Scalable Services**

---

## Suggested Flow (15 minutes)

| Time | What you cover |
|---|---|
| 00:00–01:30 | Hook — open live app, explain the problem domain |
| 01:30–03:30 | Architecture — six services, database per service |
| 03:30–06:30 | UI walkthrough — every section tied to a service |
| 06:30–09:00 | Live communication patterns — fire events, watch propagation |
| 09:00–10:30 | Circuit breaker live demo |
| 10:30–12:00 | Docker Compose, self-healing live, Kubernetes manifests |
| 12:00–13:30 | Authentication, roles, multi-tab demo |
| 13:30–15:00 | Scalability, monitoring, AI, closing |

> **Rule throughout:** Every time you click something, say which service handles it. Never let a page load without explaining what's happening behind it. Anticipated questions are in blockquotes — do NOT read them aloud, they are backup answers for when she asks.

---

## 00:00–01:30 — Hook: The Problem, Not the Code

*Open `localhost` in the browser. The landing page is showing. Do NOT start with an architecture slide.*

**Say:**

"Good morning ma'am. I'll start by showing you the application running, and then explain the architecture as we interact with it — because I think that's clearer than starting with a diagram.

Shop Floor is a manufacturing operations platform. The domain is real: a factory has production lines, each with machines. Those machines change state — running, idle, stopped, or in fault. When a machine goes into fault, it triggers a downtime event. Quality teams run inspection batches on the production output. If they find defects, they raise nonconformances. All of this needs to be tracked, analysed, and alerted on — in real time.

The challenge from a scalable services perspective is that these concerns are completely independent. The quality team doesn't care about the OEE formula. The incident team doesn't care about the inspection batch schema. If I put all of this in a single application, one team's deployment breaks everyone else. So I decomposed it into six microservices."

*Click Sign in on the landing page.*

---

## 01:30–03:30 — Architecture: Explain It Pointing at Running Services

*Log in as admin: `admin@gmail.com` / `admin.test`. Dashboard loads.*

**Say:**

"Before I walk through the UI, one sentence per service.

Service one — Production Machine Service — owns production lines and machines. It records machine state changes and publishes events. Service two — Quality Inspection Service — owns batches and inspection records. It also publishes events. Service three — Operations Intelligence Service — consumes those events and computes OEE, the manufacturing industry's standard KPI. Service four — Incident Service — consumes the same events and automatically creates incident tickets. Service five — Alert Service — evaluates configurable rules against events and fires webhook notifications. Service six — Auth Service — manages users and issues JWT tokens.

All six are running right now as Docker containers, alongside Postgres, RabbitMQ, Redis, the NGINX gateway, Prometheus and Grafana. The entire system starts with a single `docker compose up`.

None of these services share a database. That is the first and most important design principle: **Database per Service**. Each service has its own logical Postgres database — `auth_db`, `production_db`, `quality_db`, `intelligence_db`, `incident_db`, `alerts_db` — and its own dedicated Postgres user and password. A service physically cannot connect to another service's database because it doesn't have the credentials. This isn't a convention — it's enforced at the database layer."

> **Anticipated question:** *"Why is each service's database isolated if they're all in the same Postgres instance?"*
>
> **Answer:** "The physical location of the databases is a deployment detail. The principle is that no service accesses another service's data directly — it must go through that service's API or consume its published events. I could move each database to a separate Postgres instance with zero application changes, because the connection strings are environment variables. For this academic deployment, one Postgres instance hosting six isolated databases is pragmatic and sufficient."

> **Anticipated question:** *"Why a separate auth service?"*
>
> **Answer:** "Auth has its own domain — users, roles, token lifecycle — that evolves independently of everything else. If I embedded it in the production service, a production schema migration could break login. Separating it means I can scale it independently during peak login periods, or swap it for an OAuth provider later, without touching any other service."

---

## 03:30–06:30 — UI Walkthrough: Every Click Has a Service Behind It

### Dashboard (Service 3 + Service 4)

*You are on the Dashboard.*

**Say:**

"The KPI cards — OEE percentage, downtime hours, active incidents — come from two services. The OEE figures are from the Intelligence Service. The incident counts are from the Incident Service. Each number is a separate API call routed through the NGINX gateway."

### Production (Service 1)

*Click Production → Production Lines.*

"This page hits Service 1. I can see production lines. Inside a line I see the machines, their current state, and their downtime history. Each machine has a status badge — RUNNING, IDLE, STOPPED, FAULT. When a machine transitions state, an event is written to an outbox table in the same database transaction as the state record. I'll show that relay mechanism shortly."

### Quality (Service 2)

*Click Quality → Inspection Batches.*

"Service 2. An inspection batch is opened for a work order, records are submitted against it, and if defects are found a nonconformance is raised. Each nonconformance has a severity: OBSERVATION, MINOR, MAJOR, CRITICAL. The nonconformance lifecycle — OPEN, UNDER REVIEW, DISPOSITIONED — is managed entirely within Service 2."

### Intelligence / OEE (Service 3)

*Click Intelligence → OEE Dashboard.*

"This is the most technically interesting service. OEE — Overall Equipment Effectiveness — is Availability times Performance times Quality. Availability is run time divided by planned production time. Performance is actual pieces produced times ideal cycle time, divided by run time. Quality is good pieces divided by total pieces.

To compute Performance, Service 3 needs the ideal cycle time for a production line. That value lives in Service 1's database, and Service 3 cannot query it directly. So it makes a synchronous gRPC call to Service 1 — `GetMachineConfig` — to fetch it at query time. I'll demonstrate what happens when that gRPC call fails."

> **Anticipated question:** *"Why gRPC and not a REST call?"*
>
> **Answer:** "gRPC uses protobuf — a strongly typed binary contract. If the message schema between Service 3 and Service 1 goes out of sync, it fails at compile time, not at runtime. It runs over HTTP/2 which multiplexes requests over a single connection with lower latency than REST for intra-cluster calls. The contract is in a `.proto` file that both services share."

> **Anticipated question:** *"What if the gRPC call fails?"*
>
> **Answer:** "The function returns `None`. The OEE calculation proceeds with partial data, and the response includes a `data_quality: PARTIAL` flag. The service stays up and continues serving all other requests. I'll show this explicitly in the circuit breaker demonstration."

### Incidents (Service 4)

*Click Incidents.*

"Incidents are created automatically — nobody types them in. When Service 1 publishes a machine downtime event to RabbitMQ, Service 4 consumes it and creates the incident. Same for quality nonconformances from Service 2. As admin, I can transition an incident — OPEN → INVESTIGATING → RESOLVED → CLOSED — and add corrective actions. Every status change is recorded in an audit trail."

### Live Command Centre (Service 1 + Redis)

*Click Live in sidebar.*

"This page opens a Server-Sent Events connection — a persistent HTTP stream — to Service 1. Machine state changes appear here in real time. This works through Redis Pub/Sub: when any replica of Service 1 processes a state change, it publishes to a Redis channel called `sf.machine.state`. All replicas of Service 1 subscribe to that channel and fan out to their connected SSE clients. This means if I scale Service 1 to three replicas, every browser tab stays connected regardless of which replica it's talking to — no event is missed."

---

## 06:30–09:00 — Live Communication Patterns: Fire Events, Watch Propagation

*Go to Simulator page. Keep the Incidents page open in a second browser tab.*

**Say:**

"Now let me show you all three communication patterns in one live demonstration."

### Pattern 1: REST

*Select a production line and machine.*

"The Simulator makes a standard REST POST to the NGINX gateway. The gateway applies rate limiting — 30 requests per minute per IP — and proxies to Service 1. Service 1 validates the JWT token from the Authorization header, verifies the user has the `production:write` scope, and processes the request. That is REST — synchronous, request-response, the simplest pattern."

### Pattern 2: Transactional Outbox → RabbitMQ → Consumers (Async)

*Click 'Downtime Started' in the Simulator.*

"I just sent a machine downtime event. Watch the incident tab.

Here is what happened under the hood. Service 1 executed one database transaction that wrote two rows simultaneously: the machine event record in the `machine_events` table, and an outbox event row in the `outbox_events` table, marked PENDING. These are in the same ACID transaction — both commit or neither does. This is the **Transactional Outbox Pattern**. It solves a fundamental problem: if I wrote to the database and then published to RabbitMQ as two separate operations, a crash between them loses the event permanently. With the outbox, the event is durably recorded alongside the business row.

A background relay task runs every two seconds. It queries `outbox_events` using `SELECT FOR UPDATE SKIP LOCKED` — that prevents duplicate publishing if multiple relay instances are running — picks up PENDING rows, and publishes them to RabbitMQ. Only after RabbitMQ acknowledges durability does the row get marked PUBLISHED.

The relay retries until it succeeds. If RabbitMQ is temporarily unavailable, the rows stay PENDING. When RabbitMQ recovers, the relay picks them up."

*Switch to the Incidents tab.*

"An incident has appeared — automatically. Service 4 is subscribed to the `fp.machine.events` RabbitMQ exchange with the routing key `machine.downtime.started`. It received the message, checked the event ID against its `processed_events` table — a deduplication table with the event ID as primary key — and created the incident.

The deduplication is essential. RabbitMQ guarantees **at-least-once delivery** — the same message can arrive twice, for example after a consumer crash mid-processing. Without the idempotency check we would create duplicate incidents. The `processed_events` table ensures we act on each event exactly once."

> **Anticipated question:** *"What if Service 4 is down when the event is published?"*
>
> **Answer:** "RabbitMQ holds the message in a durable queue. When Service 4 restarts, it consumes from where it left off. If processing itself fails — say, the database is temporarily unreachable — the consumer rejects the message and I have a three-tier retry queue topology: 5-second TTL queue, 30-second queue, 120-second queue. After all three tiers, the message lands in a permanent dead-letter queue for manual inspection. This gives Service 4 a 155-second recovery window before giving up on a message."

> **Anticipated question:** *"Why not Kafka instead of RabbitMQ?"*
>
> **Answer:** "For this domain, RabbitMQ fits better. I need routing by event type, TTL-based retry queues, and dead-letter queues — all built in. Kafka is better suited for high-throughput log-structured streams where consumers need to replay from arbitrary offsets. The retry topology I need would require additional infrastructure on top of Kafka. For this scale of manufacturing events, RabbitMQ is the right tool."

### Pattern 3: gRPC

"The third pattern — gRPC — fires every time the OEE dashboard loads. Service 3 calls Service 1's `MachineQueryService.GetMachineConfig` via gRPC to retrieve the ideal cycle time. I'll make it visible in the next section."

---

## 09:00–10:30 — Circuit Breaker Live Demo

*Before starting: Terminal A is already running the log watcher from the previous section. If not, run it now.*

```bash
docker compose logs intelligence-service --follow 2>&1 | grep -i "circuit\|OPEN\|CLOSED\|HALF\|gRPC"
```

**Say:**

"I'll simulate a production service failure. The circuit breaker in Service 3 protects it from thread exhaustion when Service 1 is unavailable. It's configured with a threshold of 5 consecutive failures and a 30-second recovery window."

*In Terminal B:*

```bash
docker compose stop production-service
```

"Service 1 is now down. I'll make five OEE requests — I'm adding a cache-busting parameter each time so each one actually reaches the intelligence-service and isn't served from Redis cache."

*In the browser address bar, load each URL one at a time, pressing Enter between each:*

```
localhost/intelligence/oee?_=1
localhost/intelligence/oee?_=2
localhost/intelligence/oee?_=3
localhost/intelligence/oee?_=4
localhost/intelligence/oee?_=5
```

"Each request attempted the gRPC call to Service 1 and got connection refused. After five consecutive failures the circuit **opens**. Watch the log."

*(Point to Terminal A — it shows: `Circuit 'S1_gRPC' → open (failures=5)`)*

"Now one more — `?_=6`."

*Load `localhost/intelligence/oee?_=6` in the browser.*

"That came back instantly — no 5-second timeout wait. The open circuit returns `None` immediately without touching the network at all. The response contains `data_quality: PARTIAL`. Service 3 is completely healthy — the dashboard loads, downtime analytics work, every other endpoint is unaffected. Only the ideal-cycle-time sub-metric is degraded.

Without the circuit breaker, each of those six requests holds a thread for the full 5-second gRPC timeout. Under load that exhausts the thread pool and Service 3 itself goes down — cascading failure. The circuit breaker breaks that chain."

*Restore Service 1 now — before waiting:*

```bash
docker compose start production-service
```

"I'm bringing Service 1 back up. After 30 seconds the circuit enters HALF-OPEN — it allows exactly one probe request through to test recovery."

*Wait 30 seconds, then load `localhost/intelligence/oee?_=7`.*

*(Point to Terminal A — it shows: `Circuit 'S1_gRPC' → half-open (probing)` then `Circuit 'S1_gRPC' → closed (recovered)`)*

"The probe succeeded. Circuit is CLOSED. Full OEE is restored."

> **Anticipated question:** *"Why not just catch the exception and return an error?"*
>
> **Answer:** "With a plain try-catch, every request still waits the full 5-second gRPC timeout before the exception is raised. Under concurrent load that holds threads. The circuit breaker's key property is that once OPEN, calls fail in microseconds without touching the network at all — it's a resource protection mechanism, not just error handling."

---

## 10:30–12:00 — Docker Compose, Self-Healing, Kubernetes

*Open `docker-compose.yml` briefly.*

**Say:**

"The entire system starts with `docker compose up`. The startup order is non-trivial — Postgres must be ready before any service runs its Alembic migration; RabbitMQ must be ready before the outbox relay starts. I solve this with health checks. Every database runs `pg_isready` as its health check. RabbitMQ uses `rabbitmq-diagnostics ping`. Redis uses `redis-cli ping`. Every service uses `depends_on: condition: service_healthy`. The gateway waits on all six services. The first time you run this, everything starts in the correct order automatically, with zero manual coordination."

### Self-Healing Demo (Docker Compose)

*Terminal A — stream container events live:*

```bash
docker events --filter event=start --filter event=die \
  --format "{{.Time}} {{.Actor.Attributes.name}}: {{.Action}}"
```

*Terminal B — simulate a process crash:*

```bash
docker kill $(docker compose ps -q auth-service)
```

**Say:**

"I just sent SIGKILL to the auth-service container — simulating a process crash, not a graceful shutdown. Watch Terminal A.

Docker detected the unclean exit. Because every service in this Compose file has `restart: unless-stopped`, the Docker daemon automatically schedules a restart — not because I typed a command, but because the restart policy is enforced by the daemon itself. Within about 15 seconds the container is back up, FastAPI has started, and the health check is passing again. No human intervened.

This is the same concept as Kubernetes self-healing — the difference is scale and traffic isolation. Kubernetes gives you multiple replicas so the surviving pod handles all traffic during the restart window. And the readiness probe means a restarting pod never receives a request until it has passed the health check. That two-probe pattern is defined in the Kubernetes manifests."

### Kubernetes Manifests — Production-Ready Architecture

*Open [k8s/auth-service/deployment.yaml](k8s/auth-service/deployment.yaml) in the editor.*

**Say:**

"This is the Kubernetes Deployment manifest for the auth-service. `replicas: 2` — two pods always running. The ReplicaSet controller continuously reconciles actual state against desired state. If one pod disappears, a replacement is scheduled in seconds while the surviving pod continues taking traffic.

The **readiness probe** hits `/ready`. The service entrypoint runs Alembic migrations before starting FastAPI, and `/ready` only returns 200 after those migrations complete. No request ever reaches a pod that hasn't finished migrating.

The **liveness probe** hits `/health`. Three consecutive failures and Kubernetes restarts the container automatically — no alert, no pager, no human.

Every service has this identical pattern. The Docker Compose environment is what's running now. These manifests describe exactly the same six services and deploy them with `kubectl apply -k k8s/` to any cluster. The architecture is production-ready."

> **Anticipated question:** *"Why Kubernetes on top of Docker Compose? Couldn't you just use Compose?"*
>
> **Answer:** "Docker Compose is a single-host tool — if the machine fails, everything fails. Kubernetes runs across a cluster; if a node fails, pods reschedule onto healthy nodes. Compose also has no built-in rolling update strategy — updating a service requires downtime. Kubernetes rolling updates start new pods before terminating old ones. For this academic environment Docker Compose is what actually runs, but the K8s manifests demonstrate the architecture scales to production."

---

## 12:00–13:30 — Authentication, Roles, Multi-Tab Demo

*Open three browser tabs at `localhost`.*

**Say:**

"I'll demonstrate role-based access control with three simultaneous users, one per tab.

First, an important implementation detail about where JWT validation happens. The NGINX gateway does not validate the JWT — it is a pure reverse proxy with rate limiting. JWT validation is handled inside each service by the shared `fp_auth` library. When a request arrives at a service, the `require_scope()` dependency extracts the token from the Authorization header, decodes it with the JWT secret, and verifies the required scope. This means every service independently enforces access control — there is no single point of failure where bypassing the gateway bypasses authentication.

A second detail: the JWT token is stored in `sessionStorage`, not `localStorage`. `sessionStorage` is per browser tab — it does not persist across tabs and is cleared when the tab closes. `localStorage` is shared across all tabs on the same origin. If I used `localStorage`, logging in as operator in tab 2 would overwrite the admin token in tab 1. Each of these three tabs is completely isolated."

*Tab 1 → log in as `viewer@gmail.com` / `viewer.demo`.*
*Tab 2 → log in as `operator@gmail.com` / `operator.demo`.*
*Tab 3 → log in as `admin@gmail.com` / `admin.test`.*

"Viewer's JWT contains read-only scopes: `production:read`, `quality:read`, `intelligence:read`, `incidents:read`, `alerts:read`. On the Incidents page — no Assign or transition buttons visible. On the Simulator — all send buttons are disabled with a tooltip saying 'Requires operator or admin role'. The UI gates are driven entirely by the scopes in the JWT, decoded on the frontend — not by an extra API call."

*Switch to operator tab.*

"Operator adds `production:write`, `quality:write`, `incidents:write`. They can run the Simulator, change incident states, submit inspection results. They cannot access Alert Rules — that requires the `alerts:manage` scope. Notice the Alerts item is hidden from the sidebar entirely for this role."

*Switch to admin tab.*

"Admin has all scopes including `alerts:manage`, `users:manage`, and `system:configure`. Full access.

The token is signed with HS256 using the JWT_SECRET_KEY environment variable shared across all services. If a user is logged out, the token's `jti` claim is written to Redis with a TTL matching the remaining token lifetime. Services check this blocklist on every protected request — revoked tokens are rejected even before they expire."

> **Anticipated question:** *"Why not validate the JWT in NGINX and inject headers, so services don't need to do it?"*
>
> **Answer:** "That would work and is a valid alternative. I chose service-level validation because it keeps each service independently deployable — you can deploy a service directly without routing through NGINX in development or testing, and auth still works. It also means a misconfigured NGINX cannot accidentally bypass auth. The tradeoff is that the JWT secret must be distributed to all six services rather than to NGINX alone."

---

## 13:30–15:00 — Scalability, Monitoring, AI Usage, Conclusion

*Open `localhost:3001` — Grafana.*

**Say:**

"Every service exposes a `/metrics` endpoint in Prometheus format. Prometheus scrapes all six services every 15 seconds. Grafana visualises request rates, error rates, database pool utilisation, and RabbitMQ queue depths. In production, rising queue depth on a consumer is an early warning that the consumer is falling behind — you can scale it before messages start timing out into the dead-letter queue.

On scalability — every service is stateless. All persistent state lives in Postgres, Redis, or RabbitMQ, not in the application process. If I need to handle more machine events, I add replicas of Service 1. Redis Pub/Sub ensures all replicas fan out to SSE clients. If OEE computation is slow under load, I scale Service 3 independently. The database per service principle is what makes this safe — each service's database scales with that service alone, not as a shared bottleneck.

On AI usage: I used Claude Code as a development assistant throughout. It accelerated implementation — the protobuf definitions, the three-tier retry queue topology, the Alembic migration files. Every architectural decision — why the transactional outbox, why gRPC for that specific call, why three retry tiers, why service-level JWT validation — those were my own decisions, made by understanding the trade-offs. AI wrote code faster; it did not design the system.

To conclude: Shop Floor demonstrates six independent microservices with three distinct communication patterns — REST, asynchronous RabbitMQ with transactional outbox, and synchronous gRPC — a production-grade resilience pattern in the circuit breaker, database isolation enforced at the credential level, role-based access control validated inside each service, and a containerised deployment that works identically from a single Docker Compose command and is fully described in Kubernetes manifests. Thank you."

---

## Quick Reference: Anticipated Questions

| Question | Answer |
|---|---|
| Why microservices? | Independent deployability, independent scaling, failure isolation. A bug in quality service does not bring down incident tracking. |
| What is OEE? | Availability × Performance × Quality. Availability = RunTime / PPT. Performance = (pieces × idealCycleTime) / RunTime. Quality = goodPieces / totalPieces. |
| What is the transactional outbox? | Write domain event and business row in one ACID transaction. Relay publishes to RabbitMQ separately. Eliminates the dual-write race where a crash between DB write and broker publish loses the event. |
| What if RabbitMQ goes down? | Outbox rows stay PENDING. The relay retries on restart. No events are lost because they are durably stored in Postgres before the relay attempts publication. |
| What is at-least-once delivery? | RabbitMQ may redeliver a message after a consumer crash. The `processed_events` table (TEXT primary key = event_id) ensures each event is acted on exactly once. |
| Why not Kafka? | RabbitMQ provides TTL retry queues, dead-letter, and routing by key out of the box. Kafka suits high-volume log-structured replay scenarios — overkill for this domain. |
| Circuit breaker thresholds? | S3→S1 gRPC: 5 failures, 30-second recovery, 5-second call timeout. S5→webhook: 3 failures, 60-second recovery. |
| Why JWT and not sessions? | JWT is stateless — each service decodes it locally with no database lookup. Sessions require a central store on every request. Logout handled with a Redis `jti` blocklist. |
| sessionStorage vs localStorage? | sessionStorage is per tab, cleared on close. localStorage is shared across all tabs. We need per-tab isolation so three different users can be logged in simultaneously. |
| Does NGINX validate the JWT? | No — NGINX is a pure reverse proxy with IP-based rate limiting. JWT validation happens inside each service via the `fp_auth` library. |
| What is the gRPC fallback? | There is no separate REST fallback call. The gRPC function returns `None` on failure. OEE is computed with partial data and the response includes `data_quality: PARTIAL`. |
| Readiness vs liveness probe? | Readiness: pod is ready for traffic (migration complete). Liveness: pod is still alive. Failed readiness → removed from load balancer. Failed liveness → container restarted. |
| How did you use AI? | Implementation acceleration. All architectural decisions were my own. |

---

## Pre-Demo Checklist (5 minutes before)

```bash
# 1. Confirm all containers healthy — every service should show "(healthy)" or "Up"
docker compose ps

# 2. Confirm seed data exists
docker exec -i sf_postgres psql -U postgres -d incident_db -c "SELECT COUNT(*) FROM incidents;"
docker exec -i sf_postgres psql -U postgres -d production_db -c "SELECT COUNT(*) FROM machines;"
# If either returns 0, run: python3 scripts/seed_demo.py

# 3. Set up Terminal A: circuit breaker log watcher
docker compose logs intelligence-service --follow 2>&1 | grep -i "circuit\|OPEN\|CLOSED\|HALF\|gRPC"

# 4. Set up Terminal B: container event stream (for self-healing demo)
docker events --filter event=start --filter event=die \
  --format "{{.Time}} {{.Actor.Attributes.name}}: {{.Action}}"

# 5. Keep Terminal C ready (blank) for:
#    docker compose stop production-service    ← circuit breaker trigger
#    docker compose start production-service   ← circuit breaker recovery
#    docker kill $(docker compose ps -q auth-service)  ← self-healing trigger

# 6. Pre-open browser tabs (do NOT log in yet — do that live during the demo)
#    Tab 1: localhost         → will log in as viewer
#    Tab 2: localhost         → will log in as operator
#    Tab 3: localhost         → will log in as admin  ← START HERE
#    Tab 4: localhost/live    → Command Centre SSE demo
#    Tab 5: localhost:3001    → Grafana (admin/admin)

# 7. Quick smoke test: log in as admin, check Dashboard loads KPIs, check Incidents has data
```

---

## Credentials

| Role | Email | Password |
|---|---|---|
| Admin | admin@gmail.com | admin.test |
| Operator | operator@gmail.com | operator.demo |
| Viewer | viewer@gmail.com | viewer.demo |

---

*Kolla Aaditya Shasidhar · 2025sl93012*
