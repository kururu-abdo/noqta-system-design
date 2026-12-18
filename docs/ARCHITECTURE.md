# Architecture

## Style: modular monolith first

One deployable API service with strict internal modules, one PostgreSQL primary, Redis for cache/pub-sub/rate limits, and a job queue for async work. Module boundaries mirror future service boundaries, so extraction later is a deployment change, not a rewrite (ADR-001).

## Modules

| Module | Responsibility | Owns |
|---|---|---|
| Identity | AuthN (OTP/JWT), sessions, role claims | `users`, credentials |
| Pickup points | Partner points, capacity, opening hours, geo search | `pickup_points` |
| Shipments | Creation, label/tracking code, queries | `shipments` |
| Shipment engine | State machine, transition validation, event log | `shipment_events` |
| Assignment | Courier selection, load balancing, reassignment | `assignments` |
| Notifications | Push/SMS templates (Arabic), delivery, retries | `notifications` |
| Realtime | WebSocket fan-out of shipment events | — (Redis pub/sub) |
| Audit | Immutable actor/action log | `audit_log` |
| Admin/ops | Exceptions, support tooling, reports | read models |

Rules: modules communicate through in-process interfaces and domain events; only the owning module writes its tables; cross-module reads go through interfaces, not joins, except reporting read models.

## Data flow: a transition

```mermaid
sequenceDiagram
    participant App as Operator/Courier app
    participant API as API
    participant ENG as Shipment engine
    participant DB as PostgreSQL
    participant Q as Queue / Redis
    App->>API: POST /shipments/{id}/events (Idempotency-Key)
    API->>ENG: apply(event, actor)
    ENG->>DB: BEGIN; lock shipment row
    ENG->>ENG: validate transition + role + ownership
    ENG->>DB: insert event (unique idempotency key), update state+version
    ENG->>DB: COMMIT
    ENG-->>Q: publish shipment.updated (outbox)
    Q-->>App: push + websocket fan-out
    API-->>App: 200 {state, version}
```

Key properties:

- **Transactional outbox:** the event row and an outbox row commit together; a relay publishes to queue/Redis. Notifications can lag or retry without ever losing a transition.
- **Row lock + version:** concurrent scans of the same parcel serialize; optimistic `version` lets clients detect stale state.
- **Idempotency at the edge:** `(shipment_id, idempotency_key)` is unique; a retry returns the original result (prototype demonstrates this).

## Clients

- Sender/recipient app: Arabic RTL, tracking timeline from the event log.
- Operator app: scan-driven (barcode/QR), minimal typing, works with intermittent connectivity.
- Courier app: route list, scan at pickup/dropoff, offline queue with client-generated event IDs — the server's idempotency makes replay safe.
- Admin console: exceptions queue (failed, expired, unassigned), point/courier management.

## External dependencies

Push (FCM/APNs), SMS OTP provider, maps/geocoding for point search, object storage for label PDFs / proof-of-handover photos. Each sits behind an adapter interface; failure of any one degrades a feature, not the shipment core (see SCALING.md failure modes).
