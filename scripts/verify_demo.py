#!/usr/bin/env python3
"""
Verify demo seed for ShopFloor.

Checks:
  1. Row counts in all five databases
  2. OEE API returns non-null values for each machine
  3. Line OEE API returns availability for both lines
  4. Incidents and alert notifications are present

Usage (from project root):
    python3 scripts/verify_demo.py

Requires: Docker CLI, sf_postgres running; gateway accessible at http://localhost.
"""

import json
import subprocess
import sys
import urllib.request
import urllib.error
from datetime import datetime, timezone, timedelta

GATEWAY = "http://localhost"

LINE_A = "00000000-0000-0000-0000-000000000010"
LINE_B = "00000000-0000-0000-0000-000000000020"

MACHINES = {
    "MA1": "00000000-0000-0000-0000-000000000100",
    "MA2": "00000000-0000-0000-0000-000000000200",
    "MA3": "00000000-0000-0000-0000-000000000300",
    "MB1": "00000000-0000-0000-0000-000000000400",
    "MB2": "00000000-0000-0000-0000-000000000500",
    "MB3": "00000000-0000-0000-0000-000000000600",
}

PASS = "\033[32mPASS\033[0m"
FAIL = "\033[31mFAIL\033[0m"
WARN = "\033[33mWARN\033[0m"

failures = 0


def check(label: str, ok: bool, detail: str = "") -> None:
    global failures
    icon = PASS if ok else FAIL
    if not ok:
        failures += 1
    suffix = f"  ({detail})" if detail else ""
    print(f"  {icon}  {label}{suffix}")


