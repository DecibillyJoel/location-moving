import unittest

from tool.sources import walkability


class FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return self._payload

    def raise_for_status(self):
        return None


def feature(geoid, score):
    return {"attributes": {"GEOID20": geoid, "NatWalkInd": score}}


class WalkabilityTests(unittest.TestCase):
    def test_fetch_state_block_groups_returns_scores(self):
        payload = {"features": [feature("420030201005", 16.33), feature("420030201006", 8.0)]}
        got = walkability.fetch_state_block_groups("42", http=lambda *a, **k: FakeResponse(payload))
        self.assertEqual(
            got,
            [
                {"geoid": "420030201005", "nat_walk_ind": 16.33},
                {"geoid": "420030201006", "nat_walk_ind": 8.0},
            ],
        )

    def test_fetch_state_block_groups_pages_until_short_page(self):
        pages = [
            [feature(f"4200302{i:05d}", 10.0) for i in range(walkability.PAGE_SIZE)],
            [feature("420030999999", 12.0)],
        ]
        calls = []

        def http(url, params=None, timeout=None):
            calls.append(dict(params))
            return FakeResponse({"features": pages[len(calls) - 1]})

        got = walkability.fetch_state_block_groups("42", http=http)
        self.assertEqual(len(got), walkability.PAGE_SIZE + 1)
        self.assertEqual(calls[0]["resultOffset"], 0)
        self.assertEqual(calls[1]["resultOffset"], walkability.PAGE_SIZE)
        self.assertEqual(calls[0]["where"], "STATEFP='42'")

    def test_fetch_state_block_groups_skips_missing_score(self):
        payload = {"features": [feature("420030201005", None)]}
        got = walkability.fetch_state_block_groups("42", http=lambda *a, **k: FakeResponse(payload))
        self.assertEqual(got, [])

    def test_fetch_state_block_groups_raises_on_api_error(self):
        payload = {"error": {"message": "Invalid query"}}
        with self.assertRaises(RuntimeError):
            walkability.fetch_state_block_groups("42", http=lambda *a, **k: FakeResponse(payload))
