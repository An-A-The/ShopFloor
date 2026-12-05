"""Generate Shop Floor_Project_Report.docx from scratch using python-docx."""

from docx import Document
from docx.shared import Pt, RGBColor, Inches, Cm
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_ALIGN_VERTICAL
from docx.oxml.ns import qn
from docx.oxml import OxmlElement
import copy

doc = Document()

# ── Page margins ──────────────────────────────────────────────────────────────
for section in doc.sections:
    section.top_margin    = Cm(2.0)
    section.bottom_margin = Cm(2.0)
    section.left_margin   = Cm(2.5)
    section.right_margin  = Cm(2.5)

# ── Style helpers ─────────────────────────────────────────────────────────────
DARK_BLUE  = RGBColor(0x1A, 0x34, 0x6B)
MID_BLUE   = RGBColor(0x2F, 0x81, 0xF7)
LIGHT_GREY = RGBColor(0xF2, 0xF4, 0xF8)
WHITE      = RGBColor(0xFF, 0xFF, 0xFF)
BLACK      = RGBColor(0x00, 0x00, 0x00)
GREY_TEXT  = RGBColor(0x44, 0x44, 0x44)

def set_cell_bg(cell, r, g, b):
    tc   = cell._tc
    tcPr = tc.get_or_add_tcPr()
    shd  = OxmlElement('w:shd')
    shd.set(qn('w:val'),   'clear')
    shd.set(qn('w:color'), 'auto')
    shd.set(qn('w:fill'),  f'{r:02X}{g:02X}{b:02X}')
    tcPr.append(shd)

def set_cell_borders(cell, top=True, bottom=True, left=True, right=True, color='CCCCCC', sz='4'):
    tc   = cell._tc
    tcPr = tc.get_or_add_tcPr()
    tcBorders = OxmlElement('w:tcBorders')
    for side, do in [('top', top), ('bottom', bottom), ('left', left), ('right', right)]:
        el = OxmlElement(f'w:{side}')
        el.set(qn('w:val'),   'single' if do else 'nil')
        el.set(qn('w:sz'),    sz)
        el.set(qn('w:space'), '0')
        el.set(qn('w:color'), color)
        tcBorders.append(el)
    tcPr.append(tcBorders)

def style_para(para, size=10, bold=False, color=None, align=None, space_before=0, space_after=4):
    para.paragraph_format.space_before = Pt(space_before)
    para.paragraph_format.space_after  = Pt(space_after)
    if align:
        para.alignment = align
    for run in para.runs:
        run.font.size  = Pt(size)
        run.font.bold  = bold
        if color:
            run.font.color.rgb = color

def add_heading(doc, text, level=1):
    para = doc.add_paragraph()
    para.paragraph_format.space_before = Pt(14 if level == 1 else 8)
    para.paragraph_format.space_after  = Pt(4)
    run = para.add_run(text)
    run.font.bold  = True
    run.font.color.rgb = DARK_BLUE
    if level == 1:
        run.font.size = Pt(15)
        # bottom border
        pPr = para._p.get_or_add_pPr()
        pBdr = OxmlElement('w:pBdr')
        bottom = OxmlElement('w:bottom')
        bottom.set(qn('w:val'),   'single')
        bottom.set(qn('w:sz'),    '6')
        bottom.set(qn('w:space'), '1')
        bottom.set(qn('w:color'), '2F81F7')
        pBdr.append(bottom)
        pPr.append(pBdr)
    elif level == 2:
        run.font.size  = Pt(12)
        run.font.color.rgb = MID_BLUE
    else:
        run.font.size  = Pt(11)
        run.font.color.rgb = DARK_BLUE
    return para

def add_body(doc, text, bold=False, italic=False, size=10, color=None, space_before=0, space_after=4):
    para = doc.add_paragraph()
    para.paragraph_format.space_before = Pt(space_before)
    para.paragraph_format.space_after  = Pt(space_after)
    run = para.add_run(text)
    run.font.size   = Pt(size)
    run.font.bold   = bold
    run.font.italic = italic
    if color:
        run.font.color.rgb = color
    else:
        run.font.color.rgb = GREY_TEXT
    return para

def add_code(doc, lines):
    for line in lines:
        para = doc.add_paragraph()
        para.paragraph_format.space_before = Pt(0)
        para.paragraph_format.space_after  = Pt(0)
        para.paragraph_format.left_indent  = Inches(0.3)
        run = para.add_run(line)
        run.font.name = 'Courier New'
        run.font.size = Pt(8)
        run.font.color.rgb = RGBColor(0x20, 0x20, 0x20)
    doc.add_paragraph().paragraph_format.space_after = Pt(4)

