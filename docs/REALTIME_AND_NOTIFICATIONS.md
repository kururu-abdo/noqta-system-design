# Realtime & notifications

## Two channels, different guarantees

| Channel | Used for | Guarantee |
|---|---|---|
| Push (FCM/APNs) + SMS fallback | "Ready for pickup", delivered, failed delivery | At-least-once, retried, deduplicated by notification ID |
| WebSocket | Live tracking screen, operator/courier queues | Best-effort; client refetches state on reconnect |

Push is the durable user-facing signal; WebSocket is a latency optimization. Nothing important depends on a socket being connected.

## Flow

1. Transition commits with an outbox row (same DB transaction).
2. Outbox relay publishes `shipment.updated` to the job queue and Redis pub/sub.
3. Notification worker renders the Arabic template, sends push, records status/attempts in `notifications`; exponential backoff, then SMS fallback for `ready_for_pickup` if push fails.
4. Realtime gateway fans the event out to subscribed sockets (sender, recipient session, involved operator/courier).

## Design decisions

- **At-least-once + dedupe:** every notification carries a stable ID derived from the event ID; clients/providers dedupe, so retries never double-notify visibly.
- **Ordering:** events for one shipment are ordered by `version`; clients ignore versions ≤ last seen. Cross-shipment ordering is not guaranteed and not needed.
- **Reconnect:** client sends last seen version per shipment; server replays missed events from `shipment_events` or tells the client to refetch. The event log makes this trivial.
- **Auth on sockets:** JWT at connect, subscription authorized per shipment (same ownership rules as REST); sockets are read-only — mutations always go through REST so idempotency/audit apply uniformly.
- **Courier location (optional):** pings go to Redis with TTL, not Postgres; only the latest position per courier is kept, and only while they have active assignments. History, if ever needed, goes to a time-series store, not the transactional DB.
- **Quiet hours / language:** templates in Arabic first; non-urgent notifications respect local quiet hours (Asia/Riyadh); `ready_for_pickup` is urgent and exempt.
