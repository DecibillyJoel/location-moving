import unittest

from tool.sources import county


class FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return self._payload

    def raise_for_status(self):
        return None


class CountyTests(unittest.TestCase):
    def test_lookup_point_returns_county_and_block_group(self):
        payload = {
            "result": {
                "geographies": {
                    "Counties": [{"NAME": "Allegheny County", "GEOID": "42003"}],
                    "Census Blocks": [{"GEOID": "420030201003021"}],
                }
            }
        }
        got = county.lookup_point(40.44, -80.0, http=lambda *a, **k: FakeResponse(payload))
        self.assertEqual(
            got, {"county_name": "Allegheny County", "block_group": "420030201003"}
        )

    def test_lookup_point_uses_singular_benchmark_param(self):
        seen = {}

        def http(url, params=None, timeout=None):
            seen.update(params)
            return FakeResponse({"result": {"geographies": {}}})

        county.lookup_point(40.44, -80.0, http=http)
        self.assertIn("benchmark", seen)
        self.assertNotIn("benchmarks", seen)
        self.assertEqual(seen["vintage"], "Census2010_Current")

    def test_lookup_point_empty_returns_none(self):
        payload = {"result": {"geographies": {}}}
        got = county.lookup_point(40.44, -80.0, http=lambda *a, **k: FakeResponse(payload))
        self.assertIsNone(got)