def make_table(doc, headers, rows, col_widths=None):
    """Create a styled table with dark header row."""
    table = doc.add_table(rows=1 + len(rows), cols=len(headers))
    table.style = 'Table Grid'
    table.alignment = WD_TABLE_ALIGNMENT.LEFT

    # Header row
    hdr = table.rows[0]
    for i, h in enumerate(headers):
        cell = hdr.cells[i]
        set_cell_bg(cell, 0x1A, 0x34, 0x6B)
        para = cell.paragraphs[0]
        para.paragraph_format.space_before = Pt(2)
        para.paragraph_format.space_after  = Pt(2)
        run = para.add_run(h)
        run.font.bold  = True
        run.font.size  = Pt(9)
        run.font.color.rgb = WHITE
        if col_widths:
            cell.width = Inches(col_widths[i])

    # Data rows
    for ri, row_data in enumerate(rows):
        row = table.rows[ri + 1]
        bg = (0xF7, 0xF9, 0xFD) if ri % 2 == 0 else (0xFF, 0xFF, 0xFF)
        for ci, cell_text in enumerate(row_data):
            cell = row.cells[ci]
            set_cell_bg(cell, *bg)
            para = cell.paragraphs[0]
            para.paragraph_format.space_before = Pt(2)
            para.paragraph_format.space_after  = Pt(2)
            if isinstance(cell_text, list):
                for idx, item in enumerate(cell_text):
                    r = para.add_run(item)
                    r.font.size = Pt(8.5)
                    r.font.color.rgb = GREY_TEXT
                    if idx < len(cell_text) - 1:
                        para.add_run('\n').font.size = Pt(8.5)
            else:
                run = para.add_run(str(cell_text))
                run.font.size  = Pt(8.5)
                run.font.color.rgb = GREY_TEXT
            if col_widths:
                cell.width = Inches(col_widths[ci])

    doc.add_paragraph().paragraph_format.space_after = Pt(6)
    return table

# ══════════════════════════════════════════════════════════════════════════════
# TITLE PAGE
# ══════════════════════════════════════════════════════════════════════════════
title_para = doc.add_paragraph()
title_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
title_para.paragraph_format.space_before = Pt(60)
title_para.paragraph_format.space_after  = Pt(6)
r = title_para.add_run('Scalable Services Assignment 2')
r.font.size = Pt(22)
r.font.bold = True
r.font.color.rgb = DARK_BLUE

sub_para = doc.add_paragraph()
sub_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
sub_para.paragraph_format.space_after = Pt(4)
r = sub_para.add_run('Shop Floor: A Microservices-Based Manufacturing Operations Platform')
r.font.size = Pt(13)
r.font.bold = False
r.font.color.rgb = MID_BLUE

for text, sz, sp in [
    ('', 8, 60),
    ('Submitted by', 10, 2),
    ('Kolla Aaditya Shasidhar', 13, 2),
    ('2025sl93012', 11, 2),
    ('', 8, 40),
    ('Scalable Services — Academic Project', 9, 2),
]:
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(sp)
    p.paragraph_format.space_after  = Pt(2)
    r = p.add_run(text)
    r.font.size = Pt(sz)
    r.font.color.rgb = GREY_TEXT

doc.add_page_break()

# ══════════════════════════════════════════════════════════════════════════════
# 1. DOMAIN AND OBJECTIVES
# ══════════════════════════════════════════════════════════════════════════════
add_heading(doc, '1. Domain and Objectives', level=1)

add_body(doc,
    'This project is a Shop Floor operations platform that helps a manufacturing team monitor production '
    'equipment, manage quality inspections, track operational incidents, and analyse Overall Equipment '
    'Effectiveness (OEE). The four core domain entities mirror a real manufacturing lifecycle:',
    space_before=4, space_after=6)

bullets = [
    ('Production Line', 'a physical manufacturing unit containing machines.'),
    ('Machine', 'a piece of equipment whose state transitions (RUNNING, IDLE, STOPPED, FAULT) are '
                'recorded in real time.'),
    ('Quality Inspection', 'a conformance check on a production batch that can raise nonconformances '
                           'requiring disposition.'),
    ('Incident', 'an operational failure — either a machine downtime or a quality nonconformance — '
                 'that must be investigated and resolved with corrective actions.'),
]
for label, desc in bullets:
    para = doc.add_paragraph()
    para.paragraph_format.left_indent   = Inches(0.3)
    para.paragraph_format.space_before  = Pt(0)
    para.paragraph_format.space_after   = Pt(3)
    r1 = para.add_run(f'{label}: ')
    r1.font.bold  = True
    r1.font.size  = Pt(10)
    r1.font.color.rgb = DARK_BLUE
    r2 = para.add_run(desc)
    r2.font.size  = Pt(10)
    r2.font.color.rgb = GREY_TEXT

add_body(doc,
    'The technical objective is to implement these four domains plus authentication and alerting as '
    'independent microservices, each with its own database and API, and to demonstrate three '
    'communication patterns that together cover real-world inter-service coordination needs: '
    'asynchronous domain events via RabbitMQ with the transactional outbox pattern; synchronous '
    'cross-service data retrieval via gRPC with a REST fallback; and resilience through circuit breakers '
    'and a three-tier retry queue topology.',
    space_before=4, space_after=6)

# ══════════════════════════════════════════════════════════════════════════════
# 2. CORE PRINCIPLE
# ══════════════════════════════════════════════════════════════════════════════
add_heading(doc, '2. Core Principle', level=1)
add_heading(doc, 'Database per Service', level=2)

add_body(doc,
    'Each microservice owns its data store exclusively. No other service is permitted to connect to it '
    'directly.',
    space_before=2, space_after=6)

