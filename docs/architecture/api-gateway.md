# API Gateway — Software Architecture

**Project:** UniFlow — Distributed Campus Management System  
**Component:** API Gateway (Nginx)  
**Owner:** Anas  
**Status:** Implemented and tested  
**Technology:** Nginx 1.30 (Alpine)

---

## 1. Overview

### 1.1 Purpose

The API Gateway is the single entry point for the web client. It receives every `/api/...` request and forwards it to the service that owns that path, so the client only needs one address.

### 1.2 Objectives

- One address for all services: `http://127.0.0.1:8080`.
- Route each path to the right service.
- Pass the login token on unchanged.
- Give every request a correlation ID to follow it across services.
- Answer cleanly when a service is not running.

---

## 2. Scope and Responsibilities

### 2.1 In Scope

1. Path-based routing.
2. Correlation IDs.
3. Uniform JSON errors (`404`, `503`).
4. Basic hardening (body size limit, no version disclosure).

### 2.2 Out of Scope

- Checking login tokens: each service checks them itself.
- Business rules of any kind.
- Load balancing across several copies (possible later).

---

## 3. Architectural Design

### 3.1 Position in the System

```text
   Web client
       │  http://127.0.0.1:8080/api/...
       ▼
 ┌──────────────┐
 │ API Gateway  │
 └──────┬───────┘
        ├── /api/auth, /api/users          → auth:8001
        ├── /api/rooms, /api/bookings      → booking:8002
        ├── /api/events                    → event:8003
        ├── /api/equipment, /api/loans     → equipment:8004
        ├── /api/notifications             → notification:8005
        ├── /api/analytics                 → analytics:8006
        └── /api/audit                     → audit:8007
```

### 3.2 Routing Table

| Path prefix | Service | Owner |
|---|---|---|
| `/api/auth`, `/api/users` | `auth:8001` | Islem |
| `/api/rooms`, `/api/bookings` | `booking:8002` | Islem |
| `/api/events` | `event:8003` | Tesnim |
| `/api/equipment`, `/api/loans` | `equipment:8004` | Anas |
| `/api/notifications` | `notification:8005` | Tesnim |
| `/api/analytics` | `analytics:8006` | Anas |
| `/api/audit` | `audit:8007` | not assigned |

Matching is exact on the prefix: `/api/equipmentX` does not reach Equipment.

### 3.3 Service Discovery

The gateway uses Docker's internal DNS and looks names up per request. It therefore starts even while some services do not exist yet; their paths answer `503 {"detail":"service unavailable"}`.

---

## 4. Internal Structure

```text
infrastructure/nginx/
├── default.conf          # routes, correlation ID, errors
└── snippets/proxy.conf   # shared forwarding settings
```

---

## 5. Request Handling

### 5.1 Forwarded Headers

| Header | Purpose |
|---|---|
| `Authorization` | Login token, passed unchanged. |
| `X-Correlation-ID` | Request tracking ID. |
| `X-Forwarded-For`, `X-Real-IP` | Original client address. |
| `X-Forwarded-Proto`, `Host` | Original scheme and host. |

### 5.2 Correlation IDs

- If the client sends a valid `X-Correlation-ID` (letters, digits, `.`, `_`, `-`, up to 64), it is kept; otherwise the gateway creates one.
- It is sent to the service, returned in the response and written in the access log.
- Equipment also stores it in its Kafka events, so one click can be followed from the browser to Analytics.

### 5.3 Timeouts and Limits

| Setting | Value |
|---|---|
| Connect timeout | 3 s |
| Read timeout | 30 s |
| Maximum request body | 1 MB |

---

## 6. Security Considerations

- Only the gateway is meant for clients. All ports are bound to `127.0.0.1`.
- To expose the gateway on a network, set `GATEWAY_BIND=0.0.0.0` in `.env`.
- `server_tokens off` hides the Nginx version; `X-Content-Type-Options: nosniff` on every answer.
- `/metrics` endpoints are not routed, so they are only reachable inside the Docker network.

---

## 7. Testing Strategy

`tests/integration/gateway.sh` checks against the running stack:

| Check | Expected |
|---|---|
| Gateway health | `200` |
| Equipment without token | `401` |
| Token passed on | `200` |
| Analytics as student / admin | `403` / `200` |
| Service not running | `503` JSON |
| Unknown or lookalike path | `404` |
| Correlation ID kept, created, and reaching Kafka events | yes |

---

## 8. Architectural Decisions and Open Questions

**Decisions**
- Token checking stays in each service, so the gateway has no shared secret.
- Lazy DNS lookups so the gateway works before all services exist.

**Open questions**
- HTTPS when the project is deployed on a real server.
- Rate limiting for login attempts (with Islem).
