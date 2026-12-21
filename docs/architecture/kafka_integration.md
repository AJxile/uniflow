# UniFlow — Kafka Integration Architecture

**Project:** UniFlow — Distributed Campus Management System  
**Component:** Kafka Messaging Infrastructure and Integration  
**Architecture Style:** Event-Driven Architecture  
**Messaging Platform:** Apache Kafka  
**Status:** Architecture Draft

---

## 1. Introduction

### 1.1 Purpose

Apache Kafka serves as the asynchronous messaging backbone of UniFlow.

It enables independent microservices to exchange business events without requiring direct synchronous communication for every operation.

This document defines the Kafka integration architecture, including:

- Kafka infrastructure and topic organization.
- Event producers and consumers.
- Event message contracts.
- Partitioning and consumer groups.
- Offset management and delivery semantics.
- Idempotent message processing.
- Retry mechanisms and Dead Letter Queues.
- Failure handling and recovery.

### 1.2 Architectural Objectives

The Kafka integration aims to provide:

- Loose coupling between microservices.
- Reliable asynchronous communication.
- Independent message consumption.
- Scalable event processing.
- Controlled message ordering.
- Duplicate-safe message processing.
- Fault tolerance and recovery.

---

## 2. Kafka Architecture

### 2.1 Main Components

| Component | Responsibility |
|---|---|
| Kafka Cluster | Provides the distributed messaging infrastructure. |
| Broker | Stores and serves Kafka messages. |
| Topic | Organizes messages by logical event category. |
| Partition | Enables parallel message storage and consumption. |
| Producer | Publishes messages to Kafka topics. |
| Consumer | Retrieves and processes messages. |
| Consumer Group | Coordinates multiple consumers processing a topic. |
| Offset | Identifies a consumer's position within a partition. |
| Dead Letter Queue | Stores messages that cannot be processed successfully. |

### 2.2 Logical Architecture

The following diagram illustrates the messaging responsibilities relevant to UniFlow.

```text
                 UNIFLOW MICROSERVICES
                         |
                         |
              +----------------------+
              |    Event Producers   |
              +----------------------+
                         |
                         v
              +----------------------+
              |    Kafka Cluster     |
              |                      |
              |   campus.events      |
              |                      |
              +----------------------+
                         |
              +----------+----------+
              |                     |
              v                     v
       Event Consumers       Other Consumers
              |
              v
       Notification Service
              |
              v
       PostgreSQL Database
              |
              v
       Notification API


       Notification Retry / DLQ
              |
              v
       Failure Investigation
       and Controlled Replay
```

The diagram represents logical message flow rather than a physical deployment topology.

---

## 3. Topic Design

### 3.1 Topic Organization

Kafka topics organize messages according to their logical purpose.

The initial UniFlow topic design uses the following names:

| Topic | Purpose |
|---|---|
| `campus.events` | Carries business events published by UniFlow services. |
| `campus.notifications` | Reserved for notification-related events if the Notification Service later needs to publish events. |
| `campus.events.notification.retry` | Stores events awaiting another processing attempt by the Notification Service. |
| `campus.events.notification.dlq` | Stores events that the Notification Service cannot process successfully after the retry policy is exhausted. |

The retry and DLQ topics are scoped to the Notification Service consumer. This prevents its retry policy from interfering with other services consuming the original events.

`campus.notifications` is optional in the initial implementation. The Notification Service can operate as a consumer-only service until a concrete outbound event requirement is established.

### 3.2 Topic Configuration

The following configuration is a proposed starting point, not a final production configuration.

| Property | Development Proposal |
|---|---|
| Topic name | `campus.events` |
| Partitions | 3 |
| Replication factor | 1 for a single-broker local environment |
| Message format | JSON |
| Retention | Configurable according to project requirements |
| Cleanup policy | Delete |
| Key | Aggregate identifier |

For a multi-broker environment, replication factor and minimum in-sync replicas must be configured according to the available broker count and durability requirements.

### 3.3 Partitioning Strategy

Partitions allow Kafka to process messages in parallel.

UniFlow should use a meaningful message key to preserve ordering for related business operations.

For event lifecycle messages, the proposed key is the event's aggregate identifier.

Example:

```text
Key: campus-event-123

EventCreated
EventUpdated
EventCancelled
```

