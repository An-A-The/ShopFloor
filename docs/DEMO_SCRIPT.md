# Shop Floor — Demonstration Script
**Kolla Aaditya Shasidhar · 2025sl93012 · Scalable Services**

---

## Timing Overview

| Time | Section |
|---|---|
| 00:00–01:30 | Open the app live, explain the domain |
| 01:30–03:30 | Architecture — six services, six databases |
| 03:30–06:30 | UI walkthrough — every page, every service |
| 06:30–09:00 | Fire events live — watch three communication patterns |
| 09:00–10:30 | Circuit breaker — break S1, watch S3 degrade gracefully |
| 10:30–12:00 | Docker health checks, self-healing live demo, K8s manifests |
| 12:00–13:30 | JWT decoded live, three roles, multi-tab isolation |
| 13:30–15:00 | Scalability, monitoring, AI usage, closing |

> Anticipated questions are in **blockquotes**. Do NOT read them aloud — they are your backup answers if she asks. The *italics* are stage directions for you only.

---

## Before You Begin — Set Up Your Environment

Do this the moment you sit down, before anyone is watching.

**Three terminal windows open:**

```bash
# Terminal A — circuit breaker log watcher (keep running the whole demo)
cd ~/ShopFloor
docker compose logs intelligence-service --follow 2>&1 | grep -i "circuit\|OPEN\|CLOSED\|HALF\|gRPC"

# Terminal B — container event stream (for self-healing demo)
docker events --filter event=start --filter event=die \
  --format "{{.Time}} {{.Actor.Attributes.name}}: {{.Action}}"

# Terminal C — blank, ready for commands
```

