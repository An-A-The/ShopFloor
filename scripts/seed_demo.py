#!/usr/bin/env python3
"""
FactoryPulse Demo Data Seed
============================
Creates a consistent fictional factory across all 6 microservice databases.
Safe to run multiple times — every record uses a fixed UUID/key and ON CONFLICT DO NOTHING.

Factory: NovaTech Industries — Wolfsburg Plant
  2 production lines, 6 machines, 7 days of historical events.
  OEE target: ~58% Line Alpha, ~53% Line Beta (industry-realistic).

Usage — inside Docker (recommended):
  docker compose exec -T production-service python3 - < scripts/seed_demo.py

Usage — from host (requires asyncpg: pip install asyncpg):
  python3 scripts/seed_demo.py --host localhost
"""

import asyncio
import sys
from datetime import datetime, timezone, timedelta

try:
    import asyncpg
except ImportError:
    print("ERROR: asyncpg not installed. Inside Docker run via:")
    print("  docker compose exec -T production-service python3 - < scripts/seed_demo.py")
    sys.exit(1)

# ─── Connection host ───────────────────────────────────────────────────────────
HOST = "postgres"
if "--host" in sys.argv:
    idx = sys.argv.index("--host")
    HOST = sys.argv[idx + 1]

AUTH_DSN  = f"postgresql://auth_user:auth_pass@{HOST}:5432/auth_db"
PROD_DSN  = f"postgresql://production_user:prod_pass@{HOST}:5432/production_db"
QUAL_DSN  = f"postgresql://quality_user:quality_pass@{HOST}:5432/quality_db"
INTEL_DSN = f"postgresql://intelligence_user:intel_pass@{HOST}:5432/intelligence_db"
INCID_DSN = f"postgresql://incident_user:incident_pass@{HOST}:5432/incident_db"
ALERT_DSN = f"postgresql://alert_user:alert_pass@{HOST}:5432/alerts_db"

# ─── Fixed IDs ────────────────────────────────────────────────────────────────
# UUID hex chars: 0-9 and a-f only.  Scheme: 00000000-0000-0000-{group}-{seq}
# group  00   = plant/lines/machines/shifts
# group  01   = machine events (today's shift)
# group  02   = downtime periods (S1)
# group  03   = work orders (S2)
# group  04   = inspection batches (S2 + history refs)
# group  05   = inspection records (S2)
# group  06   = nonconformance records (S2)
# group  07   = intel downtime records (S3)  IDT1-5 today; IDT6+ historical
# group  08   = production counts (S3)       PC1-6 today; PC7+ historical
# group  09   = quality-event UUIDs          PC_EVT1-6 today; 7+ historical
# group  0a   = incidents (S4)
# group  0b   = corrective actions (S4)
# group  0c   = audit history (S4)
# group  0d   = alert rules (S5)
# group  0e   = alert notifications (S5)
# group  000f = machine severity config (S1)
# group  0010 = auth demo users (S0)
# group  0011 = historical source event refs (intel/incident projections)

PLANT    = "00000000-0000-0000-0000-000000000001"
L_ALPHA  = "00000000-0000-0000-0000-000000000010"
L_BETA   = "00000000-0000-0000-0000-000000000020"

# Machines
MA1 = "00000000-0000-0000-0000-000000000100"  # Spot Welder SW-01     ICT=25s
MA2 = "00000000-0000-0000-0000-000000000200"  # Conveyor Transfer CT-A ICT=15s
MA3 = "00000000-0000-0000-0000-000000000300"  # Vision System VS-A    ICT=10s
MB1 = "00000000-0000-0000-0000-000000000400"  # CNC Lathe L-01        ICT=90s
MB2 = "00000000-0000-0000-0000-000000000500"  # Milling Centre MC-01  ICT=120s
MB3 = "00000000-0000-0000-0000-000000000600"  # CMM Probe Station     ICT=60s

# Shifts
SH1 = "00000000-0000-0000-0000-000000001000"
SH2 = "00000000-0000-0000-0000-000000002000"
SH3 = "00000000-0000-0000-0000-000000003000"

# Machine events (today's shift)
E01 = "00000000-0000-0000-0001-000000000001"  # MA1 IDLE→RUNNING  T-8h
E02 = "00000000-0000-0000-0001-000000000002"  # MA1 RUNNING→FAULT T-7h
E03 = "00000000-0000-0000-0001-000000000003"  # MA1 FAULT→RUNNING T-5.5h
E04 = "00000000-0000-0000-0001-000000000004"  # MA1 RUNNING→STOPPED T-4h
E05 = "00000000-0000-0000-0001-000000000005"  # MA1 STOPPED→RUNNING T-3.5h
E06 = "00000000-0000-0000-0001-000000000006"  # MA2 IDLE→RUNNING  T-8h
E07 = "00000000-0000-0000-0001-000000000007"  # MA2 RUNNING→FAULT T-2h
E08 = "00000000-0000-0000-0001-000000000008"  # MA2 FAULT→RUNNING T-1.5h
E09 = "00000000-0000-0000-0001-000000000009"  # MA3 IDLE→RUNNING  T-8h
E10 = "00000000-0000-0000-0001-00000000000a"  # MB1 IDLE→RUNNING  T-8h
E11 = "00000000-0000-0000-0001-00000000000b"  # MB1 RUNNING→FAULT T-6h
E12 = "00000000-0000-0000-0001-00000000000c"  # MB1 FAULT→RUNNING T-5h
E13 = "00000000-0000-0000-0001-00000000000d"  # MB2 IDLE→RUNNING  T-8h
E14 = "00000000-0000-0000-0001-00000000000e"  # MB2 RUNNING→FAULT T-3h
E15 = "00000000-0000-0000-0001-00000000000f"  # MB2 FAULT→RUNNING T-2h
E16 = "00000000-0000-0000-0001-000000000010"  # MB3 IDLE→RUNNING  T-8h

# Downtime periods (S1)
DP1 = "00000000-0000-0000-0002-000000000001"
DP2 = "00000000-0000-0000-0002-000000000002"
DP3 = "00000000-0000-0000-0002-000000000003"
DP4 = "00000000-0000-0000-0002-000000000004"
DP5 = "00000000-0000-0000-0002-000000000005"

# Work orders (S2)
WO1 = "00000000-0000-0000-0003-000000000001"
WO2 = "00000000-0000-0000-0003-000000000002"
WO3 = "00000000-0000-0000-0003-000000000003"
WO4 = "00000000-0000-0000-0003-000000000004"
WO5 = "00000000-0000-0000-0003-000000000005"
WO6 = "00000000-0000-0000-0003-000000000006"

# Inspection batches (S2 — today)
IB1 = "00000000-0000-0000-0004-000000000001"
IB2 = "00000000-0000-0000-0004-000000000002"
IB3 = "00000000-0000-0000-0004-000000000003"
IB4 = "00000000-0000-0000-0004-000000000004"
IB5 = "00000000-0000-0000-0004-000000000005"
IB6 = "00000000-0000-0000-0004-000000000006"

# Inspection records (S2)
IR1 = "00000000-0000-0000-0005-000000000001"
IR2 = "00000000-0000-0000-0005-000000000002"
IR3 = "00000000-0000-0000-0005-000000000003"
IR4 = "00000000-0000-0000-0005-000000000004"
IR5 = "00000000-0000-0000-0005-000000000005"
IR6 = "00000000-0000-0000-0005-000000000006"

# Nonconformance records (S2)
NC1 = "00000000-0000-0000-0006-000000000001"
NC2 = "00000000-0000-0000-0006-000000000002"
NC3 = "00000000-0000-0000-0006-000000000003"

