# NOQTA — System Design

A system-design deep dive and runnable reference prototype for **NOQTA**, an Arabic-first parcel pickup-point delivery platform for Saudi Arabia. Senders drop parcels at pickup points, couriers move them between points, and recipients collect them — with role-based access, a shipment engine, realtime tracking, and push notifications.

> This repository documents the design and proves the core domain rules with tested code. Capacity numbers below are **stated assumptions for design purposes**, not production metrics.

## Product context

Last-mile delivery to home addresses is expensive and failure-prone. Pickup points (partner shops / lockers) consolidate many parcels into one stop, give recipients a predictable collection point, and let couriers run dense routes between points instead of door to door.

**Actors**

| Actor | What they do |
|---|---|
| Sender | Creates a shipment, drops the parcel at an origin pickup point, tracks it |
| Pickup operator | Receives, stores, and hands over parcels at a pickup point |
| Courier | Collects parcels from origin points, transports, delivers to destination points |
| Recipient | Gets notified, collects with a pickup code |
| Admin / ops | Manages points, couriers, exceptions, support |
| System | Assignment engine, notifications, expiry/return jobs |

## Requirements

### Functional
- Create shipment with origin/destination pickup points; generate label + tracking code.
- Shipment lifecycle as an explicit state machine; every transition is an auditable event.
- Assign couriers to shipments (load-balanced, capacity-aware); reassign on failure.
- Realtime tracking for sender/recipient; push notifications on key transitions.
- Pickup verification with a one-time code at handover.
- Role-based access: each actor sees and mutates only what their role allows.
- Exception flows: failed delivery, expired pickup window, return to sender, cancellation.

### Non-functional
- **Consistency where it matters:** a parcel's state must never fork — transitions are transactional and idempotent; reads may be eventually consistent.
- **Availability:** tracking reads stay up even if assignment/notifications lag.
- **Latency:** p95 < 300 ms for core API reads/writes (design target).
- **Auditability:** immutable event log per shipment; who did what, when, from which role.
- **Arabic/RTL-first clients**, offline-tolerant courier/operator apps (queued scans sync later).
- **Privacy:** recipient phone/address are PII — encrypted at rest, masked in logs, role-scoped.

## Capacity estimates (assumptions)

Assumptions, chosen to size the design — not measured traffic:

- 50,000 shipments/day at target scale, peak hour ≈ 10% of daily volume.
- Each shipment ≈ 8 lifecycle events → 400k events/day ≈ 5 writes/s average, ~50/s peak. Trivial for one Postgres primary; the hard part is correctness, not throughput.
- Tracking reads ≈ 5 per shipment → 250k reads/day, cacheable.
- Courier location pings (optional realtime map): 500 active couriers × 1 ping/15 s ≈ 33 writes/s — keep these out of the transactional store (see SCALING.md).
- Storage: shipment + events ≈ 4 KB → ~200 MB/day, ~70 GB/year before archival. Partition events by month.

Conclusion: a **modular monolith on PostgreSQL** is the right starting point; scale out reads and async work before splitting services (ADR-001).

## High-level architecture

```mermaid
flowchart LR
    subgraph Clients
        S[Sender / Recipient app<br/>Arabic RTL]
        O[Pickup operator app]
        C[Courier app<br/>offline queue]
        A[Admin console]
    end
    GW[API gateway<br/>authN, rate limit]
    API[NOQTA API<br/>modular monolith]
    ENG[Shipment engine<br/>state machine + assignment]
    PG[(PostgreSQL<br/>shipments, events, audit)]
    RD[(Redis<br/>cache, rate limits, pub/sub)]
    Q[Job queue<br/>notifications, expiry, retries]
    PUSH[Push provider<br/>FCM / APNs]
    WS[Realtime gateway<br/>WebSockets]

    S & O & C & A --> GW --> API
    API --> ENG --> PG
    API --> RD
    ENG -->|events| Q --> PUSH
    ENG -->|events| RD --> WS --> S
    API -.->|tracking reads| RD
```

## Key flows

1. **Create & drop off** — Sender creates shipment → `created`; operator scans parcel at origin point → `dropped_off`. Both writes carry idempotency keys, so mobile retries never duplicate.
2. **Assign & transport** — Assignment engine picks the least-loaded courier with capacity near the origin point → `assigned`; courier scan → `in_transit`; arrival scan at destination point → `ready_for_pickup` + push to recipient with pickup code.
3. **Collect** — Operator verifies pickup code → `delivered`. Wrong/expired code attempts are rate-limited and audited.
4. **Exceptions** — Failed delivery → retry or `returned`; uncollected parcels expire after the pickup window → `returned`; cancellation only before drop-off (sender) or by admin after.

## Repository map

| Path | Contents |
|---|---|
| `docs/ARCHITECTURE.md` | Components, boundaries, data flow |
| `docs/DATA_MODEL.md` + `docs/schema.sql` | PostgreSQL schema, indexes, constraints |
| `docs/API.md` + `docs/openapi.yaml` | REST API, auth, idempotency, pagination, errors |
| `docs/SHIPMENT_LIFECYCLE.md` | State machine, transition + role rules |
| `docs/REALTIME_AND_NOTIFICATIONS.md` | WebSockets, push, delivery guarantees |
| `docs/SECURITY.md` | RBAC matrix, STRIDE-lite threat model, PII handling |
| `docs/SCALING.md` | Bottlenecks, caching, queues, partitioning, failure modes |
| `docs/DECISIONS.md` | Architecture decision records |
| `docs/CI.md` | CI workflow to add under `.github/workflows/` |
| `prototype/` | Stdlib-only Python model of the lifecycle, role checks, idempotency, assignment — with tests |

## Run the prototype

```bash
cd prototype
python3 -m unittest discover -s tests -v   # 11 tests
```

The prototype encodes the same transition table, role rules, and idempotent event application specified in the docs, so the design is executable, not just prose.

## License

MIT
