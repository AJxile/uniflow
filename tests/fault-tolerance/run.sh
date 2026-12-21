#!/usr/bin/env bash
# Failure tests against a separate copy of the stack, deleted afterwards.
#   bash tests/fault-tolerance/run.sh
# Takes about 5 minutes. Needs the images built once: docker compose build
set -u
cd "$(dirname "$0")/../.."
# Git Bash on Windows: pass /opt/... paths to Docker unchanged.
export MSYS_NO_PATHCONV=1
STACK=(docker compose -p uniflow-tests -f docker-compose.yml -f tests/fault-tolerance/isolated.yml)
SERVICES=(postgres kafka analytics analytics-consumer equipment equipment-outbox gateway)
failures=0

say() { printf '\n== %s\n' "$*"; }
check() {  # check <name> <expected> <actual>
    if [ "$2" = "$3" ]; then echo "PASS $1"; else echo "FAIL $1: expected $2, got $3"; failures=$((failures + 1)); fi
}
helper() { "${STACK[@]}" exec -T analytics python - "$@" < tests/fault-tolerance/helper.py; }
sql() {  # sql <database> <query>
    "${STACK[@]}" exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d "$1" -Atc "$2"' _ "$1" "$2"
}
counted() { sql analytics_db "select coalesce(sum(event_count), 0) from daily_statistics where event_type = '$1'"; }
waiting() { sql equipment_db "select count(*) from outbox_events where published_at is null"; }
lag() {
    local described
    described=$("${STACK[@]}" exec -T kafka /opt/kafka/bin/kafka-consumer-groups.sh \
        --bootstrap-server localhost:9092 --describe --group analytics-service-group 2>/dev/null) \
        || { echo "could not read the lag"; return; }
    echo "$described" | awk '$2 == "campus.events" && $5 ~ /^[0-9]+$/ {
              # No saved position yet ("-") means nothing in that partition was read.
              sum += ($4 ~ /^[0-9]+$/) ? $5 - $4 : $5
          } END { print sum + 0 }'
}
wait_until() {  # wait_until <seconds> <expected> <command...>: retry until the command prints expected
    local deadline=$((SECONDS + $1)) expected=$2 value; shift 2
    while :; do
        value=$("$@" 2>/dev/null)
        [ "$value" = "$expected" ] || [ $SECONDS -ge $deadline ] && { echo "$value"; return; }
        sleep 2
    done
}
healthy() { "${STACK[@]}" up -d --wait "$@" > /dev/null 2>&1; }

trap '"${STACK[@]}" down -v --remove-orphans > /dev/null 2>&1' EXIT

say "Starting a separate test stack"
# A cold start can be slow on a busy disk, so try twice.
healthy "${SERVICES[@]}" || healthy "${SERVICES[@]}" || { echo "the test stack did not start"; exit 1; }
helper borrow 1 > /dev/null   # creates the campus.events topic
wait_until 60 1 counted EquipmentBorrowed > /dev/null

say "1. Analytics consumer stopped, then restarted"
before=$(counted EquipmentBorrowed)
"${STACK[@]}" stop analytics-consumer > /dev/null 2>&1
check "borrowing works while Analytics is stopped" "ok 5" "$(helper borrow 5)"
check "Kafka holds the 5 unread messages" 5 "$(wait_until 30 5 lag)"
healthy analytics-consumer
check "after the restart all 5 are counted" $((before + 5)) "$(wait_until 60 $((before + 5)) counted EquipmentBorrowed)"
check "nothing left unread" 0 "$(wait_until 30 0 lag)"

say "2. Repeated and broken messages"
before=$(counted BookingCreated)
helper send created dup-1 dup-1 dup-1 > /dev/null
helper send junk junk-1 > /dev/null
helper send backwards bad-1 > /dev/null
check "a message sent 3 times is counted once" $((before + 1)) "$(wait_until 30 $((before + 1)) counted BookingCreated)"
sleep 3
reasons=$(helper dlq)
echo "$reasons" | sed 's/^/     /'
check "the 2 broken messages are set aside" 2 "$(echo "$reasons" | grep -c 'set aside')"
check "consumer still healthy" healthy "$("${STACK[@]}" ps analytics-consumer --format '{{.Health}}')"

say "3. Kafka down"
before=$(counted EquipmentBorrowed)
"${STACK[@]}" stop kafka > /dev/null 2>&1
check "borrowing still works while Kafka is down" "ok 3" "$(helper borrow 3)"
sleep 5
check "the 3 messages wait in the outbox" 3 "$(waiting)"
healthy kafka
check "once Kafka is back the outbox is emptied" 0 "$(wait_until 120 0 waiting)"
check "and Analytics counts all 3" $((before + 3)) "$(wait_until 60 $((before + 3)) counted EquipmentBorrowed)"

say "4. Analytics database down"
before=$(counted BookingCreated)
"${STACK[@]}" stop postgres > /dev/null 2>&1
helper send created db-1 db-2 db-3 > /dev/null
sleep 10
check "the consumer waits instead of losing messages" 3 "$(lag)"
healthy postgres
check "once the database is back all 3 are counted" $((before + 3)) "$(wait_until 90 $((before + 3)) counted BookingCreated)"
check "Equipment works again too" "ok 1" "$(helper borrow 1)"

say "5. More consumers in the group"
COUNT=3000
for consumers in 1 3; do
    "${STACK[@]}" stop analytics-consumer > /dev/null 2>&1
    before=$(counted BookingRejected)
    helper flood $COUNT "scale-$consumers" > /dev/null
    peak=$(lag)
    start=$SECONDS
    healthy --scale analytics-consumer=$consumers analytics-consumer
    done_count=$(wait_until 300 $((before + COUNT)) counted BookingRejected)
    took=$((SECONDS - start))
    check "$consumers consumer(s) handle all $COUNT messages" $((before + COUNT)) "$done_count"
    echo "     lag before start: $peak, time to catch up: ${took}s (about $((COUNT / (took > 0 ? took : 1))) messages/s)"
done
"${STACK[@]}" exec -T kafka /opt/kafka/bin/kafka-consumer-groups.sh --bootstrap-server localhost:9092 \
    --describe --group analytics-service-group 2>/dev/null | awk 'NR > 1 && $2 == "campus.events" { print "     partition " $3 " -> " $7 }'

echo
if [ "$failures" -eq 0 ]; then echo "All failure tests passed"; else echo "$failures check(s) failed"; exit 1; fi