# S3 downtime record IDs (today's shift — IDT1-IDT5; historical IDT6+ via idt_uuid())
IDT1 = "00000000-0000-0000-0007-000000000001"
IDT2 = "00000000-0000-0000-0007-000000000002"
IDT3 = "00000000-0000-0000-0007-000000000003"
IDT4 = "00000000-0000-0000-0007-000000000004"
IDT5 = "00000000-0000-0000-0007-000000000005"

# S3 production count IDs (today — PC1-PC6; historical PC7+ via pc_uuid())
PC1 = "00000000-0000-0000-0008-000000000001"
PC2 = "00000000-0000-0000-0008-000000000002"
PC3 = "00000000-0000-0000-0008-000000000003"
PC4 = "00000000-0000-0000-0008-000000000004"
PC5 = "00000000-0000-0000-0008-000000000005"
PC6 = "00000000-0000-0000-0008-000000000006"
# Quality inspection-completed event UUIDs (source for today's production counts)
PC_EVT1 = "00000000-0000-0000-0009-000000000001"
PC_EVT2 = "00000000-0000-0000-0009-000000000002"
PC_EVT3 = "00000000-0000-0000-0009-000000000003"
PC_EVT4 = "00000000-0000-0000-0009-000000000004"
PC_EVT5 = "00000000-0000-0000-0009-000000000005"
PC_EVT6 = "00000000-0000-0000-0009-000000000006"

# S4 incidents
INC1 = "00000000-0000-0000-000a-000000000001"
INC2 = "00000000-0000-0000-000a-000000000002"
INC3 = "00000000-0000-0000-000a-000000000003"
INC4 = "00000000-0000-0000-000a-000000000004"
INC5 = "00000000-0000-0000-000a-000000000005"
INC6 = "00000000-0000-0000-000a-000000000006"
INC7 = "00000000-0000-0000-000a-000000000007"
INC8 = "00000000-0000-0000-000a-000000000008"

# S4 corrective actions
CA1 = "00000000-0000-0000-000b-000000000001"
CA2 = "00000000-0000-0000-000b-000000000002"
CA3 = "00000000-0000-0000-000b-000000000003"
CA4 = "00000000-0000-0000-000b-000000000004"

# S4 audit history (today — AH1-AH7; historical via ah_uuid())
AH1 = "00000000-0000-0000-000c-000000000001"
AH2 = "00000000-0000-0000-000c-000000000002"
AH3 = "00000000-0000-0000-000c-000000000003"
AH4 = "00000000-0000-0000-000c-000000000004"
AH5 = "00000000-0000-0000-000c-000000000005"
AH6 = "00000000-0000-0000-000c-000000000006"
AH7 = "00000000-0000-0000-000c-000000000007"

# S5 alert rules
AR1 = "00000000-0000-0000-000d-000000000001"
AR2 = "00000000-0000-0000-000d-000000000002"
AR3 = "00000000-0000-0000-000d-000000000003"
AR4 = "00000000-0000-0000-000d-000000000004"

# S5 alert notifications
AN1 = "00000000-0000-0000-000e-000000000001"
AN2 = "00000000-0000-0000-000e-000000000002"
AN3 = "00000000-0000-0000-000e-000000000003"
AN4 = "00000000-0000-0000-000e-000000000004"
AN5 = "00000000-0000-0000-000e-000000000005"
AN6 = "00000000-0000-0000-000e-000000000006"
AN7 = "00000000-0000-0000-000e-000000000007"
AN8 = "00000000-0000-0000-000e-000000000008"

# Auth demo users
USR_OP = "00000000-0000-0000-0010-000000000001"  # operator
USR_VW = "00000000-0000-0000-0010-000000000002"  # viewer

# ─── Helper UUID generators (for 7-day history) ────────────────────────────────
def pc_uuid(n):   return f"00000000-0000-0000-0008-{n:012x}"
def pce_uuid(n):  return f"00000000-0000-0000-0009-{n:012x}"
def idt_uuid(n):  return f"00000000-0000-0000-0007-{n:012x}"
def ah_uuid(n):   return f"00000000-0000-0000-000c-{n:012x}"
def hist_evt(n):  return f"00000000-0000-0000-0011-{n:012x}"
def ibc_hist(n):  return f"00000000-0000-0000-0004-{n:012x}"
def msc_uuid(n):  return f"00000000-0000-0000-000f-{n:012x}"


def now():
    return datetime.now(timezone.utc)

def ago(**kwargs):
    return now() - timedelta(**kwargs)


# ─── S0: auth_db ──────────────────────────────────────────────────────────────

async def seed_auth_users(conn):
    print("  Seeding S0 — auth_db …")
    # Pre-computed bcrypt hashes (bcrypt.hash("password", rounds=12))
    OPERATOR_HASH = "$2b$12$lUjco0k3pbcLulbGtVyPeOSCuwfjYb/p3NwXiM2vM.1dID2W.csPW"
    VIEWER_HASH   = "$2b$12$B.pHYeRA8KTa0yNM3uv8ReizoWFrgnGuDjWX5tSKPK6T21eHlmZfC"
    users = [
        (USR_OP, 'operator@gmail.com', OPERATOR_HASH, 'operator', True),
        (USR_VW, 'viewer@gmail.com',  VIEWER_HASH,   'viewer',   True),
    ]
    n_new = 0
    for u in users:
        r = await conn.execute("""
            INSERT INTO users (id, email, hashed_password, role, is_active)
            VALUES ($1, $2, $3, $4, $5)
            ON CONFLICT DO NOTHING
        """, *u)
        n_new += 1 if r.endswith("1") else 0
    print(f"    users: {n_new} new ({len(users)} defined — operator + viewer)")


# ─── S1: production_db ────────────────────────────────────────────────────────

