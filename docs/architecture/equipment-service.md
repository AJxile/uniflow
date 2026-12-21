# Equipment Management Service — Software Architecture

**Project:** UniFlow — Distributed Campus Management System  
**Service:** Equipment Management Service (port 8004)  
**Owner:** Anas  
**Status:** Implemented and tested  
**Technology:** Python 3.12, FastAPI, SQLAlchemy 2, Alembic, PostgreSQL 17, Apache Kafka (confluent-kafka)

---

## 1. Overview

### 1.1 Purpose

The Equipment Management Service manages the university's shared equipment (projectors, laptops, cameras, lab kits) and the loans of that equipment to students and staff.

It records who borrowed what, how many, and when it is due back, and it guarantees that the university never lends more items than it owns.

### 1.2 Objectives

- Show the available equipment and stock.
- Let any signed-in user borrow and return equipment.
- Let administrators add equipment and change quantities.
- Prevent over-lending, including when many users borrow the last item at the same time.
- Publish every borrow and return to Kafka without ever losing a message.

---

## 2. Scope and Responsibilities

### 2.1 In Scope

1. Equipment catalogue and stock levels.
2. Borrowing, with a due date (7 days by default).
3. Returning, by the borrower or an administrator.
4. A user's own loan history.
5. Publishing `EquipmentBorrowed` and `EquipmentReturned` events through a transactional outbox.

### 2.2 Out of Scope

- User accounts and login (Auth Service).
- Rooms and bookings (Booking Service).
- Reminders for late returns (Notification Service, through Kafka events).
- Statistics (Analytics Service).

---

## 3. Architectural Design

### 3.1 Architecture Style

Layered service with two processes built from the same image:

| Process | Container | Role |
|---|---|---|
| Web API | `equipment` | Answers HTTP requests and writes loans and outbox rows in one transaction. |
| Outbox publisher | `equipment-outbox` | Reads unsent outbox rows and sends them to Kafka. |

### 3.2 Architectural Layers

| Layer | Responsibilities | Main Components |
|---|---|---|
| Presentation | HTTP routes, request and response schemas | `routes/equipment.py`, `routes/loans.py`, `routes/health.py` |
| Security | Login token checks, roles | `security.py` (`current_user`, `admin`) |
| Business rules | Stock, borrowing, returning, outbox messages | `stock.py` |
| Persistence | Tables and migrations | `models.py`, `migrations/` (Alembic) |
| Messaging | Sending outbox rows to Kafka | `outbox.py` |
| Observability | Metrics and correlation IDs | `metrics.py`, `correlation.py` |

### 3.3 Component Responsibilities

**Routes** validate input (for example, quantity between 1 and 100) and call the business rules inside one database transaction.

**Business rules (`stock.py`)**
- *Borrow*: takes stock with one conditional `UPDATE ... WHERE available_quantity >= quantity`. If no row changes, the answer is `409 not enough in stock`. Then it creates the loan and an outbox row.
- *Return*: locks the loan (`SELECT ... FOR UPDATE`), checks the owner or admin and that it is still active, gives the stock back, and adds an outbox row.
- *Change total*: never below the number currently on loan.

**Outbox publisher** sends waiting messages in batches of 100, in the order they were saved, and marks them published only after Kafka confirms.

---

## 4. Internal Structure

```text
services/equipment/
├── app/
│   ├── main.py            # FastAPI app, error handlers, middleware
│   ├── config.py          # settings from environment variables
│   ├── database.py        # engine, transactions
│   ├── models.py          # tables
│   ├── stock.py           # business rules
│   ├── security.py        # login tokens and roles
│   ├── outbox.py          # Kafka publisher process
│   ├── metrics.py         # Prometheus metrics
│   ├── correlation.py     # X-Correlation-ID
│   └── routes/            # equipment, loans, health
├── migrations/            # Alembic database migrations
├── tests/                 # 30 tests, real PostgreSQL
└── Dockerfile
```

---

## 5. Data Architecture

### 5.1 Database

PostgreSQL database `equipment_db`, owned by `equipment_user`. No other service reads it.

### 5.2 Main Entities

#### Equipment

| Attribute | Type | Description |
|---|---|---|
| equipment_id | UUID | Unique identifier. |
| name | VARCHAR(100) | For example "Epson projector". |
| category | VARCHAR(50) | For example "projector". |
| total_quantity | INTEGER ≥ 0 | How many the university owns. |
| available_quantity | INTEGER, 0 ≤ x ≤ total | How many can be borrowed now. |
| created_at | TIMESTAMP | Creation time. |

#### Loan