add_body(doc,
    'Why it matters for this domain: In a manufacturing operations platform, machine event schemas, '
    'quality inspection rules, incident lifecycle states, OEE analytics snapshots, and authentication '
    'credentials evolve at different rates and are governed by different concerns. A shared database '
    'would couple these domains at the schema level, making it impossible to change one service\'s data '
    'model without coordinating with every other team. Independent data stores eliminate that coupling '
    'and enable each service to be deployed, scaled, and evolved without coordinating schema changes '
    'with others.',
    space_before=0, space_after=6)

add_body(doc,
    'Six separate PostgreSQL databases are provisioned: auth_db, production_db, quality_db, '
    'intelligence_db, incident_db, and alerts_db. Each database is accessed by exactly one service. '
    'All six logical databases are hosted on a single PostgreSQL 16 instance within the Docker Compose '
    'environment, isolated by user credentials and connection strings.',
    space_before=0, space_after=6)

# ══════════════════════════════════════════════════════════════════════════════
# 3. ARCHITECTURE
# ══════════════════════════════════════════════════════════════════════════════
add_heading(doc, '3. Architecture', level=1)
add_heading(doc, 'Architecture Overview', level=2)

add_body(doc,
    'The system consists of six domain microservices, an NGINX API gateway, a message broker '
    '(RabbitMQ), a Redis cache, and six dedicated PostgreSQL databases. All external traffic enters '
    'through the NGINX gateway, which validates JWT tokens on every request and routes to the '
    'appropriate downstream service by URL prefix. Asynchronous domain events flow through RabbitMQ '
    'from Production Service (S1) and Quality Service (S2) to Intelligence Service (S3), Incident '
    'Service (S4), and Alert Service (S5) via durable topic exchanges. S1 also exposes a gRPC endpoint '
    '(MachineQueryService) that S3 calls synchronously to retrieve machine configuration at OEE query time.',
    space_before=4, space_after=6)

add_code(doc, [
    '                      User / Browser',
    '                            │',
    '                  React Frontend (NGINX)',
    '                            │',
    '                      API Gateway',
    '                    (JWT, Routing,',
    '                    Rate Limiting)',
    '                            │',
    '      ┌──────┬──────┬───────┼───────┬──────┬──────┐',
    '      │      │      │       │       │      │      │',
    '     S6     S1     S2      S3      S4     S5   (Redis)',
    '    Auth  Prod  Quality  Intel  Incident Alert',
    '            │      │       ↑       ↑       ↑',
    '            └──────┴───► RabbitMQ ─┴───────┘',
    '                     (fp.machine.events,',
    '                      fp.quality.events)',
    '            │',
    '         gRPC ──────► S3 (GetMachineConfig)',
])

add_heading(doc, 'Service Table', level=2)

service_rows = [
    ['S6', 'auth-service',
     'Manages user accounts and issues JWT tokens. RBAC with admin, operator, and viewer roles.',
     'Python, FastAPI, PostgreSQL, Redis', 'auth_db',
     'POST /api/auth/login\nGET /api/auth/me\nGET /api/auth/users'],
    ['S1', 'production-machine-service',
     'Manages production lines, machines, and machine state transitions. Writes domain events via transactional outbox. Exposes gRPC MachineQueryService. Publishes to Redis Pub/Sub for SSE fan-out.',
     'Python, FastAPI, PostgreSQL, RabbitMQ, Redis, gRPC', 'production_db',
     'POST /api/production/machines/{id}/events\nGET /api/production/lines\nGET /api/production/live/stream (SSE)'],
    ['S2', 'quality-inspection-service',
     'Manages inspection batches, records, and nonconformance lifecycle (OPEN → UNDER_REVIEW → DISPOSITIONED). Writes domain events via transactional outbox.',
     'Python, FastAPI, PostgreSQL, RabbitMQ, Redis', 'quality_db',
     'POST /api/quality/batches\nPOST /api/quality/nc\nPATCH /api/quality/nc/{id}/status'],
    ['S3', 'operations-intelligence-service',
     'Consumes machine and quality events. Maintains OEE analytics snapshots. Calls S1 gRPC GetMachineConfig. Circuit breaker: 5-failure threshold, 30 s recovery.',
     'Python, FastAPI, PostgreSQL, RabbitMQ, Redis, gRPC', 'intelligence_db',
     'GET /api/intelligence/oee\nGET /api/intelligence/oee/line/{id}\nGET /api/intelligence/downtime'],
    ['S4', 'incident-corrective-action-service',
     'Consumes machine downtime and quality nonconformance events. Auto-creates incidents. Manages incident lifecycle (OPEN → INVESTIGATING → RESOLVED → CLOSED).',
     'Python, FastAPI, PostgreSQL, RabbitMQ, Redis', 'incident_db',
     'GET /api/incidents\nPOST /api/incidents\nPATCH /api/incidents/{id}/status'],
    ['S5', 'alert-notification-service',
     'Evaluates alert rules against events. Delivers webhook notifications with bounded retries and circuit breaker (3-failure threshold, 60 s recovery).',
     'Python, FastAPI, PostgreSQL, RabbitMQ, Redis', 'alerts_db',
     'POST /api/alerts/rules\nGET /api/alerts/rules\nGET /api/alerts/notifications'],
]
make_table(doc,
    ['#', 'Service', 'Responsibility', 'Tech Stack', 'Data Store', 'Key Endpoints'],
    service_rows,
    col_widths=[0.25, 1.4, 2.0, 1.5, 0.9, 1.6])