async def seed_production(conn):
    print("  Seeding S1 — production_db …")

    await conn.execute("""
        INSERT INTO production_lines
          (id, plant_id, name, description, status, ideal_cycle_time_seconds)
        VALUES
          ($1, $2, 'Assembly Line Alpha',
           'High-volume spot welding and conveyor assembly', 'ACTIVE', 25),
          ($3, $2, 'CNC Machining Beta',
           'Precision CNC lathe, milling, and CMM inspection', 'ACTIVE', 90)
        ON CONFLICT (id) DO NOTHING
    """, L_ALPHA, PLANT, L_BETA)
    print("    production_lines: 2")

    machines = [
        (MA1, L_ALPHA, PLANT, 'Spot Welder SW-01',      'SPOT_WELDER',     'SW-2021-001',  'ACTIVE', 25),
        (MA2, L_ALPHA, PLANT, 'Conveyor Transfer CT-A', 'CONVEYOR',        'CT-2020-002',  'ACTIVE', 15),
        (MA3, L_ALPHA, PLANT, 'Vision System VS-A',     'VISION_INSPECTOR','VS-2022-003',  'ACTIVE', 10),
        (MB1, L_BETA,  PLANT, 'CNC Lathe L-01',         'CNC_LATHE',       'CNC-2019-004', 'ACTIVE', 90),
        (MB2, L_BETA,  PLANT, 'Milling Centre MC-01',   'MILLING_CENTRE',  'MC-2020-005',  'ACTIVE', 120),
        (MB3, L_BETA,  PLANT, 'CMM Probe Station',      'CMM',             'CMM-2021-006', 'ACTIVE', 60),
    ]
    for m in machines:
        await conn.execute("""
            INSERT INTO machines
              (id, line_id, plant_id, name, machine_type, serial_number,
               status, ideal_cycle_time_seconds)
            VALUES ($1,$2,$3,$4,$5,$6,$7,$8)
            ON CONFLICT (id) DO NOTHING
        """, *m)
    print(f"    machines: {len(machines)}")

    shifts = [
        (SH1, L_ALPHA, PLANT, 'Day Shift',   ago(hours=8),  now(),        30),
        (SH2, L_ALPHA, PLANT, 'Night Shift', ago(hours=16), ago(hours=8), 30),
        (SH3, L_BETA,  PLANT, 'Day Shift',   ago(hours=8),  now(),        30),
    ]
    for s in shifts:
        await conn.execute("""
            INSERT INTO shifts
              (id, line_id, plant_id, name, shift_start, shift_end,
               scheduled_break_minutes)
            VALUES ($1,$2,$3,$4,$5,$6,$7)
            ON CONFLICT (id) DO NOTHING
        """, *s)
    print(f"    shifts: {len(shifts)}")

    events = [
        # MA1 — Spot Welder SW-01
        (E01, MA1, L_ALPHA, PLANT, 'RUNNING', None,      ago(hours=8),              None,       None,              None),
        (E02, MA1, L_ALPHA, PLANT, 'FAULT',   'RUNNING', ago(hours=7),              'op.maint', 'ELECTRICAL_FAULT','MECHANICAL'),
        (E03, MA1, L_ALPHA, PLANT, 'RUNNING', 'FAULT',   ago(hours=5, minutes=30),  'op.maint', None,              None),
        (E04, MA1, L_ALPHA, PLANT, 'STOPPED', 'RUNNING', ago(hours=4),              'op.line',  'SCHEDULED_BREAK', 'PLANNED'),
        (E05, MA1, L_ALPHA, PLANT, 'RUNNING', 'STOPPED', ago(hours=3, minutes=30),  'op.line',  None,              None),
        # MA2 — Conveyor Transfer CT-A
        (E06, MA2, L_ALPHA, PLANT, 'RUNNING', None,      ago(hours=8),              None,       None,              None),
        (E07, MA2, L_ALPHA, PLANT, 'FAULT',   'RUNNING', ago(hours=2),              'op.line',  'JAM',             'MECHANICAL'),
        (E08, MA2, L_ALPHA, PLANT, 'RUNNING', 'FAULT',   ago(hours=1, minutes=30),  'op.maint', None,              None),
        # MA3 — Vision System VS-A
        (E09, MA3, L_ALPHA, PLANT, 'RUNNING', None,      ago(hours=8),              None,       None,              None),
        # MB1 — CNC Lathe L-01
        (E10, MB1, L_BETA,  PLANT, 'RUNNING', None,      ago(hours=8),              None,       None,              None),
        (E11, MB1, L_BETA,  PLANT, 'FAULT',   'RUNNING', ago(hours=6),              'op.cnc',   'TOOL_CHANGE',     'MAINTENANCE'),
        (E12, MB1, L_BETA,  PLANT, 'RUNNING', 'FAULT',   ago(hours=5),              'op.cnc',   None,              None),
        # MB2 — Milling Centre MC-01
        (E13, MB2, L_BETA,  PLANT, 'RUNNING', None,      ago(hours=8),              None,       None,              None),
        (E14, MB2, L_BETA,  PLANT, 'FAULT',   'RUNNING', ago(hours=3),              'op.maint', 'COOLANT_LEAK',    'MECHANICAL'),
        (E15, MB2, L_BETA,  PLANT, 'RUNNING', 'FAULT',   ago(hours=2),              'op.maint', None,              None),
        # MB3 — CMM Probe Station
        (E16, MB3, L_BETA,  PLANT, 'RUNNING', None,      ago(hours=8),              None,       None,              None),
    ]
    n_new = 0
    for e in events:
        r = await conn.execute("""
            INSERT INTO machine_events
              (id, machine_id, line_id, plant_id, event_type, new_state,
               previous_state, event_time, operator_id,
               downtime_reason_code, downtime_category)
            VALUES ($1,$2,$3,$4,'STATE_CHANGE',$5,$6,$7,$8,$9,$10)
            ON CONFLICT (id) DO NOTHING
        """, *e)
        n_new += 1 if r.endswith("1") else 0
    print(f"    machine_events: {len(events)} defined ({n_new} new)")

    states = [
        (MA1, 'RUNNING', E05, ago(hours=3, minutes=30)),
        (MA2, 'RUNNING', E08, ago(hours=1, minutes=30)),
        (MA3, 'RUNNING', E09, ago(hours=8)),
        (MB1, 'RUNNING', E12, ago(hours=5)),
        (MB2, 'RUNNING', E15, ago(hours=2)),
        (MB3, 'RUNNING', E16, ago(hours=8)),
    ]
    for s in states:
        await conn.execute("""
            INSERT INTO machine_states
              (machine_id, current_state, last_applied_event_id,
               state_entered_at, updated_at)
            VALUES ($1,$2,$3,$4,NOW())
            ON CONFLICT (machine_id) DO UPDATE
              SET current_state          = EXCLUDED.current_state,
                  last_applied_event_id  = EXCLUDED.last_applied_event_id,
                  state_entered_at       = EXCLUDED.state_entered_at,
                  updated_at             = EXCLUDED.updated_at
        """, *s)
    print(f"    machine_states: {len(states)} (upserted)")

    downtime_periods = [
        (DP1, MA1, L_ALPHA, PLANT, E02, E03,
         ago(hours=7),             ago(hours=5, minutes=30),
         'ELECTRICAL_FAULT', 'MECHANICAL', 'HIGH'),
        (DP2, MA1, L_ALPHA, PLANT, E04, E05,
         ago(hours=4),             ago(hours=3, minutes=30),
         'SCHEDULED_BREAK',  'PLANNED',    'LOW'),
        (DP3, MA2, L_ALPHA, PLANT, E07, E08,
         ago(hours=2),             ago(hours=1, minutes=30),
         'JAM',              'MECHANICAL', 'MEDIUM'),
        (DP4, MB1, L_BETA,  PLANT, E11, E12,
         ago(hours=6),             ago(hours=5),
         'TOOL_CHANGE',      'MAINTENANCE','MEDIUM'),
        (DP5, MB2, L_BETA,  PLANT, E14, E15,
         ago(hours=3),             ago(hours=2),
         'COOLANT_LEAK',     'MECHANICAL', 'HIGH'),
    ]
    for d in downtime_periods:
        await conn.execute("""
            INSERT INTO downtime_periods
              (id, machine_id, line_id, plant_id, start_event_id, end_event_id,
               started_at, ended_at,
               downtime_reason_code, downtime_category, severity)
            VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11)
            ON CONFLICT (id) DO NOTHING
        """, *d)
    print(f"    downtime_periods: {len(downtime_periods)}")

    sev_configs = [
        (msc_uuid(1),  'ELECTRICAL_FAULT',    'MECHANICAL',  'HIGH',   'Main contactor relay or wiring failure'),
        (msc_uuid(2),  'COOLANT_LEAK',         'MECHANICAL',  'HIGH',   'Hydraulic or coolant circuit leak'),
        (msc_uuid(3),  'TOOL_CHANGE',          'MAINTENANCE', 'MEDIUM', 'Planned tool replacement or wear-based change'),
        (msc_uuid(4),  'JAM',                  'MECHANICAL',  'MEDIUM', 'Material or workpiece jam in conveyor/fixture'),
        (msc_uuid(5),  'SCHEDULED_BREAK',      'PLANNED',     'LOW',    'Operator-initiated scheduled break'),
        (msc_uuid(6),  'SENSOR_FAILURE',       'ELECTRICAL',  'HIGH',   'Proximity sensor or encoder signal loss'),
        (msc_uuid(7),  'CONVEYOR_BELT_SLIP',   'MECHANICAL',  'MEDIUM', 'Belt misalignment or tension loss'),
        (msc_uuid(8),  'CALIBRATION_DUE',      'MAINTENANCE', 'LOW',    'Scheduled calibration cycle due'),
        (msc_uuid(9),  'SOFTWARE_ERROR',       'PROCESS',     'MEDIUM', 'PLC or HMI software/communication fault'),
        (msc_uuid(10), 'MATERIAL_SHORTAGE',    'PROCESS',     'LOW',    'Waiting for raw material or component supply'),
    ]
    for sc in sev_configs:
        await conn.execute("""
            INSERT INTO machine_severity_config
              (id, reason_code, category, severity, description)
            VALUES ($1, $2, $3, $4, $5)
            ON CONFLICT DO NOTHING
        """, *sc)
    print(f"    machine_severity_config: {len(sev_configs)}")