Messages with the same key are routed to the same partition, preserving their order within that partition.

**Important:** Kafka guarantees ordering within a partition, not across all partitions.

Changing the partition count can change key-to-partition mapping, so partition expansion must be considered carefully when ordering matters.

---

## 4. Producers and Consumers

### 4.1 Event Producers

A producer publishes business events to Kafka when relevant operations occur within its owning service.

The producer is responsible for:

- Constructing the event envelope.
- Serializing the message.
- Selecting the appropriate topic.
- Providing a meaningful partition key.
- Handling publication errors.
- Reporting publication success or failure.

The Event Management Service acts as a producer for campus event lifecycle messages.

Other services may publish their own business events according to their respective owners' implementations and the agreed integration contracts.

### 4.2 Event Management Producer

The Event Management Service publishes events such as:

- `EventCreated`
- `EventUpdated`
- `EventCancelled`

These messages are published to:

`campus.events`

The producer should use the event's aggregate identifier as the Kafka message key.

### 4.3 Notification Consumer

The Notification Service subscribes to:

`campus.events`

Its responsibilities include:

1. Receiving Kafka messages.
2. Validating event envelopes and payloads.
3. Identifying supported event types.
4. Applying notification-generation rules.
5. Persisting notification records.
6. Recording processed event identifiers.
7. Committing offsets after successful database persistence.

### 4.4 Consumer Groups

Consumer groups allow multiple consumer instances to cooperate when processing a topic.

Proposed consumer group:

| Consumer | Consumer Group | Subscription |
|---|---|---|
| Notification Service | `notification-service-group` | `campus.events` |

Multiple instances of the Notification Service can join this group to distribute partition processing.

Each partition is assigned to only one consumer within the same group at a time.

Different consumer groups can independently consume the same topic without sharing offsets.

---

## 5. Event Message Contracts

### 5.1 Standard Event Envelope

All services publishing messages to shared UniFlow topics must follow an agreed event contract.

Proposed JSON envelope:

```json
{
  "event_id": "uuid",
  "event_type": "EventCreated",
  "occurred_at": "2026-12-21T09:30:00Z",
  "source": "event-management-service",
  "version": 1,
  "aggregate_id": "campus-event-123",
  "payload": {
    "event_name": "Campus Conference",
    "recipient_ids": [
      "user-uuid-1",
      "user-uuid-2"
    ]
  }
}
```

### 5.2 Field Definitions

| Field | Type | Description |
|---|---|---|
| `event_id` | UUID | Unique identifier for the published event message. |
| `event_type` | String | Identifies the business event. |
| `occurred_at` | ISO 8601 timestamp | Time when the business event occurred. |
| `source` | String | Name of the producing service. |
| `version` | Integer | Event contract version. |
| `aggregate_id` | String | Identifier of the business entity associated with the event. |
| `payload` | Object | Event-specific information. |

### 5.3 Event Contract Rules

- Every published event must have a unique `event_id`.
- Event types must follow an agreed naming convention.
- Timestamps must use a consistent timezone representation, preferably UTC.
- Producers must provide the required fields.
- Consumers must validate incoming messages.
- Existing event contracts must evolve compatibly whenever possible.
- Breaking schema changes require an explicit versioning and migration strategy.

### 5.4 Example Event Types

| Event Type | Producing Service | Potential Consumer |
|---|---|---|
| `EventCreated` | Event Management | Notification |
| `EventUpdated` | Event Management | Notification |
| `EventCancelled` | Event Management | Notification |
| Other agreed business events | Respective service owner | Notification or other interested consumers |

The final list of event types and their payloads must be agreed upon by the team.

---

## 6. Message Delivery and Offset Management

### 6.1 Consumer Offset

An offset represents a consumer's position in a Kafka partition.

Kafka uses offsets to track which messages have been consumed and committed by each consumer group.

### 6.2 Manual Offset Management

The Notification Service should use manual offset commits.

The processing sequence is:

1. Consume a Kafka message.
2. Validate the message.
3. Check whether it has already been processed.
4. Process the event.
5. Persist the notification and processed-event record in one database transaction.
6. Commit the Kafka offset.

The offset must not be committed before successful persistence.

### 6.3 Delivery Semantics

The proposed integration uses **at-least-once delivery with idempotent consumers**.

This means:

