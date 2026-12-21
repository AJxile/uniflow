# Analytics Service — Software Architecture

**Project:** UniFlow — Distributed Campus Management System  
**Service:** Analytics Service (port 8006)  
**Owner:** Anas  
**Status:** Implemented and tested  
**Technology:** Python 3.12, FastAPI, SQLAlchemy 2, Alembic, PostgreSQL 17, Apache Kafka (confluent-kafka)

---

## 1. Overview

### 1.1 Purpose

The Analytics Service collects business events from the other UniFlow services through Kafka and turns them into statistics for administrators: reservations per day, booking outcomes, most requested resources and room utilization.

It never calls the other services and never reads their databases. Everything it knows arrives as Kafka events.

### 1.2 Objectives

- Consume events from Kafka reliably, without losing or double-counting any.
- Keep daily counters per event type and per resource.
- Set aside messages that can never be counted (Dead Letter Queue).
- Offer one overview endpoint for administrators.

---

## 2. Scope and Responsibilities

### 2.1 In Scope

1. Kafka consumption with manual offset commits.
2. Event validation against the shared envelope.
3. Daily statistics and resource usage counters.
4. Duplicate detection (idempotency).
5. Retry with backoff for temporary failures, DLQ for permanent ones.
6. The administrator statistics API.

### 2.2 Out of Scope

- Creating bookings, events or loans (owned by their services).
- Sending notifications.
- Raw event storage or replay of the full history.

---

## 3. Architectural Design

### 3.1 Architecture Style

Event-driven service with two processes built from the same image:

| Process | Container | Role |
|---|---|---|
| Web API | `analytics` | Serves the statistics to administrators. |
| Kafka consumer | `analytics-consumer` | Reads events and updates the counters. Can run several copies. |

### 3.2 Architectural Layers

| Layer | Responsibilities | Main Components |
|---|---|---|
| Presentation | HTTP routes | `routes/overview.py`, `routes/health.py` |
| Security | Login token, admin role | `security.py` |
| Messaging | Kafka loop, batches, offsets, DLQ | `consumer.py` |
| Processing | One message in, one result out | `processing.py` |
| Domain rules | Envelope validation, what each event changes | `events.py` |
| Persistence | Counters, processed events | `statistics.py`, `models.py`, `migrations/` |

### 3.3 Component Responsibilities

**Consumer (`consumer.py`)** reads up to 200 messages at a time, saves them in one database transaction, sends rejected messages to the DLQ, then commits the offsets.

**Processor (`processing.py`)** classifies each message as `COUNTED`, `DUPLICATE` or `REJECTED`, and re-raises temporary database errors so the batch is retried.

**Event rules (`events.py`)**

| Event | Effect |
|---|---|
| `BookingCreated` | Room: +1 request, + reserved minutes (dated by start time). |
| `BookingCancelled` | Room: reserved minutes given back. |
| `BookingRejected` | Room: +1 request. |
| `EquipmentBorrowed` | Equipment: +1 request. |
| Any valid event | +1 in the daily count for its type. |

**Statistics writer (`statistics.py`)** inserts the event ID into `processed_events` first; if it already exists, nothing else changes. Counters use upserts and never go below zero.

---

## 4. Internal Structure

```text
services/analytics/
├── app/
│   ├── main.py            # FastAPI app and error handlers
│   ├── config.py          # settings (topics, group, DLQ, JWT)
│   ├── consumer.py        # Kafka loop
│   ├── processing.py      # one message → one result
│   ├── events.py          # envelope and event rules
│   ├── statistics.py      # counter updates
│   ├── models.py          # tables
│   ├── security.py        # login token, admin role
│   ├── metrics.py         # Prometheus metrics
│   ├── dev_token.py       # test tokens until Auth exists
│   └── routes/            # overview, health
├── migrations/            # Alembic
├── tests/                 # 57 tests, real PostgreSQL
└── Dockerfile
```

---

## 5. Data Architecture

### 5.1 Database

PostgreSQL database `analytics_db`, owned by `analytics_user`. Only this service reads it.

### 5.2 Main Entities

#### DailyStatistic

| Attribute | Type | Description |
|---|---|---|
| stat_date | DATE | The day (UTC). |
| event_type | VARCHAR(100) | For example `BookingCreated`. |
| event_count | BIGINT ≥ 0 | Events of that type that day. |

