# UniFlow

A distributed campus management system for **room reservations**, **campus events** and **equipment borrowing**, built on microservices and Apache Kafka.

> Status: Kafka, PostgreSQL, Auth, Booking, Equipment and Analytics run locally. Booking and
> Equipment publish what happened to Kafka; Analytics counts it and shows the statistics.

## Tech stack

| Area | Tools |
|---|---|
| Web UI | React + TypeScript |
| APIs and persistence | Python, FastAPI, Pydantic, SQLAlchemy, PostgreSQL |
| Event streaming | Apache Kafka (KRaft mode) |
| Deployment | Docker Compose, Nginx (API gateway) |
| Monitoring and testing | Prometheus, Grafana, pytest, Locust |

## Services

| Service | Port | Owner |
|---|---|---|
| Auth | 8001 | Islem |
| Booking | 8002 | Islem |
| Event | 8003 | Tesnim |
| Equipment | 8004 | Anas |
| Notification | 8005 | Tesnim |
| Analytics | 8006 | Anas |
| Audit | 8007 | _unassigned_ |

Kafka infrastructure and event contracts: Tesnim. API gateway, Docker and monitoring: Anas.

## Repository layout

```
frontend/          React app
services/          one folder per service (auth, booking, event, equipment,
                   notification, analytics, audit)
infrastructure/    kafka, nginx, postgres, prometheus, grafana config
shared/
  event-schemas/   Kafka event formats every service must follow
  common-utils/    shared code (e.g. JWT checking)
tests/             integration, load, fault-tolerance
docs/              architecture, API, UML
```

## Getting started

Requirements: Git and Docker (Docker Desktop on Windows, or Docker Engine on Linux / WSL / a VM).

```bash
git clone https://github.com/AJxile/uniflow.git
cd uniflow
```

Create your settings file, then open `.env` and change the passwords:

```bash
cp .env.example .env
```

Start everything:

```bash
docker compose up -d --build --wait
```

| Task | Command |
|---|---|
| See what is running | `docker compose ps` |
| Read the logs | `docker compose logs -f kafka` |
| Stop, keep the data | `docker compose down` |
| Stop and **delete all data** | `docker compose down -v` |

### Addresses

The website and anyone testing the APIs use the **gateway**:
`http://127.0.0.1:8080/api/...` (for example `/api/equipment`). It sends each path
to the service that owns it, passes the login token on, and gives every request an
`X-Correlation-ID`. A service that isn't running yet answers `503`.

| | From a container | From your own machine |
|---|---|---|
| Gateway | `gateway:80` | `http://127.0.0.1:8080` |
| Kafka | `kafka:9092` | `127.0.0.1:9094` |
| PostgreSQL | `postgres:5432` | `127.0.0.1:5433` |
| Auth | `auth:8001` | `http://127.0.0.1:8001/docs` |
| Auth outbox | no address: it only sends to Kafka | `docker compose logs -f auth-outbox` |
| Booking | `booking:8002` | `http://127.0.0.1:8002/docs` |
| Booking outbox | no address: it only sends to Kafka | `docker compose logs -f booking-outbox` |
| Booking consumer | no address: it only reads Kafka | `docker compose logs -f booking-consumer` |
| Equipment | `equipment:8004` | `http://127.0.0.1:8004/docs` |
| Equipment outbox | no address: it only sends to Kafka | `docker compose logs -f equipment-outbox` |
| Analytics | `analytics:8006` | `http://127.0.0.1:8006/docs` |
| Analytics consumer | no address: it only reads Kafka | `docker compose logs -f analytics-consumer` |

All ports are bound to `127.0.0.1`, so other computers can't reach them. The
direct service ports exist for debugging and `/docs`; only the gateway is meant
for clients. To show the gateway on your network, set `GATEWAY_BIND=0.0.0.0` in `.env`.

Each service has its own database and login, for example `equipment_db` with
`equipment_user`. The password is `EQUIPMENT_DB_PASSWORD` in `.env`.

PostgreSQL reads the passwords only the first time it starts. After changing
them, run `docker compose down -v` (this deletes all local data) and start again.

### Tests

Gateway checks, with the stack running:

```bash
bash tests/integration/gateway.sh
```

Failure tests and load test, each in a separate copy of the stack (results in
[docs/test-results.md](docs/test-results.md)):

```bash
bash tests/fault-tolerance/run.sh
bash tests/load/run.sh
```

Each service runs its tests inside its Docker build:

```bash
docker build --target test --output type=cacheonly --progress=plain services/analytics
docker build --target test --output type=cacheonly --progress=plain services/equipment
docker build --target test --output type=cacheonly --progress=plain services/auth
docker build --target test --output type=cacheonly --progress=plain services/booking
```

The first run installs PostgreSQL for the tests and takes a few minutes. Later
runs are much faster.

### Analytics tables

The service creates or updates its tables each time it starts, using Alembic.
After changing `app/models.py`, add a file in `services/analytics/migrations/versions`.
Never edit a migration that others already ran: add a new one.

### Analytics consumer

`analytics-consumer` reads `campus.events` and counts each message once, using
its `event_id`. It follows Tesnim's draft message format
(`docs/architecture/kafka_integration.md` on the `Tesnim` branch):

```json
{"event_id": "evt-1", "event_type": "BookingCreated",
 "occurred_at": "2026-12-07T09:30:00Z", "source": "booking-service",
 "version": 1, "aggregate_id": "BK-101",
 "payload": {"room_id": "LAB-03",
             "start_time": "2026-12-10T10:00:00Z", "end_time": "2026-12-10T12:00:00Z"}}
```

Messages it can never count are copied to `campus.events.analytics.dlq`, with the
reason in the `dlq.error` header. Topic names are settings (`KAFKA_TOPICS`,
`KAFKA_DLQ_TOPIC`), so they can follow whatever the team decides.

### Equipment

| Endpoint | Who | What |
|---|---|---|
| `GET /api/equipment` | signed in | all items and how many are available |
| `POST /api/equipment` | admin | add an item |
| `PATCH /api/equipment/{id}` | admin | change the total (never below what is on loan) |
| `POST /api/loans` | signed in | borrow; `409` when not enough is left |
| `GET /api/loans/me` | signed in | your loans with due dates |
| `POST /api/loans/{id}/return` | borrower or admin | return; `409` if already returned |

Every borrow and return also saves a message in `outbox_events`, in the same
transaction. `equipment-outbox` sends them to `campus.events` and keeps them while
Kafka is down.

### Monitoring

| | Address | |
|---|---|---|
| Grafana | `http://127.0.0.1:3000` | dashboards, open without signing in; admin user `admin`, password `GRAFANA_ADMIN_PASSWORD` in `.env` |
| Prometheus | `http://127.0.0.1:9090` | the raw numbers; *Status → Targets* shows what it collects |

Two dashboards, in the *UniFlow* folder:

- **Kafka and events**: brokers up, consumer lag, messages per second, outbox age
  and waiting messages, failed and set-aside events.
- **APIs and resources**: requests per second, response time, 4xx and 5xx errors,
  CPU and memory per program.

Each FastAPI service serves its numbers at `/metrics` (copy `app/metrics.py` to add
it to another service). The consumer and the outbox publisher serve theirs on port
9100 inside the Docker network. Grafana's very first start takes a few minutes.

### Auth and Booking

Endpoints, rules and messages: [auth-service.md](docs/architecture/auth-service.md) and
[booking-service.md](docs/architecture/booking-service.md). To make the first
administrator, register an account, then:

```bash
docker compose exec auth python -m app.make_admin sara@example.com
```

### Login tokens

Protected endpoints need a login token (JWT) from `POST /api/auth/login`. It is signed
with `JWT_SECRET` from `.env` (HS256) and contains `sub` (user id), `role`, `aud` =
`uniflow` and `exp`. For a quick test token without an account:

```bash
docker compose exec analytics python -m app.dev_token admin
```

Then open `http://127.0.0.1:8006/docs`, click **Authorize** and paste it.

## Working together

- Work on your own branch, never directly on `main`.
- Open a pull request to merge into `main`.
- Never commit `.env` files or passwords. Copy `.env.example` to `.env` instead.