- Messages may be delivered more than once.
- Successful processing must be safe to repeat.
- Duplicate messages must not create duplicate notifications.

The design does not claim exactly-once processing across Kafka and PostgreSQL because their transactions are not automatically atomic together.

---

## 7. Idempotency

### 7.1 Purpose

Idempotency prevents repeated delivery of the same event from producing duplicate business effects.

This is particularly important when a consumer crashes after committing a database transaction but before committing its Kafka offset.

### 7.2 Implementation

The Notification Service maintains a `ProcessedEvent` table.

Each successfully processed message has a unique `event_id`.

Before generating notifications, the consumer checks whether that identifier has already been recorded.

The notification records and corresponding processed-event record must be inserted in the same database transaction.

A unique database constraint on `event_id` provides an additional safeguard against concurrent duplicate processing.

### 7.3 Processing Logic

```text
Receive Message
      |
      v
Validate Message
      |
      v
Check ProcessedEvent
      |
      v
Already Processed?
      |
   +--+--+
   |     |
  Yes    No
   |     |
   v     v
Commit  Process Event
Offset      |
            v
       Database Transaction
            |
            v
       Commit Transaction
            |
            v
       Commit Kafka Offset
```

---

## 8. Retry Mechanism

### 8.1 Purpose

Retries allow the system to recover from temporary processing failures.

Examples include:

- Temporary database connection failures.
- Temporary infrastructure unavailability.
- Transient service dependency failures.

### 8.2 Retry Strategy

The Notification Service should implement controlled retry handling with:

- A configurable maximum number of attempts.
- Exponential backoff or another controlled delay strategy.
- Retry attempt tracking.
- Error classification.
- A dedicated retry topic.

Proposed retry topic:

`campus.events.notification.retry`

### 8.3 Retry Processing Flow

1. The consumer receives an event.
2. Processing fails.
3. The error is classified.
4. If the failure is transient and attempts remain, the message is scheduled for retry.
5. The retry message is published successfully before the original offset is committed.
6. The retry consumer processes the message again.
7. If all attempts fail, the message is routed to the DLQ.

A retry mechanism must preserve the original event identifier and include retry metadata.

Example:

```json
{
  "event_id": "original-event-uuid",
  "event_type": "EventCreated",
  "retry_attempt": 2,
  "original_topic": "campus.events",
  "last_error": "Temporary database connection failure",
  "payload": {
    "event_name": "Campus Conference"
  }
}
```

Retry metadata may be carried in Kafka headers or in a dedicated retry envelope. The implementation must select one consistent approach.

---

## 9. Dead Letter Queue (DLQ)

### 9.1 Purpose

The Dead Letter Queue stores messages that cannot be processed successfully after the retry policy is exhausted, as well as messages classified as permanently invalid according to the agreed failure policy.

Proposed topic:

`campus.events.notification.dlq`

### 9.2 DLQ Responsibilities

The DLQ supports:

- Isolating problematic messages.
- Preserving the original message for investigation.
- Recording processing failure information.
- Supporting controlled replay after correction.
- Preventing repeated failures from blocking normal message processing.

### 9.3 DLQ Message Metadata

A DLQ message should preserve:

- Original event identifier.
- Original event type.
- Original topic and partition.
- Original offset.
- Failure reason.
- Retry attempt count.
- Failure timestamp.
- Original message payload.

### 9.4 Replay

Messages should not be replayed automatically without considering the cause of failure.

An authorized recovery procedure should:

1. Identify the failure.
2. Resolve the underlying issue.
3. Validate the message.
4. Republish it to the appropriate processing topic.
5. Preserve the original event identifier for idempotency.

---

## 10. Failure Handling

### 10.1 Producer Failure

If a producer cannot publish an event:

- It must detect the publication failure.
- It must not mark an outbox record as published unless Kafka confirms successful publication.
- It should retry transient publication failures.
- It should preserve the event for subsequent publication attempts.

### 10.2 Consumer Failure

If a consumer fails during message processing:

- The offset must not be committed prematurely.
- Transient errors should follow the retry policy.
- Permanent errors should follow the DLQ policy.
- The original event must remain recoverable.

### 10.3 Consumer Crash

If a consumer crashes:

- Kafka reassigns its partitions to available consumers in the same group.
- Uncommitted messages may be delivered again.
- Idempotent processing protects against duplicate business effects.