# ─── S2: quality_db ───────────────────────────────────────────────────────────

async def seed_quality(conn):
    print("  Seeding S2 — quality_db …")

    batches = [
        (IB1, WO1, MA1, L_ALPHA, PLANT, 'CLOSED', 220, 205, 15,
         ago(hours=8), ago(hours=4, minutes=30)),
        (IB2, WO2, MA2, L_ALPHA, PLANT, 'CLOSED', 260, 254,  6,
         ago(hours=8), ago(hours=3)),
        (IB3, WO3, MA3, L_ALPHA, PLANT, 'CLOSED', 100,  99,  1,
         ago(hours=8), ago(hours=2)),
        (IB4, WO4, MB1, L_BETA,  PLANT, 'CLOSED', 180, 171,  9,
         ago(hours=8), ago(hours=4)),
        (IB5, WO5, MB2, L_BETA,  PLANT, 'CLOSED', 130, 123,  7,
         ago(hours=8), ago(hours=2, minutes=30)),
        (IB6, WO6, MB3, L_BETA,  PLANT, 'CLOSED', 220, 218,  2,
         ago(hours=8), ago(hours=1)),
    ]
    for b in batches:
        await conn.execute("""
            INSERT INTO inspection_batches
              (id, work_order_id, machine_id, line_id, plant_id,
               status, total_inspected, total_conforming, total_nonconforming,
               opened_at, closed_at)
            VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11)
            ON CONFLICT (id) DO NOTHING
        """, *b)
    print(f"    inspection_batches: {len(batches)}")

    records = [
        (IR1, IB1, WO1, MA1, L_ALPHA, PLANT, 220, 205, 15, ago(hours=4, minutes=30), 'insp.kumar'),
        (IR2, IB2, WO2, MA2, L_ALPHA, PLANT, 260, 254,  6, ago(hours=3),             'insp.patel'),
        (IR3, IB3, WO3, MA3, L_ALPHA, PLANT, 100,  99,  1, ago(hours=2),             'insp.patel'),
        (IR4, IB4, WO4, MB1, L_BETA,  PLANT, 180, 171,  9, ago(hours=4),             'insp.chen'),
        (IR5, IB5, WO5, MB2, L_BETA,  PLANT, 130, 123,  7, ago(hours=2, minutes=30), 'insp.chen'),
        (IR6, IB6, WO6, MB3, L_BETA,  PLANT, 220, 218,  2, ago(hours=1),             'insp.kumar'),
    ]
    for r in records:
        await conn.execute("""
            INSERT INTO inspection_records
              (id, batch_id, work_order_id, machine_id, line_id, plant_id,
               inspected_quantity, conforming_quantity, nonconforming_quantity,
               inspection_time, inspector_id)
            VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11)
            ON CONFLICT (id) DO NOTHING
        """, *r)
    print(f"    inspection_records: {len(records)}")

    ncs = [
        (NC1, IR1, WO1, MA1, L_ALPHA, PLANT,
         'DIMENSIONAL',    'GEOMETRY', 'MAJOR',    5,
         ago(hours=4, minutes=30), 'DISPOSITIONED',
         'SCRAP',  'Part outside tolerance — scrapped',
         'insp.kumar', ago(hours=4), 'eng.sarah', ago(hours=3, minutes=30)),
        (NC2, IR1, WO1, MA1, L_ALPHA, PLANT,
         'WELDING_DEFECT', 'PROCESS',  'MINOR',   10,
         ago(hours=4, minutes=30), 'DISPOSITIONED',
         'REWORK', 'Minor porosity — reworked successfully',
         'insp.kumar', ago(hours=3, minutes=50), 'eng.sarah', ago(hours=3, minutes=20)),
        (NC3, IR4, WO4, MB1, L_BETA,  PLANT,
         'SURFACE_FINISH', 'DIMENSIONAL', 'CRITICAL', 3,
         ago(hours=4), 'OPEN',
         None, None, None, None, None, None),
    ]
    for nc in ncs:
        await conn.execute("""
            INSERT INTO nonconformance_records
              (id, inspection_record_id, work_order_id, machine_id, line_id,
               plant_id, defect_code, defect_category, severity,
               quantity_affected, detected_at, status, disposition_outcome,
               disposition_notes, reviewed_by, reviewed_at,
               dispositioned_by, dispositioned_at)
            VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18)
            ON CONFLICT (id) DO NOTHING
        """, *nc)
    print(f"    nonconformance_records: {len(ncs)}")


# ─── S3: intelligence_db ──────────────────────────────────────────────────────

# 7-day historical production counts per machine (inspected, conforming)
# index = day ago (1=yesterday … 7=last week), machine order: MA1 MA2 MA3 MB1 MB2 MB3
_HIST_PROD = [
    [(218, 205), (255, 249), (99,  98),  (172, 164), (124, 118), (218, 216)],  # -1d
    [(205, 193), (248, 241), (103, 102), (168, 161), (118, 112), (225, 223)],  # -2d
    [(225, 215), (262, 258), (97,  96),  (179, 171), (131, 124), (212, 210)],  # -3d
    [(198, 186), (251, 246), (101, 100), (165, 158), (120, 115), (220, 218)],  # -4d
    [(230, 220), (268, 263), (104, 103), (183, 175), (135, 129), (228, 226)],  # -5d
    [(212, 199), (243, 237), (96,  95),  (170, 162), (122, 116), (215, 213)],  # -6d
    [(208, 196), (258, 252), (98,  97),  (176, 168), (127, 121), (222, 220)],  # -7d
]

