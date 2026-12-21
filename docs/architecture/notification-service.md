# Notification Service — Software Architecture

**Project:** UniFlow — Distributed Campus Management System  
**Service:** Notification Service  
**Status:** Architecture Draft  
**Architecture Style:** Layered Architecture with Clean Architecture principles  
**Proposed Technologies:** Python, FastAPI, PostgreSQL, Apache Kafka

---

## 1. Overview

### 1.1 Purpose

The Notification Service is responsible for processing application events received through Apache Kafka and managing in-app notifications for UniFlow users.

It acts as an independent service within the distributed system, allowing other services to communicate notification-related information asynchronously without directly depending on the Notification Service implementation.

### 1.2 Objectives

The service aims to:

- Consume relevant application events from Kafka.
- Validate incoming event messages.
- Determine whether an event requires a notification.
- Identify notification recipients using the event contract.
- Generate and persist notifications.
- Provide APIs for retrieving and managing notifications.
- Prevent duplicate notifications through idempotent processing.
- Handle message-processing failures through retries and Dead Letter Queues (DLQ).

---

## 2. Scope and Responsibilities

### 2.1 In Scope

The Notification Service is responsible for:

1. Kafka event consumption.
2. Incoming event validation and processing.
3. Notification generation.
4. Notification persistence.
5. Notification retrieval.
6. Notification read-status management.
7. Duplicate event detection.
8. Message-processing error handling.
9. Kafka offset management.
10. Retry and DLQ integration.

### 2.2 Out of Scope

The service does not own:

- User account management or authentication.
- Event creation and management.
- Room and booking management.
- Equipment management.
- Analytics and reporting.
- The internal implementation of other services.

The Notification Service only relies on information provided through agreed API interfaces and Kafka event contracts.

### 2.3 Initial Functional Scope

The initial implementation focuses on **in-app notifications**.

Email, SMS, and push notifications are not included in the initial scope and may be introduced later through additional delivery adapters.

---

## 3. Architectural Design

### 3.1 Architecture Style

The service follows a Layered Architecture inspired by Clean Architecture principles.

Its internal organization separates HTTP communication, application workflows, domain logic, and infrastructure concerns.

### 3.2 Architectural Layers

| Layer | Responsibilities | Main Components |
|---|---|---|
| Presentation | Handles HTTP requests and responses. | Notification API, Controllers, Schemas |
| Application | Coordinates notification use cases and event processing. | Use Cases, Application Services, Event Processors |
| Domain | Defines notification entities, statuses, and business rules. | Notification Entity, Enums, Domain Exceptions |
| Infrastructure | Implements external integrations and persistence. | Kafka Consumer, PostgreSQL, Repositories |

**Dependency principle:** The Domain Layer remains independent of infrastructure technologies. Infrastructure components implement the interfaces required by the application.

### 3.3 Component Responsibilities

**Notification API / Controller**
- Exposes notification-related HTTP endpoints.
- Handles incoming requests.
- Validates request parameters and delegates operations to application services.
- Returns appropriate HTTP responses.

**Notification Application Service**
- Coordinates notification-related use cases.
- Manages notification creation and retrieval workflows.
- Coordinates read-status updates.

**Kafka Consumer**
- Subscribes to configured Kafka topics.
- Receives application events.
- Passes messages to the event-processing workflow.
- Manages acknowledgment and offset commits according to processing outcomes.

**Event Validator**
- Validates the structure of incoming messages.
- Checks required event metadata and payload fields.
- Rejects unsupported or malformed messages.

**Event Processor**
- Identifies supported event types.
- Applies notification-generation rules.
- Extracts recipient and notification information from the event payload.
- Initiates notification creation.

**Idempotency Handler**
- Checks whether an event has already been successfully processed.
- Prevents duplicate notification generation.
- Uses persistent processed-event records.

**Notification Repository**
- Provides notification persistence and retrieval operations.
- Abstracts database operations from application logic.

**Database**
- Stores notification records.
- Stores processed-event identifiers for idempotency.

