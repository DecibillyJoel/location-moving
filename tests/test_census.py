import io
import tempfile
import unittest
import zipfile
from pathlib import Path

from tool.sources import census


class FakeResponse:
    def __init__(self, payload=None, content=None):
        self._payload = payload
        self.content = content

    def json(self):
        return self._payload

    def raise_for_status(self):
        return None


class CensusTests(unittest.TestCase):
    def test_fetch_places_parses_rows(self):
        payload = [
            ["NAME", "B01003_001E", "B25064_001E", "B19013_001E", "B01002_001E", "state", "place"],
            ["Pittsburgh city, Pennsylvania", "300000", "1200", "60000", "32.5", "42", "61000"],
        ]
        rows = census.fetch_places("42", "KEY", http=lambda *a, **k: FakeResponse(payload=payload))
        self.assertEqual(
            rows[0],
            {
                "geoid": "4261000",
                "name": "Pittsburgh city, Pennsylvania",
                "population": 300000,
                "median_rent": 1200.0,
                "median_income": 60000.0,
                "median_age": 32.5,
            },
        )

    def test_fetch_places_treats_negative_sentinel_as_none(self):
        payload = [
            ["NAME", "B01003_001E", "B25064_001E", "B19013_001E", "B01002_001E", "state", "place"],
            ["Small town, Georgia", "400", "-666666666", "-666666666", "-666666666", "13", "00080"],
        ]
        rows = census.fetch_places("13", "KEY", http=lambda *a, **k: FakeResponse(payload=payload))
        self.assertIsNone(rows[0]["median_rent"])
        self.assertIsNone(rows[0]["median_income"])
        self.assertIsNone(rows[0]["median_age"])

    def test_fetch_places_reports_invalid_key_on_non_json(self):
        class HtmlResponse(FakeResponse):
            def json(self):
                raise ValueError("not json")

        with self.assertRaises(RuntimeError) as ctx:
            census.fetch_places("42", "BAD", http=lambda *a, **k: HtmlResponse())
        self.assertIn("CENSUS_API_KEY", str(ctx.exception))

    def test_load_gazetteer_parses_zip(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr(
                "2024_Gaz_place_national.txt",
                "USPS\tGEOID\tANSICODE\tNAME\tLSAD\tFUNCSTAT\tALAND\tAWATER\tALAND_SQMI\tAWATER_SQMI\tINTPTLAT\tINTPTLONG\n"
                "PA\t4261000\t02088364\tPittsburgh city\t25\tA\t151107777\t2385280\t58.34\t0.92\t+40.439627\t-079.976260\n",
            )
        with tempfile.TemporaryDirectory() as d:
            cache = Path(d) / "gazetteer.csv"
            got = census.load_gazetteer(
                cache, http=lambda *a, **k: FakeResponse(content=buf.getvalue())
            )
            self.assertAlmostEqual(got["4261000"][0], 40.439627, places=5)
            self.assertAlmostEqual(got["4261000"][1], -79.976260, places=5)
            self.assertAlmostEqual(got["4261000"][2], 58.34, places=2)
            self.assertTrue(cache.exists())

    def test_load_gazetteer_uses_cache(self):
        with tempfile.TemporaryDirectory() as d:
            cache = Path(d) / "gazetteer.csv"
            cache.write_text("geoid,lat,lon,land_sqmi\n4261000,40.44,-80.0,58.34\n", encoding="utf-8")

            def fail(*a, **k):
                raise AssertionError("network must not be called")

            got = census.load_gazetteer(cache, http=fail)
            self.assertEqual(got["4261000"], (40.44, -80.0, 58.34))

    def test_fetch_places_transport_error_hides_key_and_url(self):
        from unittest import mock

        def http(url, **kwargs):
            raise ConnectionError(f"failed {url}?key=SECRETKEY SECRETKEY")

        with mock.patch("tool.net.time.sleep"):
            with self.assertRaises(RuntimeError) as ctx:
                census.fetch_places("42", "SECRETKEY", http=http)
        self.assertNotIn("SECRETKEY", str(ctx.exception))
        self.assertNotIn("https://", str(ctx.exception))

    def test_load_gazetteer_invalid_archive_raises_clean_error(self):
        with tempfile.TemporaryDirectory() as d:
            cache = Path(d) / "gazetteer.csv"
            with self.assertRaises(RuntimeError) as ctx:
                census.load_gazetteer(
                    cache, http=lambda *a, **k: FakeResponse(content=b"not a zip")
                )
            self.assertIn("invalid", str(ctx.exception))
