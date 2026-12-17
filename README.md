# UniFlow

A distributed campus management system for **room reservations**, **campus events** and **equipment borrowing**, built on microservices and Apache Kafka.

> Status: project setup. Nothing runs yet.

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

How to start the stack will be added with `docker-compose.yml`.

## Working together

- Work on your own branch, never directly on `main`.
- Open a pull request to merge into `main`.
- Never commit `.env` files or passwords. Copy `.env.example` to `.env` instead.
