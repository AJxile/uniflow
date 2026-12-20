# Event Management Service — Software Architecture

**Project:** UniFlow — Distributed Campus Management System  
**Service:** Event Management Service  
**Status:** Initial Architecture Draft  
**Technology:** Python, FastAPI, PostgreSQL, Apache Kafka

## 1. Purpose

The Event Management Service is responsible for managing campus events throughout their lifecycle. It provides an API for creating, retrieving, updating, and cancelling events, and communicates relevant event changes to other services through Apache Kafka.

## 2. Scope and Responsibilities

The service is responsible for:

- Creating campus events.
- Retrieving event details and event listings.
- Updating event information.
- Cancelling events.
- Persisting event information in its own database.
- Publishing event lifecycle events through Kafka.
- Maintaining consistency between database changes and published events.

## 3. Service Boundaries

The Event Management Service owns event-related data and business rules.

It does not own:

- User accounts or authentication.
- Room management or room availability.
- Room booking and booking concurrency.
- Equipment management.
- Analytics and reporting.

These responsibilities belong to other UniFlow services.

## 4. External Dependencies and Communication

| Dependency | Interaction |
|---|---|
| User Service | Obtain or validate relevant user references through an agreed interface. |
| Room Management Service | Obtain room information when required. |
| Booking Service | Coordinate event-related room booking through its published interface. |
| Kafka | Publish event lifecycle changes for interested consumers. |

The service communicates through documented APIs and Kafka event contracts. It does not directly access another service's database.

## 5. Architectural Principles

- **Service autonomy:** Event data is owned and persisted by this service.
- **Separation of concerns:** API, business logic, persistence, and messaging responsibilities remain separate.
- **Event-driven communication:** Relevant changes are published through Kafka.
- **Reliable event publication:** A transactional outbox may be used to avoid losing events when database and broker operations fail independently.
- **Idempotency:** Consumers and message-processing operations must safely handle duplicate delivery.

## 6. Open Design Decisions

The following decisions must be finalized before detailed component and database design:

- Whether event registration and cancellation are part of this service.
- Event capacity and participant-management rules, if applicable.
- Room booking coordination and ownership boundaries.
- Event status transitions and validation rules.
- Kafka event contracts and topic configuration.