# Historical downtime events: (day_ago, machine_idx, reason, category, hour_offset, duration_min)
# hour_offset = hours past start-of-day (so actual time = day_ago*24 + hour_offset hours ago)
_HIST_DT = [
    (1, 0, 'ELECTRICAL_FAULT',  'MECHANICAL',  7,  90),
    (1, 4, 'COOLANT_LEAK',      'MECHANICAL',  5,  60),
    (2, 0, 'SCHEDULED_BREAK',   'PLANNED',     4,  30),
    (2, 3, 'TOOL_CHANGE',       'MAINTENANCE', 6,  90),
    (2, 4, 'SENSOR_FAILURE',    'ELECTRICAL',  3,  45),
    (3, 1, 'JAM',               'MECHANICAL',  3,  60),
    (3, 3, 'CALIBRATION_DUE',   'MAINTENANCE', 7,  60),
    (4, 0, 'COOLANT_LEAK',      'MECHANICAL',  5, 150),
    (4, 4, 'TOOL_CHANGE',       'MAINTENANCE', 2,  60),
    (4, 1, 'SCHEDULED_BREAK',   'PLANNED',     6,  60),
    (5, 0, 'SCHEDULED_BREAK',   'PLANNED',     4,  45),
    (5, 2, 'SENSOR_FAILURE',    'ELECTRICAL',  7,  30),
    (6, 1, 'JAM',               'MECHANICAL',  2,  45),
    (6, 3, 'SENSOR_FAILURE',    'ELECTRICAL',  5,  60),
    (6, 4, 'COOLANT_LEAK',      'MECHANICAL',  7,  60),
    (7, 0, 'ELECTRICAL_FAULT',  'MECHANICAL',  6,  90),
    (7, 3, 'TOOL_CHANGE',       'MAINTENANCE', 3,  60),
    (7, 4, 'CONVEYOR_BELT_SLIP','MECHANICAL',  7,  90),
]

_M_INFO = [  # (machine_id, line_id, plant_id)
    (MA1, L_ALPHA, PLANT),
    (MA2, L_ALPHA, PLANT),
    (MA3, L_ALPHA, PLANT),
    (MB1, L_BETA,  PLANT),
    (MB2, L_BETA,  PLANT),
    (MB3, L_BETA,  PLANT),
]


async def seed_intelligence(conn):
    print("  Seeding S3 — intelligence_db …")

    snapshots = [
        (MA1, L_ALPHA, PLANT, 'RUNNING', ago(hours=3, minutes=30)),
        (MA2, L_ALPHA, PLANT, 'RUNNING', ago(hours=1, minutes=30)),
        (MA3, L_ALPHA, PLANT, 'RUNNING', ago(hours=8)),
        (MB1, L_BETA,  PLANT, 'RUNNING', ago(hours=5)),
        (MB2, L_BETA,  PLANT, 'RUNNING', ago(hours=2)),
        (MB3, L_BETA,  PLANT, 'RUNNING', ago(hours=8)),
    ]
    for s in snapshots:
        await conn.execute("""
            INSERT INTO machine_status_snapshots
              (machine_id, line_id, plant_id, current_state, state_entered_at, updated_at)
            VALUES ($1,$2,$3,$4,$5,NOW())
            ON CONFLICT (machine_id) DO UPDATE
              SET current_state    = EXCLUDED.current_state,
                  state_entered_at = EXCLUDED.state_entered_at,
                  updated_at       = NOW()
        """, *s)
    print(f"    machine_status_snapshots: {len(snapshots)} (upserted)")

    # source_event_id = the machine event UUID that triggered the downtime
    downtime_records = [
        (IDT1, MA1, L_ALPHA, PLANT, E02, 'ELECTRICAL_FAULT', 'MECHANICAL',
         ago(hours=7),             ago(hours=5, minutes=30)),
        (IDT2, MA1, L_ALPHA, PLANT, E04, 'SCHEDULED_BREAK',  'PLANNED',
         ago(hours=4),             ago(hours=3, minutes=30)),
        (IDT3, MA2, L_ALPHA, PLANT, E07, 'JAM',              'MECHANICAL',
         ago(hours=2),             ago(hours=1, minutes=30)),
        (IDT4, MB1, L_BETA,  PLANT, E11, 'TOOL_CHANGE',      'MAINTENANCE',
         ago(hours=6),             ago(hours=5)),
        (IDT5, MB2, L_BETA,  PLANT, E14, 'COOLANT_LEAK',     'MECHANICAL',
         ago(hours=3),             ago(hours=2)),
    ]
    for d in downtime_records:
        await conn.execute("""
            INSERT INTO machine_downtime_records
              (id, machine_id, line_id, plant_id, source_event_id,
               downtime_reason_code, downtime_category, started_at, ended_at)
            VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9)
            ON CONFLICT (id) DO NOTHING
        """, *d)
    print(f"    machine_downtime_records (today): {len(downtime_records)}")

    prod_counts = [
        (PC1, MA1, L_ALPHA, PLANT, IB1, PC_EVT1, ago(hours=4, minutes=30), 220, 205, 15),
        (PC2, MA2, L_ALPHA, PLANT, IB2, PC_EVT2, ago(hours=3),             260, 254,  6),
        (PC3, MA3, L_ALPHA, PLANT, IB3, PC_EVT3, ago(hours=2),             100,  99,  1),
        (PC4, MB1, L_BETA,  PLANT, IB4, PC_EVT4, ago(hours=4),             180, 171,  9),
        (PC5, MB2, L_BETA,  PLANT, IB5, PC_EVT5, ago(hours=2, minutes=30), 130, 123,  7),
        (PC6, MB3, L_BETA,  PLANT, IB6, PC_EVT6, ago(hours=1),             220, 218,  2),
    ]
    for p in prod_counts:
        await conn.execute("""
            INSERT INTO production_counts
              (id, machine_id, line_id, plant_id, source_batch_id,
               source_event_id, inspection_time,
               total_inspected, total_conforming, total_nonconforming)
            VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10)
            ON CONFLICT (id) DO NOTHING
        """, *p)
    print(f"    production_counts (today): {len(prod_counts)}")

    # 7 days of historical production counts
    extra_pe = []
    hist_pc_count = 0
    for d_idx, day_data in enumerate(_HIST_PROD):
        day_ago = d_idx + 1
        for m_idx, (insp, conf) in enumerate(day_data):
            pc_n  = 7 + d_idx * 6 + m_idx   # starts at 7, no collision with PC1-PC6
            mid, lid, pid = _M_INFO[m_idx]
            itime = ago(hours=day_ago * 24 + m_idx + 1)
            await conn.execute("""
                INSERT INTO production_counts
                  (id, machine_id, line_id, plant_id, source_batch_id,
                   source_event_id, inspection_time,
                   total_inspected, total_conforming, total_nonconforming)
                VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10)
                ON CONFLICT (id) DO NOTHING
            """, pc_uuid(pc_n), mid, lid, pid,
                 ibc_hist(pc_n), pce_uuid(pc_n),
                 itime, insp, conf, insp - conf)
            extra_pe.append((pce_uuid(pc_n), 'quality.inspection.completed'))
            hist_pc_count += 1
    print(f"    production_counts (7-day history): {hist_pc_count}")

    # 7 days of historical downtime records
    dt_n   = 6   # IDT6, IDT7, … (IDT1-IDT5 are today's)
    hist_n = 1   # hist_evt(1), hist_evt(2), …
    for (day_ago, m_idx, reason, cat, h_off, dur_min) in _HIST_DT:
        mid, lid, pid = _M_INFO[m_idx]
        h_src  = hist_evt(hist_n)
        start  = ago(hours=day_ago * 24 + h_off)
        end    = start + timedelta(minutes=max(dur_min, 1))
        await conn.execute("""
            INSERT INTO machine_downtime_records
              (id, machine_id, line_id, plant_id, source_event_id,
               downtime_reason_code, downtime_category, started_at, ended_at)
            VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9)
            ON CONFLICT (id) DO NOTHING
        """, idt_uuid(dt_n), mid, lid, pid, h_src, reason, cat, start, end)
        extra_pe.append((h_src + '-dt-start', 'machine.downtime.started'))
        extra_pe.append((h_src + '-dt-end',   'machine.downtime.ended'))
        dt_n   += 1
        hist_n += 1
    print(f"    machine_downtime_records (7-day history): {len(_HIST_DT)}")

    # Today's processed events
    proc_events = [
        (E01, 'machine.state.changed'), (E02, 'machine.state.changed'),
        (E03, 'machine.state.changed'), (E04, 'machine.state.changed'),
        (E05, 'machine.state.changed'), (E06, 'machine.state.changed'),
        (E07, 'machine.state.changed'), (E08, 'machine.state.changed'),
        (E09, 'machine.state.changed'), (E10, 'machine.state.changed'),
        (E11, 'machine.state.changed'), (E12, 'machine.state.changed'),
        (E13, 'machine.state.changed'), (E14, 'machine.state.changed'),
        (E15, 'machine.state.changed'), (E16, 'machine.state.changed'),
        (E02 + '-dt-start', 'machine.downtime.started'),
        (E04 + '-dt-start', 'machine.downtime.started'),
        (E07 + '-dt-start', 'machine.downtime.started'),
        (E11 + '-dt-start', 'machine.downtime.started'),
        (E14 + '-dt-start', 'machine.downtime.started'),
        (E03 + '-dt-end', 'machine.downtime.ended'),
        (E05 + '-dt-end', 'machine.downtime.ended'),
        (E08 + '-dt-end', 'machine.downtime.ended'),
        (E12 + '-dt-end', 'machine.downtime.ended'),
        (E15 + '-dt-end', 'machine.downtime.ended'),
        (PC_EVT1, 'quality.inspection.completed'),
        (PC_EVT2, 'quality.inspection.completed'),
        (PC_EVT3, 'quality.inspection.completed'),
        (PC_EVT4, 'quality.inspection.completed'),
        (PC_EVT5, 'quality.inspection.completed'),
        (PC_EVT6, 'quality.inspection.completed'),
    ]
    all_pe = proc_events + extra_pe
    for pe in all_pe:
        await conn.execute("""
            INSERT INTO processed_events (event_id, event_type)
            VALUES ($1, $2)
            ON CONFLICT (event_id) DO NOTHING
        """, *pe)
    print(f"    processed_events: {len(all_pe)} total ({len(proc_events)} today + {len(extra_pe)} history)")