def psql_count(db: str, table: str) -> int:
    proc = subprocess.run(
        [
            "docker", "exec", "-i", "sf_postgres",
            "psql", "-U", "postgres", "-d", db,
            "-t", "-A", "-c", f"SELECT COUNT(*) FROM {table};",
        ],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        return -1
    return int(proc.stdout.strip())


def api_get(path: str) -> dict | list | None:
    try:
        url = f"{GATEWAY}{path}"
        with urllib.request.urlopen(url, timeout=5) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        return {"_error": e.code, "_url": url}
    except Exception as e:
        return {"_error": str(e), "_url": path}


# ─────────────────────────────────────────────────────────────────────────────
# 1. Row counts
# ─────────────────────────────────────────────────────────────────────────────

def check_row_counts() -> None:
    print("\n── Row counts ───────────────────────────────────────────")

    counts = {
        "production_db": [
            ("production_lines",      2),
            ("machines",              6),
            ("shifts",                2),
            ("machine_severity_config", 4),
            ("machine_events",       24),
            ("machine_states",        6),
            ("downtime_periods",      6),
        ],
        "quality_db": [
            ("inspection_batches",   12),
            ("inspection_records",   12),
            ("nonconformance_records", 4),
        ],
        "intelligence_db": [
            ("machine_status_snapshots",  6),
            ("machine_downtime_records",  6),
            ("production_counts",        12),
        ],
        "incident_db": [
            ("incidents",              3),
            ("corrective_actions",     4),
            ("incident_audit_history", 3),
        ],
        "alerts_db": [
            ("alert_rules",        3),
            ("alert_notifications", 5),
        ],
    }

    for db, tables in counts.items():
        print(f"\n  {db}")
        for table, expected in tables:
            n = psql_count(db, table)
            ok = n >= expected
            check(f"{table}: {n} rows", ok,
                  f"expected ≥{expected}" if not ok else "")


# ─────────────────────────────────────────────────────────────────────────────
# 2. API health checks
# ─────────────────────────────────────────────────────────────────────────────

def check_service_health() -> None:
    print("\n── Service health ───────────────────────────────────────")
    for svc, path in [
        ("S1 production",   "/api/production/health"),
        ("S2 quality",      "/api/quality/health"),
        ("S3 intelligence", "/api/intelligence/health"),
        ("S4 incidents",    "/api/incidents/health"),
        ("S5 alerts",       "/api/alerts/health"),
        ("Gateway",         "/gateway/health"),
    ]:
        resp = api_get(path)
        ok = isinstance(resp, dict) and "_error" not in resp
        check(svc, ok, str(resp.get("_error", "")) if not ok else "")


# ─────────────────────────────────────────────────────────────────────────────
# 3. OEE API responses
# ─────────────────────────────────────────────────────────────────────────────

def check_oee() -> None:
    print("\n── OEE API (per-machine, auto-fetches ICT from gRPC) ────")

    now    = datetime.now(timezone.utc)
    t0     = now - timedelta(hours=8)
    ppt    = 28800

    from_q = t0.strftime("%Y-%m-%dT%H:%M:%SZ")
    to_q   = now.strftime("%Y-%m-%dT%H:%M:%SZ")

    for m, mid in MACHINES.items():
        path = (
            f"/api/intelligence/analytics/machines/{mid}/oee"
            f"?from_time={from_q}&to_time={to_q}"
            f"&planned_production_time_seconds={ppt}"
        )
        resp = api_get(path)

        if isinstance(resp, dict) and "_error" not in resp:
            avail = resp.get("availability")
            oee   = resp.get("oee")
            dq    = resp.get("data_quality", "?")
            ok    = avail is not None
            detail = (
                f"avail={avail:.3f} oee={oee:.3f} dq={dq}"
                if ok else f"availability=null, dq={dq}"
            )
            check(f"Machine {m} OEE", ok, detail)
        else:
            check(f"Machine {m} OEE", False, str(resp))

    print("\n── OEE API (per-line) ───────────────────────────────────")
    for label, line_id in [("Line A", LINE_A), ("Line B", LINE_B)]:
        path = (
            f"/api/intelligence/analytics/lines/{line_id}/oee"
            f"?from_time={from_q}&to_time={to_q}"
            f"&planned_production_time_seconds={ppt}"
        )
        resp = api_get(path)
        if isinstance(resp, dict) and "_error" not in resp:
            avail = resp.get("availability")
            dq    = resp.get("data_quality", "?")
            ok    = avail is not None
            detail = (
                f"avail={avail:.3f} dq={dq}"
                if ok else f"availability=null, dq={dq}"
            )
            check(f"{label} OEE", ok, detail)
        else:
            check(f"{label} OEE", False, str(resp))


# ─────────────────────────────────────────────────────────────────────────────
# 4. Data APIs
# ─────────────────────────────────────────────────────────────────────────────

def check_data_apis() -> None:
    print("\n── Data APIs ────────────────────────────────────────────")

    def items(r: dict | list) -> list:
        """Extract item list from either a plain list or a {items:[...]} paginated response."""
        if isinstance(r, list):
            return r
        if isinstance(r, dict) and "items" in r:
            return r["items"]
        return []

    # Production lines
    resp = api_get("/api/production/production-lines?page_size=100")
    rows = items(resp) if not (isinstance(resp, dict) and "_error" in resp) else []
    seeded = [l for l in rows if l.get("id") in {LINE_A, LINE_B}]
    check("Production lines visible", len(seeded) == 2, f"found {len(seeded)}/2 seeded lines")

    # Quality batches
    resp = api_get("/api/quality/inspection-batches?page_size=100")
    rows = items(resp) if not (isinstance(resp, dict) and "_error" in resp) else []
    check("Quality batches", len(rows) >= 12, f"found {len(rows)}")

    # Incidents
    resp = api_get("/api/incidents/incidents?page_size=20")
    rows = items(resp) if not (isinstance(resp, dict) and "_error" in resp) else []
    seeded = [i for i in rows if i.get("id") in {
        "00000000-0000-0000-000a-000000000001",
        "00000000-0000-0000-000a-000000000002",
        "00000000-0000-0000-000a-000000000003",
    }]
    check("Incidents visible", len(seeded) == 3, f"found {len(seeded)}/3 seeded incidents")

    # Alert rules
    resp = api_get("/api/alerts/alert-rules")
    rows = items(resp) if not (isinstance(resp, dict) and "_error" in resp) else []
    seeded = [r for r in rows if r.get("id") in {
        "00000000-0000-0000-000d-000000000001",
        "00000000-0000-0000-000d-000000000002",
        "00000000-0000-0000-000d-000000000003",
    }]
    check("Alert rules visible", len(seeded) == 3, f"found {len(seeded)}/3 seeded rules")

    # Nonconformances
    resp = api_get("/api/quality/nonconformances?page_size=20")
    rows = items(resp) if not (isinstance(resp, dict) and "_error" in resp) else []
    check("Nonconformances", len(rows) >= 4, f"found {len(rows)}")


# ─────────────────────────────────────────────────────────────────────────────
# Main
# ─────────────────────────────────────────────────────────────────────────────

def main() -> None:
    print("ShopFloor demo verification")
    print(f"  Gateway: {GATEWAY}")
    print(f"  Time:    {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}")

    check_row_counts()
    check_service_health()
    check_oee()
    check_data_apis()

    print(f"\n── Summary ──────────────────────────────────────────────")
    if failures == 0:
        print(f"  {PASS}  All checks passed")
    else:
        print(f"  {FAIL}  {failures} check(s) failed — review output above")
        sys.exit(1)


if __name__ == "__main__":
    main()
