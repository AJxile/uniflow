# UniFlow — Software Architecture Overview

**Project:** UniFlow — Distributed Campus Management System  
**Architecture Style:** Microservices Architecture with Event-Driven Communication  
**Messaging Platform:** Apache Kafka  
**Status:** Architecture Draft

---

## 1. Introduction

UniFlow is a distributed campus management system designed to support university operations through independently organized services.

The system follows a microservices architecture in which individual services manage specific business capabilities and communicate through defined interfaces.

Apache Kafka provides asynchronous event-driven communication between services, reducing direct dependencies and enabling independent event processing.

## 2. System Architecture

UniFlow is organized into independent services, each responsible for a specific functional area.

### 2.1 Service Overview

| Service | Main Responsibility |
|---|---|
| User Service | User and member management. |
| Room Management Service | Room and laboratory management. |
| Booking Service | Booking operations and related business rules. |
| Event Management Service | Campus event creation, management, and lifecycle operations. |
| Notification Service | Notification generation, persistence, and delivery through the in-app notification interface. |
| Equipment Management Service | Equipment management and borrowing operations. |
| Analytics Service | Collection and analysis of relevant system information. |
| API Gateway | Entry point for client requests and service routing. |

### 2.2 Logical Architecture

The system follows three broad communication levels:

1. **Client Layer:** Provides the user-facing interface.
2. **Service Layer:** Contains independent business services.
3. **Messaging and Data Layer:** Supports asynchronous communication through Kafka and independent service persistence.

Each service owns its internal business logic and data. Services must not directly access another service's database.

## 3. Event-Driven Communication

### 3.1 Apache Kafka

Apache Kafka acts as the asynchronous messaging backbone of UniFlow.

Services publish events when relevant business operations occur. Other services subscribe to the corresponding Kafka topics and process events independently.

This approach supports:

- Loose coupling between services.
- Asynchronous processing.
- Independent consumer groups.
- Message buffering.
- Fault tolerance and recovery.
- Scalable event consumption.

### 3.2 Event Management Integration

The Event Management Service publishes relevant campus event lifecycle events through Kafka.

Examples include:

- `EventCreated`
- `EventUpdated`
- `EventCancelled`

These events can be consumed by interested services, including the Notification Service.

### 3.3 Notification Integration

The Notification Service consumes relevant events from Kafka and determines whether they require in-app notifications.

Its processing responsibilities include:

- Event validation.
- Notification generation.
- Database persistence.
- Duplicate-event detection.
- Offset management.
- Retry and Dead Letter Queue handling.

The Notification Service exposes REST endpoints for retrieving and managing notifications.

## 4. Service Communication Patterns

UniFlow uses two main communication patterns:

### 4.1 Synchronous Communication

REST APIs are used when a service or client requires an immediate response.

Examples include:
- Retrieving notification records.
- Requesting event details.
- Updating notification read status.

### 4.2 Asynchronous Communication

Kafka is used to exchange business events between independent services.

Examples include:
- Publishing event lifecycle changes.
- Consuming events to generate notifications.
- Processing messages independently of the original request.

The communication pattern is selected according to the operation's requirements.

## 5. Data Ownership

Each microservice maintains ownership of its own data.

| Service | Data Ownership |
|---|---|
| Event Management | Campus event records. |
| Notification | Notification records and processed-event records. |
| Other services | Their respective business data. |

Cross-service data access must use agreed APIs or event contracts rather than direct database access.

## 6. Reliability and Fault Tolerance

Because UniFlow is a distributed system, individual services and communication components may fail independently.

The architecture incorporates reliability mechanisms including:

- Independent service persistence.
- Kafka message retention and consumer offset management.
- Idempotent message processing.
- Retry mechanisms for transient failures.
- Dead Letter Queues for messages that exceed retry limits.
- Transactional outbox pattern where reliable database-to-Kafka publication is required.
- Controlled recovery and message replay.

These mechanisms help prevent message loss, duplicate processing, and cascading failures.

## 7. Architectural Boundaries

The architecture is developed collaboratively, with each team member responsible for specific services.

The Event Management Service, Notification Service, and Kafka integration are documented separately to establish clear internal designs and shared communication contracts.

Other services remain under their respective owners. Their internal implementation details are outside the scope of these architecture documents.

## 8. Related Architecture Documents

| Document | Description |
|---|---|
| `event-management-service.md` | Internal architecture of the Event Management Service. |
| `notification-service.md` | Internal architecture of the Notification Service. |
| `kafka-integration.md` | Kafka infrastructure, event contracts, topics, producers, consumers, and reliability mechanisms. |

## 9. Conclusion

UniFlow adopts a microservices architecture supported by event-driven communication through Apache Kafka.

Independent service ownership, clearly defined interfaces, and reliable asynchronous messaging provide the foundation for a modular and maintainable distributed campus management system.

The architecture overview establishes the system-wide context, while the individual service documents define the detailed architecture within each assigned responsibility.