---

## 4. Internal Structure

### 4.1 Proposed Folder Organization

```text
notification_service/
│
├── presentation/
│   ├── routes/
│   ├── controllers/
│   └── schemas/
│
├── application/
│   ├── use_cases/
│   ├── services/
│   ├── event_processors/
│   └── interfaces/
│
├── domain/
│   ├── entities/
│   ├── enums/
│   ├── exceptions/
│   └── interfaces/
│
├── infrastructure/
│   ├── messaging/
│   │   ├── kafka_consumer.py
│   │   └── event_validator.py
│   │
│   ├── persistence/
│   │   ├── models/
│   │   └── repositories/
│   │
│   └── config/
│
├── tests/
│   ├── unit/
│   ├── integration/
│   └── api/
│
└── main.py
```

This structure represents the proposed logical organization of the service. Specific modules may be adjusted during implementation.

---

## 5. Data Architecture

### 5.1 Database

The Notification Service uses its own PostgreSQL database.

Notification data is owned by this service and is not stored in or directly accessed through another service's database.

### 5.2 Main Entities

#### Notification

Represents an in-app notification delivered to a user.

| Attribute | Type | Description |
|---|---|---|
| id | UUID | Unique notification identifier. |
| recipient_id | UUID | Identifier of the intended recipient. |
| source_event_id | UUID | Identifier of the event that generated the notification. |
| title | VARCHAR | Notification title. |
| message | TEXT | Notification content. |
| notification_type | VARCHAR | Category of notification. |
| is_read | BOOLEAN | Indicates whether the notification has been read. |
| created_at | TIMESTAMP | Notification creation timestamp. |
| read_at | TIMESTAMP, nullable | Timestamp when the notification was read. |

#### ProcessedEvent

Tracks successfully processed incoming events to support idempotent message handling.

| Attribute | Type | Description |
|---|---|---|
| id | UUID | Unique record identifier. |
| event_id | UUID | Identifier of the incoming Kafka event. |
| event_type | VARCHAR | Type of the processed event. |
| processed_at | TIMESTAMP | Processing completion timestamp. |

**Constraints:**
- `ProcessedEvent.event_id` must be unique.
- A notification must reference its originating event through `source_event_id`.
- The notification and corresponding processed-event record must be persisted within the same database transaction.

### 5.3 Data Ownership

The service owns:

- Notification records.
- Notification read status.
- Processed-event records.

Recipient identifiers are references supplied by the event contract. The service does not own user profile information.

---

## 6. API Design

The Notification Service exposes REST endpoints through FastAPI.

| Method | Endpoint | Description |
|---|---|---|
| GET | `/api/v1/notifications` | Retrieve notifications for the authenticated user. |
| GET | `/api/v1/notifications/{notification_id}` | Retrieve a specific notification. |
| PATCH | `/api/v1/notifications/{notification_id}/read` | Mark a notification as read. |
| PATCH | `/api/v1/notifications/read-all` | Mark all notifications as read. |
| DELETE | `/api/v1/notifications/{notification_id}` | Delete a notification. |

### 6.1 API Considerations

- Notification retrieval should support pagination.
- Users must only access their own notifications.
- Authentication and identity validation are handled through the agreed UniFlow authentication integration.
- A notification identifier must be validated before read-status changes or deletion.
- API responses should use consistent status codes and error formats.

---

## 7. Kafka Integration

### 7.1 Communication Model

The Notification Service follows an event-driven communication model.

It consumes relevant events published by other UniFlow services through Apache Kafka.

The service does not require direct synchronous communication with event-producing services for normal notification processing.

### 7.2 Consumer Responsibilities

The Kafka consumer is responsible for:

- Subscribing to configured topics.
- Deserializing incoming messages.
- Passing messages to the event-processing workflow.
- Handling processing failures.
- Committing offsets only after successful processing and persistence.
- Supporting duplicate message delivery safely.

### 7.3 Event Processing

