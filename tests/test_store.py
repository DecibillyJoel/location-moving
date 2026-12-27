import tempfile
import unittest
from pathlib import Path

from tool import store


class StoreTests(unittest.TestCase):
    def test_upsert_and_read_places(self):
        with tempfile.TemporaryDirectory() as d:
            conn = store.connect(Path(d) / "t.sqlite")
            store.upsert(
                conn,
                "places",
                [
                    {
                        "geoid": "4261000",
                        "state": "PA",
                        "name": "Pittsburgh city, Pennsylvania",
                        "lat": 40.44,
                        "lon": -80.0,
                        "population": 300000,
                        "median_rent": 1200.0,
                        "median_income": 60000.0,
                        "acs_year": "2024",
                    }
                ],
                ("geoid",),
            )
            store.upsert(
                conn,
                "walkability",
                [{"geoid": "4261000", "nat_walk_ind": 16.3, "block_group": "420030201005"}],
                ("geoid",),
            )
            store.upsert(
                conn,
                "crime",
                [
                    {
                        "geoid": "4261000",
                        "ori": "PA0260100",
                        "agency_name": "Pittsburgh Bureau of Police",
                        "agency_type": "City",
                        "crime_scope": "city",
                        "violent_crimes": 300,
                        "agency_population": 300000,
                        "violent_rate": 100.0,
                        "year": "2024",
                    }
                ],
                ("geoid",),
            )
            rows = store.places(conn, ["PA"])
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["nat_walk_ind"], 16.3)
            self.assertEqual(rows[0]["violent_rate"], 100.0)
            self.assertEqual(rows[0]["crime_scope"], "city")

    def test_log_fetch_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            conn = store.connect(Path(d) / "t.sqlite")
            self.assertIsNone(store.last_fetch(conn, "census", "GA"))
            store.log_fetch(conn, "census", "GA", "2026-12-27")
            self.assertEqual(store.last_fetch(conn, "census", "GA"), "2026-12-27")

    def test_upsert_rejects_unknown_table(self):
        with tempfile.TemporaryDirectory() as d:
            conn = store.connect(Path(d) / "t.sqlite")
            with self.assertRaises(ValueError):
                store.upsert(conn, "secrets", [{"a": 1}], ("a",))
