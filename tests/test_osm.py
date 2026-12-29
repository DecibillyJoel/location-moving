import tempfile
import unittest
from pathlib import Path

from tool.sources import osm

FIXTURE = Path(__file__).parent / "fixtures" / "tiny.osm"
PLACES = [
    {"geoid": "1000100", "lat": 0.00005, "lon": 0.00005},
    {"geoid": "1000200", "lat": 1.0, "lon": 1.0},
    {"geoid": "1000300", "lat": None, "lon": None},
]


class FakeResponse:
    def __init__(self, chunks):
        self._chunks = chunks

    def raise_for_status(self):
        return None

    def iter_content(self, chunk_size=1):
        return iter(self._chunks)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class OsmTests(unittest.TestCase):
    def test_slugs_cover_supported_states(self):
        expected = {
            "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "DC", "FL",
            "GA", "HI", "ID", "IL", "IN", "IA", "KS", "KY", "LA", "ME",
            "MD", "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH",
            "NJ", "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA", "RI",
            "SC", "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI",
            "WY",
        }
        self.assertEqual(set(osm.SLUGS), expected)
        self.assertEqual(osm.SLUGS["PA"], "pennsylvania")
        self.assertEqual(osm.SLUGS["NJ"], "new-jersey")
        self.assertEqual(osm.SLUGS["DC"], "district-of-columbia")

    def test_download_extract_writes_file_and_uses_state_url(self):
        with tempfile.TemporaryDirectory() as d:
            seen = {}

            def http(url, stream=True, timeout=None):
                seen["url"] = url
                seen["stream"] = stream
                return FakeResponse([b"abc", b"def"])

            path = osm.download_extract("DE", Path(d), http=http)
            self.assertEqual(path.name, "delaware-latest.osm.pbf")
            self.assertEqual(path.read_bytes(), b"abcdef")
            self.assertEqual(seen["url"], osm.BASE_URL + "/delaware-latest.osm.pbf")
            self.assertEqual(list(Path(d).iterdir()), [path])

    def test_ensure_extract_downloads_missing_or_empty_file(self):
        with tempfile.TemporaryDirectory() as d:
            calls = []

            def http(url, stream=True, timeout=None):
                calls.append(url)
                return FakeResponse([b"data"])

            path = osm.ensure_extract("DE", Path(d), http=http)
            self.assertEqual(len(calls), 1)
            self.assertEqual(path.read_bytes(), b"data")
            osm.ensure_extract("DE", Path(d), http=http)
            self.assertEqual(len(calls), 1)
            path.write_bytes(b"")
            osm.ensure_extract("DE", Path(d), http=http)
            self.assertEqual(len(calls), 2)

    def test_load_extract_raises_clear_error_on_bad_file(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "bad.osm.pbf"
            path.write_bytes(b"not an osm file")
            with self.assertRaises(RuntimeError) as ctx:
                osm.load_extract(path)
            self.assertIn("Delete the file", str(ctx.exception))

    def test_load_extract_parses_ways_and_pois(self):
        ways, pois = osm.load_extract(FIXTURE)
        self.assertEqual(len(ways), 2)
        self.assertEqual(ways[0]["nodes"], [1, 2, 3])
        self.assertEqual(len(ways[0]["coords"]), 3)
        tokens = {token for poi in pois for token in poi["tokens"]}
        self.assertEqual(
            tokens, {"coffee", "grocery", "essential:bank", "essential:post_office", "parks"}
        )
        park = [poi for poi in pois if "parks" in poi["tokens"]][0]
        self.assertEqual(park["way_nodes"], [1, 2, 4, 1])

    def test_compute_state_rows_matches_and_skips_unmatched(self):
        rows = osm.compute_state_rows(FIXTURE, PLACES)
        self.assertEqual([row["geoid"] for row in rows], ["1000100"])
        row = rows[0]
        self.assertEqual(row["coffee"], 1)
        self.assertEqual(row["parks"], 1)
        self.assertEqual(row["essentials"], 2)
        self.assertAlmostEqual(row["grocery_walk_m"], 222.39, places=1)
        self.assertIsNone(row["pharmacy_walk_m"])
        self.assertIsNone(row["transit_walk_m"])

    def test_download_extract_error_is_clean_and_removes_part(self):
        class FailResponse:
            def __init__(self):
                self.closed = False
                self.status_code = 200

            def raise_for_status(self):
                raise RuntimeError("500 for https://download.geofabrik.de/secret")

            def close(self):
                self.closed = True

        response = FailResponse()

        def http(url, stream=True, timeout=None):
            return response

        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(RuntimeError) as ctx:
                osm.download_extract("DE", Path(d), http=http)
            self.assertNotIn("https://", str(ctx.exception))
            self.assertTrue(response.closed)
            self.assertEqual(list(Path(d).iterdir()), [])
