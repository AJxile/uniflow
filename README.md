# UniFlow

A distributed campus management system for **room reservations**, **campus events** and **equipment borrowing**, built on microservices and Apache Kafka.

> Status: Kafka, PostgreSQL and Analytics run locally. Analytics reads Kafka messages,
> counts them and shows the statistics at `GET /api/analytics/overview` (admins only).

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

| | From a container | From your own machine |
|---|---|---|
| Kafka | `kafka:9092` | `127.0.0.1:9094` |
| PostgreSQL | `postgres:5432` | `127.0.0.1:5433` |
| Analytics | `analytics:8006` | `http://127.0.0.1:8006/docs` |
| Analytics consumer | no address: it only reads Kafka | `docker compose logs -f analytics-consumer` |

Each service has its own database and login, for example `equipment_db` with
`equipment_user`. The password is `EQUIPMENT_DB_PASSWORD` in `.env`.

PostgreSQL reads the passwords only the first time it starts. After changing
them, run `docker compose down -v` (this deletes all local data) and start again.

### Tests

```bash
docker build --target test --output type=cacheonly --progress=plain services/analytics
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

### Login tokens (until the Auth service exists)

Protected endpoints need a login token (JWT). Until Islem's Auth service decides
the real format, tokens are signed with `JWT_SECRET` from `.env` (HS256) and
contain `sub` (user id), `role`, `aud` = `uniflow` and `exp`. To get a test token:

```bash
docker compose exec analytics python -m app.dev_token admin
```

Then open `http://127.0.0.1:8006/docs`, click **Authorize** and paste it.

## Working together

- Work on your own branch, never directly on `main`.
- Open a pull request to merge into `main`.
- Never commit `.env` files or passwords. Copy `.env.example` to `.env` instead.
