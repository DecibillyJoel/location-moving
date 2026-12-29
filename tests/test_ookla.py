import tempfile
import unittest
from pathlib import Path

from tool.geo import haversine_km
from tool.sources import ookla


class FakeResponse:
    def __init__(self, chunks=(), status_code=200):
        self.chunks = list(chunks)
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def iter_content(self, chunk_size=0):
        return iter(self.chunks)


class OoklaTests(unittest.TestCase):
    def test_quadkey_tile_roundtrip(self):
        self.assertEqual(ookla.quadkey_to_tile("12"), (2, 1))
        self.assertEqual(ookla.tile_to_quadkey(2, 1, 2), "12")
        self.assertEqual(ookla.tile_to_quadkey(0, 0, 16), "0" * 16)
        self.assertEqual(ookla.quadkey_to_tile("0" * 16), (0, 0))

    def test_tile_bounds_and_center(self):
        lat_min, lat_max, lon_min, lon_max = ookla.tile_bounds("0")
        self.assertAlmostEqual(lat_min, 0.0, places=3)
        self.assertAlmostEqual(lat_max, 85.0511, places=3)
        self.assertAlmostEqual(lon_min, -180.0, places=3)
        self.assertAlmostEqual(lon_max, 0.0, places=3)
        lat, lon = ookla.tile_center("0")
        self.assertAlmostEqual(lon, -90.0, places=3)
        self.assertAlmostEqual(lat, 66.5133, places=3)

    def test_tiles_within_radius_returns_centers_inside_radius(self):
        tiles = ookla.tiles_within_radius(40.44, -80.0)
        self.assertGreater(len(tiles), 15)
        self.assertEqual(len(tiles), len(set(tiles)))
        for quadkey in tiles:
            lat, lon = ookla.tile_center(quadkey)
            self.assertLessEqual(haversine_km(40.44, -80.0, lat, lon), ookla.RADIUS_KM + 0.001)

    def test_tiles_within_radius_includes_containing_tile(self):
        quadkey = ookla.latlon_to_quadkey(40.44, -80.0)
        self.assertIn(quadkey, ookla.tiles_within_radius(40.44, -80.0))

    def test_aggregate_place_weights_by_tests(self):
        tiles = [
            {"tests": 100, "lat_ms": 30.0, "d_kbps": 200000.0, "u_kbps": 10000.0},
            {"tests": 300, "lat_ms": 50.0, "d_kbps": 400000.0, "u_kbps": 30000.0},
        ]
        got = ookla.aggregate_place(tiles)
        self.assertEqual(got["tests"], 400)
        self.assertAlmostEqual(got["latency_ms"], 45.0)
        self.assertAlmostEqual(got["download_kbps"], 350000.0)
        self.assertAlmostEqual(got["upload_kbps"], 25000.0)

    def test_aggregate_place_empty_or_zero_tests(self):
        self.assertIsNone(ookla.aggregate_place([]))
        self.assertIsNone(
            ookla.aggregate_place([{"tests": 0, "lat_ms": 30.0, "d_kbps": 100.0, "u_kbps": 10.0}])
        )

    def test_file_url(self):
        self.assertEqual(
            ookla.file_url("2026-07-01"),
            "https://ookla-open-data.s3.amazonaws.com/parquet/performance/type=fixed/year=2026/quarter=3/2026-07-01_performance_fixed_tiles.parquet",
        )

    def test_ensure_tiles_uses_cached_file(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "2026-07-01_performance_fixed_tiles.parquet"
            path.write_bytes(b"PARQUET")

            def http(*args, **kwargs):
                raise AssertionError("must not download")

            got = ookla.ensure_tiles("2026-07-01", Path(d), http=http)
            self.assertEqual(got, path)

    def test_ensure_tiles_downloads_missing_file(self):
        calls = []

        def http(url, **kwargs):
            calls.append(url)
            return FakeResponse(chunks=[b"PAR", b"QUET"])

        with tempfile.TemporaryDirectory() as d:
            got = ookla.ensure_tiles("2026-07-01", Path(d), http=http)
            self.assertEqual(got.read_bytes(), b"PARQUET")
            self.assertEqual(calls, [ookla.file_url("2026-07-01")])

    def test_compute_state_rows_matches_near_tiles_only(self):
        import pyarrow as pa
        import pyarrow.parquet as pq

        near = ookla.latlon_to_quadkey(40.44, -80.0)
        far = ookla.latlon_to_quadkey(34.05, -118.24)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "tiles.parquet"
            table = pa.table(
                {
                    "quadkey": [near, far],
                    "avg_d_kbps": [200000.0, 90000.0],
                    "avg_u_kbps": [10000.0, 5000.0],
                    "avg_lat_ms": [25.0, 70.0],
                    "tests": [120, 50],
                }
            )
            pq.write_table(table, path)
            places = [
                {"geoid": "4261000", "lat": 40.44, "lon": -80.0},
                {"geoid": "0644000", "lat": 34.05, "lon": -118.24},
                {"geoid": "9999999", "lat": 41.0, "lon": -79.0},
                {"geoid": "8888888", "lat": None, "lon": None},
            ]
            rows = {row["geoid"]: row for row in ookla.compute_state_rows(path, places)}
            self.assertEqual(set(rows), {"4261000", "0644000"})
            self.assertEqual(rows["4261000"]["tests"], 120)
            self.assertAlmostEqual(rows["4261000"]["latency_ms"], 25.0)
            self.assertEqual(rows["0644000"]["tests"], 50)

    def test_ensure_tiles_wraps_connection_error(self):
        def http(url, **kwargs):
            raise ConnectionError("down")

        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(RuntimeError):
                ookla.ensure_tiles("2026-07-01", Path(d), http=http)

    def test_invalid_dates_raise(self):
        for value in ("2026-7-1", "2026-13-01", "2026-02-30", "../x"):
            with self.assertRaises(ValueError):
                ookla.validate_date(value)
            with self.assertRaises(ValueError):
                ookla.ensure_tiles(value, Path("/tmp"))

    def test_ensure_tiles_cleans_part_file_and_closes_response(self):
        class BrokenResponse:
            status_code = 200

            def __init__(self):
                self.closed = False

            def iter_content(self, chunk_size=0):
                yield b"partial"
                raise RuntimeError("stream failed")

            def raise_for_status(self):
                return None

            def close(self):
                self.closed = True

        response = BrokenResponse()

        def http(url, **kwargs):
            return response

        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(RuntimeError):
                ookla.ensure_tiles("2026-07-01", Path(d), http=http)
            self.assertTrue(response.closed)
            self.assertEqual(list(Path(d).iterdir()), [])

    def test_read_tiles_batches_and_filters_non_finite(self):
        import pyarrow as pa
        import pyarrow.parquet as pq

        quad = ookla.latlon_to_quadkey(40.44, -80.0)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "tiles.parquet"
            table = pa.table(
                {
                    "quadkey": [quad, quad, quad],
                    "avg_d_kbps": [100000.0, None, -5.0],
                    "avg_u_kbps": [10000.0, 5.0, 5.0],
                    "avg_lat_ms": [20.0, 30.0, 30.0],
                    "tests": [10, 0, 5],
                }
            )
            pq.write_table(table, path)
            got = ookla.read_tiles(path, {quad})
            # Rows aggregate per quadkey with tests > 0 and finite values.
            self.assertIn(quad, got)
            self.assertEqual(got[quad]["tests"], 10)