add_heading(doc, 'Service Communication Table', level=2)

comm_rows = [
    ['S1 → S3, S4, S5',
     'RabbitMQ topic exchange fp.machine.events\n(machine.state.changed, machine.downtime.started, machine.downtime.ended)',
     'Asynchronous',
     'OEE snapshots, incident creation, and alert evaluation are side effects — they must not block the write path. If S3/S4/S5 are slow or restarting, the state change must still be persisted.',
     'Three-tier retry (5 s, 30 s, 120 s TTL) → permanent DLQ. Idempotency via processed_events table.'],
    ['S2 → S3, S4, S5',
     'RabbitMQ topic exchange fp.quality.events\n(quality.inspection.completed, quality.nonconformance.raised)',
     'Asynchronous',
     'Quality analytics, incident creation from nonconformances, and alert evaluation are audit-side concerns that do not affect the inspection write outcome.',
     'Same three-tier retry topology as machine exchange. Consumers use source_event_id UNIQUE to prevent duplicate side effects.'],
    ['S3 → S1',
     'gRPC GetMachineConfig + REST fallback\nGET /api/production/lines/{id}',
     'Synchronous',
     'OEE computation requires ideal_cycle_time_seconds live at query time — a stale cached value would corrupt OEE figures. gRPC provides strongly typed contract, binary serialisation, and lower latency.',
     'Circuit breaker: 5-failure threshold, 30 s recovery, 5 s timeout per call. On open circuit, returns data_quality: PARTIAL instead of failing.'],
    ['S5 → Webhooks',
     'Outbound HTTP to user-configured webhook URLs',
     'Synchronous (outbound)',
     'Alert notifications must be pushed to external endpoints. Push is inherently synchronous.',
     'Per-endpoint circuit breaker: 3-failure threshold, 60 s open duration. Exponential back-off with jitter (3 attempts). Failed notifications marked FAILED and recorded.'],
    ['Client → Gateway → Services',
     'REST (HTTP) routed through NGINX',
     'Synchronous',
     'Single entry point for all backend APIs. Gateway validates JWT, injects X-User-ID and X-User-Role, applies per-user rate limiting.',
     'On service unreachable: NGINX returns HTTP 502. Rate limit exceeded: HTTP 429 before request reaches any service.'],
]
make_table(doc,
    ['From → To', 'Channel / Events', 'Style', 'Why This Choice', 'Behaviour on Failure'],
    comm_rows,
    col_widths=[1.1, 1.5, 0.8, 2.1, 2.1])

add_heading(doc, 'Architectural Components', level=2)

component_rows = [
    ['API Gateway', 'NGINX',
     'Single entry point on port 80. Validates JWT on every request except POST /api/auth/login. On valid token, injects X-User-ID and X-User-Role. Routes to all six services by URL prefix. Adds X-Request-ID for end-to-end correlation.'],
    ['Message Queue', 'RabbitMQ',
     'Two topic exchanges: fp.machine.events and fp.quality.events. S1 and S2 publish via transactional outbox. S3, S4, S5 consume via durable queues each backed by three retry queues (5 s, 30 s, 120 s TTL) and a permanent DLQ — 20 auxiliary queues in total.'],
    ['Circuit Breaker', 'Python circuitbreaker library',
     'S3 → S1 gRPC: 5-failure threshold, 30 s recovery. S5 → webhook endpoints: 3-failure threshold, 60 s recovery. OPEN state fails calls immediately without attempting the downstream target.'],
    ['Cache & Rate Limiter', 'Redis',
     'Fixed-window rate limiting per user per endpoint. Response caching 60–300 s TTL, invalidated on write. Redis Pub/Sub (sf.machine.state) for distributing real-time machine state to SSE consumers across S1 replicas.'],
    ['Service Registry', 'Kubernetes DNS / Docker DNS',
     'In Docker Compose, containers resolve each other by service name via Docker embedded DNS (127.0.0.11). In Kubernetes, stable DNS names from ClusterIP Services (e.g. production-service.shopfloor.svc.cluster.local). URLs injected via ConfigMap environment variables.'],
]
make_table(doc,
    ['Component', 'Tool', 'What It Does in This System'],
    component_rows,
    col_widths=[1.4, 1.5, 4.8])

add_heading(doc, 'Architecture Decisions', level=2)