### 10.4 Database Failure

If the Notification Service database is temporarily unavailable:

- Notification persistence fails.
- The Kafka offset remains uncommitted.
- The message is retried according to the configured retry strategy.

---

## 11. Transactional Outbox Pattern

### 11.1 Problem

Publishing a Kafka message and updating a database are two independent operations.

If a service updates its database successfully but fails to publish the corresponding Kafka message, the system can become inconsistent.

### 11.2 Proposed Solution

The Event Management Service uses the Transactional Outbox Pattern.

Within one database transaction, it:

1. Updates the event record.
2. Inserts the corresponding outbox record.
3. Commits both changes.

A separate Outbox Publisher reads pending records and publishes them to Kafka.

After successful publication, the record is marked as published.

### 11.3 Important Reliability Consideration

A crash may occur after Kafka acknowledges a message but before the outbox record is marked as published.

The publisher may therefore publish the same event again.

This is expected and must be handled through unique event identifiers and idempotent consumers.

The Transactional Outbox Pattern is required where reliable database-to-Kafka publication is needed; it does not make the database and Kafka one atomic transaction.

---

## 12. Scalability and Performance

Kafka supports horizontal message-processing scalability through partitions and consumer groups.

The proposed architecture supports:

- Multiple producer instances.
- Multiple consumer instances.
- Parallel processing across partitions.
- Independent consumer groups.
- Configurable retention.
- Controlled message batching.

The number of partitions should be selected according to expected throughput, ordering requirements, and the number of consumers.

Increasing the number of consumers beyond the number of assigned partitions does not increase parallelism for that topic within the same consumer group.

---

## 13. Security

The Kafka integration should apply appropriate security controls:

- Authenticate Kafka clients.
- Restrict topic access through authorization policies.
- Protect credentials using environment configuration or secret management.
- Use encrypted connections when supported by the deployment environment.
- Validate message payloads.
- Avoid logging sensitive information.
- Apply least-privilege permissions to producers and consumers.

For local development, a simplified configuration may be used, but production security must not rely on that configuration.

---

## 14. Monitoring and Observability

The Kafka integration should expose operational information to help detect failures and processing delays.

Important metrics include:

| Metric | Purpose |
|---|---|
| Consumer lag | Measures how far consumers are behind their topics. |
| Messages produced | Tracks producer activity. |
| Messages consumed | Tracks consumer activity. |
| Processing failures | Identifies unsuccessful message handling. |
| Retry count | Tracks repeated processing attempts. |
| DLQ message count | Identifies messages requiring investigation. |
| Consumer availability | Monitors consumer health. |
| Broker availability | Monitors Kafka infrastructure health. |

Logs should include correlation identifiers such as `event_id` to help trace a message across services.

---

## 15. Testing Strategy

| Test Type | Purpose |
|---|---|
| Producer Tests | Verify event serialization, keys, and publication behavior. |
| Consumer Tests | Verify message consumption and processing. |
| Contract Tests | Validate event envelope and payload compatibility. |
| Integration Tests | Verify Kafka and database integration. |
| Idempotency Tests | Verify duplicate messages do not create duplicate notifications. |
| Retry Tests | Verify transient failure handling. |
| DLQ Tests | Verify exhausted or permanently invalid messages are routed correctly. |
| Recovery Tests | Verify consumer restart and message replay behavior. |

---

## 16. Architectural Decisions and Open Questions

The following decisions must be finalized before implementation:

1. Final topic names and ownership.
2. Final partition count and replication configuration.
3. Exact event types and payload schemas.
4. Consumer group configuration.
5. Retry attempt limits and backoff intervals.
6. Retry and DLQ message metadata format.
7. Message retention policies.
8. Kafka authentication and authorization configuration.
9. Monitoring and recovery procedures.
10. Whether `campus.notifications` is required in the initial implementation.

---

## 17. Conclusion

Apache Kafka provides the asynchronous messaging infrastructure for UniFlow.

The proposed integration architecture establishes standardized event contracts, topic organization, partitioning, producer and consumer responsibilities, and reliability mechanisms.

Through idempotent processing, manual offset management, retry handling, Dead Letter Queues, and transactional outbox publication, UniFlow can support reliable communication between independently operating microservices.

This architecture provides a foundation for implementing and integrating the messaging responsibilities across the UniFlow project.
