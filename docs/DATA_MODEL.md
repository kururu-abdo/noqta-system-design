# Data model

PostgreSQL. Design principles:

- **Event log is the source of truth for history**; `shipments.state` is a transactional projection for fast reads.
- **UUID primary keys** (no sequential IDs to enumerate); human tracking code is separate and unguessable enough for lookup with rate limiting.
- **Constraints in the database**, not only in app code: state enum, capacity checks, one active assignment, unique idempotency keys.
- **PII isolation:** recipient phone in its own column, encrypted at rest (app-level envelope encryption), never in event payloads or logs.
- Timestamps `timestamptz`, UTC stored, Asia/Riyadh rendered in clients.

## Entities

| Table | Purpose |
|---|---|
| `users` | All actors; `role` enum (sender, pickup_operator, courier, admin) |
| `pickup_points` | Partner points: geo, capacity, hours, status |
| `operator_points` | Which operators work at which points (many-to-many) |
| `shipments` | Current state projection + parties + points + pickup code hash |
| `shipment_events` | Append-only lifecycle events with idempotency keys |
| `assignments` | Courier ↔ shipment, active flag, assigned/released times |
| `notifications` | Push/SMS outbox: template, channel, status, attempts |
| `audit_log` | Actor, action, target, metadata — append-only |
| `outbox` | Transactional outbox for queue/Redis publication |

## Indexing notes

- `shipments(sender_id, created_at desc)`, `shipments(state, destination_pickup_id)` for operator queues.
- `shipment_events(shipment_id, created_at)` for timelines; unique `(shipment_id, idempotency_key)`.
- Partial unique index: one `assignments` row with `released_at IS NULL` per shipment.
- `pickup_points` geo: `earthdistance`/PostGIS GiST for nearest-point search; start with lat/lon + bounding-box filter, add PostGIS when point count grows.
- Partition `shipment_events` and `audit_log` by month at scale (see SCALING.md).

Full DDL: [schema.sql](schema.sql).