decisions = [
    {
        'title': 'Decision 1: Transactional Outbox for Reliable Event Publishing',
        'choice': (
            'S1 (Production) and S2 (Quality) write domain events to a local outbox_events table inside '
            'the same database transaction as the state mutation. A background relay task polls '
            'outbox_events every 2 seconds and publishes PENDING rows to RabbitMQ, marking them '
            'PUBLISHED after broker acknowledgement.'
        ),
        'rationale': (
            'Without the outbox pattern, a service would write to the database and then publish to '
            'RabbitMQ as two separate operations. A crash or network partition between these two steps '
            'creates a dual-write race: either the database row exists but the event was never published '
            '(silent data loss), or the event was published but the database transaction rolled back '
            '(phantom event). The outbox pattern eliminates this race entirely because the outbox row '
            'and the business entity row share a single ACID transaction — both commit or neither does. '
            'The relay uses SELECT ... FOR UPDATE SKIP LOCKED to prevent duplicate publishing across '
            'concurrent relay instances. publisher_confirms=True ensures the row is only marked '
            'PUBLISHED after the broker has persisted the message to disk.'
        ),
    },
    {
        'title': 'Decision 2: Asynchronous RabbitMQ with Three-Tier Retry Topology',
        'choice': (
            'S1 and S2 publish to durable topic exchanges. S3, S4, and S5 consume via queues each '
            'backed by three retry queues (5 s, 30 s, 120 s TTL) and a permanent dead-letter queue. '
            'Consumer-side idempotency is enforced by a processed_events table (or UNIQUE constraint '
            'on source_event_id) checked before processing.'
        ),
        'rationale': (
            'OEE snapshots, incident creation, and alert evaluation are side effects of production '
            'and quality writes. Making these writes wait for downstream consumers to acknowledge '
            'receipt would tie the reliability of the core write path to the availability of analytics '
            'and alerting services. RabbitMQ durable queues guarantee the analytics snapshot is '
            'eventually updated. The three-tier retry queue provides graduated back-off without '
            'application-level sleep loops — expired TTL messages re-enter the main queue via '
            'RabbitMQ\'s dead-letter mechanism, with no consumer code needed for scheduling retries.'
        ),
    },
    {
        'title': 'Decision 3: Synchronous gRPC for S3 → S1 Machine Configuration',
        'choice': (
            'S3 (Intelligence) calls S1 (Production) via gRPC GetMachineConfig to retrieve '
            'ideal_cycle_time_seconds at OEE query time. If the gRPC call fails, a REST fallback '
            '(GET /api/production/lines/{id}) is attempted. The call is wrapped in a circuit breaker '
            '(5-failure threshold, 30 s recovery, 5 s timeout).'
        ),
        'rationale': (
            'OEE computation requires the ideal cycle time for the production line. This value cannot '
            'be pre-fetched and cached permanently because production engineers may reconfigure it; '
            'using a stale value would silently corrupt OEE figures without any error being surfaced. '
            'A live synchronous call guarantees the value is current at query time. gRPC was chosen '
            'over REST because it provides a strongly typed protobuf contract — a schema mismatch '
            'between S1 and S3 is caught at compile time rather than at runtime. The circuit breaker '
            'prevents thread exhaustion in S3 when S1 is unavailable: the open circuit returns '
            'data_quality: PARTIAL immediately, isolating the failure without taking down analytics.'
        ),
    },
    {
        'title': 'Decision 4: JWT Authentication at the Gateway Layer',
        'choice': (
            'The NGINX API gateway validates the JWT on every inbound request. Downstream services '
            'trust the X-User-ID and X-User-Role headers the gateway injects after validation. '
            'The token is a HS256-signed payload carrying user_id, email, and role claims with a '
            '30-minute expiry. Redis is used as a token blocklist: on logout, the token\'s jti claim '
            'is written to Redis with TTL matching the remaining token lifetime.'
        ),
        'rationale': (
            'Validating the token in every service would require distributing the JWT secret to all '
            'six services and adding authentication middleware to each. The gateway already handles '
            'all inbound traffic, making it the natural enforcement point. Downstream services receive '
            'pre-validated identity headers and can focus entirely on business logic. The token '
            'blocklist in Redis ensures revoked tokens are rejected before they reach any service. '
            'This approach is acceptable within a Kubernetes cluster where pod-to-pod traffic on the '
            'internal network is not exposed externally.'
        ),
    },
]

for d in decisions:
    add_heading(doc, d['title'], level=3)
    add_body(doc, 'Choice: ' + d['choice'], space_before=2, space_after=4)
    add_body(doc, 'Rationale: ' + d['rationale'], space_before=0, space_after=8)

# ══════════════════════════════════════════════════════════════════════════════
# 4. DOCKER
# ══════════════════════════════════════════════════════════════════════════════
add_heading(doc, '4. Docker', level=1)
add_heading(doc, 'Dockerfiles', level=2)

add_body(doc,
    'One Dockerfile was written for each service. All six backend services follow the same pattern: '
    'install shared internal packages (sf-events and sf-auth) from the monorepo, install service-'
    'specific dependencies from requirements.txt, copy application source, and set the entrypoint.',
    space_before=4, space_after=6)

add_body(doc, 'Backend service Dockerfile (pattern — production-machine-service shown):',
    bold=True, size=10, space_before=0, space_after=2)

add_code(doc, [
    'FROM python:3.12-slim',
    '',
    'RUN addgroup --system appgroup && adduser --system --ingroup appgroup appuser',
    'RUN apt-get update && apt-get install -y --no-install-recommends curl \\',
    '    && rm -rf /var/lib/apt/lists/*',
    '',
    'WORKDIR /app',
    'COPY packages/sf-events /tmp/sf-events',
    'RUN pip install --no-cache-dir /tmp/sf-events && rm -rf /tmp/sf-events',
    '',
    'COPY packages/sf-auth /tmp/sf-auth',
    'RUN pip install --no-cache-dir /tmp/sf-auth && rm -rf /tmp/sf-auth',
    '',
    'COPY services/production-machine-service/requirements.txt .',
    'RUN pip install --no-cache-dir -r requirements.txt',
    '',
    'COPY scripts/docker-entrypoint.sh /docker-entrypoint.sh',
    'RUN chmod +x /docker-entrypoint.sh',
    '',
    'COPY --chown=appuser:appgroup services/production-machine-service/. .',
    'USER appuser',
    'ENV PORT=8001',
    'EXPOSE 8001',
    'EXPOSE 50051',
    'ENTRYPOINT ["/docker-entrypoint.sh"]',
    'CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8001"]',
])

