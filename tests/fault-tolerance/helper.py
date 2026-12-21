"""Test helper. Runs inside the Analytics container of the test stack, which has the
Kafka client and can reach the other containers:

    docker compose exec -T analytics python - <command> [args] < helper.py

Commands:
    borrow <count>         borrow and return items through the gateway, print "ok <n>"
    send <kind> <id>...    send hand-made events to campus.events
    flood <count> <tag>    send <count> distinct BookingRejected events quickly
    dlq                    print the messages set aside by Analytics
"""

import json
import sys
import time
import urllib.error
import urllib.request

from confluent_kafka import Consumer, Producer

from app.dev_token import make_token

KAFKA = "kafka:9092"
TOPIC = "campus.events"
DLQ = "campus.events.analytics.dlq"
GATEWAY = "http://gateway"


def call(method, path, token, body=None):
    request = urllib.request.Request(
        GATEWAY + path,
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, json.loads(response.read() or b"null")
    except urllib.error.HTTPError as error:
        return error.code, None


def borrow(count):
    admin, student = make_token("admin", "admin-1"), make_token("student", "tester")
    status, item = call("POST", "/api/equipment", admin,
                        {"name": "Failure test item", "category": "test", "total_quantity": count})
    assert status == 201, status
    ok = 0
    for _ in range(count):
        status, loan = call("POST", "/api/loans", student, {"equipment_id": item["equipment_id"]})
        ok += status == 201
    print(f"ok {ok}")


def event(kind, event_id):
    payloads = {
        "created": ("BookingCreated", {"room_id": "LAB-01", "start_time": "2026-12-21T10:00:00Z",
                                       "end_time": "2026-12-21T11:00:00Z"}),
        "rejected": ("BookingRejected", {"room_id": "LAB-01"}),
        "backwards": ("BookingCreated", {"room_id": "LAB-01", "start_time": "2026-12-21T11:00:00Z",
                                         "end_time": "2026-12-21T10:00:00Z"}),
    }
    if kind == "junk":
        return b"this is not json"
    event_type, payload = payloads[kind]
    return json.dumps({
        "event_id": event_id, "event_type": event_type, "occurred_at": "2026-12-21T09:00:00Z",
        "source": "failure-test", "version": 1, "aggregate_id": "LAB-01", "payload": payload,
    }).encode()


def producer():
    return Producer({"bootstrap.servers": KAFKA, "acks": "all", "linger.ms": 5})


def send(kind, ids):
    out = producer()
    for event_id in ids:
        out.produce(TOPIC, key=event_id.encode(), value=event(kind, event_id))
    print(f"sent {len(ids) - out.flush(15)}")


def flood(count, tag):
    out = producer()
    start = time.monotonic()
    for n in range(count):
        out.produce(TOPIC, key=f"{tag}-{n}".encode(), value=event("rejected", f"{tag}-{n}"))
        out.poll(0)
    left = out.flush(30)
    print(f"sent {count - left} in {time.monotonic() - start:.1f}s")


def dlq():
    reader = Consumer({"bootstrap.servers": KAFKA, "group.id": f"dlq-reader-{time.time()}",
                       "auto.offset.reset": "earliest", "enable.auto.commit": False})
    reader.subscribe([DLQ])
    empty = 0
    while empty < 5:
        message = reader.poll(1.0)
        if message is None or message.error():
            empty += 1
            continue
        headers = {key: value.decode() for key, value in message.headers() or []}
        print(f"set aside | {headers.get('dlq.error')}")
    reader.close()


command = sys.argv[1]
if command == "borrow":
    borrow(int(sys.argv[2]))
elif command == "send":
    send(sys.argv[2], sys.argv[3:])
elif command == "flood":
    flood(int(sys.argv[2]), sys.argv[3])
elif command == "dlq":
    dlq()
else:
    sys.exit(__doc__)
