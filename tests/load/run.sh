#!/usr/bin/env bash
# Load test against a separate copy of the stack, deleted afterwards.
#   bash tests/load/run.sh [users] [seconds]      (default 50 users for 60 s)
# Then checks that every borrow and return reached Analytics through Kafka.
set -u
cd "$(dirname "$0")/../.."
USERS=${1:-50}
SECONDS_TO_RUN=${2:-60}
STACK=(docker compose -p uniflow-tests -f docker-compose.yml -f tests/fault-tolerance/isolated.yml)
RESULTS=tests/load/results
export MSYS_NO_PATHCONV=1

sql() { "${STACK[@]}" exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d "$1" -Atc "$2"' _ "$1" "$2"; }
trap '"${STACK[@]}" down -v --remove-orphans > /dev/null 2>&1' EXIT

echo "== Starting a separate test stack"
SERVICES=(postgres kafka analytics analytics-consumer equipment equipment-outbox gateway)
# A cold start can be slow on a busy disk, so try twice.
"${STACK[@]}" up -d --wait "${SERVICES[@]}" > /dev/null 2>&1 || "${STACK[@]}" up -d --wait "${SERVICES[@]}" > /dev/null 2>&1 \
    || { echo "the test stack did not start"; exit 1; }
token() { "${STACK[@]}" exec -T analytics python -c "from app.dev_token import make_token; print(make_token('$1', '$2'))"; }
students=$(for n in $(seq 20); do token student "student-$n"; done | paste -sd, -)
admin=$(token admin admin-1)

echo "== $USERS users for ${SECONDS_TO_RUN}s through the gateway"
mkdir -p "$RESULTS"
folder=$(cd tests/load && pwd -W 2>/dev/null || pwd)
docker run --rm --network uniflow-tests_uniflow -v "$folder:/mnt/locust" \
    -e STUDENT_TOKENS="$students" -e ADMIN_TOKEN="$admin" \
    locustio/locust:2.48.0 -f /mnt/locust/locustfile.py --headless --host http://gateway \
    --users "$USERS" --spawn-rate 10 --run-time "${SECONDS_TO_RUN}s" --stop-timeout 5 \
    --csv /mnt/locust/results/run --only-summary 2>&1 | grep -vE '^\[.*(INFO|WARNING)/' | tail -25

echo
echo "== Did every borrow and return reach Analytics?"
for i in $(seq 60); do
    waiting=$(sql equipment_db "select count(*) from outbox_events where published_at is null")
    [ "$waiting" = 0 ] && break; sleep 2
done
borrowed=$(sql equipment_db "select count(*) from loans")
returned=$(sql equipment_db "select count(*) from loans where status = 'RETURNED'")
for i in $(seq 90); do
    counted=$(sql analytics_db "select coalesce(sum(event_count), 0) from daily_statistics where event_type in ('EquipmentBorrowed', 'EquipmentReturned')")
    [ "$counted" = $((borrowed + returned)) ] && break; sleep 2
done
echo "loans: $borrowed borrowed, $returned returned; outbox waiting: $waiting; Analytics counted: $counted"
if [ "$waiting" = 0 ] && [ "$counted" = $((borrowed + returned)) ]; then
    echo "PASS every borrow and return was counted exactly once"
else
    echo "FAIL expected $((borrowed + returned)) counted"; exit 1
fi
