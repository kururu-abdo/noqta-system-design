# Scaling & failure modes

At the assumed scale (README: ~50k shipments/day) one Postgres primary and a few API instances are plenty. This document is the path beyond that, ordered by what breaks first.

## Bottlenecks in order

1. **Tracking reads** — highest volume, most cacheable. Redis cache per shipment (invalidate on event), then read replicas for timeline queries.
2. **Notification fan-out** — bursts at peak scan times. Queue with worker autoscaling; provider rate limits handled by backoff, not by blocking transitions.
3. **Event/audit table growth** — monthly range partitioning; archive cold partitions to object storage; indexes stay small.
4. **Assignment hot spots** — many parcels at one point at shift start. Assignment runs as queued jobs per origin point with row locks scoped to candidate couriers; capacity counters updated transactionally.
5. **Write throughput on shipments** — far later. If reached: shard by city/region (natural boundary — most shipments are intra-region), or extract the shipment engine as a service behind the same event contract.

## Caching

- Pickup-point search: cache by geo-grid cell, short TTL, capacity included approximately (exact check at creation).
- Shipment state for tracking: cache-aside, invalidated by outbox events; stale-by-seconds is acceptable, wrong-state is not — version in payload lets clients detect staleness.
- Never cache authorization decisions across role changes; JWT TTL bounds the window.

## Queues & async

Jobs: notifications, assignment, pickup-expiry, return processing, label generation, outbox relay. All jobs idempotent (keyed by event/job ID), dead-letter queue with ops alerting, per-topic concurrency limits so a push-provider outage can't starve assignment.

## Data scaling

- Read replicas for tracking/reporting; primary only for writes and read-your-writes paths.
- Partition `shipment_events`, `audit_log`, `notifications` by month.
- Courier location in Redis (TTL), never in the transactional store.
- Backups: PITR + tested restores; RPO minutes, RTO under an hour as design targets.

## Failure modes

| Failure | Impact | Mitigation |
|---|---|---|
| Push provider down | Delayed notifications | Queue retries + SMS fallback for ready-for-pickup; transitions unaffected |
| Redis down | No cache/realtime/rate-limit state | API falls back to DB reads; WebSocket clients refetch; rate limits degrade to per-instance |
| Queue backlog | Assignment/notification lag | Autoscale workers, priority topics, ops alerts on age of oldest job |
| Postgres primary failover | Brief write unavailability | Managed HA failover; clients retry with idempotency keys — safe by design |
| Courier app offline | Scans delayed | Offline queue with client event IDs; server applies in version order, conflicts surfaced to ops |
| Pickup point closes suddenly | Parcels stranded | Admin bulk-reassign destination point; recipients notified; audit trail |
| Duplicate/replayed requests | Double transitions | Idempotency keys + unique constraints (prototype-tested) |
| Clock skew on devices | Wrong event times | Server timestamps authoritative; client time kept as metadata only |
