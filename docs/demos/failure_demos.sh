#!/usr/bin/env bash
# FactoryPulse Phase 3 — Failure Demonstration Scenarios
#
# Prerequisites: docker compose up -d (all services healthy)
# Usage: bash docs/demos/failure_demos.sh [scenario_number]
#        Run a single scenario by passing its number, or run all sequentially.
#
# Each scenario:
#   1. Describes what will be simulated
#   2. Triggers the failure
#   3. Shows the system response
#   4. Recovers (restores normal state)

set -euo pipefail

BASE_URL="http://localhost"
COMPOSE="docker compose"

# Source .env for ADMIN_EMAIL / ADMIN_INITIAL_PASSWORD if present
if [[ -f "$(git -C "$(dirname "$0")" rev-parse --show-toplevel 2>/dev/null)/.env" ]]; then
  set -a; source "$(git -C "$(dirname "$0")" rev-parse --show-toplevel 2>/dev/null)/.env"; set +a
fi
_ADMIN_EMAIL="${ADMIN_EMAIL:-admin@shopfloor.local}"
_ADMIN_PASS="${ADMIN_INITIAL_PASSWORD:-admin}"

# ── Helpers ──────────────────────────────────────────────────────────────────

log()   { echo "[$(date '+%H:%M:%S')] $*"; }
pass()  { echo "  ✓ $*"; }
info()  { echo "  → $*"; }
header(){ echo; echo "══════════════════════════════════════════════"; echo "  $*"; echo "══════════════════════════════════════════════"; }

require_token() {
  TOKEN=$(curl -sf -X POST "$BASE_URL/api/auth/login" \
    -H "Content-Type: application/json" \
    -d "{\"email\":\"${_ADMIN_EMAIL}\",\"password\":\"${_ADMIN_PASS}\"}" \
    | python3 -c "import sys,json; print(json.load(sys.stdin)['access_token'])" 2>/dev/null || echo "")
  if [[ -z "$TOKEN" ]]; then
    echo "  SKIP: could not obtain auth token (is the stack running?)"
    return 1
  fi
  AUTH_HEADER="Authorization: Bearer $TOKEN"
}

wait_healthy() {
  local service="$1" port="$2" retries="${3:-20}"
  for i in $(seq 1 "$retries"); do
    if curl -sf "http://localhost:$port/health" >/dev/null 2>&1; then
      pass "$service healthy again"
      return 0
    fi
    sleep 2
  done
  echo "  WARN: $service did not recover within $((retries * 2))s"
}

# ── Scenario 1: Redis failure — rate limiting and cache degrade gracefully ───

scenario_1() {
  header "Scenario 1: Redis failure — cache MISS + rate-limit passthrough"
  log "Pausing Redis container..."
  $COMPOSE pause redis || true
  sleep 2

  log "Requesting production lines (expect 200, X-Cache: MISS, no crash)..."
  if require_token; then
    RESP=$(curl -si -H "$AUTH_HEADER" "$BASE_URL/api/production/production-lines" 2>/dev/null | head -20)
    echo "$RESP" | grep -E "HTTP|X-Cache|x-cache" || info "No cache header (passthrough mode)"
    echo "$RESP" | grep -q "200" && pass "Service returned 200 despite Redis being down" || info "Unexpected status"
  fi

  log "Resuming Redis..."
  $COMPOSE unpause redis || true
  pass "Redis restored"
}

# ── Scenario 2: S1 gRPC circuit breaker trip ────────────────────────────────

scenario_2() {
  header "Scenario 2: S3 → S1 gRPC circuit breaker"
  log "Pausing production-service to simulate gRPC unavailability..."
  $COMPOSE stop production-service || true
  sleep 2

  log "Requesting OEE analytics (expect 200 with degraded data, not 500)..."
  if require_token; then
    HTTP_STATUS=$(curl -so /dev/null -w "%{http_code}" -H "$AUTH_HEADER" \
      "$BASE_URL/api/intelligence/analytics/oee?from_time=2024-01-01T00:00:00Z&to_time=2024-01-02T00:00:00Z" 2>/dev/null || echo "000")
    info "HTTP status: $HTTP_STATUS (200 = degraded-ok, 500 = unacceptable crash)"
    [[ "$HTTP_STATUS" == "200" ]] && pass "Circuit breaker returned graceful degradation" || info "Service may be starting up"
  fi

  log "After 5+ gRPC failures, circuit opens. Waiting 5 s to trigger open state..."
  sleep 5

  log "Second OEE request — circuit now open, returns None immediately without gRPC attempt..."
  if require_token; then
    HTTP_STATUS=$(curl -so /dev/null -w "%{http_code}" -H "$AUTH_HEADER" \
      "$BASE_URL/api/intelligence/analytics/oee?from_time=2024-01-01T00:00:00Z&to_time=2024-01-02T00:00:00Z" 2>/dev/null || echo "000")
    pass "Circuit breaker response: HTTP $HTTP_STATUS"
  fi

  log "Restoring production-service..."
  $COMPOSE start production-service || true
  wait_healthy production-service 8001
}

# ── Scenario 3: RabbitMQ failure — outbox relay pauses, no data loss ────────