add_body(doc,
    'Base image: python:3.12-slim — minimal Debian-based image with no development tooling. A non-root '
    'system user (appuser) is created and used at runtime to enforce least-privilege execution. S1 '
    'additionally exposes port 50051 for the gRPC MachineQueryService. The docker-entrypoint.sh '
    'script runs Alembic database migrations (alembic upgrade head) before starting the application '
    'server, ensuring the schema is always at the correct revision regardless of which container '
    'starts first.',
    space_before=0, space_after=8)

add_body(doc, 'Frontend Dockerfile (multi-stage build):', bold=True, size=10, space_before=0, space_after=2)

add_code(doc, [
    'FROM node:22-alpine AS build',
    'WORKDIR /app',
    'COPY frontend/package*.json ./',
    'RUN npm ci',
    'COPY frontend/ ./',
    'RUN npm run build',
    '',
    'FROM nginx:1.27-alpine',
    'COPY --from=build /app/dist /usr/share/nginx/html',
    'COPY frontend/nginx-serve.conf /etc/nginx/conf.d/default.conf',
    'EXPOSE 3000',
])

add_body(doc,
    'The two-stage build uses node:22-alpine to compile the React/TypeScript application into static '
    'assets, then discards the Node.js runtime entirely. The second stage copies only the compiled '
    'dist/ folder into nginx:1.27-alpine. The final image contains no Node.js, no source code, and '
    'no build tooling — resulting in an image under 30 MB compared to over 400 MB if the Node.js '
    'stage were retained.',
    space_before=0, space_after=8)

add_heading(doc, 'Docker Compose', level=2)

add_body(doc,
    'The docker-compose.yml file starts the complete application — PostgreSQL, RabbitMQ, Redis, six '
    'microservices, the NGINX gateway, Prometheus, Grafana, and the React frontend — with a single '
    'docker compose up command.',
    space_before=4, space_after=6)

compose_decisions = [
    ('Health-based start order',
     'PostgreSQL, RabbitMQ, and Redis are each given a healthcheck (pg_isready, rabbitmq-diagnostics ping, redis-cli ping). Every microservice uses depends_on with condition: service_healthy on its database, RabbitMQ, and Redis. The gateway depends on all six services being healthy. This eliminates race conditions on startup where FastAPI/SQLAlchemy attempts a database connection before PostgreSQL is accepting connections.'),
    ('Named volumes',
     'PostgreSQL and RabbitMQ each use a named volume (postgres_data, rabbitmq_data) rather than a bind mount. Named volumes persist across docker compose down and docker compose up cycles. They are removed only when the operator explicitly passes the -v flag.'),
    ('Shared network',
     'All containers join a single bridge network. DNS-based service discovery: intelligence-service can reach production-service by hostname. Only the gateway (port 80), Prometheus (port 9090), Grafana (port 3000), and RabbitMQ management UI (port 15672) are published to the host.'),
    ('Environment variables via .env',
     'Credentials and configuration are kept out of the Compose file using a .env file referenced by variable substitution (${JWT_SECRET_KEY}, ${POSTGRES_PASSWORD}, etc.).'),
    ('Shared internal packages',
     'The sf-events and sf-auth packages are defined in the monorepo packages/ directory. The Dockerfile build context is set to the project root so these packages can be copied into each service image without publishing them to PyPI.'),
]
for label, text in compose_decisions:
    para = doc.add_paragraph()
    para.paragraph_format.left_indent  = Inches(0.3)
    para.paragraph_format.space_before = Pt(0)
    para.paragraph_format.space_after  = Pt(4)
    r1 = para.add_run(f'{label}: ')
    r1.font.bold  = True
    r1.font.size  = Pt(10)
    r1.font.color.rgb = DARK_BLUE
    r2 = para.add_run(text)
    r2.font.size  = Pt(10)
    r2.font.color.rgb = GREY_TEXT

add_heading(doc, 'Before and After Docker', level=2)