# ─── S4: incident_db ──────────────────────────────────────────────────────────

async def seed_incidents(conn):
    print("  Seeding S4 — incident_db …")

    all_incidents = [
        # ── Today's incidents ──────────────────────────────────────────────────
        (INC1, f"{E02}:production-service", E02, 'production-service',
         'MACHINE_DOWNTIME',
         'Critical: Spot Welder SW-01 Electrical Fault',
         'Unexpected electrical fault on SW-01 caused 90-minute unplanned downtime. '
         'Root cause: failed contactor relay in main control panel.',
         'CRITICAL', 'OPEN',
         MA1, L_ALPHA, PLANT, 'eng.james',
         ago(hours=7), None, None),
        (INC2, f"{E11}:production-service", E11, 'production-service',
         'MACHINE_DOWNTIME',
         'Major: CNC Lathe L-01 Unplanned Tool Failure',
         'Worn tool holder caused unplanned 60-minute stoppage on L-01. '
         'Tool replaced; preventive maintenance scheduled.',
         'MAJOR', 'INVESTIGATING',
         MB1, L_BETA, PLANT, 'eng.sarah',
         ago(hours=6), None, None),
        (INC3, f"{NC3}:quality-service", NC3, 'quality-service',
         'QUALITY_NC',
         'Minor: Surface Finish NCs on CNC Lathe Batch MB1-IB4',
         '3 parts with critical surface finish defects detected on CNC Lathe batch. '
         'Disposition: scrap. Machine parameters reviewed.',
         'MINOR', 'RESOLVED',
         MB1, L_BETA, PLANT, 'eng.sarah',
         ago(hours=4), ago(hours=1, minutes=30), None),
        # ── Historical incidents ───────────────────────────────────────────────
        (INC4, f"{hist_evt(19)}:production-service", hist_evt(19), 'production-service',
         'MACHINE_DOWNTIME',
         'Minor: Vision System VS-A Sensor Calibration Error',
         'Vision system failed calibration check; sensor realigned and recalibrated. '
         '30-minute planned stoppage. No quality escapes.',
         'MINOR', 'RESOLVED',
         MA3, L_ALPHA, PLANT, 'eng.sarah',
         ago(hours=26), ago(hours=25), None),
        (INC5, f"{hist_evt(20)}:quality-service", hist_evt(20), 'quality-service',
         'QUALITY_NC',
         'Major: CMM Probe Tip Contamination — Batch MB3',
         'CMM probe tip contaminated, causing false rejections on 5 parts. '
         'Probe tip replaced; re-inspection cleared all 5 parts.',
         'MAJOR', 'CLOSED',
         MB3, L_BETA, PLANT, 'eng.james',
         ago(hours=50), ago(hours=49), ago(hours=47)),
        (INC6, f"{hist_evt(21)}:production-service", hist_evt(21), 'production-service',
         'MACHINE_DOWNTIME',
         'Minor: Conveyor Transfer CT-A Belt Jam',
         'Belt jam on Assembly Line Alpha. Cleared by operator in 20 minutes. '
         'Root cause: foreign object on belt track.',
         'MINOR', 'RESOLVED',
         MA2, L_ALPHA, PLANT, 'eng.sarah',
         ago(hours=74), ago(hours=73, minutes=40), None),
        (INC7, f"{hist_evt(22)}:production-service", hist_evt(22), 'production-service',
         'MACHINE_DOWNTIME',
         'Critical: CNC Lathe L-01 Spindle Bearing Degradation',
         'Spindle bearing showing excessive vibration signature. Emergency replacement '
         'performed; 4-hour downtime. OEM parts expedited. PM schedule updated.',
         'CRITICAL', 'CLOSED',
         MB1, L_BETA, PLANT, 'eng.james',
         ago(hours=98), ago(hours=94), ago(hours=93)),
        (INC8, f"{hist_evt(23)}:production-service", hist_evt(23), 'production-service',
         'MACHINE_DOWNTIME',
         'Major: Spot Welder SW-01 Transformer Overheat Warning',
         'Transformer temperature exceeded 85°C threshold during peak production. '
         'Investigating cooling system effectiveness; replacement may be required.',
         'MAJOR', 'INVESTIGATING',
         MA1, L_ALPHA, PLANT, 'eng.james',
         ago(hours=122), None, None),
    ]
    for inc in all_incidents:
        await conn.execute("""
            INSERT INTO incidents
              (id, idempotency_key, source_event_id, source_service,
               incident_type, title, description, severity, status,
               machine_id, line_id, plant_id, assigned_to,
               opened_at, resolved_at, closed_at)
            VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16)
            ON CONFLICT (id) DO NOTHING
        """, *inc)
    print(f"    incidents: {len(all_incidents)}")

    all_cas = [
        (CA1, INC1, 'MAINTENANCE',
         'Inspect and replace electrical contactors on SW-01; '
         'update PM schedule to check contactors quarterly.',
         'eng.james', ago(hours=-24), 'OPEN', None),
        (CA2, INC2, 'MAINTENANCE',
         'Replace worn tool holder assembly on CNC Lathe L-01; '
         'schedule preventive tool inspection every 500 hours.',
         'eng.sarah', ago(hours=-8), 'COMPLETED', ago(hours=1)),
        (CA3, INC7, 'MAINTENANCE',
         'Replace spindle bearing assembly on CNC Lathe L-01; '
         'schedule quarterly vibration analysis on all CNC spindles.',
         'eng.james', ago(hours=90), 'COMPLETED', ago(hours=93)),
        (CA4, INC8, 'ENGINEERING',
         'Assess transformer cooling system capacity on SW-01; '
         'install additional cooling fans if thermal analysis confirms inadequacy.',
         'eng.sarah', ago(hours=-5 * 24), 'OPEN', None),
    ]
    for ca in all_cas:
        await conn.execute("""
            INSERT INTO corrective_actions
              (id, incident_id, action_type, description, assigned_to,
               due_date, status, completed_at)
            VALUES ($1,$2,$3,$4,$5,$6,$7,$8)
            ON CONFLICT (id) DO NOTHING
        """, *ca)
    print(f"    corrective_actions: {len(all_cas)}")

    all_history = [
        # Today
        (AH1, INC1, 'CREATED',    None,            'OPEN',           'system',          ago(hours=7)),
        (AH2, INC2, 'CREATED',    None,            'OPEN',           'system',          ago(hours=6)),
        (AH3, INC2, 'STATUS',     'OPEN',          'INVESTIGATING',  'supervisor.chen', ago(hours=5, minutes=30)),
        (AH4, INC3, 'CREATED',    None,            'OPEN',           'system',          ago(hours=4)),
        (AH5, INC3, 'STATUS',     'OPEN',          'INVESTIGATING',  'supervisor.chen', ago(hours=3, minutes=30)),
        (AH6, INC3, 'STATUS',     'INVESTIGATING', 'RESOLVED',       'eng.sarah',       ago(hours=1, minutes=30)),
        (AH7, INC1, 'CA_ADDED',   None,            CA1,              'eng.james',       ago(hours=6, minutes=45)),
        # Historical
        (ah_uuid(8),  INC4, 'CREATED',    None,            'OPEN',           'system',          ago(hours=26)),
        (ah_uuid(9),  INC4, 'STATUS',     'OPEN',          'RESOLVED',       'eng.sarah',       ago(hours=25)),
        (ah_uuid(10), INC5, 'CREATED',    None,            'OPEN',           'system',          ago(hours=50)),
        (ah_uuid(11), INC5, 'STATUS',     'OPEN',          'INVESTIGATING',  'supervisor.chen', ago(hours=49, minutes=30)),
        (ah_uuid(12), INC5, 'STATUS',     'INVESTIGATING', 'RESOLVED',       'eng.james',       ago(hours=49)),
        (ah_uuid(13), INC5, 'STATUS',     'RESOLVED',      'CLOSED',         'supervisor.chen', ago(hours=47)),
        (ah_uuid(14), INC6, 'CREATED',    None,            'OPEN',           'system',          ago(hours=74)),
        (ah_uuid(15), INC6, 'STATUS',     'OPEN',          'RESOLVED',       'eng.sarah',       ago(hours=73, minutes=40)),
        (ah_uuid(16), INC7, 'CREATED',    None,            'OPEN',           'system',          ago(hours=98)),
        (ah_uuid(17), INC7, 'STATUS',     'OPEN',          'INVESTIGATING',  'supervisor.chen', ago(hours=97)),
        (ah_uuid(18), INC7, 'STATUS',     'INVESTIGATING', 'RESOLVED',       'eng.james',       ago(hours=94)),
        (ah_uuid(19), INC7, 'STATUS',     'RESOLVED',      'CLOSED',         'supervisor.chen', ago(hours=93)),
        (ah_uuid(20), INC7, 'CA_ADDED',   None,            CA3,              'eng.james',       ago(hours=94)),
        (ah_uuid(21), INC8, 'CREATED',    None,            'OPEN',           'system',          ago(hours=122)),
        (ah_uuid(22), INC8, 'STATUS',     'OPEN',          'INVESTIGATING',  'supervisor.chen', ago(hours=121)),
        (ah_uuid(23), INC8, 'CA_ADDED',   None,            CA4,              'eng.sarah',       ago(hours=120)),
    ]
    for h in all_history:
        await conn.execute("""
            INSERT INTO incident_audit_history
              (id, incident_id, action, old_value, new_value, actor, timestamp)
            VALUES ($1,$2,$3,$4,$5,$6,$7)
            ON CONFLICT (id) DO NOTHING
        """, *h)
    print(f"    incident_audit_history: {len(all_history)}")

    proc = [
        (E02 + '-incident',         'machine.downtime.started'),
        (E11 + '-incident',         'machine.downtime.started'),
        (NC3 + '-incident',         'quality.nonconformance.raised'),
        (hist_evt(19) + '-incident','machine.downtime.started'),
        (hist_evt(20) + '-incident','quality.nonconformance.raised'),
        (hist_evt(21) + '-incident','machine.downtime.started'),
        (hist_evt(22) + '-incident','machine.downtime.started'),
        (hist_evt(23) + '-incident','machine.downtime.started'),
    ]
    for p in proc:
        await conn.execute("""
            INSERT INTO processed_events (event_id, event_type)
            VALUES ($1,$2)
            ON CONFLICT (event_id) DO NOTHING
        """, *p)
    print(f"    processed_events: {len(proc)}")


