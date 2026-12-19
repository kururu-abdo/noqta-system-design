import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from noqta import (Courier, PermissionDenied, PickupPoint, Role, Shipment,
                   ShipmentEvent, State, TransitionError, assign_courier,
                   nearest_pickup_point)


def shipment() -> Shipment:
    return Shipment("shp_1", sender_id="usr_sender",
                    origin_pickup_id="pk_riyadh_1",
                    destination_pickup_id="pk_jeddah_1")


def ev(eid, to, role, actor="usr_1"):
    return ShipmentEvent(eid, to, role, actor)


class LifecycleTests(unittest.TestCase):
    def test_happy_path_full_lifecycle(self):
        s = shipment()
        steps = [
            (State.DROPPED_OFF, Role.PICKUP_OPERATOR),
            (State.ASSIGNED, Role.SYSTEM),
            (State.IN_TRANSIT, Role.COURIER),
            (State.READY_FOR_PICKUP, Role.COURIER),
            (State.DELIVERED, Role.PICKUP_OPERATOR),
        ]
        for i, (to, role) in enumerate(steps):
            result = s.apply(ev(f"e{i}", to, role))
            self.assertTrue(result["applied"])
        self.assertEqual(s.state, State.DELIVERED)
        self.assertEqual(s.version, 5)
        self.assertEqual(len(s.history), 5)

    def test_invalid_transition_rejected(self):
        s = shipment()
        with self.assertRaises(TransitionError):
            s.apply(ev("e1", State.DELIVERED, Role.ADMIN))  # created -> delivered
        self.assertEqual(s.state, State.CREATED)
        self.assertEqual(s.version, 0)

    def test_terminal_state_rejects_further_transitions(self):
        s = shipment()
        s.apply(ev("e1", State.CANCELLED, Role.SENDER, actor="usr_sender"))
        with self.assertRaises(TransitionError):
            s.apply(ev("e2", State.DROPPED_OFF, Role.PICKUP_OPERATOR))

    def test_role_check_blocks_wrong_actor(self):
        s = shipment()
        with self.assertRaises(PermissionDenied):
            s.apply(ev("e1", State.DROPPED_OFF, Role.COURIER))

    def test_sender_cannot_cancel_others_shipment(self):
        s = shipment()
        with self.assertRaises(PermissionDenied):
            s.apply(ev("e1", State.CANCELLED, Role.SENDER, actor="usr_other"))

    def test_idempotent_event_application(self):
        s = shipment()
        first = s.apply(ev("evt-123", State.DROPPED_OFF, Role.PICKUP_OPERATOR))
        retry = s.apply(ev("evt-123", State.DROPPED_OFF, Role.PICKUP_OPERATOR))
        self.assertTrue(first["applied"])
        self.assertFalse(retry["applied"])
        self.assertTrue(retry["duplicate"])
        self.assertEqual(s.version, 1)          # applied exactly once
        self.assertEqual(len(s.history), 1)

    def test_failed_delivery_retry_and_return(self):
        s = shipment()
        for i, (to, role) in enumerate([
                (State.DROPPED_OFF, Role.PICKUP_OPERATOR),
                (State.ASSIGNED, Role.SYSTEM),
                (State.IN_TRANSIT, Role.COURIER),
                (State.FAILED_DELIVERY, Role.COURIER),
                (State.IN_TRANSIT, Role.COURIER)]):
            s.apply(ev(f"e{i}", to, role))
        self.assertEqual(s.state, State.IN_TRANSIT)


class AssignmentTests(unittest.TestCase):
    def test_nearest_pickup_skips_full_points(self):
        near_full = PickupPoint("pk_near", 24.71, 46.67, capacity=10, current_load=10)
        far_free = PickupPoint("pk_far", 24.80, 46.70, capacity=10, current_load=2)
        chosen = nearest_pickup_point(24.71, 46.67, [near_full, far_free])
        self.assertEqual(chosen.pickup_id, "pk_far")

    def test_no_pickup_capacity_returns_none(self):
        full = PickupPoint("pk_1", 24.71, 46.67, capacity=1, current_load=1)
        self.assertIsNone(nearest_pickup_point(24.71, 46.67, [full]))

    def test_courier_assignment_balances_load(self):
        origin = PickupPoint("pk_1", 24.71, 46.67, capacity=100)
        busy_near = Courier("c_near", 24.71, 46.67, active_shipments=15)
        idle_far = Courier("c_far", 24.90, 46.80, active_shipments=1)
        self.assertEqual(assign_courier(origin, [busy_near, idle_far]).courier_id, "c_far")

    def test_courier_at_capacity_not_assigned(self):
        origin = PickupPoint("pk_1", 24.71, 46.67, capacity=100)
        full = Courier("c_1", 24.71, 46.67, active_shipments=20, max_shipments=20)
        self.assertIsNone(assign_courier(origin, [full]))


if __name__ == "__main__":
    unittest.main()
