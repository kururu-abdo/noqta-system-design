"""NOQTA reference prototype: shipment lifecycle, role checks, idempotency, assignment.

Stdlib only. This models the domain rules described in docs/SHIPMENT_LIFECYCLE.md
and docs/SECURITY.md; it is not the production service.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import Enum


class Role(str, Enum):
    SENDER = "sender"
    PICKUP_OPERATOR = "pickup_operator"
    COURIER = "courier"
    ADMIN = "admin"
    SYSTEM = "system"


class State(str, Enum):
    CREATED = "created"
    DROPPED_OFF = "dropped_off"
    ASSIGNED = "assigned"
    IN_TRANSIT = "in_transit"
    READY_FOR_PICKUP = "ready_for_pickup"
    DELIVERED = "delivered"
    FAILED_DELIVERY = "failed_delivery"
    RETURNED = "returned"
    CANCELLED = "cancelled"


TERMINAL = {State.DELIVERED, State.RETURNED, State.CANCELLED}

# (from_state, to_state) -> roles allowed to perform the transition
TRANSITIONS: dict[tuple[State, State], set[Role]] = {
    (State.CREATED, State.DROPPED_OFF): {Role.PICKUP_OPERATOR, Role.ADMIN},
    (State.CREATED, State.CANCELLED): {Role.SENDER, Role.ADMIN},
    (State.DROPPED_OFF, State.ASSIGNED): {Role.SYSTEM, Role.ADMIN},
    (State.DROPPED_OFF, State.CANCELLED): {Role.ADMIN},
    (State.ASSIGNED, State.IN_TRANSIT): {Role.COURIER, Role.ADMIN},
    (State.ASSIGNED, State.DROPPED_OFF): {Role.SYSTEM, Role.ADMIN},  # unassign
    (State.IN_TRANSIT, State.READY_FOR_PICKUP): {Role.COURIER, Role.PICKUP_OPERATOR, Role.ADMIN},
    (State.IN_TRANSIT, State.FAILED_DELIVERY): {Role.COURIER, Role.ADMIN},
    (State.READY_FOR_PICKUP, State.DELIVERED): {Role.PICKUP_OPERATOR, Role.ADMIN},
    (State.READY_FOR_PICKUP, State.RETURNED): {Role.PICKUP_OPERATOR, Role.ADMIN},
    (State.FAILED_DELIVERY, State.IN_TRANSIT): {Role.COURIER, Role.ADMIN},  # retry
    (State.FAILED_DELIVERY, State.RETURNED): {Role.ADMIN, Role.SYSTEM},
}


class TransitionError(Exception):
    """Invalid state transition."""


class PermissionDenied(Exception):
    """Actor role may not perform this transition."""


@dataclass
class ShipmentEvent:
    event_id: str          # client-supplied idempotency key
    to_state: State
    actor_role: Role
    actor_id: str
    note: str = ""


@dataclass
class Shipment:
    shipment_id: str
    sender_id: str
    origin_pickup_id: str
    destination_pickup_id: str
    state: State = State.CREATED
    version: int = 0
    applied_event_ids: set[str] = field(default_factory=set)
    history: list[ShipmentEvent] = field(default_factory=list)

    def apply(self, event: ShipmentEvent) -> dict:
        """Apply an event idempotently.

        Re-applying the same event_id is a no-op that returns the original
        outcome, so retries from mobile clients / webhooks are safe.
        """
        if event.event_id in self.applied_event_ids:
            return {"applied": False, "duplicate": True,
                    "state": self.state.value, "version": self.version}

        allowed_roles = TRANSITIONS.get((self.state, event.to_state))
        if allowed_roles is None:
            raise TransitionError(
                f"{self.state.value} -> {event.to_state.value} is not a valid transition")
        if event.actor_role not in allowed_roles:
            raise PermissionDenied(
                f"role {event.actor_role.value} cannot move "
                f"{self.state.value} -> {event.to_state.value}")
        if event.actor_role is Role.SENDER and event.actor_id != self.sender_id:
            raise PermissionDenied("sender can only act on their own shipments")

        self.state = event.to_state
        self.version += 1
        self.applied_event_ids.add(event.event_id)
        self.history.append(event)
        return {"applied": True, "duplicate": False,
                "state": self.state.value, "version": self.version}


@dataclass
class PickupPoint:
    pickup_id: str
    lat: float
    lon: float
    capacity: int
    current_load: int = 0

    @property
    def has_capacity(self) -> bool:
        return self.current_load < self.capacity


@dataclass
class Courier:
    courier_id: str
    lat: float
    lon: float
    active_shipments: int = 0
    max_shipments: int = 20


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def nearest_pickup_point(lat: float, lon: float,
                         points: list[PickupPoint]) -> PickupPoint | None:
    """Nearest pickup point that still has capacity (None if all full)."""
    candidates = [p for p in points if p.has_capacity]
    if not candidates:
        return None
    return min(candidates, key=lambda p: _haversine_km(lat, lon, p.lat, p.lon))


def assign_courier(origin: PickupPoint, couriers: list[Courier]) -> Courier | None:
    """Least-loaded courier within capacity, tie-broken by distance to origin.

    Score = active_shipments (primary) then distance. Keeps load balanced
    instead of always picking the closest courier until they saturate.
    """
    candidates = [c for c in couriers if c.active_shipments < c.max_shipments]
    if not candidates:
        return None
    return min(candidates,
               key=lambda c: (c.active_shipments,
                              _haversine_km(origin.lat, origin.lon, c.lat, c.lon)))
