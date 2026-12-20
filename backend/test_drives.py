"""Offline owner, driver and receiver journey through the drive command API.

Run with python3 backend/test_drives.py. No deployed resources or bot calls.
"""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent / "src"))
import drives

BASE = "https://example.invalid/trip"
HUB = dict(name="Demo hub", contact="Depot desk", location="Gate 9", latitude=28.61,
           longitude=77.2, googleUrl="https://www.google.com/maps/search/?api=1&query=28.61%2C77.2")
RECEIVER = dict(name="Demo shelter", location="Gate B, floor 2", contact="Shift lead",
                priority="HIGH", minimumLoad=1, latitude=28.65, longitude=77.22)


class DriveJourney(unittest.TestCase):
    def load(self, key):
        return deepcopy(self.db.get(key))

    def save(self, state):
        stored = self.db.get(state["id"])
        if state["version"] != (stored["version"] if stored else 0):
            raise drives.Conflict("Stale test write")
        state["version"] += 1
        self.db[state["id"]] = deepcopy(state)

    def call(self, body, remote=False):
        return drives.process(body, remote, self.load, self.save, BASE)

    def create(self):
        return self.call(dict(action="create", name="Winter test", coordinator="Desk",
                              coordinatorContact="Demo coordinator", simulated=True))

    def owner(self, action="view", **values):
        version = self.db[self.key]["version"]
        return self.call({"action":action, "driveId":self.key, "token":self.token,
                          "version":version, **values})

    def state(self):
        return self.owner()["state"]

    def link(self, role, trip_id):
        url = self.owner("link", role=role, tripId=trip_id)["link"]
        prefix, fragment = url.split("#")
        self.assertEqual(prefix, BASE)
        drive, trip, actual_role, token = fragment.split("/")
        self.assertEqual((drive,trip,actual_role), (self.key,trip_id,role))
        return dict(driveId=drive, tripId=trip, role=role, token=token)

    def remote(self, link, action="view", **values):
        if action != "view" and "version" not in values:
            values["version"] = self.remote(link)["trip"]["version"]
        return self.call(dict(link, action=action, **values), remote=True)

    def setUp(self):
        self.db = {}
        created = self.create()
        self.key, self.token = created["state"]["id"], created["owner"]
        now = datetime.now(timezone.utc)
        self.eta = (now + timedelta(minutes=20)).isoformat()
        self.hours = dict(confirmedBy="Desk", receivingUntil=(now + timedelta(hours=2)).isoformat())
        self.owner("point", quantity=20, **HUB)
        self.owner("request", quantity=20, **RECEIVER)
        self.assertEqual(self.state()["plan"], [])
        self.hub = self.state()["points"][0]["id"]
        self.shelter = self.state()["requests"][0]["id"]
        self.owner("update", requestId=self.shelter, quantity=20, minimumLoad=1, **self.hours)
        for kind in ("Volunteer","Distributor"):
            self.owner("person", kind=kind, name=kind, contact="Demo team", capacity=20)
        self.a, self.b = [p["id"] for p in self.state()["people"]]

    def assign(self, person):
        proposal, = self.state()["plan"]
        result = self.owner("assign", personId=person, **proposal)
        return result["state"]["trips"][-1]["id"]

    def deliver(self, person):
        trip = self.assign(person)
        driver = self.link("driver",trip)
        self.remote(driver,"accept",eta=self.eta)
        self.remote(driver,"collect")
        self.remote(driver,"deliver")
        return trip, self.link("receiver",trip)

    def test_remove_and_restore(self):
        self.owner('archive',id=self.shelter)
        self.assertFalse(self.state()['plan'])
        with self.assertRaises(ValueError):
            self.owner('archive',id=self.shelter)
        self.owner('restore',id=self.shelter)
        self.assertEqual(self.state()['plan'][0]['quantity'],20)
        self.assign(self.a)
        with self.assertRaises(ValueError):
            self.owner('archive',id=self.shelter)

    def test_no_duplicate_after_restore(self):
        self.owner('update',requestId=self.shelter,quantity=0)
        self.owner('request',quantity=1,**RECEIVER)
        with self.assertRaises(ValueError):
            self.owner('restore',id=self.shelter)

    def test_short_receipt_replacement_and_completion(self):
        trip, receiver = self.deliver(self.a)
        self.remote(receiver,"receive",received=17)
        with self.assertRaises(ValueError):
            self.remote(receiver,"handout",count=18)
        self.remote(receiver,"handout",count=17)
        self.owner("donate",pointId=self.hub,quantity=3,note="Additional stock")
        self.assertEqual(self.state()["plan"], [])
        with self.assertRaises(ValueError):
            self.owner("close",note="Premature")
        self.owner("reconcile",tripId=trip,how="damaged",count=3,note="Three damaged in transit")
        self.assertEqual(self.state()["plan"], [
            dict(collectionPointId=self.hub,shelterRequestId=self.shelter,quantity=3)])
        with self.assertRaises(ValueError):
            self.owner("reconcile",tripId=trip,how="returned",count=3,note="Duplicate")
        _, replacement = self.deliver(self.b)
        self.remote(replacement,"receive",received=3)
        with self.assertRaises(ValueError):
            self.owner("close",note="Still held")
        self.remote(replacement,"handout",count=3)
        final = self.owner("close",note="All 20 distributed")["state"]
        self.assertTrue(final["closed"])
        self.assertEqual(final["points"][0]["inventory"],0)
        self.assertEqual(final["points"][0]["donated"],23)
        self.assertEqual(sum(t["distributed"] for t in final["trips"]),20)
        self.assertEqual(final["trips"][0]["damaged"],3)
        with self.assertRaises(ValueError):
            self.owner("donate",pointId=self.hub,quantity=5,note="Late")
        with self.assertRaises(ValueError):
            self.remote(replacement,"handout",count=1)

    def test_duplicate_stale_writes_and_drive_isolation(self):
        before = self.state()
        for duplicate in (RECEIVER,dict(RECEIVER,name="Other"),dict(RECEIVER,latitude=28.71)):
            with self.assertRaises(ValueError):
                self.owner("request",quantity=20,**duplicate)
        with self.assertRaises(drives.Conflict):
            self.owner("donate",pointId=self.hub,quantity=1,note="Stale",version=before["version"]-1)
        other = self.create()
        self.assertNotEqual(self.key,other["state"]["id"])
        self.assertEqual(other["state"]["points"],[])
        self.assertEqual(other["state"]["requests"],[])
        self.assertNotIn("ownerHash",before)
        with self.assertRaises(ValueError):
            self.owner(token=other["owner"])
        self.assertEqual(self.state(),before)

    def test_scoped_links_stale_trip_and_expiry(self):
        trip = self.assign(self.a)
        driver = self.link("driver",trip)
        receiver = self.link("receiver",trip)
        view = self.remote(driver)
        self.assertEqual(view["point"]["googleUrl"],HUB["googleUrl"])
        self.assertEqual(view["request"]["location"],RECEIVER["location"])
        self.assertNotIn("contact", self.remote(receiver)["point"])
        self.assertNotIn("people",view)
        self.assertNotIn("driverKey",self.state()["trips"][0])
        with self.assertRaises(ValueError):
            self.remote(dict(receiver,role="driver"))
        with self.assertRaises(ValueError):
            self.remote(receiver,"accept",eta=self.eta)
        with self.assertRaises(ValueError):
            self.remote(driver,"close")
        self.remote(driver,"accept",eta=self.eta)
        with self.assertRaises(drives.Conflict):
            self.remote(driver,"collect",version=view["trip"]["version"])
        self.remote(driver,"collect")
        self.remote(driver,"deliver")
        with self.assertRaises(ValueError):
            self.remote(driver,"receive",received=20)
        new = self.link("receiver",trip)
        with self.assertRaises(ValueError):
            self.remote(receiver)
        with patch.object(drives.time,"time",return_value=10**12):
            with self.assertRaises(ValueError):
                self.remote(new)

    def test_found_and_held_return(self):
        trip, receiver = self.deliver(self.a)
        self.remote(receiver,"receive",received=17)
        self.owner("reconcile",tripId=trip,how="found",count=2,note="Count corrected")
        self.owner("reconcile",tripId=trip,how="returned",count=1,note="Driver returned one")
        self.remote(receiver,"handout",count=16)
        self.owner("return",tripId=trip,note="Three unused blankets back at depot")
        with self.assertRaises(ValueError):
            self.owner("return",tripId=trip,note="Duplicate return")
        state = self.state()
        self.assertEqual(state["points"][0]["inventory"],4)
        self.assertEqual(state["requests"][0]["allocatedQuantity"],16)
        self.assertEqual(state["plan"][0]["quantity"],4)
        self.owner("update",requestId=self.shelter,quantity=16,minimumLoad=1,**self.hours)
        self.assertTrue(self.owner("close",note="Remaining need withdrawn")["state"]["closed"])

    def test_no_show_reassignment_and_transfer(self):
        trip = self.assign(self.a)
        driver = self.link("driver",trip)
        accepted = self.remote(driver,"accept",eta=self.eta)
        receiver = self.link("receiver",trip)
        self.owner("decline",tripId=trip)
        for expired in (driver,receiver):
            with self.assertRaises(ValueError):
                self.remote(expired)
        with self.assertRaises(ValueError):
            self.remote(driver,"collect",version=accepted["trip"]["version"])
        self.assertEqual(self.state()["points"][0]["inventory"],20)
        self.assertEqual(self.state()["requests"][0]["allocatedQuantity"],0)
        next_trip = self.assign(self.b)
        next_driver = self.link("driver",next_trip)
        self.remote(next_driver,"accept",eta=self.eta)
        self.remote(next_driver,"collect")
        with self.assertRaises(ValueError):
            self.owner("decline",tripId=next_trip)
        self.remote(next_driver,"problem",note="Van stopped")
        self.owner("transfer",tripId=next_trip,personId=self.a,note="Physical handoff complete")
        with self.assertRaises(ValueError):
            self.remote(next_driver)
        self.owner("return",tripId=next_trip,note="Back at hub")
        self.assertEqual(self.state()["points"][0]["inventory"],20)
        self.assertEqual(self.state()["requests"][0]["allocatedQuantity"],0)
        self.owner("update",requestId=self.shelter,quantity=0)
        self.assertEqual(self.state()["plan"],[])


if __name__ == "__main__":
    unittest.main()