| Attribute | Type | Description |
|---|---|---|
| loan_id | UUID | Unique identifier. |
| equipment_id | UUID, foreign key | The item borrowed. |
| user_id | VARCHAR(100) | From the login token (users live in the Auth Service). |
| quantity | INTEGER > 0 | How many. |
| borrowed_at / due_at | TIMESTAMP | Start and due date. |
| returned_at | TIMESTAMP, nullable | Set on return. |
| status | `ACTIVE` or `RETURNED` | Must match `returned_at`. |

#### OutboxEvent

| Attribute | Type | Description |
|---|---|---|
| event_id | UUID | Also the Kafka event ID. |
| position | BIGINT identity | Sending order. |
| topic / key | VARCHAR | Kafka topic and key (the equipment ID). |
| payload | JSONB | The full event envelope. |
| created_at / published_at | TIMESTAMP | Saved and confirmed by Kafka. |
| attempts / last_error | INTEGER / VARCHAR | Failed sending attempts. |

Database constraints enforce the rules even if code has a bug: stock never negative, never above total, status consistent.

---

## 6. API Design

All paths are reached through the API Gateway (`http://127.0.0.1:8080`).

| Method | Endpoint | Who | Description |
|---|---|---|---|
| GET | `/api/equipment` | signed in | List equipment and availability. |
| GET | `/api/equipment/{id}` | signed in | One item. |
| POST | `/api/equipment` | admin | Add an item. |
| PATCH | `/api/equipment/{id}` | admin | Change the total quantity. |
| POST | `/api/loans` | signed in | Borrow. `409` if not enough stock. |
| GET | `/api/loans/me` | signed in | The user's own loans, newest first. |
| POST | `/api/loans/{id}/return` | borrower or admin | Return. `409` if already returned. |
| GET | `/health/live`, `/health/ready` | anyone | Health checks. |
| GET | `/metrics` | Prometheus | Metrics (not exposed by the gateway). |

Errors: `401` not signed in, `403` not allowed, `404` not found, `409` conflict, `422` invalid input, `503` database unavailable.

---

## 7. Kafka Integration

### 7.1 Published Events

Topic `campus.events` (following Tesnim's event contract draft), key = equipment ID, so all events of one item stay in order.

| Event | When | Payload |
|---|---|---|
| `EquipmentBorrowed` | A loan is created | loan_id, equipment_id, user_id, quantity, borrowed_at, due_at |
| `EquipmentReturned` | A loan is returned | loan_id, equipment_id, user_id, quantity, returned_at |

Envelope: `event_id`, `event_type`, `occurred_at`, `source` (`equipment-service`), `version`, `aggregate_id`, `correlation_id`, `payload`.

### 7.2 Transactional Outbox

1. The loan change and the outbox row are saved in **one** database transaction: never one without the other.
2. The outbox publisher sends unsent rows (`FOR UPDATE SKIP LOCKED`, so two publishers never send the same row).
3. Rows are marked published only after Kafka confirms (`acks=all`, idempotent producer).
4. If Kafka is down, rows stay in the outbox and the publisher retries with a growing delay (1 s up to 30 s).

Delivery is **at least once**: a crash right after Kafka's confirmation can send a message twice. Consumers remove duplicates with `event_id`.

---

## 8. Reliability and Concurrency

| Risk | Protection |
|---|---|
| Two users take the last item | Conditional `UPDATE`: only one succeeds, the other gets `409`. |
| Two "return" clicks at once | Row lock on the loan: the second sees `RETURNED` and gets `409`. |
| Kafka down | Borrowing keeps working; messages wait in the outbox. |
| Database down | `503` answers; connections are re-checked before use. |
| Lost message | Impossible by design: change and message share one transaction. |

---

## 9. Security Considerations

- Every endpoint except health requires a login token (JWT, HS256, audience `uniflow`). Placeholder format until the Auth Service is ready.
- Role `admin` manages stock; anyone else can only borrow and return their own loans.
- The container runs as a non-root user; the port is bound to `127.0.0.1` only.
- The database password comes from `.env`, which is never committed.

---

## 10. Testing Strategy

| Test Level | What is checked |
|---|---|
| API tests | Every endpoint, roles, ownership, errors. |
| Database tests | Migrations create exactly the tables in the models and can be undone. |
| Concurrency tests | 10 threads borrow the last item: exactly 1 succeeds. 10 return clicks: stock goes back once. |
| Outbox tests | Sending, marking, retry when Kafka or the database is down. |
| Failure tests | Kafka stopped: borrowing works, messages sent later (`tests/fault-tolerance`). |
| Load test | 50 users, 0 errors (`tests/load`). |

Results: [`docs/test-results.md`](../test-results.md).

---

## 11. Architectural Decisions and Open Questions

**Decisions**
- Outbox instead of sending to Kafka directly from the request.
- `GET /api/loans/me` added (not in the original design) so the UI can show due dates.

**Open questions**
- Final JWT format and role names (Islem).
- Final topic name and event envelope (Tesnim).
- Whether some roles (for example teachers) get different borrowing rules.
