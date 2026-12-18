# Shipment lifecycle

The shipment engine is an explicit state machine. Clients never set state directly; they submit **events**, and the engine validates `(current_state → target_state, actor_role, ownership)` before applying.

```mermaid
stateDiagram-v2
    [*] --> created
    created --> dropped_off: operator scan at origin
    created --> cancelled: sender / admin
    dropped_off --> assigned: assignment engine
    dropped_off --> cancelled: admin only
    assigned --> in_transit: courier pickup scan
    assigned --> dropped_off: unassign (system/admin)
    in_transit --> ready_for_pickup: arrival scan at destination
    in_transit --> failed_delivery: courier reports failure
    failed_delivery --> in_transit: retry
    failed_delivery --> returned: admin/system
    ready_for_pickup --> delivered: pickup code verified
    ready_for_pickup --> returned: pickup window expired
    delivered --> [*]
    returned --> [*]
    cancelled --> [*]
```

## Transition rules

| From | To | Allowed roles | Notes |
|---|---|---|---|
| created | dropped_off | pickup_operator, admin | Operator must belong to the origin point |
| created | cancelled | sender (own), admin | Free cancellation before drop-off |
| dropped_off | assigned | system, admin | Assignment engine; courier capacity checked |
| dropped_off | cancelled | admin | Parcel physically present; ops decision |
| assigned | in_transit | courier (assigned), admin | Courier scan = chain-of-custody handover |
| assigned | dropped_off | system, admin | Unassign (courier unavailable) |
| in_transit | ready_for_pickup | courier, pickup_operator, admin | Triggers recipient push + pickup code |
| in_transit | failed_delivery | courier, admin | Reason code required |
| failed_delivery | in_transit | courier, admin | Retry attempt |
| failed_delivery | returned | admin, system | After max attempts (policy, e.g. 3) |
| ready_for_pickup | delivered | pickup_operator, admin | Pickup code verified; attempts rate-limited |
| ready_for_pickup | returned | pickup_operator, admin | Pickup window expired (policy, e.g. 5 days) |

Terminal states: `delivered`, `returned`, `cancelled` — no outgoing transitions.

## Invalid transitions (examples)

- `created → delivered`, `created → in_transit`: parcel was never scanned in.
- `delivered → anything`: terminal.
- `ready_for_pickup → in_transit`: collected parcels don't re-enter transit; a return is a new shipment.
- Any transition by the wrong role (e.g. courier marking `delivered`) → `403`, audited.
- Sender acting on another sender's shipment → `404` (existence not leaked).

## Invariants

1. State changes only via validated events; every event is append-only in `shipment_events`.
2. `shipments.state` always equals the latest event's target state (same transaction).
3. `version` increments by exactly 1 per applied event; duplicate idempotency keys change nothing.
4. A shipment has at most one active assignment.
5. Chain of custody: every physical handover (operator↔courier↔operator↔recipient) is a scanned event with actor ID.

The prototype (`prototype/noqta.py`) implements this table, role checks, ownership check, and idempotent application, with tests for valid paths, invalid transitions, terminal states, role violations, and duplicate events.