Each incoming message must contain a standardized event envelope.

Proposed structure:

```json
{
  "event_id": "uuid",
  "event_type": "EventCreated",
  "occurred_at": "2026-12-20T10:00:00Z",
  "source": "event-management-service",
  "version": 1,
  "payload": {
    "recipient_ids": ["user-uuid"],
    "event_name": "Campus Conference"
  }
}
```

This is an illustrative contract. The final envelope and payload schemas must be agreed upon across the UniFlow team.

### 7.4 Event Handling Rules

The Notification Service must:

1. Receive the event.
2. Validate the event envelope and payload.
3. Check whether the event has already been processed.
4. Identify the applicable notification-generation rule.
5. Create the notification record or records.
6. Persist notification records and the processed-event record in one database transaction.
7. Commit the Kafka offset after successful persistence.

Unsupported event types should be handled according to an explicit policy rather than silently generating notifications.

---

## 8. Reliability and Fault Tolerance

### 8.1 Idempotent Processing

Kafka may deliver a message more than once.

To prevent duplicate notifications, the service maintains a unique processed-event identifier.

Before processing a message, it checks whether its `event_id` already exists in the ProcessedEvent table.

If the event has already been processed, the consumer skips notification generation and safely commits the offset.

### 8.2 Offset Management

Offsets are committed only after the database transaction succeeds.

This prevents messages from being acknowledged before their corresponding notifications have been persisted.

If the service crashes after the database transaction commits but before the offset is committed, Kafka may redeliver the event. Idempotency ensures that this does not generate duplicate notifications.

### 8.3 Retry Mechanism

Transient failures, such as temporary database unavailability, may be retried.

Retry handling must include:

- Configurable maximum attempts.
- Controlled retry delays.
- Failure classification.
- Tracking of retry attempts.
- Routing to a DLQ after the retry limit is reached.

### 8.4 Dead Letter Queue

Messages that cannot be processed after the configured retry policy are routed to a Dead Letter Queue.

The DLQ supports:

- Isolating problematic messages.
- Recording failure information.
- Investigating processing errors.
- Controlled replay after the underlying issue is resolved.

Malformed messages and unsupported event types must follow an explicit permanent-failure policy.

### 8.5 Delivery Semantics

The initial design uses at-least-once Kafka delivery with idempotent database processing.

This provides effectively-once notification creation for a given event under the defined uniqueness and transaction constraints. It does not claim end-to-end exactly-once delivery across Kafka and PostgreSQL.

---

## 9. Security Considerations

- Protect notification endpoints through the agreed authentication mechanism.
- Ensure users can only retrieve and modify their own notifications.
- Validate incoming Kafka messages.
- Avoid storing unnecessary personal information in notification payloads.
- Use secure configuration for Kafka and database credentials.
- Avoid exposing sensitive message content in application logs.

---

## 10. Testing Strategy

| Test Level | Purpose |
|---|---|
| Unit Tests | Validate notification business rules and event-processing logic. |
| Integration Tests | Verify PostgreSQL persistence and Kafka consumer integration. |
| API Tests | Validate notification endpoints and access restrictions. |
| Reliability Tests | Verify duplicate handling, retries, offset management, and DLQ behavior. |

---

## 11. Architectural Decisions and Open Questions

The following decisions must be finalized during detailed design:

1. Final Kafka topic names and consumer group configuration.
2. Exact event types that generate notifications.
3. Final event envelope and payload schemas.
4. Retry strategy and maximum retry attempts.
5. DLQ naming and replay procedure.
6. Notification retention and deletion policy.
7. Authentication integration and recipient identity validation.
8. Whether email or push delivery will be supported in a future iteration.

---

## 12. Conclusion

The Notification Service is designed as an independent, event-driven component within UniFlow.

Its layered architecture separates application logic from infrastructure integrations, while Kafka enables asynchronous communication between services.

Persistent idempotency records, controlled offset management, retries, and DLQ handling provide a foundation for reliable notification processing in a distributed environment.
