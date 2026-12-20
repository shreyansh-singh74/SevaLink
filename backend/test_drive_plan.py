"""Pure planner tests. Run python3 backend/test_drive_plan.py."""
from copy import deepcopy
from decimal import Decimal
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).parent / "src"))
from allocation_engine import propose_allocation
from drive_plan import plan


def depot(name, stock, lat):
    return dict(id=name, inventory=stock, latitude=lat, longitude=77.2)


def request(name="hall", count=20, minimum=10, **kwargs):
    return dict(id=name, quantity=count, minimumLoad=minimum,
                latitude=28.61, longitude=77.2, **{"confirmed": True, **kwargs})


class DrivePlanner(unittest.TestCase):
    def test_nearby_undersized_depot(self):
        state = {"points": [depot("near", 6, 28.61), depot("far", 20, 28.7)],
                 "requests": [request()]}
        original = deepcopy(state)
        self.assertEqual(plan(state), [{"collectionPointId":"far", "shelterRequestId":"hall", "quantity":20}])
        self.assertEqual(state, original)

    def test_lower_bound_requires_rerouting(self):
        # A 14 + 6 solution fails, as does excluding either depot.
        state = {"points": [depot("near", 14, 28.61), depot("far", 11, 28.7)],
                 "requests": [request(minimum=Decimal(10))]}
        self.assertEqual(sorted(j["quantity"] for j in plan(state)), [10,10])

    def test_skip_closed_without_hiding_shortage(self):
        result = propose_allocation([depot("hub", 20, 28.61)], [
            request("closed", priority="CRITICAL", receivingUntil="2020-01-01T00:00:00+05:30"),
            request("ready", priority="HIGH", receivingUntil="2099-01-01T00:00:00Z")])
        self.assertEqual(result["inputs"]["unfilled"], 20)
        self.assertEqual(result["unfilledRequests"][0]["shelterRequestId"], "closed")
        self.assertEqual(result["assignments"][0]["shelterRequestId"], "ready")

    def test_skip_unconfirmed_cancelled_and_zero(self):
        rows = [request("a",confirmed=False),request("b",status="CANCELLED"),request("c",count=0),
                request("d",cancelled=True),request("e",allocatedQuantity=5),request("f",receivingUntil="invalid")]
        jobs = plan({"points":[depot("hub", 100, 28.61)],"requests":rows})
        self.assertEqual(jobs,[{"collectionPointId":"hub","shelterRequestId":"e","quantity":15}])

    def test_preserve_priority(self):
        jobs = plan({"points":[depot("hub", 10, 28.61)],"requests":[
            request("low", priority="MEDIUM"),request("urgent", priority="CRITICAL")]})
        self.assertEqual(jobs,[{"collectionPointId":"hub","shelterRequestId":"urgent","quantity":10}])


if __name__ == "__main__":
    unittest.main()