# ─── S5: alerts_db ────────────────────────────────────────────────────────────

async def seed_alerts(conn):
    print("  Seeding S5 — alerts_db …")
    import json

    rules = [
        (AR1, 'Machine Fault Alert',
         'Fire when any machine transitions into FAULT or STOPPED state',
         'machine.downtime.started', None, None,
         'https://hooks.example.com/sf-fault-alerts', True),
        (AR2, 'Quality NC Alert',
         'Fire on every nonconformance raised with severity MAJOR or CRITICAL',
         'quality.nonconformance.raised', 'severity', 'CRITICAL',
         'https://hooks.example.com/sf-quality-alerts', True),
        (AR3, 'Downtime Recovery Notification',
         'Fire when a machine returns to RUNNING after downtime (inactive — demo)',
         'machine.downtime.ended', None, None,
         'https://hooks.example.com/sf-recovery', False),
        (AR4, 'OEE Below Threshold Alert',
         'Fire when line OEE drops below 50% threshold (inactive — demo)',
         'intelligence.oee.degradation', 'threshold', '0.50',
         'https://hooks.example.com/sf-oee-alerts', False),
    ]
    for r in rules:
        await conn.execute("""
            INSERT INTO alert_rules
              (id, name, description, event_type,
               condition_key, condition_value, webhook_url, is_active,
               created_at, updated_at)
            VALUES ($1,$2,$3,$4,$5,$6,$7,$8,NOW(),NOW())
            ON CONFLICT (id) DO NOTHING
        """, *r)
    print(f"    alert_rules: {len(rules)}")

    notifications = [
        (AN1, AR1, 'machine.downtime.started',
         json.dumps({"machine_id": MA1, "line_id": L_ALPHA, "plant_id": PLANT,
                     "new_state": "FAULT", "downtime_reason_code": "ELECTRICAL_FAULT"}),
         'https://hooks.example.com/sf-fault-alerts', 'DELIVERED',
         1, None, ago(hours=7)),
        (AN2, AR1, 'machine.downtime.started',
         json.dumps({"machine_id": MB1, "line_id": L_BETA, "plant_id": PLANT,
                     "new_state": "FAULT", "downtime_reason_code": "TOOL_CHANGE"}),
         'https://hooks.example.com/sf-fault-alerts', 'DELIVERED',
         1, None, ago(hours=6)),
        (AN3, AR1, 'machine.downtime.started',
         json.dumps({"machine_id": MB2, "line_id": L_BETA, "plant_id": PLANT,
                     "new_state": "FAULT", "downtime_reason_code": "COOLANT_LEAK"}),
         'https://hooks.example.com/sf-fault-alerts', 'FAILED',
         3, 'Connection timed out after 3 retries — check webhook URL',
         ago(hours=3)),
        (AN4, AR2, 'quality.nonconformance.raised',
         json.dumps({"machine_id": MB1, "line_id": L_BETA, "plant_id": PLANT,
                     "defect_code": "SURFACE_FINISH", "severity": "CRITICAL",
                     "quantity_affected": 3}),
         'https://hooks.example.com/sf-quality-alerts', 'DELIVERED',
         1, None, ago(hours=4)),
        (AN5, AR2, 'quality.nonconformance.raised',
         json.dumps({"machine_id": MA1, "line_id": L_ALPHA, "plant_id": PLANT,
                     "defect_code": "DIMENSIONAL", "severity": "MAJOR",
                     "quantity_affected": 5}),
         'https://hooks.example.com/sf-quality-alerts', 'DELIVERED',
         1, None, ago(hours=4, minutes=30)),
        (AN6, AR1, 'machine.downtime.started',
         json.dumps({"machine_id": MA2, "line_id": L_ALPHA, "plant_id": PLANT,
                     "new_state": "FAULT", "downtime_reason_code": "JAM"}),
         'https://hooks.example.com/sf-fault-alerts', 'FAILED',
         3, 'HTTP 503 — webhook endpoint unavailable',
         ago(hours=74)),
        (AN7, AR1, 'machine.downtime.started',
         json.dumps({"machine_id": MB1, "line_id": L_BETA, "plant_id": PLANT,
                     "new_state": "FAULT", "downtime_reason_code": "TOOL_CHANGE",
                     "day": "historical"}),
         'https://hooks.example.com/sf-fault-alerts', 'DELIVERED',
         1, None, ago(hours=98)),
        (AN8, AR1, 'machine.downtime.started',
         json.dumps({"machine_id": MA1, "line_id": L_ALPHA, "plant_id": PLANT,
                     "new_state": "FAULT", "downtime_reason_code": "ELECTRICAL_FAULT",
                     "day": "historical"}),
         'https://hooks.example.com/sf-fault-alerts', 'DELIVERED',
         1, None, ago(hours=122)),
    ]
    for n in notifications:
        await conn.execute("""
            INSERT INTO alert_notifications
              (id, rule_id, event_type, event_payload,
               webhook_url, status, attempts, error_message,
               delivered_at, created_at)
            VALUES ($1,$2,$3,$4::jsonb,$5,$6,$7,$8,$9,$9)
            ON CONFLICT (id) DO NOTHING
        """, *n)
    print(f"    alert_notifications: {len(notifications)}")


