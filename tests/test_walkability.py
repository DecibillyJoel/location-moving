import unittest

from tool.sources import walkability


class FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return self._payload

    def raise_for_status(self):
        return None


def feature(geoid, score, dist=None, freq=None):
    return {"attributes": {"GEOID20": geoid, "NatWalkInd": score, "D4A": dist, "D4C": freq}}


def params_state(http, state_fips):
    seen = {}

    def capture(url, params=None, timeout=None):
        seen.update(params)
        return FakeResponse({"features": [feature("420030201005", 10.0)]})

    walkability.fetch_state_block_groups(state_fips, http=capture, workers=1)
    return seen.get("where")


class WalkabilityTests(unittest.TestCase):
    def test_fetch_state_block_groups_returns_scores(self):
        payload = {"features": [feature("420030201005", 16.33), feature("420030201006", 8.0)]}

        def http(url, params=None, timeout=None):
            return FakeResponse(payload if params["resultOffset"] == 0 else {"features": []})

        got = walkability.fetch_state_block_groups("42", http=http, workers=2)
        self.assertEqual(
            got,
            [
                {"geoid": "420030201005", "nat_walk_ind": 16.33, "transit_dist_m": None, "transit_freq": None},
                {"geoid": "420030201006", "nat_walk_ind": 8.0, "transit_dist_m": None, "transit_freq": None},
            ],
        )

    def test_fetch_state_block_groups_reads_transit_fields(self):
        payload = {"features": [feature("420030201005", 16.33, 120.5, 14.0)]}

        def http(url, params=None, timeout=None):
            return FakeResponse(payload if params["resultOffset"] == 0 else {"features": []})

        got = walkability.fetch_state_block_groups("42", http=http, workers=1)
        self.assertEqual(got[0]["transit_dist_m"], 120.5)
        self.assertEqual(got[0]["transit_freq"], 14.0)

    def test_fetch_state_block_groups_treats_negative_sentinel_as_missing(self):
        payload = {"features": [feature("420030201005", 10.0, -99999.0, -99999.0)]}

        def http(url, params=None, timeout=None):
            return FakeResponse(payload if params["resultOffset"] == 0 else {"features": []})

        got = walkability.fetch_state_block_groups("42", http=http, workers=1)
        self.assertIsNone(got[0]["transit_dist_m"])
        self.assertIsNone(got[0]["transit_freq"])

    def test_out_fields_include_transit(self):
        seen = {}

        def http(url, params=None, timeout=None):
            seen.update(params)
            return FakeResponse({"features": [feature("420030201005", 10.0)]})

        walkability.fetch_state_block_groups("42", http=http, workers=1)
        self.assertEqual(seen["outFields"], "GEOID20,NatWalkInd,D4A,D4C")

    def test_fetch_state_block_groups_pages_until_short_page(self):
        page_one = [feature(f"4200302{i:05d}", 10.0) for i in range(walkability.PAGE_SIZE)]
        page_two = [feature("420030999999", 12.0)]
        pages = {0: page_one, walkability.PAGE_SIZE: page_two}
        calls = []

        def http(url, params=None, timeout=None):
            offset = params["resultOffset"]
            calls.append(offset)
            return FakeResponse({"features": pages.get(offset, [])})

        got = walkability.fetch_state_block_groups("42", http=http, workers=2)
        self.assertEqual(len(got), walkability.PAGE_SIZE + 1)
        self.assertIn(0, calls)
        self.assertIn(walkability.PAGE_SIZE, calls)
        self.assertEqual(params_state(http, "42"), "STATEFP='42'")

    def test_fetch_state_block_groups_skips_missing_score(self):
        payload = {"features": [feature("420030201005", None)]}

        def http(url, params=None, timeout=None):
            return FakeResponse(payload if params["resultOffset"] == 0 else {"features": []})

        got = walkability.fetch_state_block_groups("42", http=http, workers=2)
        self.assertEqual(got, [])

    def test_fetch_state_block_groups_raises_on_api_error(self):
        payload = {"error": {"message": "Invalid query"}}
        with self.assertRaises(RuntimeError):
            walkability.fetch_state_block_groups("42", http=lambda *a, **k: FakeResponse(payload))

    def test_query_orders_by_geoid_and_short_state_uses_one_call(self):
        calls = []

        def http(url, params=None, timeout=None):
            calls.append(dict(params))
            return FakeResponse({"features": [feature("420030201005", 10.0)]})

        walkability.fetch_state_block_groups("42", http=http, workers=4)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["orderByFields"], "GEOID20 ASC")

    def test_exceeded_transfer_limit_fetches_next_offset(self):
        calls = []

        def http(url, params=None, timeout=None):
            offset = params["resultOffset"]
            calls.append(offset)
            if offset == 0:
                return FakeResponse(
                    {"features": [feature("420030201005", 10.0)], "exceededTransferLimit": True}
                )
            return FakeResponse({"features": [feature("420030201006", 11.0)]})

        got = walkability.fetch_state_block_groups("42", http=http, workers=1)
        self.assertEqual(calls, [0, walkability.PAGE_SIZE])
        self.assertEqual(len(got), 2)

    def test_api_error_message_is_clean(self):
        payload = {"error": {"message": "\x1b[31mInvalid query\x00"}}
        with self.assertRaises(RuntimeError) as ctx:
            walkability.fetch_state_block_groups("42", http=lambda *a, **k: FakeResponse(payload))
        self.assertIn("Invalid query", str(ctx.exception))
        self.assertNotIn("\x1b", str(ctx.exception))
