# Anas: Equipment, Integration & DevOps

Branch: `Anas`. Tick a box (`[x]`) when the task is done and tested.
Source: UniFlow technical design. Week numbers are the design's proposed roadmap.

## 0. Project setup

- [x] Create the GitHub repository and folder layout
- [x] Add README, `.gitignore` and `.gitattributes`
- [x] Invite Islem and Tesnim

## 1. Docker Compose base (week 1, MVP)

Needed by everyone, so it comes first.

- [x] `docker-compose.yml` with one Kafka broker (KRaft mode) and PostgreSQL
- [x] One database and one login per service
- [x] Persistent volumes, health checks and a private network
- [x] `.env.example` with every setting, no real passwords
- [x] Smoke test: send and receive one Kafka message
- [x] README: how to start and stop the stack

## 2. Analytics service, port 8006 (week 3, MVP)

- [x] FastAPI project with health endpoint and Dockerfile
- [x] Tables: `daily_statistics`, `resource_usage`, `processed_events`
- [x] Kafka consumer group (reads `campus.events`, following Tesnim's draft; topic names are a setting)
- [x] Ignore duplicate events using `event_id`
- [x] Commit offsets only after the data is saved
- [x] `GET /api/analytics/overview` (admin only, with a placeholder token format until Auth exists)
- [x] Reservations per day, most requested resource types, booking status breakdown
- [x] Room utilization per room (assumes rooms open 08:00 to 20:00; an overall figure needs the room list from Islem)
- [x] Tests, using fake events until the other services are ready

## 3. Equipment service, port 8004 (week 4)

- [x] FastAPI project with health endpoint and Dockerfile
- [x] Tables: `equipment`, `loans`, `outbox_events`
- [x] `GET /api/equipment`: list stock (plus admin `POST` and `PATCH` to manage it)
- [x] `POST /api/loans`: borrow, returns 409 when out of stock
- [x] `POST /api/loans/{id}/return`: return equipment
- [x] Stock updates inside a transaction, quantities never negative
- [x] Outbox worker publishing `EquipmentBorrowed` and `EquipmentReturned` (to `campus.events`, following Tesnim's draft)
- [x] JWT, role and ownership checks (placeholder token format until Auth exists)
- [x] Tests, including ten people borrowing the last item at once

## 4. Nginx API gateway

- [x] Route `/api/...` to each service (services that don't exist yet answer 503)
- [x] Forward the `Authorization` header and a correlation ID
- [x] Only the gateway is meant for clients; every port is bound to 127.0.0.1

## 5. Containers for all services

- [ ] Shared Dockerfile pattern the whole team can copy
- [ ] Add each service to `docker-compose.yml` as it becomes ready
- [ ] Three-broker Kafka setup (with Tesnim)

## 6. Monitoring (week 6)

- [x] Prometheus collecting metrics from the services and a Kafka exporter
- [x] Grafana dashboards: consumer lag, throughput, outbox age, failed events
- [x] Grafana dashboards: API latency, errors, CPU and memory
- [ ] Ask Islem and Tesnim to add `/metrics` to their services (copy `app/metrics.py`), then add them to `infrastructure/prometheus/prometheus.yml`

## 7. Integration and failure tests (week 6)

Run with `bash tests/fault-tolerance/run.sh` and `bash tests/load/run.sh`.
Results: [docs/test-results.md](../test-results.md).

- [x] Consumer stop and restart: missed events are processed afterwards
- [x] Duplicate and invalid events: no double effects, invalid ones set aside
- [x] Kafka outage: outbox keeps events and sends them later
- [x] Database outage: the consumer waits, nothing is lost
- [ ] One broker down out of three: the system keeps working (needs Tesnim's three-broker Kafka)
- [x] Scale a consumer group and measure lag
- [x] Load test with Locust, recording real results

## To agree with the team

- [ ] Event envelope, event names and topic names (Tesnim). Analytics follows her draft: one topic `campus.events`, fields `occurred_at` and `payload`
- [ ] JWT secret or key, claims and role names (Islem)
- [ ] Which Kafka client library everyone uses (Analytics uses `confluent-kafka`)
- [ ] How Analytics gets the room data needed for utilization (Islem)
- [ ] Endpoint for a user's own loans: added as `GET /api/loans/me`, like `/bookings/me`. Tell the team
- [ ] Who owns the Audit service and the `notification-dlq` recovery worker
