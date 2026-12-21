# Deployment and Monitoring — Software Architecture

**Project:** UniFlow — Distributed Campus Management System  
**Components:** Docker Compose deployment, Prometheus, Grafana, failure and load tests  
**Owner:** Anas  
**Status:** Implemented and tested  
**Technology:** Docker, Docker Compose, PostgreSQL 17, Apache Kafka 4.3 (KRaft), Prometheus 3.17, Grafana 13.4, kafka-exporter, Locust

---

## 1. Overview

### 1.1 Purpose

This document describes how the whole UniFlow system is packaged, started and observed: every service runs in its own container, one command starts everything, and dashboards show the health of services and Kafka.

### 1.2 Objectives

- Same environment on every developer's laptop.
- One command to start the whole system.
- Each service isolated, with its own database.
- Live visibility of requests, errors, Kafka lag and failed events.
- Repeatable failure and load tests.

---

## 2. Deployment Architecture

### 2.1 Containers

| Container | Image | Role | Address (host) |
|---|---|---|---|
| postgres | postgres:17 | One database per service | `127.0.0.1:5433` |
| kafka | apache/kafka:4.3 | Event broker (KRaft, 3 partitions) | `127.0.0.1:9094` |
| gateway | nginx:1.30 | API entry point | `127.0.0.1:8080` |
| equipment | uniflow-equipment | Equipment API | `127.0.0.1:8004` |
| equipment-outbox | uniflow-equipment | Outbox → Kafka | — |
| analytics | uniflow-analytics | Analytics API | `127.0.0.1:8006` |
| analytics-consumer | uniflow-analytics | Kafka → statistics | — |
| kafka-exporter | danielqsj/kafka-exporter | Kafka metrics | — |
| prometheus | prom/prometheus | Metrics storage | `127.0.0.1:9090` |
| grafana | grafana/grafana | Dashboards | `127.0.0.1:3000` |

Other services (auth, booking, event, notification, audit) join the same file when their owners add them.

### 2.2 Overall Picture

```text
                Web client
                    │
              [ gateway ]
           ┌────────┴────────┐
     [ equipment ]      [ analytics ]
           │                  ▲
  [ equipment-outbox ]  [ analytics-consumer ]
           │                  ▲
           └──► [ kafka ] ────┘
                    │
              [ postgres ]   (equipment_db, analytics_db, auth_db, ...)

  [ kafka-exporter ] ─┐
  services /metrics ──┴─► [ prometheus ] ──► [ grafana ]
```

### 2.3 Networking

- All containers share the private network `uniflow` and find each other by name (`kafka:9092`, `postgres:5432`).
- Host ports are bound to `127.0.0.1`, so other computers cannot reach them.

### 2.4 Data Persistence

Named volumes keep data across restarts: `postgres-data`, `kafka-data`, `prometheus-data` (7 days), `grafana-data`.

### 2.5 Configuration and Secrets

- All passwords and the JWT secret are in `.env`, created from `.env.example` and never committed.
- On first start, `infrastructure/postgres/init-databases.sh` creates `<service>_db` and `<service>_user` for all seven services.

### 2.6 Startup Order and Health

- Services wait for `postgres` and `kafka` to be healthy.
- Each service applies its database migrations, then starts (`alembic upgrade head`). An advisory lock lets several copies start at once safely.
- Every container has a health check; `docker compose up --wait` returns when all are healthy.

### 2.7 Image Pattern

Each Python service uses the same multi-stage Dockerfile:

| Stage | Purpose |
|---|---|
| base | Python 3.12 slim, dependencies, code |
| test-tools / test | PostgreSQL in the build; runs the tests (`--target test`) |
| runtime | Non-root user, health check, start command |

---

## 3. Monitoring Architecture

### 3.1 Metrics Sources

| Source | Metrics |
|---|---|
| Equipment, Analytics APIs (`/metrics`) | Requests by route and status, response time, CPU, memory |
| Analytics consumer (port 9100) | Messages counted / duplicate / rejected, retries |
| Equipment outbox (port 9100) | Sent, failed, waiting messages, age of oldest unsent |
| kafka-exporter | Brokers, consumer lag, messages per topic |

Prometheus collects every 10 seconds. Consumers and publishers are found by DNS, so extra copies are collected automatically.

### 3.2 Dashboards

**UniFlow: Kafka and events** — brokers up, consumer lag, throughput, messages handled, outbox age and size, failed and set-aside events.

**UniFlow: APIs and resources** — requests per second, 95th percentile response time, 4xx and 5xx errors, CPU, memory, and which programs are up.

Dashboards and the data source are provisioned from files in `infrastructure/grafana/`, so every laptop gets the same dashboards.

### 3.3 Access

Grafana can be viewed without signing in; changes need the `admin` account (password in `.env`).

---

## 4. Testing Architecture

### 4.1 Test Levels

| Level | Where | How |
|---|---|---|
| Unit and database | Inside each Docker build | `docker build --target test` |
| Gateway integration | Running stack | `tests/integration/gateway.sh` |
| Failure tests | Separate stack | `tests/fault-tolerance/run.sh` |
| Load test | Separate stack | `tests/load/run.sh` (Locust) |

### 4.2 Isolated Test Stack

Failure and load tests start a second copy of the system (`-p uniflow-tests`, no ports opened) and delete it afterwards, so they never touch development data.

### 4.3 Failure Scenarios

| Scenario | Expected and observed result |
|---|---|
| Analytics consumer stopped | Messages wait in Kafka, counted after restart |
| Duplicate and broken messages | Counted once, broken ones in the DLQ |
| Kafka down | Borrowing works, outbox sends later |
| PostgreSQL down | Consumer waits, nothing lost |
| 1 vs 3 consumers | All 3,000 messages counted |

Results: [`docs/test-results.md`](../test-results.md).

---

## 5. Architectural Decisions and Open Questions

**Decisions**
- Docker Compose for development; every service in its own container and database.
- Prometheus pull model; dashboards stored as files in Git.
- Tests run inside Docker builds, so no local Python setup is needed.

**Open questions**
- Three-broker Kafka cluster and the "one broker down" test (with Tesnim).
- Other services exposing `/metrics` (copy `app/metrics.py`).
- Production deployment (server, HTTPS, image registry).
