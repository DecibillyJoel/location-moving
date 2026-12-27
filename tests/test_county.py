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
    def test_lookup_county_returns_name(self):
        payload = {"features": [{"attributes": {"NAME": "Allegheny County", "GEOID": "42003"}}]}
        got = county.lookup_county(40.44, -80.0, http=lambda *a, **k: FakeResponse(payload))
        self.assertEqual(got, "Allegheny County")

    def test_lookup_county_empty_returns_none(self):
        got = county.lookup_county(40.44, -80.0, http=lambda *a, **k: FakeResponse({"features": []}))
        self.assertIsNone(got)