#### ResourceUsage

| Attribute | Type | Description |
|---|---|---|
| usage_date | DATE | The day. |
| resource_type | `room` or `equipment` | Kind of resource. |
| resource_id | VARCHAR(100) | Room or equipment identifier. |
| request_count | BIGINT ≥ 0 | How often it was requested. |
| reserved_minutes | BIGINT ≥ 0 | Minutes booked (rooms). |

#### ProcessedEvent

| Attribute | Type | Description |
|---|---|---|
| event_id | VARCHAR(100), primary key | ID of a counted event. |
| event_type | VARCHAR(100) | Its type. |
| processed_at | TIMESTAMP | When it was counted. |

---

## 6. API Design

| Method | Endpoint | Who | Description |
|---|---|---|---|
| GET | `/api/analytics/overview?from=&to=` | admin | Statistics for a period (default last 30 days, at most 366). |
| GET | `/health/live`, `/health/ready` | anyone | Health checks. |
| GET | `/metrics` | Prometheus | Metrics. |

The overview returns: reservations per day (missing days filled with 0), booking status counts, events by type, requests by resource type, the 10 most requested resources and room utilization (reserved minutes ÷ 720 open minutes per day).

---

## 7. Kafka Integration

### 7.1 Communication Model

| Setting | Value |
|---|---|
| Topic | `campus.events` (Tesnim's draft) |
| Consumer group | `analytics-service-group` |
| Dead Letter Queue | `campus.events.analytics.dlq` |
| Offset commit | Manual, after the database commit |
| Start position for a new group | Oldest available message |

### 7.2 Processing Flow

```text
Kafka ──► read batch (≤200) ──► one DB transaction
                                  ├─ per message: savepoint
                                  │    ├─ invalid      → REJECTED
                                  │    ├─ seen before  → DUPLICATE
                                  │    └─ new          → COUNTED
                                  └─ commit
          ──► rejected messages → DLQ (with reason headers)
          ──► commit Kafka offsets
```

### 7.3 Event Handling Rules

- Unknown event types are counted by type only.
- Invalid JSON or missing fields go to the DLQ, never block the queue.
- A message the database refuses is undone alone (savepoint); the rest of the batch is kept.

---

## 8. Reliability and Fault Tolerance

### 8.1 Idempotent Processing
`processed_events` and the counters change in the same transaction, so an event is counted exactly once even if Kafka delivers it again.

### 8.2 Offset Management
Offsets are committed only after the counts are saved. A crash before the commit means the batch is read again and recognised as duplicates.

### 8.3 Retry Mechanism
Temporary database errors undo the whole batch, rewind Kafka to its first message and wait 1, 2, 4… up to 30 seconds.

### 8.4 Dead Letter Queue
Rejected messages are copied unchanged with headers `dlq.original_topic`, `dlq.original_partition`, `dlq.original_offset`, `dlq.consumer_group`, `dlq.error`, `dlq.failed_at`. If the DLQ itself cannot be reached, the batch is retried.

### 8.5 Delivery Semantics
At-least-once delivery from Kafka, effectively exactly-once counting thanks to idempotency.

### 8.6 Scaling
Several consumer copies share the topic's 3 partitions (`docker compose up --scale analytics-consumer=3`).

---

## 9. Security Considerations

- The overview is for administrators only (`401` without token, `403` for other roles).
- No personal data is stored: only counts and resource IDs.
- Non-root container, port bound to `127.0.0.1`, password from `.env`.

---

## 10. Testing Strategy

| Test Level | What is checked |
|---|---|
| Unit tests | Envelope validation and event rules. |
| Database tests | Migrations, counters, duplicates, never-negative values. |
| Consumer tests | Batches, offsets, DLQ, retry, with fake Kafka objects. |
| API tests | Overview content and access rules. |
| Failure tests | Consumer stopped, duplicates, broken messages, database down. |
| Performance | 3,000 messages in 17 s with one consumer. |

Results: [`docs/test-results.md`](../test-results.md).

---

## 11. Architectural Decisions and Open Questions

**Decisions**
- Batches of up to 200 messages per transaction: about 17 times faster than one message per transaction.
- Counters instead of raw event storage: small and fast to query.

**Open questions**
- How to get the room list and opening hours for utilization (Islem).
- Final topic names and envelope (Tesnim).
- DLQ replay tool and its owner.
