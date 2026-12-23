#!/usr/bin/env bash
# Checks the API gateway against the running stack.
#   docker compose up -d --build --wait
#   bash tests/integration/gateway.sh
set -u
GATEWAY="${GATEWAY:-http://127.0.0.1:8080}"
failures=0

check() {  # check <name> <expected> <actual>
    if [ "$2" = "$3" ]; then echo "PASS $1"; else echo "FAIL $1: expected $2, got $3"; failures=$((failures + 1)); fi
}
status() { curl -s -o /dev/null -w '%{http_code}' "$@"; }

ADMIN=$(docker compose exec -T analytics python -m app.dev_token admin)
STUDENT=$(docker compose exec -T analytics python -m app.dev_token student)

check "gateway health" 200 "$(status "$GATEWAY/health")"
check "equipment needs a login" 401 "$(status "$GATEWAY/api/equipment")"
check "the login token is passed on" 200 "$(status -H "Authorization: Bearer $STUDENT" "$GATEWAY/api/equipment")"
check "loans go to equipment" 200 "$(status -H "Authorization: Bearer $STUDENT" "$GATEWAY/api/loans/me")"
check "analytics: students refused" 403 "$(status -H "Authorization: Bearer $STUDENT" "$GATEWAY/api/analytics/overview")"
check "analytics: admins allowed" 200 "$(status -H "Authorization: Bearer $ADMIN" "$GATEWAY/api/analytics/overview")"
check "a service that is not running" 503 "$(status "$GATEWAY/api/audit/logs")"
check "its answer is JSON" '{"detail":"service unavailable"}' "$(curl -s "$GATEWAY/api/audit/logs")"
check "unknown path" 404 "$(status "$GATEWAY/nothing-here")"
check "no lookalike paths" 404 "$(status "$GATEWAY/api/equipmentX")"

# A real account from Auth: its token must work in the other services too.
post() { curl -s -X POST -H 'Content-Type: application/json' -d "$2" "$GATEWAY$1"; }
email="check-$(date +%s)-$RANDOM@example.com"
post /api/auth/register "{\"first_name\":\"Gateway\",\"last_name\":\"Check\",\"email\":\"$email\",\"password\":\"gateway-check\"}" > /dev/null
REAL=$(post /api/auth/login "{\"email\":\"$email\",\"password\":\"gateway-check\"}" | sed -E 's/.*"access_token":"([^"]+)".*/\1/')
for path in users/me rooms bookings/me equipment; do
    check "a token from Auth works for /api/$path" 200 "$(status -H "Authorization: Bearer $REAL" "$GATEWAY/api/$path")"
done

header() { curl -s -D - -o /dev/null "$@" | tr -d '\r' | awk -F': ' 'tolower($1)=="x-correlation-id"{print $2}' | tail -1; }
check "a correlation ID is kept" demo-123 "$(header -H 'X-Correlation-ID: demo-123' "$GATEWAY/health")"
generated=$(header "$GATEWAY/health")
check "a correlation ID is made when missing" 32 "${#generated}"
# Borrow through the gateway, then look for the ID in Equipment's outbox message.
item=$(curl -s -X POST -H "Authorization: Bearer $ADMIN" -H 'Content-Type: application/json' \
    -d '{"name":"Gateway check","category":"test","total_quantity":1}' "$GATEWAY/api/equipment" \
    | sed -E 's/.*"equipment_id":"([^"]+)".*/\1/')
curl -s -o /dev/null -X POST -H "Authorization: Bearer $STUDENT" -H 'Content-Type: application/json' \
    -H "X-Correlation-ID: check-$item" -d "{\"equipment_id\":\"$item\"}" "$GATEWAY/api/loans"
seen=$(docker compose exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d equipment_db -Atc "$1"' _ \
    "select count(*) from outbox_events where payload->>'correlation_id' = 'check-$item'")
check "the service receives the same ID" 1 "$seen"

echo
if [ "$failures" -eq 0 ]; then echo "All gateway checks passed"; else echo "$failures check(s) failed"; exit 1; fi
