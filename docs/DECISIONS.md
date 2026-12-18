# Architecture decision records

## ADR-001: Modular monolith before microservices
**Decision:** One deployable service, strict module boundaries, one database.
**Why:** Assumed write volume is tens of requests/second; the risks are domain correctness and iteration speed, not throughput. Distributed transactions would make the state machine harder for no benefit.
**Trade-off:** Scaling is vertical + read replicas first. Module boundaries and the event/outbox contract keep future extraction (notifications, assignment, realtime) mechanical.

## ADR-002: PostgreSQL as the system of record
**Decision:** Relational store with enums, constraints, partial unique indexes, JSONB only for metadata.
**Why:** The domain is relational (parties, points, assignments) and invariants (one active assignment, unique idempotency) belong in the database. Postgres also covers geo basics, partitioning, and full-text if needed.
**Trade-off:** Horizontal write scaling is deferred; city-based sharding is the documented escape hatch.

## ADR-003: Append-only event log + state projection
**Decision:** Every transition appends `shipment_events`; `shipments.state/version` updated in the same transaction.
**Why:** Auditability, chain of custody, timeline UI, replay for realtime reconnect, and dispute resolution all fall out of the log. Reads stay fast via the projection.
**Trade-off:** Slightly more write work per transition; event table needs partitioning/archival at scale.

## ADR-004: Idempotency keys on every mutation
**Decision:** Clients generate UUID keys; `(shipment_id, idempotency_key)` unique; retries return the original result.
**Why:** Mobile networks in the field are unreliable; operator/courier apps must retry and sync offline queues safely. This turns at-least-once delivery into effectively-once effects.
**Trade-off:** Clients must persist keys with queued actions; key reuse with different payload is a `409`.

## ADR-005: Transactional outbox for notifications/realtime
**Decision:** Outbox row commits with the transition; relay publishes to queue/Redis.
**Why:** No dual-write inconsistency: a committed transition always eventually notifies; a rolled-back one never does.
**Trade-off:** Notification latency includes relay poll interval (sub-second to seconds); acceptable for push.

## ADR-006: Pickup-code handover instead of signature
**Decision:** Recipient collects with a single-use code (hashed, expiring, attempt-limited), verified by the operator.
**Why:** Works for recipients without the app (code via SMS), faster than signatures, and gives a clean auditable `delivered` event.
**Trade-off:** Code sharing is possible by design (family member collects); mitigated by expiry, single use, and audit.