# ─── OEE verification summary ─────────────────────────────────────────────────

def print_oee_summary():
    print()
    print("─" * 60)
    print("Expected OEE with default UI settings (PPT=28800s, ICT=30s):")
    print()
    alpha_dt = 5400 + 1800 + 1800  # MA1 fault + MA1 break + MA2 jam
    alpha_rt = 28800 - alpha_dt
    alpha_av = alpha_rt / 28800
    alpha_pieces = 220 + 260 + 100
    alpha_conf   = 205 + 254 + 99
    alpha_perf = min(1.0, alpha_pieces * 30 / alpha_rt)
    alpha_qual = alpha_conf / alpha_pieces
    alpha_oee  = alpha_av * alpha_perf * alpha_qual
    print(f"  Assembly Line Alpha:")
    print(f"    Downtime : {alpha_dt}s = {alpha_dt/3600:.2f}h  (Avail {alpha_av*100:.1f}%)")
    print(f"    Perf     : {alpha_perf*100:.1f}%   Quality: {alpha_qual*100:.1f}%")
    print(f"    OEE      : {alpha_oee*100:.1f}%")
    print()
    beta_dt  = 3600 + 3600
    beta_rt  = 28800 - beta_dt
    beta_av  = beta_rt / 28800
    beta_pieces = 180 + 130 + 220
    beta_conf   = 171 + 123 + 218
    beta_perf = min(1.0, beta_pieces * 30 / beta_rt)
    beta_qual = beta_conf / beta_pieces
    beta_oee  = beta_av * beta_perf * beta_qual
    print(f"  CNC Machining Beta:")
    print(f"    Downtime : {beta_dt}s = {beta_dt/3600:.2f}h  (Avail {beta_av*100:.1f}%)")
    print(f"    Perf     : {beta_perf*100:.1f}%   Quality: {beta_qual*100:.1f}%")
    print(f"    OEE      : {beta_oee*100:.1f}%")
    print()
    print("Note: Performance uses ICT=30s (OEE Dashboard default).")
    print("      Fleet OEE endpoint uses per-machine ICT from S1 via gRPC.")
    print("─" * 60)


# ─── Main ─────────────────────────────────────────────────────────────────────

async def main():
    print()
    print("Shop Floor Demo Seed — NovaTech Industries, Wolfsburg Plant")
    print("=" * 60)

    all_dsns = [AUTH_DSN, PROD_DSN, QUAL_DSN, INTEL_DSN, INCID_DSN, ALERT_DSN]
    all_names = ["S0 auth_db", "S1 production_db", "S2 quality_db",
                 "S3 intelligence_db", "S4 incident_db", "S5 alerts_db"]
    for name, dsn in zip(all_names, all_dsns):
        try:
            conn = await asyncpg.connect(dsn)
            await conn.close()
        except Exception as e:
            print(f"  CANNOT CONNECT to {name}: {e}")
            print("  Ensure the stack is running: docker compose up -d")
            sys.exit(1)

    seed_fns = [seed_auth_users, seed_production, seed_quality,
                seed_intelligence, seed_incidents, seed_alerts]
    for fn, dsn in zip(seed_fns, all_dsns):
        conn = await asyncpg.connect(dsn)
        try:
            async with conn.transaction():
                await fn(conn)
        except Exception as e:
            print(f"  ERROR in {fn.__name__}: {e}")
            raise
        finally:
            await conn.close()

    print()
    print("Seed complete.")
    print_oee_summary()
    print()
    print("Demo credentials:")
    print("  Admin    — admin@gmail.com          / admin.test    (bootstrapped via .env)")
    print("  Operator — operator@gmail.com / operator.demo")
    print("  Viewer   — viewer@gmail.com   / viewer.demo")
    print()
    print("Demo workflow:")
    print("  1. http://localhost/dashboard")
    print("     → KPI summary: machines, incidents, today's quality")
    print("  2. http://localhost/intelligence/oee")
    print("     → Select line, PPT=28800, Break=0, ICT=30 → OEE ~58% / ~53%")
    print("  3. http://localhost/production/machines")
    print("     → 6 machines all RUNNING")
    print("  4. http://localhost/incidents")
    print("     → 8 incidents: CRITICAL (OPEN), MAJOR × 2 (1 INVESTIGATING), CLOSED × 2")
    print("  5. http://localhost/alerts")
    print("     → 4 alert rules, 8 notifications (2 FAILED)")
    print("  6. http://localhost/intelligence/downtime")
    print("     → 7-day downtime breakdown by reason and category")
    print()
    line_id = L_ALPHA
    print("API quick-check (macOS, run from host):")
    print(f'  FROM=$(date -u -v-8H +%Y-%m-%dT%H:%M:%SZ)')
    print(f'  TO=$(date -u +%Y-%m-%dT%H:%M:%SZ)')
    print(f'  curl "http://localhost/api/intelligence/analytics/lines/{line_id}/oee'
          f'?from_time=$FROM&to_time=$TO&planned_production_time_seconds=28800&ideal_cycle_time_seconds=30"')


if __name__ == "__main__":
    asyncio.run(main())