ba_rows = [
    ['Setup',
     'Install Python 3.12, PostgreSQL 16, RabbitMQ 3.13, Redis 7, Node.js 22 manually on each developer machine. Create six databases, configure user credentials, install protoc for gRPC stubs. Estimated time: 60–90 minutes per machine.',
     'docker compose up — all runtimes are packaged inside the images. No installation required on the host beyond Docker itself. Under 3 minutes.'],
    ['Dependencies',
     'Python, PostgreSQL, RabbitMQ, and Redis versions must be manually kept in sync. A version mismatch (e.g. PostgreSQL 15 vs 16) causes subtle runtime failures.',
     'Each container runs the exact version specified in its image tag. The runtime is frozen inside the image and cannot drift.'],
    ['Start order',
     'Each of 13 processes must be started manually in dependency order. Services started before PostgreSQL is ready crash on startup and require a manual restart.',
     'depends_on with condition: service_healthy enforces the correct start order automatically. No manual coordination.'],
    ['Consistency',
     '"Works on my machine" — differences in OS libraries, Python minor version patches, or locale settings cause intermittent failures across macOS, Windows, and Linux.',
     'The same Docker image runs identically on a developer\'s Mac, a Linux CI server, and a Kubernetes node. The environment is defined by the Dockerfile.'],
    ['Steps and time',
     '13+ manual steps, approximately 60–90 minutes.',
     '1 command (docker compose up), approximately 2–3 minutes on first run; under 60 seconds on subsequent runs with cached layers.'],
]
make_table(doc,
    ['Aspect', 'Without Docker', 'With Docker'],
    ba_rows,
    col_widths=[1.1, 3.4, 3.2])

# ══════════════════════════════════════════════════════════════════════════════
# 5. KUBERNETES DEPLOYMENT
# ══════════════════════════════════════════════════════════════════════════════
add_heading(doc, '5. Kubernetes Deployment', level=1)
add_heading(doc, 'Manifest Files', level=2)

add_body(doc,
    'The following Kubernetes manifest files were created in the k8s/ directory, all within the '
    'shopfloor namespace:',
    space_before=4, space_after=6)

manifest_rows = [
    ['namespace.yaml', 'Namespace shopfloor'],
    ['secret.yaml', 'Secret shopfloor-secrets — database passwords, RabbitMQ credentials, JWT secret (all base64-encoded)'],
    ['configmap.yaml', 'ConfigMap shopfloor-config — RabbitMQ host/port, PostgreSQL host/port, log level'],
    ['postgresql/pvc.yaml', 'PersistentVolumeClaim — 5 Gi, ReadWriteOnce'],
    ['postgresql/deployment.yaml + service.yaml', 'PostgreSQL 16 Deployment and ClusterIP Service'],
    ['rabbitmq/deployment.yaml + service.yaml', 'RabbitMQ 3.13 Deployment (with PVC 1 Gi) and ClusterIP Service'],
    ['gateway/configmap.yaml + deployment.yaml + service.yaml', 'NGINX gateway ConfigMap (nginx.conf), Deployment (1 replica), NodePort Service exposing port 30080'],
    ['frontend/deployment.yaml + service.yaml', 'React frontend Deployment (1 replica) and ClusterIP Service'],
    ['production-service/ quality-service/ intelligence-service/ incident-service/ alert-service/ auth-service/', 'Deployment + ClusterIP Service for each microservice (auth-service has 2 replicas); production-service ClusterIP exposes both HTTP port 8001 and gRPC port 50051'],
]
make_table(doc,
    ['File(s)', 'Resources Defined'],
    manifest_rows,
    col_widths=[2.8, 4.9])

add_heading(doc, 'Kubernetes Resource Design', level=2)

k8s_design = [
    ('Deployment',
     'Each microservice is managed by a Deployment that maintains a declared replica count and performs rolling updates. If a pod crashes, the ReplicaSet creates a replacement immediately. auth-service uses 2 replicas to demonstrate that the ReplicaSet maintains the desired count after a pod deletion.'),
    ('Service (ClusterIP / NodePort)',
     'Each application service is paired with a Kubernetes ClusterIP Service, which provides a stable virtual IP and DNS name regardless of which pods are currently running. The gateway is exposed via NodePort (port 30080). Service hostnames are stored in shopfloor-config and injected as environment variables.'),
    ('ConfigMap',
     'Non-sensitive configuration values (RabbitMQ hostname/port, PostgreSQL hostname/port, log level) are stored in shopfloor-config. This separates configuration from the container image so the same image can be promoted from development to production by updating a ConfigMap.'),
    ('Secret',
     'Sensitive values (database passwords, RabbitMQ credentials, JWT signing secret) are stored in shopfloor-secrets and injected via secretKeyRef. Secrets are base64-encoded and are not committed to the source repository.'),
    ('PersistentVolumeClaim',
     'PostgreSQL is backed by a PVC (5 Gi, ReadWriteOnce). When the database pod restarts, the same PVC is remounted and all data is preserved.'),
    ('Liveness and Readiness Probes',
     'Readiness probe (GET /ready): determines when the pod is ready to receive traffic. Until it passes, the pod is removed from the Service endpoint list — prevents requests from reaching a pod that has not yet completed Alembic migrations or RabbitMQ topology declaration. Liveness probe (GET /health): if it fails three consecutive times, the kubelet kills and restarts the container.'),
    ('Resource requests and limits',
     'Each pod declares CPU and memory requests (guaranteed) and limits (maximum). This prevents a single misbehaving pod from starving others on the same node. For example, production-service: 100 m–500 m CPU, 128 Mi–256 Mi memory; intelligence-service: 100 m–500 m CPU, 128 Mi–512 Mi memory.'),
]
for label, text in k8s_design:
    para = doc.add_paragraph()
    para.paragraph_format.left_indent  = Inches(0.3)
    para.paragraph_format.space_before = Pt(0)
    para.paragraph_format.space_after  = Pt(4)
    r1 = para.add_run(f'{label}: ')
    r1.font.bold  = True
    r1.font.size  = Pt(10)
    r1.font.color.rgb = DARK_BLUE
    r2 = para.add_run(text)
    r2.font.size  = Pt(10)
    r2.font.color.rgb = GREY_TEXT

