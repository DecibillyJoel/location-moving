import unittest

from tool.sources import hud


class FakeResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code} https://example.test?key=SECRET")


PAYLOAD = {
    "data": {
        "year": "2027",
        "counties": [
            {"fips_code": "4200399999", "county_name": "Allegheny County", "One-Bedroom": 1146, "Two-Bedroom": 1389},
            {"fips_code": "4200199999", "county_name": "Adams County", "One-Bedroom": "920", "Two-Bedroom": None},
        ],
    }
}


class HudTests(unittest.TestCase):
    def test_fetch_state_fmr_parses_counties(self):
        seen = {}

        def http(url, headers=None, timeout=None):
            seen["url"] = url
            seen["headers"] = headers
            return FakeResponse(PAYLOAD)

        rows = hud.fetch_state_fmr("PA", "KEY", http=http)
        self.assertEqual(seen["url"], hud.URL.format(state="PA"))
        self.assertEqual(seen["headers"], {"Authorization": "Bearer KEY"})
        self.assertEqual(
            rows,
            [
                {"county_fips": "42003", "state": "PA", "fmr_1br": 1146.0, "fmr_2br": 1389.0, "year": "2027"},
                {"county_fips": "42001", "state": "PA", "fmr_1br": 920.0, "fmr_2br": None, "year": "2027"},
            ],
        )

    def test_fetch_state_fmr_raises_when_no_counties(self):
        def http(url, headers=None, timeout=None):
            return FakeResponse({"data": {"year": "2027", "counties": []}})

        with self.assertRaises(RuntimeError):
            hud.fetch_state_fmr("PA", "KEY", http=http)

    def test_http_error_hides_key(self):
        def http(url, headers=None, timeout=None):
            return FakeResponse({}, status_code=401)

        with self.assertRaises(RuntimeError) as ctx:
            hud.fetch_state_fmr("PA", "SECRET", http=http)
        self.assertNotIn("SECRET", str(ctx.exception))

    def test_fetch_state_fmr_treats_non_numeric_money_as_none(self):
        payload = {
            "data": {
                "year": "2027",
                "counties": [
                    {"fips_code": "4200399999", "One-Bedroom": "N/A", "Two-Bedroom": ""},
                ],
            }
        }
        rows = hud.fetch_state_fmr("PA", "KEY", http=lambda url, headers=None, timeout=None: FakeResponse(payload))
        self.assertIsNone(rows[0]["fmr_1br"])
        self.assertIsNone(rows[0]["fmr_2br"])
