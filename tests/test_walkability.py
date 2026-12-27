import unittest

from tool.sources import walkability


class FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return self._payload

    def raise_for_status(self):
        return None


class WalkabilityTests(unittest.TestCase):
    def test_query_point_returns_score(self):
        payload = {"features": [{"attributes": {"NatWalkInd": 16.33, "GEOID20": "420030201005"}}]}
        got = walkability.query_point(40.44, -80.0, http=lambda *a, **k: FakeResponse(payload))
        self.assertEqual(got, {"nat_walk_ind": 16.33, "block_group": "420030201005"})

    def test_query_point_empty_returns_none(self):
        got = walkability.query_point(40.44, -80.0, http=lambda *a, **k: FakeResponse({"features": []}))
        self.assertIsNone(got)
