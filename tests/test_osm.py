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


class RawStream:
    def __init__(self, chunks, error_after=None):
        self.chunks = list(chunks)
        self.error_after = error_after
        self.calls = []

    def read1(self, amt=None, decode_content=None):
        self.calls.append((amt, decode_content))
        if self.error_after is not None and len(self.calls) > self.error_after:
            raise OSError("connection reset")
        if not self.chunks:
            return b""
        return self.chunks.pop(0)


class RawResponse:
    def __init__(self, chunks, status=200, headers=None, error_after=None):
        self.status_code = status
        self.headers = headers or {}
        self.raw = RawStream(chunks, error_after=error_after)
        self.closed = False

    def raise_for_status(self):
        return None

    def close(self):
        self.closed = True


class OsmDownloadTests(unittest.TestCase):
    def test_download_extract_reads_partial_chunks_and_reports_progress(self):
        from unittest import mock

        with tempfile.TemporaryDirectory() as d:
            response = RawResponse(
                [b"abc", b"def"], headers={"Content-Length": "6"}
            )
            calls = []
            reports = []

            def http(url, **kwargs):
                calls.append(kwargs)
                return response

            with mock.patch.object(osm, "PROGRESS_INTERVAL", 0):
                path = osm.download_extract(
                    "DE",
                    Path(d),
                    http=http,
                    progress=lambda done, total, speed: reports.append((done, total)),
                )
            self.assertEqual(path.read_bytes(), b"abcdef")
            self.assertEqual(response.raw.calls[0], (osm.CHUNK_SIZE, True))
            self.assertTrue(response.closed)
            self.assertEqual(calls[0]["timeout"], (osm.CONNECT_TIMEOUT, osm.READ_TIMEOUT))
            self.assertNotIn("headers", calls[0])
            self.assertEqual(reports[0], (0, 6))
            self.assertIn((3, 6), reports)
            self.assertEqual(reports[-1], (6, 6))

    def test_download_extract_resumes_with_range_after_error(self):
        with tempfile.TemporaryDirectory() as d:
            responses = [
                RawResponse(
                    [b"abc"], headers={"Content-Length": "6"}, error_after=1
                ),
                RawResponse(
                    [b"def"],
                    status=206,
                    headers={"Content-Range": "bytes 3-5/6"},
                ),
            ]
            calls = []

            def http(url, **kwargs):
                calls.append(kwargs)
                return responses[len(calls) - 1]

            path = osm.download_extract(
                "DE", Path(d), http=http, sleep=lambda _seconds: None
            )
            self.assertEqual(path.read_bytes(), b"abcdef")
            self.assertEqual(len(calls), 2)
            self.assertNotIn("headers", calls[0])
            self.assertEqual(calls[1]["headers"], {"Range": "bytes=3-"})
            self.assertTrue(all(response.closed for response in responses))

    def test_download_extract_restarts_when_server_ignores_range(self):
        with tempfile.TemporaryDirectory() as d:
            responses = [
                RawResponse(
                    [b"abc"], headers={"Content-Length": "6"}, error_after=1
                ),
                RawResponse([b"abcdef"], headers={"Content-Length": "6"}),
            ]
            calls = []

            def http(url, **kwargs):
                calls.append(kwargs)
                return responses[len(calls) - 1]

            path = osm.download_extract(
                "DE", Path(d), http=http, sleep=lambda _seconds: None
            )
            self.assertEqual(path.read_bytes(), b"abcdef")
            self.assertEqual(calls[1]["headers"], {"Range": "bytes=3-"})

    def test_download_extract_restarts_after_range_not_satisfiable(self):
        with tempfile.TemporaryDirectory() as d:
            responses = [
                RawResponse(
                    [b"abc"], headers={"Content-Length": "6"}, error_after=1
                ),
                RawResponse([], status=416),
                RawResponse([b"abcdef"], headers={"Content-Length": "6"}),
            ]
            calls = []

            def http(url, **kwargs):
                calls.append(kwargs)
                return responses[len(calls) - 1]

            path = osm.download_extract(
                "DE", Path(d), http=http, sleep=lambda _seconds: None
            )
            self.assertEqual(path.read_bytes(), b"abcdef")
            self.assertEqual(len(calls), 3)
            self.assertNotIn("headers", calls[2])

    def test_download_extract_aborts_slow_stall_and_cleans_up(self):
        import time
        from unittest import mock

        class TrickleResponse(RawResponse):
            def __init__(self):
                super().__init__([], headers={"Content-Length": "100000"})

            def read1(self, amt=None, decode_content=None):
                time.sleep(0.01)
                return b"x"

        response = TrickleResponse()
        response.raw = response
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(osm, "DOWNLOAD_ATTEMPTS", 1), mock.patch.object(
                osm, "STALL_WINDOW", 0.03
            ), mock.patch.object(osm, "MIN_PROGRESS_BYTES", 1024):
                with self.assertRaises(RuntimeError) as ctx:
                    osm.download_extract(
                        "DE", Path(d), http=lambda url, **kwargs: response
                    )
            self.assertIn("stalled", str(ctx.exception))
            self.assertTrue(response.closed)
            self.assertEqual(list(Path(d).iterdir()), [])