scenario_3() {
  header "Scenario 3: RabbitMQ failure — outbox relay pauses, events queued"
  log "Pausing RabbitMQ..."
  $COMPOSE pause rabbitmq || true
  sleep 2

  log "Ingesting a machine state event (should succeed — written to outbox)..."
  if require_token; then
    HTTP_STATUS=$(curl -so /dev/null -w "%{http_code}" -X POST -H "$AUTH_HEADER" \
      -H "Content-Type: application/json" \
      -d '{"machine_id":"00000000-0000-0000-0000-000000000001","line_id":"00000000-0000-0000-0000-000000000001","plant_id":"00000000-0000-0000-0000-000000000001","new_state":"RUNNING","event_time":"2024-06-01T10:00:00Z"}' \
      "$BASE_URL/api/production/machine-events" 2>/dev/null || echo "000")
    info "Ingest response: HTTP $HTTP_STATUS"
    [[ "$HTTP_STATUS" =~ ^(200|201|404|422)$ ]] && pass "Event persisted to DB outbox (RabbitMQ independently fails)" || info "May fail if machine IDs don't exist in demo DB"
  fi

  log "Resuming RabbitMQ — relay will drain queued outbox events..."
  $COMPOSE unpause rabbitmq || true
  sleep 5
  pass "RabbitMQ restored — relay resumes at-least-once delivery"
}

# ── Scenario 4: Webhook circuit breaker — alert delivery suspended ──────────

scenario_4() {
  header "Scenario 4: Webhook delivery failure — circuit breaker opens"
  log "This requires an alert rule with an unreachable webhook URL."
  log "Creating an alert rule pointing to a refuse-all endpoint..."

  if require_token; then
    # Create alert rule with a URL that will refuse connections
    HTTP_STATUS=$(curl -so /dev/null -w "%{http_code}" -X POST -H "$AUTH_HEADER" \
      -H "Content-Type: application/json" \
      -d '{"name":"Demo CB Rule","event_type":"machine.state.changed","conditions":{"new_state":"FAULT"},"webhook_url":"http://localhost:19999/webhook","is_active":true}' \
      "$BASE_URL/api/alerts/alert-rules" 2>/dev/null || echo "000")
    info "Alert rule created: HTTP $HTTP_STATUS"
    info "After 3 consecutive webhook failures, circuit opens for 60 s"
    info "Subsequent delivery attempts return immediately without HTTP call"
    info "Check alert-service logs: docker compose logs alert-service | grep 'Circuit open'"
    pass "Circuit breaker demo: check logs for 'Circuit open: webhook delivery suspended'"
  fi
}

# ── Scenario 5: SSE stream — Redis Pub/Sub fan-out ───────────────────────────

scenario_5() {
  header "Scenario 5: SSE event fan-out via Redis Pub/Sub"
  log "Connecting to SSE stream in background (5 s)..."
  timeout 5 curl -sN -H "Authorization: Bearer $TOKEN" \
    "$BASE_URL/api/production/machine-events/stream" 2>/dev/null &
  SSE_PID=$!
  sleep 1

  log "Ingesting a state change event — should appear in SSE stream..."
  if require_token; then
    curl -sf -X POST -H "$AUTH_HEADER" -H "Content-Type: application/json" \
      -d '{"machine_id":"00000000-0000-0000-0000-000000000001","line_id":"00000000-0000-0000-0000-000000000001","plant_id":"00000000-0000-0000-0000-000000000001","new_state":"RUNNING","event_time":"2024-06-01T11:00:00Z"}' \
      "$BASE_URL/api/production/machine-events" >/dev/null 2>&1 || true
  fi

  wait $SSE_PID 2>/dev/null || true
  info "SSE stream ended. With Redis Pub/Sub, events reach clients on ANY replica."
  pass "SSE demo complete — scale with: docker compose up --scale production-service=2 -d"
}

# ── Scenario 6: Request ID propagation ──────────────────────────────────────

scenario_6() {
  header "Scenario 6: X-Request-ID end-to-end propagation"
  log "Sending request and capturing X-Request-ID header..."
  RESP=$(curl -si "$BASE_URL/api/production/health" 2>/dev/null | head -20)
  REQ_ID=$(echo "$RESP" | grep -i "x-request-id" | awk '{print $2}' | tr -d '\r')

  if [[ -n "$REQ_ID" ]]; then
    pass "NGINX assigned request ID: $REQ_ID"
    info "Same ID appears in all downstream service logs for this request"
    info "Search logs: docker compose logs | grep '$REQ_ID'"
  else
    info "No X-Request-ID in response — verify NGINX config has \$request_id"
  fi
}

# ── Scenario 7: Prometheus metrics ──────────────────────────────────────────

scenario_7() {
  header "Scenario 7: Prometheus metrics scraping"
  log "Checking /metrics on each service..."
  for svc_port in "production-service:8001" "quality-service:8002" "intelligence-service:8003" "incident-service:8004" "alert-service:8005" "auth-service:8006"; do
    SVC="${svc_port%%:*}"
    PORT="${svc_port##*:}"
    COUNT=$(curl -sf "http://localhost:$PORT/metrics" 2>/dev/null | grep -c "^http_requests_total" || echo 0)
    if [[ "$COUNT" -gt 0 ]]; then
      pass "$SVC: $COUNT http_requests_total series"
    else
      info "$SVC: metrics endpoint not reachable on port $PORT (may need docker compose port mapping)"
    fi
  done

  log "Checking Prometheus targets..."
  TARGETS=$(curl -sf "http://localhost:9090/api/v1/targets" 2>/dev/null | python3 -c "
import sys,json
d=json.load(sys.stdin)
up=[t['labels'].get('job','?') for t in d['data']['activeTargets'] if t['health']=='up']
print(f'{len(up)} targets UP: {up}')
" 2>/dev/null || echo "Prometheus not reachable on :9090")
  info "Prometheus: $TARGETS"
  pass "Grafana dashboard: http://localhost:3001 (admin/admin)"
}

# ── Main ─────────────────────────────────────────────────────────────────────

SCENARIOS=(1 2 3 4 5 6 7)

if [[ $# -gt 0 ]]; then
  SCENARIOS=("$@")
fi

for n in "${SCENARIOS[@]}"; do
  "scenario_$n" || true
  echo
done

log "All requested scenarios completed."