**Five browser tabs open (don't log in yet):**
- Tab 1: `localhost` — will log in as viewer
- Tab 2: `localhost` — will log in as operator
- Tab 3: `localhost` — will log in as **admin** ← start presenting from here
- Tab 4: `localhost/live` — Live Command Centre
- Tab 5: `localhost:3001` — Grafana

**Log in on Tab 3 as admin right before you begin:** `admin@gmail.com` / `admin.test`

---

## 00:00–01:30 — The Problem

*You are on Tab 3. Admin is logged in. The Dashboard is showing.*

**[SEE on screen]** A dashboard with KPI numbers — OEE %, downtime hours, active incidents.

**[SAY]**

"Good morning ma'am. I'll start with the application running rather than slides.

Shop Floor is a manufacturing operations platform. A factory has production lines, each with machines. Those machines change state continuously — running, idle, stopped, or in fault. When a machine faults, it creates unplanned downtime. Quality teams run inspection batches on output — if they find defects they raise nonconformances. All of this needs to be tracked, analysed, and alerted on.

The architectural challenge is that these concerns are independent. The quality team doesn't care about OEE formulas. The incident team doesn't care about inspection schemas. If I build this as a single application, one team's deployment breaks everyone else. So I decomposed it into six microservices — and those six microservices are all running right now on my machine."

---

## 01:30–03:30 — Architecture: Six Services, Six Databases

*Still on the Dashboard.*

**[SAY]**

"One sentence per service:

Service 1 — **Production Machine Service** — owns production lines and machines. Port 8001. Service 2 — **Quality Inspection Service** — owns batches and inspection records. Port 8002. Service 3 — **Operations Intelligence Service** — computes OEE from events it receives. Port 8003. Service 4 — **Incident Service** — creates incident tickets automatically from the same events. Port 8004. Service 5 — **Alert Service** — evaluates configurable rules against events and fires webhook notifications. Port 8005. Service 6 — **Auth Service** — manages users and issues JWTs. Port 8006.

All six run as Docker containers alongside Postgres, RabbitMQ, Redis, an NGINX gateway, Prometheus, and Grafana. Single command to start everything: `docker compose up`.

The most important architectural decision: **every service has its own database**. Not its own table — its own logical Postgres database with its own dedicated username and password.

`auth_db` — `production_db` — `quality_db` — `intelligence_db` — `incident_db` — `alerts_db`

Service 3 physically cannot connect to `production_db` because it doesn't have the password. This isn't a naming convention — it's enforced at the credential level. Services can only access each other's data through APIs or events."

> **Anticipated: "Why isolated databases if they're all in the same Postgres instance?"**
> "The physical location is a deployment detail. I could move each database to its own Postgres instance with zero application code changes — the connection strings are environment variables. For this academic deployment, one instance with six isolated logical databases is pragmatic."

> **Anticipated: "Why a whole separate auth service?"**
> "Auth has its own domain — users, roles, token lifecycle — that evolves independently. If I embed it in the production service, a production schema migration could break login. Keeping it separate means I can scale it independently or swap it for an OAuth provider without touching anything else."

---

## 03:30–06:30 — UI Walkthrough: Every Page, Every Service

### Dashboard — `localhost/dashboard`

**[SEE on screen]** Four KPI tiles: OEE %, downtime hours, active incidents, quality rate. Below: a list of recent incidents and production line statuses.

**[SAY]** "These KPIs come from two different services. OEE percentage and downtime hours are from Service 3 — the Intelligence Service. Incident count is from Service 4. The dashboard makes separate API calls to both, routed through the NGINX gateway."

---

### Production Lines — click **Production** in the sidebar

**[SEE on screen]** A table of production lines. Each row shows line name, plant ID, date created.

**[DO]** Click on any production line row.

**[SEE on screen]** A detail page showing the machines on that line. Each machine has a status badge — RUNNING / IDLE / STOPPED / FAULT — and a downtime history table.

**[SAY]** "This is Service 1. The status badges are the last known machine state. When a machine changes state, two things happen in a single database transaction: the state record is updated AND an outbox event row is written. I'll show that event propagation in a minute."

---

### Quality — click **Quality** → **Inspection Batches**

**[SEE on screen]** A table of inspection batches. Columns: Work Order ID, Status (OPEN / CLOSED), inspected count, nonconformances count, date.

**[DO]** Click on any batch row.

**[SEE on screen]** Inspection records inside that batch. If there are nonconformances, they appear below with severity badges: OBSERVATION / MINOR / MAJOR / CRITICAL.

**[SAY]** "Service 2. A batch is opened for a work order. Quality technicians submit inspection records against it. If they find defects, they raise nonconformances. The nonconformance lifecycle — OPEN, UNDER REVIEW, DISPOSITIONED — lives entirely in Service 2."

---

### Intelligence / OEE — click **Intelligence** → **OEE Dashboard**

**[SEE on screen]** OEE percentage gauge, Availability / Performance / Quality breakdown, trend chart.

**[SAY]** "Service 3. OEE is the standard manufacturing KPI — Overall Equipment Effectiveness. It is Availability times Performance times Quality.

- **Availability** = actual run time ÷ planned production time
- **Performance** = pieces produced × ideal cycle time ÷ run time
- **Quality** = good pieces ÷ total pieces

To compute Performance, Service 3 needs the **ideal cycle time** for each machine. That value lives in Service 1's database, which Service 3 cannot query directly. So it makes a **synchronous gRPC call** to Service 1 to fetch it. I'll break that gRPC call intentionally in the circuit breaker demo."

> **Anticipated: "Why gRPC and not REST for that call?"**
> "gRPC uses protobuf — a strongly typed binary contract defined in a `.proto` file shared by both services. If the message schema goes out of sync, it fails at compile time, not runtime. It also runs over HTTP/2, multiplexing requests over a single connection with lower latency for intra-service calls."

---

### Incidents — click **Incidents**

**[SEE on screen]** A list of incident tickets. Each has: title, type (MACHINE_DOWNTIME or QUALITY_NC), severity (LOW/MEDIUM/HIGH/CRITICAL), status badge (OPEN / INVESTIGATING / RESOLVED / CLOSED), created date.

**[DO]** Click on any open incident.

**[SEE on screen]** Incident detail page. Shows:
- Title, type, severity, current status
- **Assign** button (top right) — assigns the incident to the current user
- Status transition buttons — e.g. **"Move to Investigating"**
- **Corrective Actions** section at the bottom — a table of action items with status and a **Complete** button per row
- **+ Add** button to add a new corrective action

**[SAY]** "Service 4. Incidents are created automatically — nobody types them in. When Service 1 publishes a machine downtime event, Service 4 receives it from RabbitMQ and creates the ticket. I can assign it, transition its status, and manage corrective actions. Every status change is immutably recorded in an audit trail."

---

### Live Command Centre — click **Live** in the sidebar

**[SEE on screen]** A real-time feed. Each entry shows: timestamp, machine name, event type, new state. Status indicator at the top says **Connected**.

**[SAY]** "This page holds an open Server-Sent Events connection — a persistent HTTP stream — to Service 1. The connection stays alive as long as the tab is open.

The real-time fan-out works through **Redis Pub/Sub**. When any replica of Service 1 processes a state change, it publishes to a Redis channel called `sf.machine.state`. All replicas subscribe and push to their connected clients. If I scale Service 1 to ten replicas, every browser tab stays in sync regardless of which replica it's connected to."

---

## 06:30–09:00 — Fire Events Live: Three Communication Patterns

*Go to Simulator page (sidebar). Keep the Live Command Centre open in Tab 4 and the Incidents list visible in another tab.*

**[SEE on screen on the Simulator page]** Two dropdowns at the top: Production Line, then Machine. Below: a grid of event buttons.

### Pattern 1 — REST (synchronous, request-response)

**[DO]** Click the Production Line dropdown. Select any line. The Machine dropdown populates. Select any machine.

**[SAY]** "Selecting a line and machine is a REST GET request to Service 1 routed through the NGINX gateway. The gateway applies rate limiting — 30 requests per minute per IP — then proxies to Service 1. Service 1 reads the Authorization header, decodes the JWT, checks the `production:write` scope, and returns the machine list. That is REST — synchronous, one request gets one response."

---

### Pattern 2 — Async via Transactional Outbox + RabbitMQ

**[DO]** With a machine selected, click the **"Downtime Started"** button.

**[SEE on screen]** A success response appears. Switch to the Incidents tab — a new incident ticket appeared automatically within about 5 seconds.

**[SAY]** "Watch what happened under the hood.

Service 1 executed **one database transaction** that wrote two rows at once:
1. The machine event record into `machine_events`
2. An outbox row into `outbox_events` with status PENDING

Both rows commit together or neither commits. This is the **Transactional Outbox Pattern**. It solves a fundamental problem: if I wrote to the database and *then* published to RabbitMQ as two separate operations, a crash between them permanently loses the event. With the outbox, the event is durably stored alongside the business row.

A background relay task runs every two seconds. It queries `outbox_events` using `SELECT FOR UPDATE SKIP LOCKED` — that prevents duplicate publishing if multiple relay instances race — picks up PENDING rows, and publishes them to RabbitMQ using publisher confirms. Only after RabbitMQ acknowledges receipt does the row get marked PUBLISHED.

Service 4 is subscribed to the `fp.machine.events` RabbitMQ exchange with the routing key `machine.downtime.started`. It received that message, checked the event ID against a `processed_events` deduplication table, and created that incident."

**[DO]** Switch to Tab 4 — Live Command Centre. The state change also appeared in the real-time feed.

"The same event triggered both outcomes — incident creation by Service 4 and the Live feed update — from a single RabbitMQ message."

> **Anticipated: "What if Service 4 is down when the event publishes?"**
> "RabbitMQ holds the message in a durable queue. When Service 4 restarts it consumes from where it left off. If processing itself fails, the consumer rejects the message and I have a three-tier retry topology: 5-second TTL queue, then 30-second, then 120-second. After all three tiers it lands in a permanent dead-letter queue. That gives Service 4 a 155-second recovery window before giving up."

> **Anticipated: "Why not Kafka?"**
> "RabbitMQ gives me routing by event type, TTL retry queues, and dead-letter queues out of the box. Kafka is better suited for high-throughput log-structured streams where consumers need to replay from arbitrary offsets. The retry topology I need would require additional infrastructure on top of Kafka. For this scale of manufacturing events, RabbitMQ is the right tool."

---

### Pattern 3 — gRPC (synchronous, binary contract)

"The third pattern fires every time the OEE dashboard loads. Service 3 calls Service 1's gRPC endpoint `MachineQueryService.GetMachineConfig` to get the ideal cycle time for each machine. I'll make it visible in the next section by breaking it."

---

## 09:00–10:30 — Circuit Breaker: Break S1, Watch S3 Degrade Gracefully

*Terminal A is running the log watcher. Terminal C is blank.*

**[DO — Terminal C]**
```bash
docker compose stop production-service
```

**[SAY]** "Service 1 — the Production Machine Service — is now down. I'll make five requests to the OEE dashboard. I'm adding a cache-busting parameter each time so each request actually hits Service 3 and doesn't serve from Redis cache."

**[DO — browser address bar, one at a time]**
```
localhost/intelligence/oee?_=1
localhost/intelligence/oee?_=2
localhost/intelligence/oee?_=3
localhost/intelligence/oee?_=4
localhost/intelligence/oee?_=5
```

**[SAY]** "Each request triggers a gRPC call from Service 3 to Service 1 — which is now refusing connections. The circuit breaker inside Service 3 is counting these failures. After five consecutive failures it opens the circuit."

**[SEE in Terminal A]**
```
Circuit 'S1_gRPC' → open (failures=5)
```

**[DO]** Load `localhost/intelligence/oee?_=6`

**[SAY]** "That loaded instantly — no 5-second timeout. The open circuit returns `None` immediately without touching the network. Look at the response — it shows `data_quality: PARTIAL`. Service 3 is completely healthy. Every other endpoint — downtime analytics, machine history — is fully functional. Only the ideal-cycle-time sub-metric is degraded.

Without the circuit breaker, each of those six requests would hold a thread for the full 5-second gRPC timeout. Under concurrent load that exhausts the thread pool and Service 3 itself goes down — cascading failure. The circuit breaks that chain."

**[DO — Terminal C, do this immediately, before waiting]**
```bash
docker compose start production-service
```

**[SAY]** "I'm bringing Service 1 back. After 30 seconds the circuit enters HALF-OPEN — it allows one test probe through."

*Wait 30 seconds.*

**[DO]** Load `localhost/intelligence/oee?_=7`

**[SEE in Terminal A]**
```
Circuit 'S1_gRPC' → half-open (probing)
Circuit 'S1_gRPC' → closed (recovered)
```

"Probe succeeded. Circuit closed. Full OEE restored."

> **Anticipated: "Why not just catch the exception?"**
> "A try-catch still waits the full 5-second timeout before the exception is raised. The circuit breaker's key property is that an OPEN circuit fails in microseconds — it doesn't touch the network at all. It is a resource protection mechanism, not error handling."

---

## 10:30–12:00 — Docker Health Checks, Self-Healing, Kubernetes

*Open `docker-compose.yml` in the editor.*

**[SAY]** "The entire system starts with `docker compose up`. The startup order is non-trivial — Postgres must be ready before services run Alembic migrations; RabbitMQ must be ready before the outbox relay starts. I enforce this with health checks.

Every database runs `pg_isready`. RabbitMQ runs `rabbitmq-diagnostics ping`. Redis runs `redis-cli ping`. Every service uses `depends_on: condition: service_healthy`. The gateway waits on all six services. Zero manual coordination — the first `docker compose up` starts everything in the correct order automatically."

---

### Self-Healing — Live Demo

*Terminal B is already running the Docker events stream. Terminal C is ready.*

**[DO — Terminal C]**
```bash
docker kill $(docker compose ps -q auth-service)
```

**[SEE in Terminal B]** Within 1–2 seconds:
```
13:24:05 shopfloor-auth-service-1: die
13:24:07 shopfloor-auth-service-1: start
```

**[SAY]** "I sent SIGKILL to the auth-service container — a hard process crash, not a graceful shutdown. Watch Terminal B.

Docker detected the unclean exit. Because every service in this Compose file has `restart: unless-stopped`, the daemon automatically schedules a restart — not because I typed a command, because the restart policy is enforced by the daemon. Within about 15 seconds the container is back up, FastAPI has started, and the health check is passing again. No human intervened.

This is the same concept as Kubernetes self-healing. The difference in Kubernetes is two things: multiple replicas so traffic flows to the surviving pod during the restart window, and the readiness probe gates traffic so a restarting pod never receives a request until it passes the health check."

---

### Kubernetes Manifests

*Open [k8s/auth-service/deployment.yaml](k8s/auth-service/deployment.yaml) in the editor.*

**[SEE on screen]** A YAML file. Point to these specific lines as you speak:

**[SAY]** "Line 9 — `replicas: 2`. Two pods always running in a cluster. The ReplicaSet controller continuously reconciles actual state against desired state. One pod disappears — a replacement is scheduled in seconds while the surviving pod takes all traffic.

Lines 53–59 — the **readiness probe**. It calls `/ready` on port 8006. The service entrypoint runs Alembic database migrations before starting FastAPI. `/ready` only returns 200 after migrations complete. No request ever reaches a pod that hasn't finished migrating.

Lines 46–51 — the **liveness probe**. It calls `/health`. Three consecutive failures and Kubernetes restarts the container. No alert, no pager, no human.

Every one of the six services has this identical two-probe pattern. The Docker Compose environment is what's running now. These manifests describe the same six services and deploy them to any cluster with `kubectl apply -k k8s/`. The architecture is production-ready."

> **Anticipated: "Why Kubernetes if Docker Compose already works?"**
> "Compose is a single-host tool. If the machine fails, everything fails. Kubernetes runs across a cluster — a failed node reschedules its pods onto healthy nodes automatically. Compose also has no rolling update strategy — updating a service takes it down. Kubernetes rolling updates start new pods before terminating old ones. Zero-downtime deployments."

---

## 12:00–13:30 — JWT Live Decode, Three Roles, Multi-Tab Isolation

### How JWT Authentication Works — Decode It Live

*You are on Tab 3, logged in as admin. Open browser DevTools: right-click anywhere → Inspect → Console tab.*

**[DO — type this in the Console]**
```javascript
sessionStorage.getItem('fp_token')
```

**[SEE]** A long string starting with `eyJ...` — that is the JWT token.

**[SAY]** "When I logged in, the Auth Service validated my email and password, generated this token, and returned it. The frontend stores it in `sessionStorage` — not `localStorage`. The difference matters: `sessionStorage` is per browser tab, isolated from every other tab. `localStorage` is shared across all tabs on the same origin. If I used `localStorage`, logging in as operator in Tab 2 would overwrite the admin token in Tab 3. Each of these tabs is completely isolated.

Let me decode this token."

**[DO]** Copy that token. Open a new tab, go to `jwt.io`. Paste the token in the Encoded box on the left.

**[SEE on screen — the Decoded section on the right]** Something like:
```json
{
  "sub": "some-uuid",
  "email": "admin@gmail.com",
  "role": "admin",
  "scopes": [
    "production:read", "production:write",
    "quality:read", "quality:write",
    "intelligence:read",
    "incidents:read", "incidents:write",
    "alerts:read", "alerts:manage",
    "users:manage", "system:configure"
  ],
  "exp": 1234567890
}
```

**[SAY]** "Three things to point out. First — `role: admin`. Second — the `scopes` array — these are the specific permissions this token grants. The NGINX gateway does not validate this token at all. NGINX is a pure reverse proxy with IP-based rate limiting. JWT validation happens inside each individual service. When a request arrives at Service 1, the `fp_auth` library — a shared package — extracts the token from the Authorization header, decodes it with the shared `JWT_SECRET_KEY`, and verifies the required scope is in this array. Every service validates independently.

Third — `exp` — the expiry timestamp. If I log this user out, the token's `jti` claim gets written to Redis with a TTL matching the remaining lifetime. Services check this Redis blocklist on every request — the token is rejected even before it expires."

---

### Role Demonstration — Three Tabs Simultaneously

**[DO]** Tab 1 → `localhost` → log in as `viewer@gmail.com` / `viewer.demo`

*Go to Incidents, click any incident.*

**[SEE on screen]** No Assign button. No transition buttons. No Add Corrective Action. The incident is read-only.

*Go to Simulator.*

**[SEE on screen]** All event buttons are greyed out with a tooltip: *"Requires operator or admin role".*

**[SAY]** "Viewer. The JWT for this account contains only read scopes. The UI decodes those scopes from the token on the frontend — no extra API call — and hides or disables every write action."

---

**[DO]** Tab 2 → `localhost` → log in as `operator@gmail.com` / `operator.demo`

*Go to Incidents, click any open incident.*

**[SEE on screen]** Assign button visible. Status transition button visible (e.g. "Move to Investigating"). Corrective Actions section shows "+ Add" button and "Complete" buttons on each row.

*Go to Simulator.*

**[SEE on screen]** All event buttons are active and clickable.

*Click the Alerts item in the sidebar.*

**[SEE on screen]** Alerts item is not in the sidebar at all for operator.

**[SAY]** "Operator adds `production:write`, `quality:write`, `incidents:write`. They can run the Simulator, transition incidents, manage corrective actions. Alert Rules requires the `alerts:manage` scope — which operator doesn't have — so the sidebar item doesn't even render."

---

**[DO]** Tab 3 → admin tab → sidebar → Alert Rules

**[SEE on screen]** Alert Rules page. Table of rules, "+ New Rule" button, Delete buttons, Active toggles.

**[DO]** Click **+ New Rule**.

**[SEE on screen]** A modal/drawer with these fields:
- **Template** buttons: Machine Fault, Unplanned Downtime, Quality Failure, Custom
- **Rule Name** — text field
- **Description** — text field
- **Event Type** — text field (e.g. `machine.state.changed`)
- **Condition Key** — text field (e.g. `new_state`)
- **Condition Value** — text field (e.g. `FAULT`)
- **Webhook URL** — text field

**[DO]** Click the **Machine Fault** template button.

**[SEE]** Event Type, Condition Key, Condition Value auto-fill with the values for a machine fault alert.

**[SAY]** "Admin has full access including `alerts:manage`. Alert rules are configurable — I pick the event type to watch for, optionally filter by a specific field value, and provide a webhook URL. When Service 5 receives a matching event from RabbitMQ, it fires an HTTP POST to that URL.

This is the same `fp_auth` library scope check in Service 5 — a request to create a rule is rejected with 403 if the token doesn't carry `alerts:manage`. The backend enforces it even if someone bypassed the frontend."

**[DO]** Close the modal without saving.

---

> **Anticipated: "Why not validate the JWT in NGINX once and inject headers?"**
> "That's a valid alternative — centralised gateway auth. I chose service-level validation because each service is independently deployable: in development or testing I can call a service directly without routing through NGINX and auth still works. It also means a misconfigured NGINX cannot accidentally bypass auth. The tradeoff is the JWT secret must be distributed to all six services rather than to NGINX alone."

---

## 13:30–15:00 — Scalability, Monitoring, AI Usage, Closing

**[DO]** Tab 5 → `localhost:3001` → Grafana → login: `admin` / `admin`

**[SEE on screen]** Dashboards showing request rates, error rates per service, database pool utilisation.

**[SAY]** "Every service exposes a `/metrics` Prometheus endpoint. Prometheus scrapes all six every 15 seconds. Grafana visualises them here.

In production, rising RabbitMQ queue depth on a consumer is the early warning that it's falling behind — you scale the consumer before messages start timing out into the dead-letter queue.

On **scalability** — every service is stateless. All persistent state lives in Postgres, Redis, or RabbitMQ, not in the application process. Need to handle more machine events? Add replicas of Service 1. Redis Pub/Sub ensures all replicas fan out to SSE clients. Need faster OEE computation? Scale Service 3 independently. Database per service is what makes this safe — each service's database scales with that service alone, not as a shared bottleneck.

On **AI usage**: I used Claude Code throughout as a development assistant. It accelerated implementation — protobuf definitions, the three-tier retry queue topology, Alembic migration files. Every architectural decision — why the transactional outbox, why gRPC for that specific call, why three retry tiers, why service-level JWT validation — those were my own decisions, made by understanding the trade-offs. AI wrote code faster; it did not design the system.

To conclude: Shop Floor demonstrates six independent microservices with three distinct communication patterns — REST, asynchronous RabbitMQ with transactional outbox, and synchronous gRPC — a production-grade resilience pattern in the circuit breaker, database isolation enforced at the credential level, role-based access control validated inside each service, and a containerised deployment that works identically from a single Docker Compose command and is fully described in Kubernetes manifests. Thank you."

---

## Quick Reference: Every Anticipated Question

| Question | Answer |
|---|---|
| Why microservices? | Independent deployability, independent scaling, failure isolation. A bug in quality service does not bring down incident tracking. |
| What is OEE? | Availability × Performance × Quality. Availability = RunTime ÷ PlannedProductionTime. Performance = (pieces × idealCycleTime) ÷ RunTime. Quality = goodPieces ÷ totalPieces. |
| What is the transactional outbox? | Write domain event and business row in one ACID transaction. A relay publishes to RabbitMQ separately. Eliminates the race where a crash between DB write and broker publish loses the event permanently. |
| What if RabbitMQ goes down? | Outbox rows stay PENDING. The relay retries on restart. Events are durably stored in Postgres before the relay even tries to publish. |
| What is at-least-once delivery? | RabbitMQ may redeliver a message after a consumer crash. The `processed_events` table (event_id as primary key) ensures each event is acted on exactly once. |
| Why not Kafka? | RabbitMQ provides TTL retry queues, dead-letter, and routing by event type out of the box. Kafka suits high-volume log-structured replay scenarios. For this domain, RabbitMQ is the right tool. |
| What is gRPC? | A strongly typed binary protocol using protobuf. Schema mismatches fail at compile time. Runs over HTTP/2 — lower latency than REST for intra-service calls. |
| What is the gRPC fallback? | There is no REST fallback. The function returns `None`. OEE is computed with partial data and the response includes `data_quality: PARTIAL`. |
| Circuit breaker thresholds? | S3→S1 gRPC: 5 failures, 30-second recovery, 5-second call timeout. |
| Why JWT and not sessions? | JWT is stateless — each service decodes it locally with no database lookup. Sessions require a central store on every request. Logout handled with a Redis `jti` blocklist. |
| Does NGINX validate the JWT? | No. NGINX is a pure reverse proxy with IP rate limiting. JWT validation happens inside each service via the shared `fp_auth` library. |
| sessionStorage vs localStorage? | sessionStorage is per tab, cleared on close. localStorage is shared across all tabs. We use sessionStorage so three different users can be logged in simultaneously across tabs. |
| Readiness vs liveness probe? | Readiness: pod ready for traffic (Alembic migrations complete). Liveness: pod still alive. Failed readiness → removed from load balancer. Failed liveness → container restarted. |
| Why Kubernetes if Compose works? | Compose is single-host. Kubernetes runs across a cluster, reschedules pods on node failure, and supports zero-downtime rolling updates. The K8s manifests show the architecture is production-ready. |
| How did you use AI? | Implementation acceleration — protobuf definitions, retry topology, migration files. All architectural decisions were my own. |

---

## Credentials

| Role | Email | Password | What they can do |
|---|---|---|---|
| Admin | admin@gmail.com | admin.test | Everything — including Alert Rules |
| Operator | operator@gmail.com | operator.demo | Simulator, incidents, production, quality — no Alerts |
| Viewer | viewer@gmail.com | viewer.demo | Read-only everything — no buttons work |

---

*Kolla Aaditya Shasidhar · 2025sl93012*