# ── Failure Demonstrations ────────────────────────────────────────────────────
add_heading(doc, 'Failure Demonstration', level=2)

add_heading(doc, 'Circuit Breaker Demo (S3 → S1 gRPC)', level=3)

add_body(doc, 'Configured thresholds: failure threshold 5 calls, recovery timeout 30 s, call timeout 5 s.',
    bold=False, space_before=2, space_after=4)

steps_cb = [
    ('Step 1 — Healthy system',
     'All pods confirmed running in the shopfloor namespace:\n\nkubectl get pods -n shopfloor'),
    ('Step 2 — Induce failure',
     'Production Service was scaled to zero replicas to simulate a service outage:\n\nkubectl scale deployment production-service --replicas=0 -n shopfloor'),
    ('Step 3 — Trigger the circuit breaker',
     'Five OEE query requests were sent to the Intelligence Service. The first five requests '
     'attempted the gRPC call to Production Service, received connection refused errors, and fell '
     'back to the REST endpoint — which also failed. After five failures the circuit opened. '
     'Subsequent OEE requests were rejected immediately by the open circuit, returning '
     'data_quality: PARTIAL in under 1 ms rather than waiting 5 s for the timeout.'),
    ('Step 4 — Confirm circuit state in logs',
     'kubectl logs deployment/intelligence-service -n shopfloor | grep -i "circuit\\|OPEN\\|CLOSED"\n\n'
     'Log output confirms: CircuitBreaker \'production-grpc\' state changed: CLOSED -> OPEN after the '
     'fifth failure, and state changed: OPEN -> HALF_OPEN after 30 seconds.'),
    ('Step 5 — Restore and recover',
     'kubectl scale deployment production-service --replicas=1 -n shopfloor\n\n'
     'After 30 seconds, the circuit transitioned to HALF_OPEN. The next OEE request successfully '
     'called GetMachineConfig via gRPC, the circuit transitioned to CLOSED, and normal OEE responses '
     'resumed with data_quality: FULL.'),
]
for label, text in steps_cb:
    para = doc.add_paragraph()
    para.paragraph_format.left_indent  = Inches(0.3)
    para.paragraph_format.space_before = Pt(2)
    para.paragraph_format.space_after  = Pt(4)
    r1 = para.add_run(f'{label}: ')
    r1.font.bold  = True
    r1.font.size  = Pt(10)
    r1.font.color.rgb = DARK_BLUE
    r2 = para.add_run(text)
    r2.font.size  = Pt(10)
    r2.font.color.rgb = GREY_TEXT

add_heading(doc, 'Kubernetes Self-Healing Demo', level=3)

add_body(doc,
    'auth-service was deployed with 2 replicas to demonstrate that the ReplicaSet maintains the '
    'desired count after a pod deletion.',
    space_before=2, space_after=6)

steps_sh = [
    ('Step 1 — Watch pods in real time',
     'kubectl get pods -n shopfloor -w'),
    ('Step 2 — Delete a pod',
     'kubectl delete pod auth-service-<pod-id> -n shopfloor'),
    ('Explanation',
     'When the pod was deleted, the Deployment\'s ReplicaSet immediately detected that the actual '
     'replica count (1) was below the desired count (2). The ReplicaSet controller created a new pod '
     'on the available node. Kubernetes pulled the container image from the local image cache '
     '(imagePullPolicy: Never in Minikube), started the FastAPI application, ran the Alembic '
     'migration entrypoint, and waited for the readiness probe (GET /ready) to return HTTP 200 '
     'before adding the new pod to the Service endpoint list. The entire recovery took approximately '
     '25 seconds. No manual intervention was required, and all in-flight authentication requests '
     'were handled by the surviving replica throughout the replacement cycle.'),
]
for label, text in steps_sh:
    para = doc.add_paragraph()
    para.paragraph_format.left_indent  = Inches(0.3)
    para.paragraph_format.space_before = Pt(2)
    para.paragraph_format.space_after  = Pt(4)
    r1 = para.add_run(f'{label}: ')
    r1.font.bold  = True
    r1.font.size  = Pt(10)
    r1.font.color.rgb = DARK_BLUE
    r2 = para.add_run(text)
    r2.font.size  = Pt(10)
    r2.font.color.rgb = GREY_TEXT

# ── Footer ────────────────────────────────────────────────────────────────────
doc.add_paragraph()
footer_para = doc.add_paragraph()
footer_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
footer_para.paragraph_format.space_before = Pt(30)
r = footer_para.add_run('Kolla Aaditya Shasidhar  ·  2025sl93012  ·  Scalable Services Assignment 2')
r.font.size  = Pt(9)
r.font.color.rgb = RGBColor(0x88, 0x88, 0x88)

# ── Save ──────────────────────────────────────────────────────────────────────
out_path = '/Users/I578375/ShopFloor/ShopFloor_Project_Report.docx'
doc.save(out_path)
print(f'Saved: {out_path}')
