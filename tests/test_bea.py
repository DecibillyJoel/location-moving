import unittest

from tool.sources import bea


class FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return self._payload

    def raise_for_status(self):
        return None


class BeaTests(unittest.TestCase):
    def test_fetch_state_rpp_keeps_latest_year_per_state(self):
        payload = {
            "BEAAPI": {
                "Results": {
                    "Data": [
                        {"GeoName": "Georgia", "DataValue": "91.2", "TimePeriod": "2023"},
                        {"GeoName": "Georgia", "DataValue": "93.4", "TimePeriod": "2024"},
                        {"GeoName": "Pennsylvania", "DataValue": "97.1", "TimePeriod": "2024"},
                    ]
                }
            }
        }
        rows = bea.fetch_state_rpp("KEY", http=lambda *a, **k: FakeResponse(payload))
        got = {r["state"]: (r["rpp"], r["year"]) for r in rows}
        self.assertEqual(got["Georgia"], (93.4, "2024"))
        self.assertEqual(got["Pennsylvania"], (97.1, "2024"))

    def test_fetch_state_rpp_raises_on_api_error(self):
        payload = {"BEAAPI": {"Results": {"Error": {"APIErrorDescription": "This UserId is not active."}}}}
        with self.assertRaises(RuntimeError) as ctx:
            bea.fetch_state_rpp("KEY", http=lambda *a, **k: FakeResponse(payload))
        self.assertIn("not active", str(ctx.exception))
