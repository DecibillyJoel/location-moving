import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tool import store


class StoreTests(unittest.TestCase):
    def test_places_wraps_read_only_schema_error(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "old.sqlite"
            conn = sqlite3.connect(path)
            conn.execute(
                "CREATE TABLE places (geoid TEXT PRIMARY KEY, name TEXT, state TEXT)"
            )
            conn.commit()
            conn.close()
            with store.open_db(path, read_only=True) as read_only:
                with self.assertRaises(store.DatabaseError):
                    store.places(read_only)

    def test_connect_closes_handle_when_schema_init_fails(self):
        fake = mock.Mock()
        fake.executescript.side_effect = sqlite3.OperationalError("boom")
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(store.sqlite3, "connect", return_value=fake):
                with self.assertRaises(sqlite3.OperationalError):
                    store.connect(Path(d) / "places.sqlite")
        fake.close.assert_called_once()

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
            conn.close()

    def test_log_fetch_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            conn = store.connect(Path(d) / "t.sqlite")
            self.assertIsNone(store.last_fetch(conn, "census", "GA"))
            store.log_fetch(conn, "census", "GA", "2026-12-27")
            self.assertEqual(store.last_fetch(conn, "census", "GA"), "2026-12-27")
            conn.close()

    def test_upsert_rejects_unknown_table(self):
        with tempfile.TemporaryDirectory() as d:
            conn = store.connect(Path(d) / "t.sqlite")
            with self.assertRaises(ValueError):
                store.upsert(conn, "secrets", [{"a": 1}], ("a",))
            conn.close()

    def test_amenities_join_and_data_table(self):
        with tempfile.TemporaryDirectory() as d:
            conn = store.connect(Path(d) / "t.sqlite")
            store.upsert(
                conn,
                "places",
                [
                    {
                        "geoid": "4201000",
                        "state": "PA",
                        "name": "Town",
                        "lat": 40.0,
                        "lon": -75.0,
                        "population": 6000,
                        "median_rent": 900.0,
                        "median_income": 50000.0,
                        "acs_year": "2024",
                    }
                ],
                ("geoid",),
            )
            store.upsert(
                conn,
                "amenities",
                [
                    {
                        "geoid": "4201000",
                        "coffee": 3,
                        "food_drink": 4,
                        "shops": 2,
                        "fitness": 1,
                        "parks": 1,
                        "entertainment": 0,
                        "essentials": 2,
                        "grocery_walk_m": 300.0,
                        "pharmacy_walk_m": None,
                        "transit_walk_m": 250.0,
                    }
                ],
                ("geoid",),
            )
            row = dict(store.places(conn, ["PA"])[0])
            self.assertEqual(row["coffee"], 3)
            self.assertEqual(row["essentials"], 2)
            self.assertAlmostEqual(row["grocery_walk_m"], 300.0)
            self.assertIsNone(row["pharmacy_walk_m"])
            conn.close()

    def test_connect_migrates_old_walkability_table(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "t.sqlite"
            conn = sqlite3.connect(path)
            conn.execute(
                "CREATE TABLE walkability (geoid TEXT PRIMARY KEY, nat_walk_ind REAL, block_group TEXT)"
            )
            conn.execute(
                "INSERT INTO walkability (geoid, nat_walk_ind, block_group) VALUES ('1', 12.0, '420030201005')"
            )
            conn.commit()
            conn.close()
            conn = store.connect(path)
            names = {r["name"] for r in conn.execute("PRAGMA table_info(walkability)")}
            self.assertTrue({"transit_dist_m", "transit_freq"} <= names)
            row = conn.execute("SELECT * FROM walkability WHERE geoid = '1'").fetchone()
            self.assertAlmostEqual(row["nat_walk_ind"], 12.0)
            self.assertIsNone(row["transit_freq"])
            conn.close()

    def test_places_attach_fmr_and_cost_levels(self):
        with tempfile.TemporaryDirectory() as d:
            conn = store.connect(Path(d) / "t.sqlite")
            places = [
                {"geoid": "1", "state": "PA", "name": "Metro town", "lat": 40.0, "lon": -79.0, "population": 8000, "median_rent": 1000.0, "median_income": 60000.0, "acs_year": "2024"},
                {"geoid": "2", "state": "PA", "name": "Micro town", "lat": 40.0, "lon": -79.0, "population": 8000, "median_rent": 1000.0, "median_income": 60000.0, "acs_year": "2024"},
                {"geoid": "3", "state": "PA", "name": "No cbsa town", "lat": 40.0, "lon": -79.0, "population": 8000, "median_rent": 1000.0, "median_income": 60000.0, "acs_year": "2024"},
                {"geoid": "4", "state": "GA", "name": "Empty county town", "lat": 33.0, "lon": -84.0, "population": 8000, "median_rent": 1000.0, "median_income": 60000.0, "acs_year": "2024"},
                {"geoid": "5", "state": "PA", "name": "Broken metro town", "lat": 40.0, "lon": -79.0, "population": 8000, "median_rent": 1000.0, "median_income": 60000.0, "acs_year": "2024"},
            ]
            store.upsert(conn, "places", places, ("geoid",))
            walk = [
                {"geoid": "1", "nat_walk_ind": 10.0, "block_group": "420030201005"},
                {"geoid": "2", "nat_walk_ind": 10.0, "block_group": "420630201005"},
                {"geoid": "3", "nat_walk_ind": 10.0, "block_group": "420010201005"},
                {"geoid": "4", "nat_walk_ind": 10.0, "block_group": "130890201005"},
                {"geoid": "5", "nat_walk_ind": 10.0, "block_group": "420050201005"},
            ]
            store.upsert(conn, "walkability", walk, ("geoid",))
            store.upsert(conn, "fmr", [
                {"county_fips": "42003", "state": "PA", "fmr_1br": 1146.0, "fmr_2br": 1389.0, "year": "2027"},
                {"county_fips": "42063", "state": "PA", "fmr_1br": 900.0, "fmr_2br": 1100.0, "year": "2027"},
                {"county_fips": "42001", "state": "PA", "fmr_1br": 850.0, "fmr_2br": 1050.0, "year": "2027"},
            ], ("county_fips",))
            store.upsert(conn, "county_cbsa", [
                {"county_fips": "42003", "cbsa_code": "38300", "cbsa_title": "Pittsburgh, PA", "cbsa_type": "Metropolitan Statistical Area"},
                {"county_fips": "42063", "cbsa_code": "10500", "cbsa_title": "Micropolis, PA", "cbsa_type": "Micropolitan Statistical Area"},
                {"county_fips": "42005", "cbsa_code": "40000", "cbsa_title": "Broken, PA", "cbsa_type": "Metropolitan Statistical Area"},
            ], ("county_fips",))
            store.upsert(conn, "rpp_parts", [
                {"geo_fips": "38300", "level": "msa", "name": "Pittsburgh, PA", "goods": 95.0, "utilities": 100.0, "services_other": 99.0, "year": "2024"},
                {"geo_fips": "40000", "level": "msa", "name": "Broken, PA", "goods": None, "utilities": 100.0, "services_other": 99.0, "year": "2024"},
                {"geo_fips": "42999", "level": "portion", "name": "Pennsylvania (Nonmetropolitan Portion)", "goods": 100.0, "utilities": 106.0, "services_other": 99.0, "year": "2024"},
                {"geo_fips": "42000", "level": "state", "name": "Pennsylvania", "goods": 97.0, "utilities": 100.0, "services_other": 102.0, "year": "2024"},
            ], ("level", "geo_fips"))
            rows = {r["geoid"]: dict(r) for r in store.places(conn, None)}
            self.assertEqual(rows["1"]["fmr_1br"], 1146.0)
            self.assertEqual(rows["1"]["fmr_year"], "2027")
            self.assertAlmostEqual(rows["1"]["cost_index"], 98.0)
            self.assertEqual(rows["1"]["cost_level"], "msa")
            self.assertEqual(rows["2"]["cost_level"], "portion")
            self.assertAlmostEqual(rows["2"]["cost_index"], 101.6667, places=3)
            self.assertEqual(rows["3"]["cost_level"], "portion")
            self.assertIsNone(rows["4"]["fmr_1br"])
            self.assertIsNone(rows["4"]["cost_index"])
            self.assertEqual(rows["5"]["cost_level"], "portion")
            conn.close()

    def test_places_use_state_row_when_no_portion(self):
        with tempfile.TemporaryDirectory() as d:
            conn = store.connect(Path(d) / "t.sqlite")
            store.upsert(conn, "places", [{"geoid": "1", "state": "GA", "name": "State town", "lat": 33.0, "lon": -84.0, "population": 8000, "median_rent": 1000.0, "median_income": 60000.0, "acs_year": "2024"}], ("geoid",))
            store.upsert(conn, "walkability", [{"geoid": "1", "nat_walk_ind": 10.0, "block_group": "130890201005"}], ("geoid",))
            store.upsert(conn, "rpp_parts", [{"geo_fips": "13000", "level": "state", "name": "Georgia", "goods": 97.0, "utilities": 100.0, "services_other": 102.0, "year": "2024"}], ("level", "geo_fips"))
            row = dict(store.places(conn, ["GA"])[0])
            self.assertEqual(row["cost_level"], "state")
            self.assertAlmostEqual(row["cost_index"], 99.6667, places=3)
            conn.close()

    def test_places_attach_internet_values(self):
        with tempfile.TemporaryDirectory() as d:
            conn = store.connect(Path(d) / "t.sqlite")
            places = [
                {"geoid": "1", "state": "PA", "name": "Wired town", "lat": 40.0, "lon": -79.0, "population": 8000, "median_rent": 1000.0, "median_income": 60000.0, "acs_year": "2024"},
                {"geoid": "2", "state": "PA", "name": "No data town", "lat": 40.0, "lon": -79.0, "population": 8000, "median_rent": 1000.0, "median_income": 60000.0, "acs_year": "2024"},
            ]
            store.upsert(conn, "places", places, ("geoid",))
            store.upsert(
                conn,
                "internet",
                [
                    {
                        "geoid": "1",
                        "wired_share": 0.9,
                        "fast_share": 0.8,
                        "latency_ms": 22.0,
                        "download_kbps": 300000.0,
                        "upload_kbps": 20000.0,
                        "tests": 400,
                        "fcc_as_of": "2026-06-30",
                        "ookla_quarter": "2026-07-01",
                    }
                ],
                ("geoid",),
            )
            rows = {r["geoid"]: dict(r) for r in store.places(conn, None)}
            self.assertEqual(rows["1"]["wired_share"], 0.9)
            self.assertEqual(rows["1"]["fast_share"], 0.8)
            self.assertEqual(rows["1"]["latency_ms"], 22.0)
            self.assertEqual(rows["1"]["download_kbps"], 300000.0)
            self.assertEqual(rows["1"]["upload_kbps"], 20000.0)
            self.assertEqual(rows["1"]["tests"], 400)
            self.assertIsNone(rows["2"]["wired_share"])
            self.assertIsNone(rows["2"]["tests"])
            conn.close()

    def test_places_attach_zillow_rent(self):
        with tempfile.TemporaryDirectory() as d:
            conn = store.connect(Path(d) / "t.sqlite")
            places = [
                {"geoid": "1", "state": "PA", "name": "Dormont borough, Pennsylvania", "lat": 40.0, "lon": -80.0, "population": 8000, "median_rent": 1106.0, "median_income": 60000.0, "acs_year": "2024"},
                {"geoid": "2", "state": "PA", "name": "No rent town", "lat": 40.0, "lon": -80.0, "population": 8000, "median_rent": 1000.0, "median_income": 60000.0, "acs_year": "2024"},
            ]
            store.upsert(conn, "places", places, ("geoid",))
            store.upsert(
                conn,
                "zillow_rent",
                [
                    {
                        "geoid": "1",
                        "rent_1br": 812.5,
                        "low_1br": 750.0,
                        "high_1br": 875.0,
                        "listings_1br": 3,
                        "url": "https://z/750",
                        "fetched_at": "2026-12-28",
                    }
                ],
                ("geoid",),
            )
            rows = {r["geoid"]: dict(r) for r in store.places(conn, None)}
            self.assertEqual(rows["1"]["zillow_rent_1br"], 812.5)
            self.assertEqual(rows["1"]["zillow_low_1br"], 750.0)
            self.assertEqual(rows["1"]["zillow_high_1br"], 875.0)
            self.assertEqual(rows["1"]["zillow_listings_1br"], 3)
            self.assertEqual(rows["1"]["zillow_url"], "https://z/750")
            self.assertEqual(rows["1"]["zillow_fetched_at"], "2026-12-28")
            self.assertIsNone(rows["2"]["zillow_rent_1br"])
            self.assertIsNone(rows["2"]["zillow_fetched_at"])
            conn.close()

    def test_connect_migrates_crime_quality_columns_and_crime_web(self):
        import sqlite3

        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "old.sqlite"
            raw = sqlite3.connect(path)
            raw.executescript(
                "CREATE TABLE crime (geoid TEXT PRIMARY KEY, ori TEXT, agency_name TEXT, "
                "agency_type TEXT, crime_scope TEXT, violent_crimes INTEGER, "
                "agency_population INTEGER, violent_rate REAL, year TEXT);"
                "CREATE TABLE walkability (geoid TEXT PRIMARY KEY, nat_walk_ind REAL, "
                "block_group TEXT);"
            )
            raw.execute(
                "INSERT INTO crime (geoid, ori, agency_name, agency_type, crime_scope, "
                "violent_crimes, agency_population, violent_rate, year) "
                "VALUES ('1', 'PA1', 'Dept', 'City', 'city', 10, 1000, 1000.0, '2024')"
            )
            raw.commit()
            raw.close()
            conn = store.connect(path)
            crime_cols = {row["name"] for row in conn.execute("PRAGMA table_info(crime)")}
            self.assertIn("months_reported", crime_cols)
            self.assertIn("participated_population", crime_cols)
            tables = {
                row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
            }
            self.assertIn("crime_web", tables)
            row = dict(conn.execute("SELECT * FROM crime WHERE geoid = '1'").fetchone())
            self.assertEqual(row["violent_rate"], 1000.0)
            self.assertEqual(row["violent_crimes"], 10)
            self.assertIsNone(row["months_reported"])
            self.assertIsNone(row["participated_population"])
            store.upsert(
                conn,
                "places",
                [
                    {
                        "geoid": "1", "state": "PA", "name": "Old town, Pennsylvania",
                        "lat": 40.0, "lon": -80.0, "population": 1000,
                        "acs_year": "2024",
                    }
                ],
                ("geoid",),
            )
            place = store.places(conn, ["PA"])[0]
            self.assertEqual(place["violent_rate"], 1000.0)
            self.assertEqual(place["ori"], "PA1")
            self.assertEqual(place["crime_year"], "2024")
            for key in (
                "property_rate",
                "property_crimes",
                "property_months_reported",
                "property_participated_population",
                "property_web_rate",
                "property_web_crimes",
                "property_web_population",
                "property_web_scope",
                "property_web_source",
                "property_web_url",
            ):
                self.assertIsNone(place[key])
            conn.close()

    def test_places_attach_crime_quality_and_web_rows(self):
        with tempfile.TemporaryDirectory() as d:
            conn = store.connect(Path(d) / "t.sqlite")
            store.upsert(
                conn,
                "places",
                [
                    {
                        "geoid": "1", "state": "GA", "name": "Savannah city, Georgia",
                        "lat": 32.08, "lon": -81.09, "population": 147000,
                        "median_rent": 1200.0, "median_income": 50000.0, "acs_year": "2024",
                    },
                    {
                        "geoid": "2", "state": "GA", "name": "No crime town, Georgia",
                        "lat": 32.0, "lon": -81.0, "population": 6000,
                        "median_rent": 900.0, "median_income": 50000.0, "acs_year": "2024",
                    },
                ],
                ("geoid",),
            )
            store.upsert(
                conn,
                "crime",
                [
                    {
                        "geoid": "1", "ori": "GA0250100",
                        "agency_name": "Savannah Police Department", "agency_type": "City",
                        "crime_scope": "city", "violent_crimes": 76,
                        "agency_population": 241780, "violent_rate": 31.4, "year": "2024",
                        "months_reported": 12, "participated_population": 241780,
                    }
                ],
                ("geoid",),
            )
            store.upsert(
                conn,
                "crime_web",
                [
                    {
                        "geoid": "1", "year": "2024", "violent_crimes": 984,
                        "population": 241780, "rate_per_100k": 407.0, "scope": "city",
                        "source_name": "SPD 2024", "source_url": "https://savannahpd.org/x.pdf",
                        "notes": "", "status": "ok", "fetched_at": "2026-12-28",
                    }
                ],
                ("geoid",),
            )
            rows = {r["geoid"]: dict(r) for r in store.places(conn, None)}
            row = rows["1"]
            self.assertEqual(row["crime_months_reported"], 12)
            self.assertEqual(row["crime_participated_population"], 241780)
            self.assertEqual(row["crime_agency_population"], 241780)
            self.assertEqual(row["crime_web_rate"], 407.0)
            self.assertEqual(row["crime_web_violent"], 984)
            self.assertEqual(row["crime_web_population"], 241780)
            self.assertEqual(row["crime_web_scope"], "city")
            self.assertEqual(row["crime_web_source"], "SPD 2024")
            self.assertEqual(row["crime_web_url"], "https://savannahpd.org/x.pdf")
            self.assertEqual(row["crime_web_fetched_at"], "2026-12-28")
            other = rows["2"]
            self.assertIsNone(other["crime_months_reported"])
            self.assertIsNone(other["crime_web_rate"])
            self.assertIsNone(other["crime_web_fetched_at"])
            conn.close()

    def test_connect_migrates_property_crime_and_web_columns(self):
        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "old.sqlite"
            conn = sqlite3.connect(db)
            conn.executescript(
                "CREATE TABLE crime (geoid TEXT PRIMARY KEY, ori TEXT, agency_name TEXT, "
                "agency_type TEXT, crime_scope TEXT, violent_crimes INTEGER, "
                "agency_population INTEGER, violent_rate REAL, year TEXT);"
                "CREATE TABLE crime_web (geoid TEXT PRIMARY KEY, year TEXT, "
                "violent_crimes INTEGER, population INTEGER, rate_per_100k REAL, "
                "scope TEXT, source_name TEXT, source_url TEXT, notes TEXT, "
                "status TEXT, fetched_at TEXT);"
            )
            conn.commit()
            conn.close()
            conn = store.connect(db)
            crime_cols = {r["name"] for r in conn.execute("PRAGMA table_info(crime)")}
            web_cols = {r["name"] for r in conn.execute("PRAGMA table_info(crime_web)")}
            conn.close()
        for column in (
            "property_crimes", "property_rate", "property_months_reported",
            "property_participated_population",
        ):
            self.assertIn(column, crime_cols)
        for column in (
            "property_crimes", "property_population", "property_rate_per_100k",
            "property_scope", "property_source_name", "property_source_url",
        ):
            self.assertIn(column, web_cols)

    def test_places_attach_property_crime_and_web_rows(self):
        with tempfile.TemporaryDirectory() as d:
            conn = store.connect(Path(d) / "t.sqlite")
            try:
                store.upsert(
                    conn, "places",
                    [{"geoid": "1", "state": "PA", "name": "Dormont borough, Pennsylvania",
                      "lat": 40.39, "lon": -80.0, "population": 8000, "acs_year": "2024"}],
                    ("geoid",),
                )
                store.upsert(
                    conn, "crime",
                    [{"geoid": "1", "ori": "PA0260100", "agency_name": "Dormont Police",
                      "agency_type": "Borough", "crime_scope": "city", "violent_crimes": 2,
                      "agency_population": 8000, "violent_rate": 25.0, "year": "2024",
                      "months_reported": 12, "participated_population": 8000,
                      "property_crimes": 40, "property_rate": 500.0,
                      "property_months_reported": 12, "property_participated_population": 8000}],
                    ("geoid",),
                )
                store.upsert(
                    conn, "crime_web",
                    [{"geoid": "1", "year": "2024", "violent_crimes": 2, "population": 8000,
                      "rate_per_100k": 25.0, "scope": "city", "source_name": "DPD",
                      "source_url": "https://x", "notes": "", "status": "ok",
                      "fetched_at": "2026-12-28", "property_crimes": 40,
                      "property_population": 8000, "property_rate_per_100k": 500.0,
                      "property_scope": "city", "property_source_name": "DPD",
                      "property_source_url": "https://p"}],
                    ("geoid",),
                )
                row = store.places(conn, ["PA"])[0]
            finally:
                conn.close()
        self.assertEqual(row["property_rate"], 500.0)
        self.assertEqual(row["property_crimes"], 40)
        self.assertEqual(row["property_months_reported"], 12)
        self.assertEqual(row["property_participated_population"], 8000)
        self.assertEqual(row["property_web_rate"], 500.0)
        self.assertEqual(row["property_web_crimes"], 40)
        self.assertEqual(row["property_web_population"], 8000)
        self.assertEqual(row["property_web_scope"], "city")
        self.assertEqual(row["property_web_source"], "DPD")
        self.assertEqual(row["property_web_url"], "https://p")

    def test_read_only_missing_database_raises_clean_error(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(store.DatabaseError):
                store.connect(Path(d) / "missing.sqlite", read_only=True)

    def test_read_only_connect_accepts_spaces_and_hash_in_path(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "place data #1" / "places.sqlite"
            conn = store.connect(path)
            conn.close()
            conn = store.connect(path, read_only=True)
            try:
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM places").fetchone()[0], 0)
            finally:
                conn.close()

    def test_places_empty_state_list_returns_empty(self):
        with tempfile.TemporaryDirectory() as d:
            conn = store.connect(Path(d) / "t.sqlite")
            self.assertEqual(store.places(conn, []), [])
            conn.close()

    def test_upsert_rejects_unknown_column(self):
        with tempfile.TemporaryDirectory() as d:
            conn = store.connect(Path(d) / "t.sqlite")
            with self.assertRaises(ValueError):
                store.upsert(conn, "places", [{"geoid": "1", "bogus": 2}], ("geoid",))
            conn.close()

    def test_key_only_upsert_keeps_existing_row(self):
        with tempfile.TemporaryDirectory() as d:
            conn = store.connect(Path(d) / "t.sqlite")
            store.upsert(conn, "places", [{"geoid": "1", "name": "Old"}], ("geoid",))
            store.upsert(conn, "places", [{"geoid": "1"}], ("geoid",))
            self.assertEqual(conn.execute("SELECT name FROM places").fetchone()[0], "Old")
            conn.close()

    def test_transaction_rolls_back_on_error(self):
        with tempfile.TemporaryDirectory() as d:
            conn = store.connect(Path(d) / "t.sqlite")
            with self.assertRaises(RuntimeError):
                with store.transaction(conn):
                    store.log_fetch(conn, "census", "PA", "2026-12-27", commit=False)
                    raise RuntimeError("boom")
            self.assertIsNone(store.last_fetch(conn, "census", "PA"))
            conn.close()
