import math
import unittest

from tool.report import COLUMNS, format_table

PITTSBURGH = {
    "geoid": "4261000",
    "name": "Pittsburgh city, Pennsylvania",
    "state": "PA",
    "population": 300000,
    "land_area_sqmi": 25.0,
    "median_rent": 1200.0,
    "median_income": 60000.0,
    "median_age": 32.5,
    "lat": 40.44,
    "lon": -80.0,
    "nat_walk_ind": 16.3,
    "violent_rate": 100.0,
    "property_rate": 400.0,
    "crime_scope": "city",
    "acs_year": "2024",
    "crime_year": "2024",
    "coffee": 5,
    "food_drink": 10,
    "shops": 8,
    "fitness": 2,
    "parks": 2,
    "entertainment": 2,
    "nightlife": 3,
    "social": 2,
    "music": 1,
    "gaming": 1,
    "tech": 1,
    "nerd": 1,
    "essentials": 5,
    "grocery_walk_m": 400.0,
    "pharmacy_walk_m": 400.0,
    "transit_walk_m": 240.0,
    "transit_freq": 20.0,
    "fmr_1br": 1146.0,
    "fmr_2br": 1389.0,
    "fmr_year": "2027",
    "cost_index": 98.0,
    "cost_level": "msa",
    "wired_share": 0.95,
    "fast_share": 0.90,
    "latency_ms": 25.0,
    "tests": 500,
}


class CliTests(unittest.TestCase):
    def test_rank_rows_have_all_report_columns(self):
        from tool.cli import build_rank_rows

        rows = build_rank_rows([PITTSBURGH], wage=18, hours=40, rent_share=0.30)
        self.assertEqual(set(rows[0].keys()), set(COLUMNS))
        r = rows[0]
        self.assertAlmostEqual(r["walkability_score"], (16.3 - 1) / 19 * 100, places=1)
        self.assertAlmostEqual(r["crime_score"], 100.0, places=1)
        self.assertAlmostEqual(r["property_crime_score"], 100.0, places=1)
        self.assertAlmostEqual(r["rent_score"], 66.3, places=1)
        self.assertAlmostEqual(r["cost_of_living_score"], 85.0, places=1)
        self.assertAlmostEqual(r["amenities_score"], 100.0, places=1)
        self.assertAlmostEqual(r["commutability_score"], 100.0, places=1)
        expected_internet = (
            0.30 * 95.0
            + 0.30 * 90.0
            + 0.25 * (100 * (80 - 25) / 60)
            + 0.15 * (100 * math.log10(501) / math.log10(1001))
        )
        self.assertAlmostEqual(r["internet_score"], expected_internet, places=1)
        self.assertAlmostEqual(r["well_roundedness_score"], 66.3, places=1)
        expected = (
            0.20 * r["well_roundedness_score"]
            + 0.0125 * r["walkability_score"]
            + 0.0125 * r["amenities_score"]
            + 0.05 * r["commutability_score"]
            + 0.20 * r["cost_of_living_score"]
            + 0.0125 * r["internet_score"]
            + 0.0125 * r["demographics_score"]
            + 0.20 * r["crime_score"]
            + 0.10 * r["property_crime_score"]
            + 0.20 * r["rent_score"]
        )
        self.assertAlmostEqual(r["total_score"], round(expected, 2), places=1)
        self.assertFalse(r["partial"])

    def test_rank_adds_well_roundedness_as_lowest_score(self):
        from tool.cli import build_rank_rows

        rows = build_rank_rows([dict(PITTSBURGH, fmr_1br=600.0)], wage=20, hours=40, rent_share=0.30)
        r = rows[0]
        self.assertAlmostEqual(r["well_roundedness_score"], r["walkability_score"], places=1)
        self.assertAlmostEqual(r["cost_of_living_score"], 85.0, places=1)
        self.assertAlmostEqual(r["well_roundedness_score"], 80.5, places=1)

    def test_rank_default_wage_is_twenty(self):
        import contextlib
        import io
        import tempfile
        from pathlib import Path

        from tool import cli, store

        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "t.sqlite"
            conn = store.connect(db)
            self._seed_place(conn, store)
            conn.close()
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = cli.main(["rank", "--states", "PA", "--db", str(db), "--min-pop", "0"])
            self.assertEqual(code, 0)
            self.assertIn("rent cap: $1,040/mo", out.getvalue())

    def test_rank_marks_missing_internet_as_partial(self):
        from tool.cli import build_rank_rows

        place = dict(PITTSBURGH, wired_share=None, fast_share=None, latency_ms=None, tests=None)
        rows = build_rank_rows([place], wage=18, hours=40, rent_share=0.30)
        self.assertTrue(rows[0]["partial"])
        self.assertIsNone(rows[0]["internet_score"])

    def test_internet_command_merges_fcc_and_ookla_rows(self):
        import tempfile
        from pathlib import Path
        from unittest import mock

        from tool import cli, store

        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "t.sqlite"
            conn = store.connect(db)
            store.upsert(
                conn,
                "places",
                [
                    {
                        "geoid": "1000100", "state": "DE", "name": "Test town", "lat": 39.0, "lon": -75.5,
                        "population": 6000, "median_rent": 900.0, "median_income": 50000.0, "acs_year": "2024",
                    }
                ],
                ("geoid",),
            )
            conn.close()
            with mock.patch.object(cli.keys, "require_key", return_value="KEY"), mock.patch.object(
                cli.fcc, "latest_as_of_date", return_value="2026-06-30"
            ), mock.patch.object(
                cli.fcc, "list_state_files", return_value={"10": 55}
            ), mock.patch.object(
                cli.fcc,
                "fetch_state_places",
                return_value=[{"geoid": "1000100", "wired_share": 0.9, "fast_share": 0.8}],
            ), mock.patch.object(
                cli.ookla, "ensure_tiles", return_value=Path(d) / "x.parquet"
            ), mock.patch.object(
                cli.ookla,
                "compute_state_rows",
                return_value=[
                    {"geoid": "1000100", "latency_ms": 20.0, "download_kbps": 300000.0, "upload_kbps": 20000.0, "tests": 50}
                ],
            ):
                code = cli.main(["internet", "--states", "DE", "--db", str(db), "--ookla-dir", d])
            self.assertEqual(code, 0)
            conn = store.connect(db)
            row = dict(conn.execute("SELECT * FROM internet WHERE geoid = '1000100'").fetchone())
            self.assertEqual(row["wired_share"], 0.9)
            self.assertEqual(row["fast_share"], 0.8)
            self.assertEqual(row["latency_ms"], 20.0)
            self.assertEqual(row["tests"], 50)
            self.assertEqual(row["fcc_as_of"], "2026-06-30")
            self.assertEqual(row["ookla_quarter"], "2026-07-01")
            self.assertIsNotNone(store.last_fetch(conn, "fcc", "DE"))
            self.assertIsNotNone(store.last_fetch(conn, "ookla", "DE"))
            conn.close()

    def test_internet_command_missing_fcc_key_still_runs_ookla(self):
        import tempfile
        from pathlib import Path
        from unittest import mock

        from tool import cli, keys, store

        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "t.sqlite"
            conn = store.connect(db)
            store.upsert(
                conn,
                "places",
                [
                    {
                        "geoid": "1000100", "state": "DE", "name": "Test town", "lat": 39.0, "lon": -75.5,
                        "population": 6000, "median_rent": 900.0, "median_income": 50000.0, "acs_year": "2024",
                    }
                ],
                ("geoid",),
            )
            conn.close()
            with mock.patch.object(
                cli.keys, "require_key", side_effect=keys.MissingKeyError("no FCC token")
            ), mock.patch.object(
                cli.ookla, "ensure_tiles", return_value=Path(d) / "x.parquet"
            ), mock.patch.object(
                cli.ookla,
                "compute_state_rows",
                return_value=[
                    {"geoid": "1000100", "latency_ms": 20.0, "download_kbps": 300000.0, "upload_kbps": 20000.0, "tests": 50}
                ],
            ):
                code = cli.main(["internet", "--states", "DE", "--db", str(db), "--ookla-dir", d])
            self.assertEqual(code, 0)
            conn = store.connect(db)
            row = dict(conn.execute("SELECT * FROM internet WHERE geoid = '1000100'").fetchone())
            self.assertIsNone(row["wired_share"])
            self.assertEqual(row["tests"], 50)
            self.assertIsNone(store.last_fetch(conn, "fcc", "DE"))
            conn.close()

    def _internet_db(self, d):
        from pathlib import Path

        from tool import store

        db = Path(d) / "t.sqlite"
        conn = store.connect(db)
        store.upsert(
            conn,
            "places",
            [
                {
                    "geoid": "1000100", "state": "DE", "name": "Test town", "lat": 39.0, "lon": -75.5,
                    "population": 6000, "median_rent": 900.0, "median_income": 50000.0, "acs_year": "2024",
                }
            ],
            ("geoid",),
        )
        return db, conn

    def test_internet_command_continues_when_fcc_connection_error(self):
        import tempfile
        from pathlib import Path
        from unittest import mock

        from tool import cli, store

        with tempfile.TemporaryDirectory() as d:
            db, conn = self._internet_db(d)
            conn.close()
            with mock.patch.object(cli.keys, "require_key", return_value="KEY"), mock.patch.object(
                cli.fcc, "latest_as_of_date", side_effect=ConnectionError("down")
            ), mock.patch.object(
                cli.ookla, "ensure_tiles", return_value=Path(d) / "x.parquet"
            ), mock.patch.object(
                cli.ookla,
                "compute_state_rows",
                return_value=[
                    {"geoid": "1000100", "latency_ms": 20.0, "download_kbps": 300000.0, "upload_kbps": 20000.0, "tests": 50}
                ],
            ):
                code = cli.main(["internet", "--states", "DE", "--db", str(db), "--ookla-dir", d])
            self.assertEqual(code, 0)
            conn = store.connect(db)
            row = dict(conn.execute("SELECT * FROM internet WHERE geoid = '1000100'").fetchone())
            self.assertIsNone(row["wired_share"])
            self.assertEqual(row["tests"], 50)
            conn.close()

    def test_internet_command_continues_when_ookla_connection_error(self):
        import tempfile
        from unittest import mock

        from tool import cli, store

        with tempfile.TemporaryDirectory() as d:
            db, conn = self._internet_db(d)
            conn.close()
            with mock.patch.object(cli.keys, "require_key", return_value="KEY"), mock.patch.object(
                cli.fcc, "latest_as_of_date", return_value="2026-06-30"
            ), mock.patch.object(
                cli.fcc, "list_state_files", return_value={"10": 55}
            ), mock.patch.object(
                cli.fcc,
                "fetch_state_places",
                return_value=[{"geoid": "1000100", "wired_share": 0.9, "fast_share": 0.8}],
            ), mock.patch.object(
                cli.ookla, "ensure_tiles", side_effect=ConnectionError("down")
            ):
                code = cli.main(["internet", "--states", "DE", "--db", str(db), "--ookla-dir", d])
            self.assertEqual(code, 0)
            conn = store.connect(db)
            row = dict(conn.execute("SELECT * FROM internet WHERE geoid = '1000100'").fetchone())
            self.assertEqual(row["wired_share"], 0.9)
            self.assertIsNone(row["latency_ms"])
            conn.close()

    def test_internet_command_continues_when_ookla_state_raises(self):
        import tempfile
        from pathlib import Path
        from unittest import mock

        from tool import cli, store

        with tempfile.TemporaryDirectory() as d:
            db, conn = self._internet_db(d)
            conn.close()
            with mock.patch.object(cli.keys, "require_key", return_value="KEY"), mock.patch.object(
                cli.fcc, "latest_as_of_date", return_value="2026-06-30"
            ), mock.patch.object(
                cli.fcc, "list_state_files", return_value={"10": 55}
            ), mock.patch.object(
                cli.fcc,
                "fetch_state_places",
                return_value=[{"geoid": "1000100", "wired_share": 0.9, "fast_share": 0.8}],
            ), mock.patch.object(
                cli.ookla, "ensure_tiles", return_value=Path(d) / "x.parquet"
            ), mock.patch.object(
                cli.ookla, "compute_state_rows", side_effect=ValueError("bad parquet")
            ):
                code = cli.main(["internet", "--states", "DE", "--db", str(db), "--ookla-dir", d])
            self.assertEqual(code, 0)
            conn = store.connect(db)
            row = dict(conn.execute("SELECT * FROM internet WHERE geoid = '1000100'").fetchone())
            self.assertEqual(row["wired_share"], 0.9)
            conn.close()

    def test_internet_command_clears_stale_fcc_columns(self):
        import tempfile
        from pathlib import Path
        from unittest import mock

        from tool import cli, store

        with tempfile.TemporaryDirectory() as d:
            db, conn = self._internet_db(d)
            store.upsert(
                conn,
                "internet",
                [{"geoid": "1000100", "wired_share": 0.5, "fast_share": 0.4, "fcc_as_of": "2025-12-31"}],
                ("geoid",),
            )
            conn.close()
            with mock.patch.object(cli.keys, "require_key", return_value="KEY"), mock.patch.object(
                cli.fcc, "latest_as_of_date", return_value="2026-06-30"
            ), mock.patch.object(
                cli.fcc, "list_state_files", return_value={"10": 55}
            ), mock.patch.object(
                cli.fcc, "fetch_state_places", return_value=[]
            ), mock.patch.object(
                cli.ookla, "ensure_tiles", return_value=Path(d) / "x.parquet"
            ), mock.patch.object(
                cli.ookla,
                "compute_state_rows",
                return_value=[
                    {"geoid": "1000100", "latency_ms": 20.0, "download_kbps": 300000.0, "upload_kbps": 20000.0, "tests": 50}
                ],
            ):
                code = cli.main(["internet", "--states", "DE", "--db", str(db), "--ookla-dir", d])
            self.assertEqual(code, 0)
            conn = store.connect(db)
            row = dict(conn.execute("SELECT * FROM internet WHERE geoid = '1000100'").fetchone())
            self.assertIsNone(row["wired_share"])
            self.assertIsNone(row["fast_share"])
            self.assertIsNone(row["fcc_as_of"])
            self.assertEqual(row["tests"], 50)
            conn.close()

    def test_internet_command_continues_when_ookla_fails(self):
        import tempfile
        from pathlib import Path
        from unittest import mock

        from tool import cli, store

        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "t.sqlite"
            conn = store.connect(db)
            conn.close()
            with mock.patch.object(cli.keys, "require_key", return_value="KEY"), mock.patch.object(
                cli.fcc, "latest_as_of_date", return_value="2026-06-30"
            ), mock.patch.object(
                cli.fcc, "list_state_files", return_value={"10": 55}
            ), mock.patch.object(
                cli.fcc,
                "fetch_state_places",
                return_value=[{"geoid": "1000100", "wired_share": 0.9, "fast_share": 0.8}],
            ), mock.patch.object(
                cli.ookla, "ensure_tiles", side_effect=RuntimeError("503")
            ):
                code = cli.main(["internet", "--states", "DE", "--db", str(db), "--ookla-dir", d])
            self.assertEqual(code, 0)
            conn = store.connect(db)
            row = dict(conn.execute("SELECT * FROM internet WHERE geoid = '1000100'").fetchone())
            self.assertEqual(row["wired_share"], 0.9)
            self.assertIsNone(row["latency_ms"])
            conn.close()

    def test_rank_keeps_row_with_missing_crime_and_scores_zero(self):
        from tool.cli import build_rank_rows

        place = dict(
            PITTSBURGH,
            geoid="1",
            name="Nowhere town, Georgia",
            state="GA",
            violent_rate=None,
            crime_scope=None,
            crime_year=None,
        )
        rows = build_rank_rows([place], wage=18, hours=40, rent_share=0.30)
        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0]["partial"])
        self.assertIsNone(rows[0]["crime_score"])

    def test_rank_columns_match_report_columns(self):
        from tool.cli import build_rank_rows

        rows = build_rank_rows([PITTSBURGH], wage=18, hours=40, rent_share=0.30)
        self.assertEqual(set(rows[0].keys()), set(COLUMNS))
        self.assertFalse(any(column.endswith("_km") for column in COLUMNS))

    def test_format_table_aligns_columns(self):
        out = format_table([{"name": "A", "total_score": 50.0}], ["name", "total_score"])
        self.assertIn("A", out)
        self.assertIn("50.0", out)

    def test_rank_marks_missing_access_as_partial(self):
        from tool.cli import build_rank_rows

        place = {
            k: v
            for k, v in PITTSBURGH.items()
            if k not in ("coffee", "essentials", "grocery_walk_m", "transit_freq")
        }
        rows = build_rank_rows([place], wage=18, hours=40, rent_share=0.30)
        self.assertTrue(rows[0]["partial"])
        self.assertIsNone(rows[0]["amenities_score"])
        self.assertIsNone(rows[0]["commutability_score"])

    def test_rank_drops_missing_transit_freq_part(self):
        from tool.cli import build_rank_rows

        rows = build_rank_rows([dict(PITTSBURGH, transit_freq=None)], wage=18, hours=40, rent_share=0.30)
        self.assertAlmostEqual(rows[0]["commutability_score"], 100.0, places=1)
        self.assertFalse(rows[0]["partial"])

    def test_rent_score_scales_to_zero_at_half_wage(self):
        from tool.cli import build_rank_rows

        rows = build_rank_rows([dict(PITTSBURGH, fmr_1br=500.0)], wage=25, hours=40, rent_share=0.30)
        self.assertAlmostEqual(rows[0]["rent_score"], 100.0, places=1)
        rows = build_rank_rows([dict(PITTSBURGH, fmr_1br=1300.0)], wage=25, hours=40, rent_share=0.30)
        self.assertAlmostEqual(rows[0]["rent_score"], 100.0, places=1)
        rows = build_rank_rows([dict(PITTSBURGH, fmr_1br=1733.33)], wage=25, hours=40, rent_share=0.30)
        self.assertAlmostEqual(rows[0]["rent_score"], 50.0, places=1)
        rows = build_rank_rows([dict(PITTSBURGH, fmr_1br=2166.67)], wage=25, hours=40, rent_share=0.30)
        self.assertAlmostEqual(rows[0]["rent_score"], 0.0, places=1)
        rows = build_rank_rows([dict(PITTSBURGH, fmr_1br=2500.0)], wage=25, hours=40, rent_share=0.30)
        self.assertAlmostEqual(rows[0]["rent_score"], 0.0, places=1)

    def test_rank_excludes_zero_rent_rows_when_filter_set(self):
        import contextlib
        import csv
        import io
        import tempfile
        from pathlib import Path

        from tool import cli, store

        def place(geoid, name):
            return {
                "geoid": geoid, "state": "PA", "name": name, "lat": 40.44, "lon": -80.0,
                "population": 6000, "median_rent": 1000.0, "median_income": 60000.0, "acs_year": "2024",
            }

        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "t.sqlite"
            conn = store.connect(db)
            store.upsert(conn, "places", [place("1", "Under cap town"), place("2", "Over cap town")], ("geoid",))
            store.upsert(
                conn,
                "walkability",
                [
                    {"geoid": "1", "nat_walk_ind": 10.0, "block_group": "420031001001"},
                    {"geoid": "2", "nat_walk_ind": 10.0, "block_group": "420051001001"},
                ],
                ("geoid",),
            )
            store.upsert(
                conn,
                "fmr",
                [
                    {"county_fips": "42003", "state": "PA", "fmr_1br": 900.0, "fmr_2br": 1100.0, "year": "2027"},
                    {"county_fips": "42005", "state": "PA", "fmr_1br": 1800.0, "fmr_2br": 1300.0, "year": "2027"},
                ],
                ("county_fips",),
            )
            conn.close()
            out_all = Path(d) / "all.csv"
            out_filtered = Path(d) / "filtered.csv"
            args = ["rank", "--states", "PA", "--min-pop", "0", "--wage", "20", "--db", str(db)]
            with contextlib.redirect_stdout(io.StringIO()):
                cli.main(args + ["--out", str(out_all)])
                cli.main(args + ["--out", str(out_filtered), "--exclude-zero-rent"])
            with out_all.open(newline="", encoding="utf-8") as handle:
                all_rows = list(csv.DictReader(handle))
            with out_filtered.open(newline="", encoding="utf-8") as handle:
                filtered_rows = list(csv.DictReader(handle))
            self.assertEqual(len(all_rows), 2)
            self.assertEqual([row["name"] for row in filtered_rows], ["Under cap town"])
            over = [row for row in all_rows if row["name"] == "Over cap town"][0]
            self.assertEqual(over["rent_score"], "0.0")

    def test_rank_marks_missing_cost_as_partial(self):
        from tool.cli import build_rank_rows

        rows = build_rank_rows([dict(PITTSBURGH, cost_index=None, cost_level=None)], wage=18, hours=40, rent_share=0.30)
        self.assertTrue(rows[0]["partial"])
        self.assertIsNone(rows[0]["cost_of_living_score"])

    def test_rank_marks_missing_fmr_as_partial(self):
        from tool.cli import build_rank_rows

        rows = build_rank_rows([dict(PITTSBURGH, fmr_1br=None)], wage=18, hours=40, rent_share=0.30)
        self.assertTrue(rows[0]["partial"])
        self.assertIsNone(rows[0]["rent_score"])

    def test_extra_sources_write_rows_and_continue_on_failure(self):
        import tempfile
        from pathlib import Path
        from unittest import mock

        from tool import cli, store

        with tempfile.TemporaryDirectory() as d:
            conn = store.connect(Path(d) / "t.sqlite")
            with mock.patch.object(cli.keys, "require_key", return_value="KEY"), mock.patch.object(cli.hud, "fetch_state_fmr", return_value=[
                {"county_fips": "42003", "state": "PA", "fmr_1br": 1146.0, "fmr_2br": 1389.0, "year": "2027"}
            ]), mock.patch.object(cli.cbsa, "fetch_counties", side_effect=__import__("requests").HTTPError("503 Server Error")), mock.patch.object(
                cli.bea, "fetch_rpp_parts", return_value=[
                    {"geo_fips": "38300", "level": "msa", "name": "Pittsburgh, PA", "goods": 95.0, "utilities": 100.0, "services_other": 99.0, "year": "2024"}
                ]
            ):
                cli._fetch_extra_sources(conn, ["PA"], "BEAKEY", Path(d) / "list1_2023.xlsx", "2026-12-27")
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM fmr").fetchone()[0], 1)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM rpp_parts").fetchone()[0], 1)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM county_cbsa").fetchone()[0], 0)
            self.assertEqual(store.last_fetch(conn, "hud", "PA"), "2026-12-27")
            self.assertEqual(store.last_fetch(conn, "rpp_parts", "us"), "2026-12-27")
            conn.close()

    def test_extra_sources_missing_hud_key_still_writes_other_sources(self):
        import tempfile
        from pathlib import Path
        from unittest import mock

        from tool import cli, keys, store

        with tempfile.TemporaryDirectory() as d:
            conn = store.connect(Path(d) / "t.sqlite")
            with mock.patch.object(cli.keys, "require_key", side_effect=keys.MissingKeyError("no HUD key")), mock.patch.object(
                cli.cbsa, "fetch_counties", return_value=[
                    {"county_fips": "42003", "cbsa_code": "38300", "cbsa_title": "Pittsburgh, PA", "cbsa_type": "Metropolitan Statistical Area"}
                ]
            ), mock.patch.object(cli.bea, "fetch_rpp_parts", return_value=[
                {"geo_fips": "38300", "level": "msa", "name": "Pittsburgh, PA", "goods": 95.0, "utilities": 100.0, "services_other": 99.0, "year": "2024"}
            ]):
                cli._fetch_extra_sources(conn, ["PA"], "BEAKEY", Path(d) / "list1_2023.xlsx", "2026-12-27")
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM fmr").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM county_cbsa").fetchone()[0], 1)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM rpp_parts").fetchone()[0], 1)
            conn.close()

    def test_access_command_writes_rows(self):
        import tempfile
        from pathlib import Path
        from unittest import mock

        from tool import cli, store

        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "t.sqlite"
            conn = store.connect(db)
            store.upsert(
                conn,
                "places",
                [
                    {
                        "geoid": "1000100",
                        "state": "DE",
                        "name": "Test town",
                        "lat": 0.00005,
                        "lon": 0.00005,
                        "population": 6000,
                        "median_rent": 900.0,
                        "median_income": 50000.0,
                        "acs_year": "2024",
                    }
                ],
                ("geoid",),
            )
            conn.close()
            (Path(d) / "x.osm.pbf").write_bytes(b"")
            got = {
                "geoid": "1000100",
                "coffee": 1,
                "food_drink": 0,
                "shops": 0,
                "fitness": 0,
                "parks": 1,
                "entertainment": 0,
                "essentials": 2,
                "grocery_walk_m": 222.39,
                "pharmacy_walk_m": None,
                "transit_walk_m": None,
            }
            with mock.patch.object(
                cli.osm, "ensure_extract", return_value=Path(d) / "x.osm.pbf"
            ), mock.patch.object(cli.osm, "compute_state_rows", return_value=[got]):
                code = cli.main(["access", "--states", "DE", "--db", str(db), "--osm-dir", d])
            self.assertEqual(code, 0)
            conn = store.connect(db)
            row = dict(conn.execute("SELECT * FROM amenities").fetchone())
            self.assertEqual(row["coffee"], 1)
            self.assertEqual(store.last_fetch(conn, "osm", "DE") is not None, True)
            conn.close()

    def test_access_command_removes_stale_rows(self):
        import tempfile
        from pathlib import Path
        from unittest import mock

        from tool import cli, store

        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "t.sqlite"
            conn = store.connect(db)
            places = [
                {"geoid": "1000100", "state": "DE", "name": "A", "lat": 0.0, "lon": 0.0, "population": 6000, "median_rent": 900.0, "median_income": 50000.0, "acs_year": "2024"},
                {"geoid": "1000200", "state": "DE", "name": "B", "lat": 0.0, "lon": 0.0, "population": 6000, "median_rent": 900.0, "median_income": 50000.0, "acs_year": "2024"},
            ]
            store.upsert(conn, "places", places, ("geoid",))
            store.upsert(conn, "amenities", [{"geoid": "1000200", "coffee": 9, "food_drink": 0, "shops": 0, "fitness": 0, "parks": 0, "entertainment": 0, "essentials": 0, "grocery_walk_m": None, "pharmacy_walk_m": None, "transit_walk_m": None}], ("geoid",))
            conn.close()
            (Path(d) / "x.osm.pbf").write_bytes(b"x")
            got = {"geoid": "1000100", "coffee": 1, "food_drink": 0, "shops": 0, "fitness": 0, "parks": 0, "entertainment": 0, "essentials": 1, "grocery_walk_m": None, "pharmacy_walk_m": None, "transit_walk_m": None}
            with mock.patch.object(cli.osm, "ensure_extract", return_value=Path(d) / "x.osm.pbf"), mock.patch.object(cli.osm, "compute_state_rows", return_value=[got]):
                code = cli.main(["access", "--states", "DE", "--db", str(db), "--osm-dir", d])
            self.assertEqual(code, 0)
            conn = store.connect(db)
            geoids = [r["geoid"] for r in conn.execute("SELECT geoid FROM amenities")]
            self.assertEqual(geoids, ["1000100"])
            conn.close()

    def _seed_place(self, conn, store, geoid="4219576", name="Dormont borough, Pennsylvania", state="PA", population=8000):
        store.upsert(
            conn,
            "places",
            [
                {
                    "geoid": geoid, "state": state, "name": name, "lat": 40.39, "lon": -80.03,
                    "population": population, "median_rent": 1106.0, "median_income": 60000.0, "acs_year": "2024",
                }
            ],
            ("geoid",),
        )

    def test_rent_command_dry_run_lists_targets_without_key(self):
        import io
        import tempfile
        from contextlib import redirect_stdout
        from pathlib import Path
        from unittest import mock

        from tool import cli, store

        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "t.sqlite"
            conn = store.connect(db)
            self._seed_place(conn, store)
            conn.close()
            out = io.StringIO()
            with mock.patch.object(cli.keys, "require_key", side_effect=AssertionError("no key")), mock.patch.object(
                cli.zillow, "fetch_place_rentals", side_effect=AssertionError("no call")
            ), redirect_stdout(out):
                code = cli.main(["rent", "--states", "PA", "--db", str(db), "--min-pop", "0", "--dry-run"])
            self.assertEqual(code, 0)
            self.assertIn("4219576 Dormont borough, Pennsylvania -> Dormont, PA", out.getvalue())
            self.assertIn("plan: 1 places, skipped 0, max 8 results, estimate $0.0072", out.getvalue())

    def test_rent_command_fetches_writes_rows_and_logs(self):
        import tempfile
        from datetime import date
        from pathlib import Path
        from unittest import mock

        from tool import cli, store

        items = [
            {"_type": "propertyGroup", "url": "https://z/group"},
            {"_type": "property", "bedrooms": 1, "price": {"value": 875}, "url": "https://z/875"},
            {"_type": "property", "bedrooms": 1, "price": {"value": 750}, "url": "https://z/750"},
        ]
        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "t.sqlite"
            conn = store.connect(db)
            self._seed_place(conn, store)
            conn.close()
            with mock.patch.object(cli.keys, "require_key", return_value="APIFYKEY"), mock.patch.object(
                cli.zillow, "fetch_place_rentals", return_value=items
            ) as fetch:
                code = cli.main(["rent", "--states", "PA", "--db", str(db), "--min-pop", "0"])
            self.assertEqual(code, 0)
            fetch.assert_called_once_with("Dormont borough, Pennsylvania", "PA", "APIFYKEY")
            conn = store.connect(db)
            row = dict(conn.execute("SELECT * FROM zillow_rent WHERE geoid = '4219576'").fetchone())
            self.assertEqual(row["rent_1br"], 812.5)
            self.assertEqual(row["low_1br"], 750.0)
            self.assertEqual(row["high_1br"], 875.0)
            self.assertEqual(row["listings_1br"], 2)
            self.assertEqual(row["url"], "https://z/750")
            self.assertEqual(row["fetched_at"], date.today().isoformat())
            self.assertEqual(store.last_fetch(conn, "zillow", "PA"), date.today().isoformat())
            conn.close()

    def test_rent_command_skips_recent_and_refresh_fetches(self):
        import tempfile
        from datetime import date, timedelta
        from pathlib import Path
        from unittest import mock

        from tool import cli, store

        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "t.sqlite"
            conn = store.connect(db)
            self._seed_place(conn, store)
            store.upsert(
                conn,
                "zillow_rent",
                [
                    {
                        "geoid": "4219576", "rent_1br": 800.0, "low_1br": 800.0, "high_1br": None,
                        "listings_1br": 1, "url": "u", "fetched_at": date.today().isoformat(),
                    }
                ],
                ("geoid",),
            )
            conn.close()
            with mock.patch.object(cli.keys, "require_key", return_value="APIFYKEY"), mock.patch.object(
                cli.zillow, "fetch_place_rentals", side_effect=AssertionError("should skip")
            ):
                code = cli.main(["rent", "--states", "PA", "--db", str(db), "--min-pop", "0"])
            self.assertEqual(code, 0)

            conn = store.connect(db)
            old = (date.today() - timedelta(days=30)).isoformat()
            conn.execute("UPDATE zillow_rent SET fetched_at = ? WHERE geoid = '4219576'", (old,))
            conn.commit()
            conn.close()
            items = [{"_type": "property", "bedrooms": 1, "price": {"value": 900}, "url": "u2"}]
            with mock.patch.object(cli.keys, "require_key", return_value="APIFYKEY"), mock.patch.object(
                cli.zillow, "fetch_place_rentals", return_value=items
            ) as fetch:
                code = cli.main(["rent", "--states", "PA", "--db", str(db), "--min-pop", "0"])
            self.assertEqual(code, 0)
            self.assertEqual(fetch.call_count, 1)
            conn = store.connect(db)
            self.assertEqual(conn.execute("SELECT rent_1br FROM zillow_rent").fetchone()[0], 900.0)
            conn.close()

            conn = store.connect(db)
            conn.execute(
                "UPDATE zillow_rent SET fetched_at = ? WHERE geoid = '4219576'", (date.today().isoformat(),)
            )
            conn.commit()
            conn.close()
            items = [{"_type": "property", "bedrooms": 1, "price": {"value": 950}, "url": "u3"}]
            with mock.patch.object(cli.keys, "require_key", return_value="APIFYKEY"), mock.patch.object(
                cli.zillow, "fetch_place_rentals", return_value=items
            ) as fetch:
                code = cli.main(["rent", "--states", "PA", "--db", str(db), "--min-pop", "0", "--refresh"])
            self.assertEqual(code, 0)
            self.assertEqual(fetch.call_count, 1)
            conn = store.connect(db)
            self.assertEqual(conn.execute("SELECT rent_1br FROM zillow_rent").fetchone()[0], 950.0)
            conn.close()

    def test_rent_command_continues_on_actor_failure_and_writes_empty_row(self):
        import io
        import tempfile
        from contextlib import redirect_stdout
        from pathlib import Path
        from unittest import mock

        from tool import cli, store

        items = [{"_type": "propertyGroup", "url": "g"}]
        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "t.sqlite"
            conn = store.connect(db)
            self._seed_place(conn, store, geoid="1", name="Dormont borough, Pennsylvania", population=8000)
            self._seed_place(conn, store, geoid="2", name="Swissvale borough, Pennsylvania", population=7000)
            conn.close()

            def fake_fetch(name, state, key):
                if name.startswith("Dormont"):
                    raise RuntimeError("Apify request failed: HTTP 500")
                return items

            out = io.StringIO()
            with mock.patch.object(cli.keys, "require_key", return_value="APIFYKEY"), mock.patch.object(
                cli.zillow, "fetch_place_rentals", side_effect=fake_fetch
            ), redirect_stdout(out):
                code = cli.main(["rent", "--states", "PA", "--db", str(db), "--min-pop", "0"])
            self.assertEqual(code, 0)
            self.assertIn("warning: zillow skipped for Dormont borough, Pennsylvania:", out.getvalue())
            self.assertIn("zillow: fetched 1, failed 1, skipped 0, results 1, cost $0.0009", out.getvalue())
            conn = store.connect(db)
            self.assertIsNone(conn.execute("SELECT rent_1br FROM zillow_rent WHERE geoid = '1'").fetchone())
            row = dict(conn.execute("SELECT * FROM zillow_rent WHERE geoid = '2'").fetchone())
            self.assertIsNone(row["rent_1br"])
            self.assertEqual(row["listings_1br"], 0)
            conn.close()

    def test_rent_command_missing_key_exits_one(self):
        import tempfile
        from pathlib import Path
        from unittest import mock

        from tool import cli, keys, store

        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "t.sqlite"
            conn = store.connect(db)
            self._seed_place(conn, store)
            conn.close()
            with mock.patch.object(
                cli.keys, "require_key", side_effect=keys.MissingKeyError("APIFY_API_KEY is not set")
            ), mock.patch.object(cli.zillow, "fetch_place_rentals", side_effect=AssertionError("no call")):
                code = cli.main(["rent", "--states", "PA", "--db", str(db), "--min-pop", "0"])
            self.assertEqual(code, 1)

    def test_rank_prefers_zillow_rent_over_fmr(self):
        from tool.cli import build_rank_rows

        place = dict(
            PITTSBURGH,
            zillow_rent_1br=812.5,
            zillow_low_1br=750.0,
            zillow_high_1br=875.0,
            zillow_listings_1br=2,
            zillow_fetched_at="2026-12-28",
        )
        rows = build_rank_rows([place], wage=18, hours=40, rent_share=0.30)
        r = rows[0]
        self.assertEqual(r["rent_source"], "zillow")
        self.assertEqual(r["zillow_rent_1br"], 812.5)
        self.assertEqual(r["zillow_low_1br"], 750.0)
        self.assertEqual(r["zillow_listings_1br"], 2)
        self.assertAlmostEqual(r["rent_score"], 100.0, places=1)

    def test_rank_falls_back_to_fmr_without_zillow(self):
        from tool.cli import build_rank_rows

        rows = build_rank_rows([PITTSBURGH], wage=18, hours=40, rent_share=0.30)
        r = rows[0]
        self.assertEqual(r["rent_source"], "fmr")
        self.assertIsNone(r["zillow_rent_1br"])
        self.assertAlmostEqual(r["rent_score"], 66.3, places=1)

    def test_show_prints_zillow_values(self):
        import io
        import tempfile
        from contextlib import redirect_stdout
        from pathlib import Path

        from tool import cli, store

        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "t.sqlite"
            conn = store.connect(db)
            store.upsert(
                conn,
                "places",
                [
                    {
                        "geoid": "4219576", "state": "PA", "name": "Dormont borough, Pennsylvania",
                        "lat": 40.39, "lon": -80.03, "population": 8000, "median_rent": 1106.0,
                        "median_income": 60000.0, "acs_year": "2024",
                    }
                ],
                ("geoid",),
            )
            store.upsert(
                conn,
                "zillow_rent",
                [
                    {
                        "geoid": "4219576", "rent_1br": 812.5, "low_1br": 750.0, "high_1br": 875.0,
                        "listings_1br": 2, "url": "https://z/750", "fetched_at": "2026-12-28",
                    }
                ],
                ("geoid",),
            )
            conn.close()
            out = io.StringIO()
            with redirect_stdout(out):
                code = cli.main(["show", "Dormont", "--db", str(db)])
            self.assertEqual(code, 0)
            self.assertIn(
                "Zillow 1BR: rent=812.5 low=750.0 high=875.0 listings=2 fetched=2026-12-28",
                out.getvalue(),
            )
            self.assertIn("Zillow URL: https://z/750", out.getvalue())

    def _seed_two_places(self, conn, store):
        self._seed_place(
            conn, store, geoid="1", name="Dormont borough, Pennsylvania", population=8000
        )
        self._seed_place(
            conn, store, geoid="2", name="Swissvale borough, Pennsylvania", population=7000
        )

    def test_crime_row_keeps_old_property_when_property_fetch_fails(self):
        from tool.cli import _crime_row

        existing = {"geoid": "1", "property_crimes": 40,
                    "property_rate": 500.0, "property_months_reported": 12,
                    "property_participated_population": 8000, "violent_rate": 10.0}
        place = {"geoid": "1"}
        agency = {"ori": "PA0260100", "agency_name": "Dormont Police",
                  "agency_type": "Borough", "crime_scope": "city"}
        violent = {"violent_crimes": 2, "agency_population": 8000,
                   "violent_rate": 25.0, "months_reported": 12,
                   "participated_population": 8000}
        row = _crime_row(existing, place, agency, 2024, violent, None)
        self.assertEqual(row["violent_rate"], 25.0)
        self.assertEqual(row["property_rate"], 500.0)
        self.assertEqual(row["property_crimes"], 40)
        self.assertEqual(row["year"], "2024")

    def test_crime_row_maps_property_fields_and_population(self):
        from tool.cli import _crime_row

        place = {"geoid": "1"}
        agency = {"ori": "PA0260100", "agency_name": "Dormont Police",
                  "agency_type": "Borough", "crime_scope": "city"}
        prop = {"violent_crimes": 40, "agency_population": 8000,
                "violent_rate": 500.0, "months_reported": 12,
                "participated_population": 8000}
        row = _crime_row(None, place, agency, 2024, None, prop)
        self.assertEqual(row["property_crimes"], 40)
        self.assertEqual(row["property_rate"], 500.0)
        self.assertEqual(row["property_months_reported"], 12)
        self.assertEqual(row["property_participated_population"], 8000)
        self.assertEqual(row["agency_population"], 8000)
        self.assertIsNone(row["violent_rate"])

    def test_property_crime_value_prefers_web_then_fbi(self):
        from tool.cli import _property_crime_value

        self.assertEqual(
            _property_crime_value({"property_web_rate": 900.0, "property_rate": 500.0}),
            (900.0, "web"),
        )
        self.assertEqual(_property_crime_value({"property_rate": 500.0}), (500.0, "fbi"))
        self.assertEqual(_property_crime_value({}), (None, None))

    def test_verify_crime_dry_run_prints_plan_without_pi(self):
        import io
        import tempfile
        from contextlib import redirect_stdout
        from pathlib import Path
        from unittest import mock

        from tool import cli, store

        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "t.sqlite"
            conn = store.connect(db)
            self._seed_place(conn, store)
            store.upsert(
                conn,
                "crime",
                [
                    {
                        "geoid": "4219576", "ori": "PA0260100",
                        "agency_name": "Dormont Police Department", "agency_type": "Borough",
                        "crime_scope": "city", "violent_crimes": 8,
                        "agency_population": 8000, "violent_rate": 100.0, "year": "2024",
                        "months_reported": 12, "participated_population": 8000,
                        "property_crimes": 40, "property_rate": 500.0,
                        "property_months_reported": 12,
                        "property_participated_population": 8000,
                    }
                ],
                ("geoid",),
            )
            conn.close()
            out = io.StringIO()
            with mock.patch.object(
                cli.crime_web, "lookup_place", side_effect=AssertionError("no call")
            ), mock.patch.object(
                cli.shutil, "which", side_effect=AssertionError("no which")
            ), redirect_stdout(out):
                code = cli.main(
                    [
                        "verify-crime", "--states", "PA", "--db", str(db),
                        "--min-pop", "0", "--dry-run",
                    ]
                )
            self.assertEqual(code, 0)
            self.assertIn("4219576 Dormont borough, Pennsylvania -> ", out.getvalue())
            self.assertIn("- FBI violent 100.0", out.getvalue())
            self.assertIn("- FBI property 500.0", out.getvalue())
            self.assertIn(
                "plan: 1 places, skipped 0, timeout 180s, workers 4", out.getvalue()
            )

    def test_verify_crime_writes_rows_and_logs(self):
        import io
        import tempfile
        from contextlib import redirect_stdout
        from datetime import date
        from pathlib import Path
        from unittest import mock

        from tool import cli, store

        ok_result = {
            "violent_crimes": 984, "violent_population": 241780,
            "violent_rate_per_100k": 407.0, "violent_scope": "city",
            "violent_source_name": "SPD",
            "violent_source_url": "https://savannahpd.org/x.pdf",
            "property_crimes": 5000, "property_population": 241780,
            "property_rate_per_100k": 2068.0, "property_scope": "city",
            "property_source_name": "SPD",
            "property_source_url": "https://savannahpd.org/x.pdf",
            "notes": "", "status": "ok",
        }
        none_result = {
            "violent_crimes": None, "violent_population": None,
            "violent_rate_per_100k": None, "violent_scope": None,
            "violent_source_name": None, "violent_source_url": None,
            "property_crimes": None, "property_population": None,
            "property_rate_per_100k": None, "property_scope": None,
            "property_source_name": None, "property_source_url": None,
            "notes": "", "status": "no_data",
        }

        def fake_lookup(name, state, year, fbi_violent, fbi_property, **kwargs):
            if name.startswith("Dormont"):
                return dict(ok_result)
            return dict(none_result)

        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "t.sqlite"
            conn = store.connect(db)
            self._seed_two_places(conn, store)
            conn.close()
            out = io.StringIO()
            with mock.patch.object(
                cli.shutil, "which", return_value="/usr/bin/pi"
            ), mock.patch.object(
                cli.crime_web, "lookup_place", side_effect=fake_lookup
            ), redirect_stdout(out):
                code = cli.main(
                    [
                        "verify-crime", "--states", "PA", "--db", str(db),
                        "--min-pop", "0", "--year", "2024", "--provider", "pi",
                    ]
                )
            self.assertEqual(code, 0)
            self.assertIn(
                "plan: 2 places, skipped 0, timeout 180s, workers 4", out.getvalue()
            )
            self.assertIn(
                "crime web: fetched 2, failed 0, skipped 0, ok 1, no_data 1",
                out.getvalue(),
            )
            conn = store.connect(db)
            row = dict(conn.execute("SELECT * FROM crime_web WHERE geoid = '1'").fetchone())
            self.assertEqual(row["rate_per_100k"], 407.0)
            self.assertEqual(row["property_rate_per_100k"], 2068.0)
            self.assertEqual(row["status"], "ok")
            self.assertEqual(row["year"], "2024")
            self.assertEqual(row["fetched_at"], date.today().isoformat())
            self.assertEqual(
                conn.execute("SELECT status FROM crime_web WHERE geoid = '2'").fetchone()[0],
                "no_data",
            )
            self.assertEqual(
                store.last_fetch(conn, "crime_web", "PA"), date.today().isoformat()
            )
            conn.close()

    def test_verify_crime_skips_recent_and_refresh_refetches(self):
        import io
        import tempfile
        from contextlib import redirect_stdout
        from datetime import date, timedelta
        from pathlib import Path
        from unittest import mock

        from tool import cli, store

        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "t.sqlite"
            conn = store.connect(db)
            self._seed_place(conn, store)
            store.upsert(
                conn,
                "crime_web",
                [
                    {
                        "geoid": "4219576", "year": "2024", "violent_crimes": None,
                        "population": None, "rate_per_100k": 100.0, "scope": "city",
                        "source_name": "x", "source_url": "https://x", "notes": "",
                        "status": "ok", "fetched_at": date.today().isoformat(),
                        "property_crimes": 40, "property_population": 8000,
                        "property_rate_per_100k": 500.0, "property_scope": "city",
                        "property_source_name": "x", "property_source_url": "https://x",
                    }
                ],
                ("geoid",),
            )
            conn.close()
            out = io.StringIO()
            with mock.patch.object(
                cli.crime_web, "lookup_place", side_effect=AssertionError("should skip")
            ), redirect_stdout(out):
                code = cli.main(
                    ["verify-crime", "--states", "PA", "--db", str(db), "--min-pop", "0"]
                )
            self.assertEqual(code, 0)
            self.assertIn(
                "crime web: fetched 0, failed 0, skipped 1, ok 0, no_data 0",
                out.getvalue(),
            )

            conn = store.connect(db)
            old = (date.today() - timedelta(days=60)).isoformat()
            conn.execute("UPDATE crime_web SET fetched_at = ? WHERE geoid = '4219576'", (old,))
            conn.commit()
            conn.close()
            result = {
                "violent_crimes": 900, "violent_population": 100000,
                "violent_rate_per_100k": 900.0, "violent_scope": "city",
                "violent_source_name": "y", "violent_source_url": "https://y",
                "property_crimes": 4000, "property_population": 100000,
                "property_rate_per_100k": 4000.0, "property_scope": "city",
                "property_source_name": "y", "property_source_url": "https://y",
                "notes": "", "status": "ok",
            }
            with mock.patch.object(
                cli.shutil, "which", return_value="/usr/bin/pi"
            ), mock.patch.object(
                cli.crime_web, "lookup_place", return_value=result
            ), redirect_stdout(io.StringIO()):
                code = cli.main(
                    [
                        "verify-crime", "--states", "PA", "--db", str(db),
                        "--min-pop", "0", "--provider", "pi",
                    ]
                )
            self.assertEqual(code, 0)
            conn = store.connect(db)
            row = dict(conn.execute("SELECT * FROM crime_web WHERE geoid = '4219576'").fetchone())
            self.assertEqual(row["rate_per_100k"], 900.0)
            self.assertEqual(row["property_rate_per_100k"], 4000.0)
            conn.close()

            conn = store.connect(db)
            conn.execute(
                "UPDATE crime_web SET fetched_at = ? WHERE geoid = '4219576'",
                (date.today().isoformat(),),
            )
            conn.commit()
            conn.close()
            with mock.patch.object(
                cli.shutil, "which", return_value="/usr/bin/pi"
            ), mock.patch.object(
                cli.crime_web, "lookup_place",
                return_value={**result, "violent_rate_per_100k": 950.0},
            ), redirect_stdout(io.StringIO()):
                code = cli.main(
                    [
                        "verify-crime", "--states", "PA", "--db", str(db),
                        "--min-pop", "0", "--refresh", "--provider", "pi",
                    ]
                )
            self.assertEqual(code, 0)
            conn = store.connect(db)
            self.assertEqual(
                conn.execute(
                    "SELECT rate_per_100k FROM crime_web WHERE geoid = '4219576'"
                ).fetchone()[0],
                950.0,
            )
            conn.close()

    def test_verify_crime_warns_on_failure_and_continues(self):
        import io
        import tempfile
        from contextlib import redirect_stdout
        from pathlib import Path
        from unittest import mock

        from tool import cli, store

        def fake_lookup(name, state, year, fbi_violent, fbi_property, **kwargs):
            if name.startswith("Dormont"):
                raise RuntimeError("pi timed out after 180s")
            return {
                "violent_crimes": None, "violent_population": None,
                "violent_rate_per_100k": 300.0, "violent_scope": "city",
                "violent_source_name": "x", "violent_source_url": "https://x",
                "property_crimes": None, "property_population": None,
                "property_rate_per_100k": 800.0, "property_scope": "city",
                "property_source_name": "x", "property_source_url": "https://x",
                "notes": "", "status": "ok",
            }

        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "t.sqlite"
            conn = store.connect(db)
            self._seed_two_places(conn, store)
            conn.close()
            out = io.StringIO()
            with mock.patch.object(
                cli.shutil, "which", return_value="/usr/bin/pi"
            ), mock.patch.object(
                cli.crime_web, "lookup_place", side_effect=fake_lookup
            ), redirect_stdout(out):
                code = cli.main(
                    [
                        "verify-crime", "--states", "PA", "--db", str(db),
                        "--min-pop", "0", "--provider", "pi",
                    ]
                )
            self.assertEqual(code, 0)
            self.assertIn(
                "warning: crime web skipped for Dormont borough, Pennsylvania: "
                "pi timed out after 180s",
                out.getvalue(),
            )
            self.assertIn(
                "crime web: fetched 1, failed 1, skipped 0, ok 1, no_data 0",
                out.getvalue(),
            )
            conn = store.connect(db)
            row = dict(conn.execute("SELECT * FROM crime_web WHERE geoid = '2'").fetchone())
            self.assertEqual(row["rate_per_100k"], 300.0)
            self.assertEqual(row["property_rate_per_100k"], 800.0)
            conn.close()

    def test_verify_crime_missing_pi_exits_one(self):
        import tempfile
        from pathlib import Path
        from unittest import mock

        from tool import cli, store

        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "t.sqlite"
            conn = store.connect(db)
            self._seed_place(conn, store)
            conn.close()
            with mock.patch.object(
                cli.shutil, "which", return_value=None
            ), mock.patch.object(
                cli.crime_web, "lookup_place", side_effect=AssertionError("no call")
            ):
                code = cli.main(
                    [
                        "verify-crime", "--states", "PA", "--db", str(db),
                        "--min-pop", "0", "--provider", "pi",
                    ]
                )
            self.assertEqual(code, 1)

    def test_rank_prefers_web_crime_rate_and_sets_ok_flag(self):
        from tool.cli import build_rank_rows

        place = dict(
            PITTSBURGH,
            violent_rate=100.0,
            crime_web_rate=80.0,
            crime_web_violent=400,
            crime_web_population=800000,
            crime_web_scope="city",
            crime_web_source="SPD",
            crime_web_url="https://x",
            crime_web_fetched_at="2026-12-28",
            crime_months_reported=12,
            crime_participated_population=300000,
            crime_agency_population=300000,
        )
        r = build_rank_rows([place], wage=20, hours=40, rent_share=0.30)[0]
        self.assertEqual(r["crime_source"], "web")
        self.assertEqual(r["crime_web_rate"], 80.0)
        self.assertEqual(r["crime_web_url"], "https://x")
        self.assertEqual(r["crime_months_reported"], 12)
        self.assertAlmostEqual(r["crime_score"], 100.0, places=1)
        self.assertEqual(r["crime_flag"], "ok")

    def test_rank_falls_back_to_fbi_crime_and_sets_flags(self):
        from tool.cli import build_rank_rows

        place = dict(
            PITTSBURGH,
            crime_web_rate=None,
            crime_months_reported=6,
            crime_participated_population=200000,
            crime_agency_population=300000,
        )
        r = build_rank_rows([place], wage=20, hours=40, rent_share=0.30)[0]
        self.assertEqual(r["crime_source"], "fbi")
        self.assertAlmostEqual(r["crime_score"], 100.0, places=1)
        self.assertEqual(r["crime_flag"], "partial_months+partial_population")

    def test_rank_uses_web_property_rate_and_flag_variants(self):
        from tool.cli import build_rank_rows

        place = dict(
            PITTSBURGH,
            property_rate=500.0,
            property_web_rate=900.0,
            property_months_reported=12,
            property_participated_population=300000,
            crime_agency_population=300000,
        )
        r = build_rank_rows([place], wage=20, hours=40, rent_share=0.30)[0]
        self.assertEqual(r["property_crime_source"], "web")
        self.assertEqual(r["property_rate"], 500.0)
        self.assertEqual(r["property_crime_web_rate"], 900.0)
        self.assertAlmostEqual(r["property_crime_score"], 83.3, places=1)
        self.assertEqual(r["property_crime_flag"], "ok")
        place = dict(PITTSBURGH, property_rate=500.0, property_months_reported=6,
                     property_participated_population=200000,
                     crime_agency_population=300000)
        r = build_rank_rows([place], wage=20, hours=40, rent_share=0.30)[0]
        self.assertEqual(r["property_crime_source"], "fbi")
        self.assertEqual(
            r["property_crime_flag"], "partial_months+partial_population"
        )
        place = dict(PITTSBURGH, property_rate=500.0, property_web_rate=1000.0)
        r = build_rank_rows([place], wage=20, hours=40, rent_share=0.30)[0]
        self.assertEqual(r["property_crime_flag"], "disagree")

    def test_rank_marks_missing_property_crime_as_partial(self):
        from tool.cli import build_rank_rows

        r = build_rank_rows([dict(PITTSBURGH, property_rate=None, property_web_rate=None)],
                            wage=20, hours=40, rent_share=0.30)[0]
        self.assertIsNone(r["property_crime_score"])
        self.assertIsNone(r["property_crime_source"])
        self.assertIsNone(r["property_crime_flag"])
        self.assertTrue(r["partial"])

    def test_rank_flags_web_and_fbi_disagreement(self):
        from tool.cli import build_rank_rows

        place = dict(PITTSBURGH, violent_rate=100.0, crime_web_rate=250.0)
        r = build_rank_rows([place], wage=20, hours=40, rent_share=0.30)[0]
        self.assertEqual(r["crime_flag"], "disagree")
        place = dict(PITTSBURGH, violent_rate=100.0, crime_web_rate=0.0)
        r = build_rank_rows([place], wage=20, hours=40, rent_share=0.30)[0]
        self.assertEqual(r["crime_source"], "web")
        self.assertAlmostEqual(r["crime_score"], 100.0, places=1)

    def test_rank_without_crime_data_has_no_source_or_flag(self):
        from tool.cli import build_rank_rows

        place = dict(
            PITTSBURGH,
            violent_rate=None,
            property_rate=None,
            crime_web_rate=None,
            crime_months_reported=None,
            crime_participated_population=None,
            crime_agency_population=None,
        )
        r = build_rank_rows([place], wage=20, hours=40, rent_share=0.30)[0]
        self.assertIsNone(r["crime_source"])
        self.assertIsNone(r["crime_flag"])
        self.assertIsNone(r["crime_score"])
        self.assertTrue(r["partial"])

    def test_show_prints_crime_source_quality_and_web(self):
        import io
        import tempfile
        from contextlib import redirect_stdout
        from pathlib import Path

        from tool import cli, store

        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "t.sqlite"
            conn = store.connect(db)
            store.upsert(
                conn,
                "places",
                [
                    {
                        "geoid": "1302840", "state": "GA", "name": "Savannah city, Georgia",
                        "lat": 32.08, "lon": -81.09, "population": 147000,
                        "median_rent": 1200.0, "median_income": 50000.0, "acs_year": "2024",
                    }
                ],
                ("geoid",),
            )
            store.upsert(
                conn,
                "crime",
                [
                    {
                        "geoid": "1302840", "ori": "GA0250100",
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
                        "geoid": "1302840", "year": "2024", "violent_crimes": 984,
                        "population": 241780, "rate_per_100k": 407.0, "scope": "city",
                        "source_name": "SPD", "source_url": "https://savannahpd.org/x.pdf",
                        "notes": "", "status": "ok", "fetched_at": "2026-12-28",
                    }
                ],
                ("geoid",),
            )
            conn.close()
            out = io.StringIO()
            with redirect_stdout(out):
                code = cli.main(["show", "Savannah", "--db", str(db)])
            self.assertEqual(code, 0)
            text = out.getvalue()
            self.assertIn("crime source: web", text)
            self.assertIn(
                "crime quality: months=12 participated_population=241780 "
                "agency_population=241780 flag=disagree",
                text,
            )
            self.assertIn(
                "crime web: rate=407.0 scope=city source=SPD fetched=2026-12-28", text
            )
            self.assertIn("crime web URL: https://savannahpd.org/x.pdf", text)

    def test_show_prints_property_crime_lines(self):
        import io
        import tempfile
        from contextlib import redirect_stdout
        from pathlib import Path

        from tool import cli, store

        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "t.sqlite"
            conn = store.connect(db)
            store.upsert(
                conn,
                "places",
                [
                    {
                        "geoid": "1302840", "state": "GA", "name": "Savannah city, Georgia",
                        "lat": 32.08, "lon": -81.09, "population": 147000,
                        "median_rent": 1200.0, "median_income": 50000.0, "acs_year": "2024",
                    }
                ],
                ("geoid",),
            )
            store.upsert(
                conn,
                "crime",
                [
                    {
                        "geoid": "1302840", "ori": "GA0250100",
                        "agency_name": "Savannah Police Department", "agency_type": "City",
                        "crime_scope": "city", "violent_crimes": 76,
                        "agency_population": 241780, "violent_rate": 31.4, "year": "2024",
                        "months_reported": 12, "participated_population": 241780,
                        "property_crimes": 1200, "property_rate": 496.3,
                        "property_months_reported": 10,
                        "property_participated_population": 200000,
                    }
                ],
                ("geoid",),
            )
            store.upsert(
                conn,
                "crime_web",
                [
                    {
                        "geoid": "1302840", "year": "2024", "violent_crimes": 984,
                        "population": 241780, "rate_per_100k": 407.0, "scope": "city",
                        "source_name": "SPD", "source_url": "https://savannahpd.org/x.pdf",
                        "notes": "", "status": "ok", "fetched_at": "2026-12-28",
                        "property_crimes": 2100, "property_population": 241780,
                        "property_rate_per_100k": 868.6, "property_scope": "county",
                        "property_source_name": "GBI",
                        "property_source_url": "https://gbi.ga.gov/p.pdf",
                    }
                ],
                ("geoid",),
            )
            conn.close()
            out = io.StringIO()
            with redirect_stdout(out):
                code = cli.main(["show", "Savannah", "--db", str(db)])
            self.assertEqual(code, 0)
            text = out.getvalue()
            self.assertIn("FBI property crime rate: 496.3 per 100,000", text)
            self.assertIn("FBI violent crime rate: 31.4 per 100,000", text)
            self.assertIn("property crime source: web", text)
            self.assertIn(
                "property crime quality: months=10 participated_population=200000 "
                "agency_population=241780 flag=partial_months+partial_population",
                text,
            )
            self.assertIn(
                "property crime web: rate=868.6 scope=county source=GBI fetched=2026-12-28",
                text,
            )
            self.assertIn("property crime web URL: https://gbi.ga.gov/p.pdf", text)

    def test_refresh_crime_updates_quality_fields_and_logs_fbi(self):
        import io
        import tempfile
        from contextlib import redirect_stdout
        from datetime import date
        from pathlib import Path
        from unittest import mock

        from tool import cli, store

        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "t.sqlite"
            conn = store.connect(db)
            self._seed_place(conn, store, geoid="1", name="Dormont borough, Pennsylvania")
            store.upsert(
                conn,
                "crime",
                [
                    {
                        "geoid": "1", "ori": "PA0260100",
                        "agency_name": "Dormont Police Department", "agency_type": "Borough",
                        "crime_scope": "city", "violent_crimes": 1,
                        "agency_population": 8000, "violent_rate": 12.5, "year": "2023",
                        "months_reported": 12, "participated_population": 8000,
                        "property_crimes": 40, "property_rate": 500.0,
                        "property_months_reported": 12,
                        "property_participated_population": 8000,
                    }
                ],
                ("geoid",),
            )
            conn.close()
            rates = {
                "PA0260100": {
                    "violent_crimes": 12, "agency_population": 8000,
                    "violent_rate": 150.0, "months_reported": 12,
                    "participated_population": 8000,
                }
            }
            prop_rates = {
                "PA0260100": {
                    "violent_crimes": 90, "agency_population": 8000,
                    "violent_rate": 1125.0, "months_reported": 12,
                    "participated_population": 8000,
                }
            }
            out = io.StringIO()
            with mock.patch.object(
                cli.keys, "require_key", return_value="FBIKEY"
            ), mock.patch.object(
                cli.crime, "fetch_violent_many", return_value=rates
            ) as fetch, mock.patch.object(
                cli.crime, "fetch_property_many", return_value=prop_rates
            ), redirect_stdout(out):
                code = cli.main(
                    ["refresh-crime", "--states", "PA", "--db", str(db), "--year", "2024"]
                )
            self.assertEqual(code, 0)
            self.assertEqual(fetch.call_args[0][0], {"PA0260100": "Dormont Police Department"})
            self.assertEqual(fetch.call_args[0][1], 2024)
            self.assertIn(
                "fbi: violent updated 1, failed 0, property updated 1, failed 0",
                out.getvalue(),
            )
            conn = store.connect(db)
            row = dict(conn.execute("SELECT * FROM crime WHERE geoid = '1'").fetchone())
            self.assertEqual(row["violent_rate"], 150.0)
            self.assertEqual(row["months_reported"], 12)
            self.assertEqual(row["participated_population"], 8000)
            self.assertEqual(row["property_crimes"], 90)
            self.assertEqual(row["property_rate"], 1125.0)
            self.assertEqual(row["property_months_reported"], 12)
            self.assertEqual(row["property_participated_population"], 8000)
            self.assertEqual(row["year"], "2024")
            self.assertEqual(store.last_fetch(conn, "fbi", "PA"), date.today().isoformat())
            conn.close()

            newer_rates = {
                "PA0260100": {
                    "violent_crimes": 13, "agency_population": 8000,
                    "violent_rate": 160.0, "months_reported": 12,
                    "participated_population": 8000,
                }
            }
            out = io.StringIO()
            with mock.patch.object(
                cli.keys, "require_key", return_value="FBIKEY"
            ), mock.patch.object(
                cli.crime, "fetch_violent_many", return_value=newer_rates
            ), mock.patch.object(
                cli.crime, "fetch_property_many", return_value={}
            ), redirect_stdout(out):
                code = cli.main(
                    ["refresh-crime", "--states", "PA", "--db", str(db), "--year", "2025"]
                )
            self.assertEqual(code, 0)
            self.assertIn(
                "fbi: violent updated 1, failed 0, property updated 0, failed 1",
                out.getvalue(),
            )
            conn = store.connect(db)
            row = dict(conn.execute("SELECT * FROM crime WHERE geoid = '1'").fetchone())
            self.assertEqual(row["violent_rate"], 160.0)
            self.assertEqual(row["property_rate"], 1125.0)
            self.assertEqual(row["property_crimes"], 90)
            conn.close()

    def test_refresh_crime_skips_row_when_both_kinds_fail(self):
        import io
        import tempfile
        from contextlib import redirect_stdout
        from pathlib import Path
        from unittest import mock

        from tool import cli, store

        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "t.sqlite"
            conn = store.connect(db)
            self._seed_place(conn, store, geoid="1", name="Dormont borough, Pennsylvania")
            store.upsert(
                conn,
                "crime",
                [
                    {
                        "geoid": "1", "ori": "PA0260100",
                        "agency_name": "Dormont Police Department", "agency_type": "Borough",
                        "crime_scope": "city", "violent_crimes": 8,
                        "agency_population": 8000, "violent_rate": 100.0, "year": "2023",
                        "months_reported": 12, "participated_population": 8000,
                        "property_crimes": 40, "property_rate": 500.0,
                        "property_months_reported": 12,
                        "property_participated_population": 8000,
                    }
                ],
                ("geoid",),
            )
            conn.close()
            out = io.StringIO()
            with mock.patch.object(
                cli.keys, "require_key", return_value="FBIKEY"
            ), mock.patch.object(
                cli.crime, "fetch_violent_many", return_value={}
            ), mock.patch.object(
                cli.crime, "fetch_property_many", return_value={}
            ), redirect_stdout(out):
                code = cli.main(
                    ["refresh-crime", "--states", "PA", "--db", str(db), "--year", "2025"]
                )
            self.assertEqual(code, 0)
            self.assertIn(
                "fbi: violent updated 0, failed 1, property updated 0, failed 1",
                out.getvalue(),
            )
            conn = store.connect(db)
            row = dict(conn.execute("SELECT * FROM crime WHERE geoid = '1'").fetchone())
            self.assertEqual(row["year"], "2023")
            self.assertEqual(row["violent_rate"], 100.0)
            self.assertEqual(row["property_rate"], 500.0)
            self.assertIsNone(store.last_fetch(conn, "fbi", "PA"))
            conn.close()

    def test_fetch_command_writes_crime_rows_for_both_kinds(self):
        import io
        import tempfile
        from contextlib import redirect_stdout
        from pathlib import Path
        from unittest import mock

        from tool import cli, store

        places = [
            {
                "geoid": "1000100", "name": "Alpha city, Delaware", "population": 6000,
                "median_rent": 900.0, "median_income": 50000.0,
            },
            {
                "geoid": "1000200", "name": "Beta town, Delaware", "population": 5000,
                "median_rent": 950.0, "median_income": 50000.0,
            },
            {
                "geoid": "1000300", "name": "Gamma town, Delaware", "population": 4000,
                "median_rent": 1000.0, "median_income": 50000.0,
            },
        ]
        gazetteer = {
            "1000100": (39.0, -75.5, 2.0),
            "1000200": (39.1, -75.6, 2.0),
            "1000300": (39.2, -75.7, 1.5),
        }
        agencies = [
            {
                "ori": "DE0010100", "agency_name": "Alpha Police Department",
                "agency_type": "City", "latitude": 39.0, "longitude": -75.5,
                "counties": "New Castle County",
            },
            {
                "ori": "DE0020100", "agency_name": "Beta Police Department",
                "agency_type": "Town", "latitude": 39.1, "longitude": -75.6,
                "counties": "New Castle County",
            },
            {
                "ori": "DE0030100", "agency_name": "Gamma Police Department",
                "agency_type": "Town", "latitude": 39.2, "longitude": -75.7,
                "counties": "New Castle County",
            },
        ]
        violent_rates = {
            "DE0010100": {
                "violent_crimes": 9, "agency_population": 6000,
                "violent_rate": 150.0, "months_reported": 12,
                "participated_population": 6000,
            },
            "DE0020100": {
                "violent_crimes": 10, "agency_population": 5000,
                "violent_rate": 200.0, "months_reported": 12,
                "participated_population": 5000,
            },
            "DE0030100": {
                "violent_crimes": 10, "agency_population": 4000,
                "violent_rate": 250.0, "months_reported": 12,
                "participated_population": 4000,
            },
        }
        property_rates = {
            "DE0010100": {
                "violent_crimes": 90, "agency_population": 6000,
                "violent_rate": 1125.0, "months_reported": 12,
                "participated_population": 6000,
            },
        }
        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "t.sqlite"
            conn = store.connect(db)
            store.upsert(
                conn,
                "crime",
                [
                    {
                        "geoid": "1000200", "ori": "DE0020100",
                        "agency_name": "Beta Police Department", "agency_type": "Town",
                        "crime_scope": "city", "violent_crimes": 1,
                        "agency_population": 5000, "violent_rate": 10.0, "year": "2023",
                        "months_reported": 12, "participated_population": 5000,
                        "property_crimes": 40, "property_rate": 500.0,
                        "property_months_reported": 12,
                        "property_participated_population": 5000,
                    }
                ],
                ("geoid",),
            )
            conn.close()
            out = io.StringIO()
            with mock.patch.object(
                cli.keys, "require_key", return_value="KEY"
            ), mock.patch.object(
                cli.census, "load_gazetteer", return_value=gazetteer
            ), mock.patch.object(
                cli.census, "fetch_places", return_value=places
            ), mock.patch.object(
                cli.walkability, "fetch_state_block_groups", return_value=[]
            ), mock.patch.object(
                cli.county, "lookup_point",
                return_value={"county_name": "New Castle County", "block_group": None},
            ), mock.patch.object(
                cli.crime, "fetch_agencies", return_value=agencies
            ), mock.patch.object(
                cli.crime, "fetch_violent_many", return_value=violent_rates
            ), mock.patch.object(
                cli.crime, "fetch_property_many", return_value=property_rates
            ), mock.patch.object(
                cli.bea, "fetch_state_rpp", return_value=[]
            ), mock.patch.object(
                cli, "_fetch_extra_sources"
            ), redirect_stdout(out):
                code = cli.main(
                    ["fetch", "--states", "DE", "--db", str(db), "--min-pop", "0"]
                )
            self.assertEqual(code, 0)
            self.assertIn(
                "warning: 2 property agencies failed to fetch for DE", out.getvalue()
            )
            self.assertIn(
                "crime DE: 3 rows, violent 3 agencies, property 1 agencies",
                out.getvalue(),
            )
            conn = store.connect(db)
            alpha = dict(conn.execute("SELECT * FROM crime WHERE geoid = '1000100'").fetchone())
            self.assertEqual(alpha["violent_rate"], 150.0)
            self.assertEqual(alpha["property_rate"], 1125.0)
            self.assertEqual(alpha["property_crimes"], 90)
            self.assertEqual(alpha["year"], "2024")

            beta = dict(conn.execute("SELECT * FROM crime WHERE geoid = '1000200'").fetchone())
            self.assertEqual(beta["violent_rate"], 200.0)
            self.assertEqual(beta["property_rate"], 500.0)
            self.assertEqual(beta["property_crimes"], 40)
            self.assertEqual(beta["property_months_reported"], 12)
            self.assertEqual(beta["year"], "2024")

            gamma = dict(conn.execute("SELECT * FROM crime WHERE geoid = '1000300'").fetchone())
            self.assertEqual(gamma["violent_rate"], 250.0)
            self.assertIsNone(gamma["property_rate"])
            self.assertIsNone(gamma["property_crimes"])
            self.assertIsNotNone(store.last_fetch(conn, "crime", "DE"))
            conn.close()

    def test_fetch_command_keeps_existing_crime_row_when_both_kinds_fail(self):
        import io
        import tempfile
        from contextlib import redirect_stdout
        from pathlib import Path
        from unittest import mock

        from tool import cli, store

        places = [
            {
                "geoid": "1000100", "name": "Alpha city, Delaware", "population": 6000,
                "median_rent": 900.0, "median_income": 50000.0,
            },
            {
                "geoid": "1000200", "name": "Beta town, Delaware", "population": 5000,
                "median_rent": 950.0, "median_income": 50000.0,
            },
        ]
        gazetteer = {"1000100": (39.0, -75.5, 2.0), "1000200": (39.1, -75.6, 2.0)}
        agencies = [
            {
                "ori": "DE0010100", "agency_name": "Alpha Police Department",
                "agency_type": "City", "latitude": 39.0, "longitude": -75.5,
                "counties": "New Castle County",
            },
            {
                "ori": "DE0020100", "agency_name": "Beta Police Department",
                "agency_type": "Town", "latitude": 39.1, "longitude": -75.6,
                "counties": "New Castle County",
            },
        ]
        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "t.sqlite"
            conn = store.connect(db)
            store.upsert(
                conn,
                "crime",
                [
                    {
                        "geoid": "1000100", "ori": "DE0010100",
                        "agency_name": "Alpha Police Department", "agency_type": "City",
                        "crime_scope": "city", "violent_crimes": 1,
                        "agency_population": 6000, "violent_rate": 10.0, "year": "2022",
                        "months_reported": 12, "participated_population": 6000,
                        "property_crimes": 40, "property_rate": 500.0,
                        "property_months_reported": 12,
                        "property_participated_population": 6000,
                    }
                ],
                ("geoid",),
            )
            conn.close()
            out = io.StringIO()
            with mock.patch.object(
                cli.keys, "require_key", return_value="KEY"
            ), mock.patch.object(
                cli.census, "load_gazetteer", return_value=gazetteer
            ), mock.patch.object(
                cli.census, "fetch_places", return_value=places
            ), mock.patch.object(
                cli.walkability, "fetch_state_block_groups", return_value=[]
            ), mock.patch.object(
                cli.county, "lookup_point",
                return_value={"county_name": "New Castle County", "block_group": None},
            ), mock.patch.object(
                cli.crime, "fetch_agencies", return_value=agencies
            ), mock.patch.object(
                cli.crime, "fetch_violent_many", return_value={}
            ), mock.patch.object(
                cli.crime, "fetch_property_many", return_value={}
            ), mock.patch.object(
                cli.bea, "fetch_state_rpp", return_value=[]
            ), mock.patch.object(
                cli, "_fetch_extra_sources"
            ), redirect_stdout(out):
                code = cli.main(
                    ["fetch", "--states", "DE", "--db", str(db), "--min-pop", "0"]
                )
            self.assertEqual(code, 0)
            self.assertIn(
                "crime DE: 0 rows, violent 0 agencies, property 0 agencies",
                out.getvalue(),
            )
            conn = store.connect(db)
            rows = {
                r["geoid"]: dict(r) for r in conn.execute("SELECT * FROM crime")
            }
            self.assertEqual(set(rows), {"1000100"})
            alpha = rows["1000100"]
            self.assertEqual(alpha["year"], "2022")
            self.assertEqual(alpha["ori"], "DE0010100")
            self.assertEqual(alpha["agency_name"], "Alpha Police Department")
            self.assertEqual(alpha["agency_type"], "City")
            self.assertEqual(alpha["crime_scope"], "city")
            self.assertEqual(alpha["violent_rate"], 10.0)
            self.assertEqual(alpha["property_rate"], 500.0)
            self.assertEqual(alpha["property_crimes"], 40)
            conn.close()


class CliConfigAndProviderTests(unittest.TestCase):
    def _seed_full_db(self, path):
        from tool import store

        conn = store.connect(path)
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
                    "land_area_sqmi": 25.0,
                    "median_rent": 1200.0,
                    "median_income": 60000.0,
                    "median_age": 32.5,
                    "acs_year": "2024",
                }
            ],
            ("geoid",),
        )
        store.upsert(
            conn,
            "walkability",
            [
                {
                    "geoid": "4261000",
                    "nat_walk_ind": 1.0,
                    "block_group": "420031001001",
                    "transit_dist_m": 200.0,
                    "transit_freq": 20.0,
                }
            ],
            ("geoid",),
        )
        store.upsert(
            conn,
            "amenities",
            [
                {
                    "geoid": "4261000",
                    "coffee": 5,
                    "food_drink": 10,
                    "shops": 8,
                    "fitness": 2,
                    "parks": 2,
                    "entertainment": 2,
                    "nightlife": 3,
                    "social": 2,
                    "music": 1,
                    "gaming": 1,
                    "tech": 1,
                    "nerd": 1,
                    "essentials": 5,
                    "grocery_walk_m": 400.0,
                    "pharmacy_walk_m": 400.0,
                    "transit_walk_m": 240.0,
                }
            ],
            ("geoid",),
        )
        store.upsert(
            conn,
            "crime",
            [
                {
                    "geoid": "4261000",
                    "ori": "PA0260100",
                    "agency_name": "Pittsburgh Police",
                    "agency_type": "City",
                    "crime_scope": "city",
                    "violent_crimes": 300,
                    "agency_population": 300000,
                    "violent_rate": 100.0,
                    "year": "2024",
                    "months_reported": 12,
                    "participated_population": 300000,
                    "property_crimes": 1200,
                    "property_rate": 400.0,
                    "property_months_reported": 12,
                    "property_participated_population": 300000,
                }
            ],
            ("geoid",),
        )
        store.upsert(
            conn,
            "internet",
            [
                {
                    "geoid": "4261000",
                    "wired_share": 0.95,
                    "fast_share": 0.90,
                    "latency_ms": 25.0,
                    "download_kbps": 300000.0,
                    "upload_kbps": 20000.0,
                    "tests": 500,
                }
            ],
            ("geoid",),
        )
        store.upsert(
            conn,
            "fmr",
            [{"county_fips": "42003", "state": "PA", "fmr_1br": 1146.0, "fmr_2br": 1389.0, "year": "2027"}],
            ("county_fips",),
        )
        store.upsert(
            conn,
            "county_cbsa",
            [
                {
                    "county_fips": "42003",
                    "cbsa_code": "38300",
                    "cbsa_title": "Pittsburgh, PA",
                    "cbsa_type": "Metropolitan Statistical Area",
                }
            ],
            ("county_fips",),
        )
        store.upsert(
            conn,
            "rpp_parts",
            [
                {
                    "geo_fips": "38300",
                    "level": "msa",
                    "name": "Pittsburgh, PA",
                    "goods": 98.0,
                    "utilities": 98.0,
                    "services_other": 98.0,
                    "year": "2024",
                }
            ],
            ("level", "geo_fips"),
        )
        conn.close()

    def _seed_simple_place(self, path):
        from tool import store

        conn = store.connect(path)
        store.upsert(
            conn,
            "places",
            [
                {
                    "geoid": "4219576",
                    "state": "PA",
                    "name": "Dormont borough, Pennsylvania",
                    "lat": 40.39,
                    "lon": -80.03,
                    "population": 8000,
                    "land_area_sqmi": 1.5,
                    "median_rent": 1106.0,
                    "median_income": 60000.0,
                    "median_age": 35.0,
                    "acs_year": "2024",
                }
            ],
            ("geoid",),
        )
        conn.close()

    def test_rank_config_disables_metric_from_total_and_well_roundedness(self):
        import contextlib
        import csv
        import io
        import tempfile
        from pathlib import Path

        from tool import cli, config, score

        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "t.sqlite"
            self._seed_full_db(db)
            config_path = Path(d) / "config.toml"
            config_path.write_text("[weights]\nwalkability = 0\n", encoding="utf-8")
            cfg = config.load_config(config_path)
            out_all = Path(d) / "all.csv"
            out_off = Path(d) / "off.csv"
            args = ["rank", "--states", "PA", "--min-pop", "0", "--wage", "18", "--db", str(db)]
            with contextlib.redirect_stdout(io.StringIO()):
                code_all = cli.main(args + ["--out", str(out_all)])
                code_off = cli.main(args + ["--out", str(out_off), "--config", str(config_path)])
            self.assertEqual(code_all, 0)
            self.assertEqual(code_off, 0)
            with out_all.open(newline="", encoding="utf-8") as handle:
                base = list(csv.DictReader(handle))[0]
            with out_off.open(newline="", encoding="utf-8") as handle:
                got = list(csv.DictReader(handle))[0]
            self.assertEqual(float(base["walkability_score"]), 0.0)
            self.assertEqual(float(base["well_roundedness_score"]), 0.0)
            self.assertGreater(float(got["well_roundedness_score"]), 0.0)
            expected = (
                float(got["well_roundedness_score"]) * cfg.weights["well_roundedness"]
                + float(got["rent_score"]) * cfg.weights["rent"]
                + float(got["crime_score"]) * cfg.weights["crime"]
                + float(got["property_crime_score"]) * cfg.weights["property_crime"]
                + float(got["cost_of_living_score"]) * cfg.weights["cost_of_living"]
                + float(got["commutability_score"]) * cfg.weights["commutability"]
                + float(got["internet_score"]) * cfg.weights["internet"]
                + float(got["amenities_score"]) * cfg.weights["amenities"]
                + float(got["demographics_score"]) * cfg.weights["demographics"]
            )
            self.assertAlmostEqual(float(got["total_score"]), expected, delta=0.2)
            self.assertGreater(float(got["total_score"]), float(base["total_score"]))

    def test_rank_missing_disabled_metric_is_not_partial(self):
        from tool import cli, score

        weights = dict(score.DEFAULT_WEIGHTS)
        weights["crime"] = 0.0
        place = dict(PITTSBURGH, violent_rate=None, crime_web_rate=None)
        rows = cli.build_rank_rows(
            [place], wage=18, hours=40, rent_share=0.30, weights=weights
        )
        self.assertFalse(rows[0]["partial"])

    def test_rank_scoring_params_from_config_change_score(self):
        import tempfile
        from pathlib import Path

        from tool import cli, config

        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "config.toml"
            path.write_text(
                "[scoring]\ncrime_rate_plateau = 50\ncrime_rate_ceiling = 150\n",
                encoding="utf-8",
            )
            cfg = config.load_config(path)
        place = dict(PITTSBURGH, violent_rate=100.0)
        default = cli.build_rank_rows([place], 18, 40, 0.30)[0]
        got = cli.build_rank_rows([place], 18, 40, 0.30, params=cfg.params)[0]
        self.assertEqual(default["crime_score"], 100.0)
        self.assertAlmostEqual(got["crime_score"], 50.0, places=1)

    def test_verify_crime_file_provider_from_config(self):
        import io
        import json
        import tempfile
        from contextlib import redirect_stdout
        from pathlib import Path
        from unittest import mock

        from tool import cli, store

        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "t.sqlite"
            self._seed_simple_place(db)
            lookup = Path(d) / "lookup.json"
            lookup.write_text(
                json.dumps(
                    [
                        {
                            "geoid": "4219576",
                            "year": "2024",
                            "violent_crimes": 8,
                            "violent_population": 8000,
                            "property_rate_per_100k": 500.0,
                            "status": "ok",
                        }
                    ]
                ),
                encoding="utf-8",
            )
            config_path = Path(d) / "config.toml"
            config_path.write_text(
                '[crime_web]\nprovider = "file"\nfile = "lookup.json"\n', encoding="utf-8"
            )
            out = io.StringIO()
            with mock.patch.object(
                cli.shutil, "which", side_effect=AssertionError("no pi lookup")
            ), mock.patch.object(
                cli.crime_web, "lookup_place", side_effect=AssertionError("no pi lookup")
            ), redirect_stdout(out):
                code = cli.main(
                    [
                        "verify-crime", "--states", "PA", "--db", str(db),
                        "--min-pop", "0", "--year", "2024", "--config", str(config_path),
                    ]
                )
            self.assertEqual(code, 0)
            self.assertIn("crime web: fetched 1, failed 0, skipped 0, ok 1, no_data 0", out.getvalue())
            conn = store.connect(db)
            row = dict(conn.execute("SELECT * FROM crime_web WHERE geoid = '4219576'").fetchone())
            self.assertEqual(row["rate_per_100k"], 100.0)
            self.assertEqual(row["property_rate_per_100k"], 500.0)
            self.assertEqual(row["status"], "ok")
            conn.close()

    def test_verify_crime_command_provider(self):
        import io
        import sys
        import tempfile
        from contextlib import redirect_stdout
        from pathlib import Path

        from tool import cli, store

        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "t.sqlite"
            self._seed_simple_place(db)
            script = Path(d) / "lookup.py"
            script.write_text(
                "import json, sys\n"
                "print(json.dumps({'violent_rate_per_100k': float(sys.argv[1]), "
                "'violent_source_name': sys.argv[2]}))\n",
                encoding="utf-8",
            )
            command = f'"{sys.executable}" "{script}" 250 {{geoid}}'
            out = io.StringIO()
            with redirect_stdout(out):
                code = cli.main(
                    [
                        "verify-crime", "--states", "PA", "--db", str(db),
                        "--min-pop", "0", "--provider", "command", "--command", command,
                    ]
                )
            self.assertEqual(code, 0)
            conn = store.connect(db)
            row = dict(conn.execute("SELECT * FROM crime_web WHERE geoid = '4219576'").fetchone())
            self.assertEqual(row["rate_per_100k"], 250.0)
            self.assertEqual(row["source_name"], "4219576")
            conn.close()

    def test_verify_crime_missing_lookup_file_skips_without_pi(self):
        import io
        import tempfile
        from contextlib import redirect_stdout
        from pathlib import Path
        from unittest import mock

        from tool import cli, store

        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "t.sqlite"
            self._seed_simple_place(db)
            missing = Path(d) / "missing.json"
            out = io.StringIO()
            with mock.patch.object(
                cli.shutil, "which", side_effect=AssertionError("no pi lookup")
            ), redirect_stdout(out):
                code = cli.main(
                    [
                        "verify-crime", "--states", "PA", "--db", str(db),
                        "--min-pop", "0", "--lookup-file", str(missing),
                    ]
                )
            self.assertEqual(code, 0)
            self.assertIn("crime web: lookup file not found:", out.getvalue())
            conn = store.connect(db)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM crime_web").fetchone()[0], 0)
            conn.close()

    def test_verify_crime_provider_none_skips(self):
        import io
        import tempfile
        from contextlib import redirect_stdout
        from pathlib import Path

        from tool import cli

        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "t.sqlite"
            self._seed_simple_place(db)
            out = io.StringIO()
            with redirect_stdout(out):
                code = cli.main(
                    [
                        "verify-crime", "--states", "PA", "--db", str(db),
                        "--min-pop", "0", "--provider", "none",
                    ]
                )
            self.assertEqual(code, 0)
            self.assertIn("crime web: provider is none", out.getvalue())

    def test_missing_config_file_exits_one(self):
        import io
        import tempfile
        from contextlib import redirect_stderr
        from pathlib import Path

        from tool import cli

        with tempfile.TemporaryDirectory() as d:
            err = io.StringIO()
            with redirect_stderr(err):
                code = cli.main(
                    [
                        "rank", "--states", "PA", "--db", str(Path(d) / "t.sqlite"),
                        "--config", str(Path(d) / "missing.toml"),
                    ]
                )
            self.assertEqual(code, 1)
            self.assertIn("config file not found", err.getvalue())


class CliHardeningTests(unittest.TestCase):
    def _seed_place(self, conn, store, geoid="4219576", name="Dormont borough, Pennsylvania", state="PA", population=8000):
        store.upsert(
            conn,
            "places",
            [{
                "geoid": geoid, "state": state, "name": name, "lat": 40.39, "lon": -80.03,
                "population": population, "median_rent": 1106.0, "median_income": 60000.0, "acs_year": "2024",
            }],
            ("geoid",),
        )

    def test_min_pop_default_is_zero_for_all_commands(self):
        from unittest import mock
        from tool import cli

        cases = [
            ("cmd_fetch", ["fetch", "--states", "PA"]),
            ("cmd_rank", ["rank", "--states", "PA"]),
            ("cmd_rent", ["rent", "--states", "PA"]),
            ("cmd_verify_crime", ["verify-crime", "--states", "PA"]),
        ]
        for attr, argv in cases:
            with self.subTest(command=argv[0]):
                with mock.patch.object(cli, attr, return_value=0) as func:
                    code = cli.main(argv)
                self.assertEqual(code, 0)
                self.assertEqual(func.call_args.args[0].min_pop, 0)

    def test_states_default_when_option_omitted(self):
        from unittest import mock
        from tool import cli, states

        cases = [
            ("cmd_fetch", ["fetch"]),
            ("cmd_internet", ["internet"]),
            ("cmd_access", ["access"]),
            ("cmd_rank", ["rank"]),
            ("cmd_rent", ["rent"]),
            ("cmd_verify_crime", ["verify-crime"]),
            ("cmd_refresh_crime", ["refresh-crime"]),
        ]
        for attr, argv in cases:
            with self.subTest(command=argv[0]):
                with mock.patch.object(cli, attr, return_value=0) as func:
                    code = cli.main(argv)
                self.assertEqual(code, 0)
                self.assertEqual(func.call_args.args[0].states, states.DEFAULT_STATES_TEXT)

    def test_validation_errors_exit_two(self):
        import contextlib
        import io
        from tool import cli

        cases = [
            ["rank", "--states", "ZZ", "--db", "/tmp/x.sqlite"],
            ["rank", "--states", "PA", "--wage", "0", "--db", "/tmp/x.sqlite"],
            ["rank", "--states", "PA", "--wage", "nan", "--db", "/tmp/x.sqlite"],
            ["rank", "--states", "PA", "--hours", "0", "--db", "/tmp/x.sqlite"],
            ["rank", "--states", "PA", "--rent-share", "1", "--db", "/tmp/x.sqlite"],
            ["rank", "--states", "PA", "--min-pop", "-1", "--db", "/tmp/x.sqlite"],
            ["rent", "--states", "PA", "--top", "-1", "--db", "/tmp/x.sqlite"],
            ["rent", "--states", "PA", "--max-age", "-1", "--db", "/tmp/x.sqlite"],
            ["rent", "--states", "PA", "--max-cost", "-1", "--db", "/tmp/x.sqlite"],
            ["verify-crime", "--states", "PA", "--timeout", "0", "--db", "/tmp/x.sqlite"],
            ["verify-crime", "--states", "PA", "--year", "0", "--db", "/tmp/x.sqlite"],
            ["refresh-crime", "--states", "PA", "--year", "0", "--db", "/tmp/x.sqlite"],
            ["fetch", "--states", "PA", "--crime-year", "0", "--db", "/tmp/x.sqlite"],
            ["internet", "--states", "PA", "--ookla-date", "not-a-date", "--db", "/tmp/x.sqlite"],
            ["fetch", "--states", "PA,,DE", "--db", "/tmp/x.sqlite"],
            ["rank", "--states", "", "--db", "/tmp/x.sqlite"],
        ]
        for args in cases:
            with self.subTest(args=args):
                err = io.StringIO()
                with contextlib.redirect_stderr(err):
                    code = cli.main(args)
                self.assertEqual(code, 2)
                self.assertIn("error:", err.getvalue())

    def test_rent_max_cost_stops_before_key_and_fetch(self):
        import contextlib
        import io
        import tempfile
        from pathlib import Path
        from unittest import mock
        from tool import cli, store

        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "t.sqlite"
            conn = store.connect(db)
            self._seed_place(conn, store)
            conn.close()
            err = io.StringIO()
            with mock.patch.object(cli.keys, "require_key", side_effect=AssertionError("no key")), mock.patch.object(
                cli.zillow, "fetch_place_rentals", side_effect=AssertionError("no call")
            ), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                code = cli.main(
                    ["rent", "--states", "PA", "--db", str(db), "--min-pop", "0", "--max-cost", "0.001"]
                )
            self.assertEqual(code, 1)
            self.assertIn("exceeds --max-cost", err.getvalue())

    def test_rent_deduplicates_same_search_name(self):
        import contextlib
        import io
        import tempfile
        from pathlib import Path
        from unittest import mock
        from tool import cli, store

        items = [{"_type": "property", "bedrooms": 1, "price": {"value": 800}, "url": "https://z/800"}]
        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "t.sqlite"
            conn = store.connect(db)
            self._seed_place(conn, store, geoid="1", name="Dormont borough, Pennsylvania")
            self._seed_place(conn, store, geoid="2", name="Dormont city, Pennsylvania")
            conn.close()
            out = io.StringIO()
            with mock.patch.object(cli.keys, "require_key", return_value="APIFYKEY"), mock.patch.object(
                cli.zillow, "fetch_place_rentals", return_value=items
            ) as fetch, contextlib.redirect_stdout(out):
                code = cli.main(
                    ["rent", "--states", "PA", "--db", str(db), "--min-pop", "0", "--dry-run"]
                )
            self.assertEqual(code, 0)
            self.assertIn("plan: 2 places, skipped 0, max 8 results, estimate $0.0072", out.getvalue())
            with mock.patch.object(cli.keys, "require_key", return_value="APIFYKEY"), mock.patch.object(
                cli.zillow, "fetch_place_rentals", return_value=items
            ) as fetch, contextlib.redirect_stdout(out):
                code = cli.main(["rent", "--states", "PA", "--db", str(db), "--min-pop", "0"])
            self.assertEqual(code, 0)
            self.assertEqual(fetch.call_count, 1)
            self.assertIn("zillow: fetched 2, failed 0, skipped 0, results 1, cost $0.0009", out.getvalue())
            conn = store.connect(db)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM zillow_rent").fetchone()[0], 2)
            conn.close()

    def test_verify_crime_commits_each_place_before_others_finish(self):
        import contextlib
        import io
        import tempfile
        import threading
        from contextlib import contextmanager
        from pathlib import Path
        from unittest import mock
        from tool import cli, store

        observed = {}
        committed = threading.Event()

        class FakeProvider:
            mode = "command"

            def lookup(self, geoid, *args, **kwargs):
                result = {
                    "violent_crimes": 8, "violent_population": 8000,
                    "violent_rate_per_100k": 100.0, "violent_scope": "city",
                    "violent_source_name": "PD", "violent_source_url": "https://x",
                    "property_crimes": None, "property_population": None,
                    "property_rate_per_100k": None, "property_scope": None,
                    "property_source_name": None, "property_source_url": None,
                    "notes": "", "status": "ok",
                }
                if geoid == "1":
                    return result
                committed.wait(3)
                import sqlite3
                conn = sqlite3.connect(str(db))
                observed["rows"] = conn.execute(
                    "SELECT COUNT(*) FROM crime_web WHERE geoid = '1'"
                ).fetchone()[0]
                conn.close()
                return {**result, "status": "no_data", "violent_rate_per_100k": None}

        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "t.sqlite"
            conn = store.connect(db)
            self._seed_place(conn, store, geoid="1", name="Dormont borough, Pennsylvania")
            self._seed_place(conn, store, geoid="2", name="Swissvale borough, Pennsylvania")
            conn.close()
            original = store.transaction

            @contextmanager
            def tracked(connection):
                with original(connection):
                    yield connection
                committed.set()

            out = io.StringIO()
            with mock.patch.object(cli.crime_web, "build_provider", return_value=FakeProvider()), mock.patch.object(
                cli.store, "transaction", side_effect=tracked
            ), contextlib.redirect_stdout(out):
                code = cli.main(
                    ["verify-crime", "--states", "PA", "--db", str(db), "--min-pop", "0", "--provider", "command"]
                )
            self.assertEqual(code, 0)
            self.assertEqual(observed.get("rows"), 1)
            conn = store.connect(db)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM crime_web").fetchone()[0], 2)
            conn.close()

    def test_fetch_warns_when_geocoder_fails(self):
        import contextlib
        import io
        import tempfile
        from pathlib import Path
        from unittest import mock
        from tool import cli, store

        places = [{"geoid": "1000100", "name": "Alpha city, Delaware", "population": 6000,
                   "median_rent": 900.0, "median_income": 50000.0, "median_age": 35.0}]
        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "t.sqlite"
            out = io.StringIO()
            with mock.patch.object(cli.keys, "require_key", return_value="KEY"), mock.patch.object(
                cli.census, "load_gazetteer", return_value={"1000100": (39.0, -75.5, 2.0)}
            ), mock.patch.object(
                cli.census, "fetch_places", return_value=places
            ), mock.patch.object(
                cli.crime, "fetch_agencies", return_value=[]
            ), mock.patch.object(
                cli.walkability, "fetch_state_block_groups", return_value=[]
            ), mock.patch.object(
                cli.county, "lookup_point", side_effect=RuntimeError("geocoder down")
            ), mock.patch.object(
                cli.bea, "fetch_state_rpp", return_value=[]
            ), mock.patch.object(cli, "_fetch_extra_sources"), contextlib.redirect_stdout(out):
                code = cli.main(["fetch", "--states", "DE", "--db", str(db), "--min-pop", "0"])
            self.assertEqual(code, 0)
            self.assertIn("warning: census geocoder failed for 1 places in DE", out.getvalue())
            conn = store.connect(db)
            self.assertEqual(store.last_fetch(conn, "census", "DE") is not None, True)
            self.assertIsNone(store.last_fetch(conn, "walkability", "DE"))
            self.assertIsNone(store.last_fetch(conn, "crime", "DE"))
            conn.close()

    def test_fetch_does_not_log_empty_sources(self):
        import contextlib
        import io
        import tempfile
        from pathlib import Path
        from unittest import mock
        from tool import cli, store

        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "t.sqlite"
            out = io.StringIO()
            with mock.patch.object(cli.keys, "require_key", return_value="KEY"), mock.patch.object(
                cli.census, "load_gazetteer", return_value={}
            ), mock.patch.object(
                cli.census, "fetch_places", return_value=[]
            ), mock.patch.object(
                cli.walkability, "fetch_state_block_groups", return_value=[]
            ), mock.patch.object(
                cli.bea, "fetch_state_rpp", return_value=[]
            ), mock.patch.object(cli, "_fetch_extra_sources"), contextlib.redirect_stdout(out):
                code = cli.main(["fetch", "--states", "DE", "--db", str(db), "--min-pop", "0"])
            self.assertEqual(code, 0)
            conn = store.connect(db)
            self.assertIsNone(store.last_fetch(conn, "census", "DE"))
            self.assertIsNone(store.last_fetch(conn, "bea", "states"))
            conn.close()

    def test_extra_sources_scopes_bea_parts_to_requested_states(self):
        import tempfile
        from pathlib import Path
        from unittest import mock
        from tool import cli, keys, store

        with tempfile.TemporaryDirectory() as d:
            conn = store.connect(Path(d) / "t.sqlite")
            with mock.patch.object(cli.keys, "require_key", side_effect=keys.MissingKeyError("no HUD")), mock.patch.object(
                cli.cbsa, "fetch_counties", return_value=[]
            ), mock.patch.object(
                cli.bea, "fetch_rpp_parts", return_value=[]
            ) as parts:
                cli._fetch_extra_sources(conn, ["PA"], "BEAKEY", Path(d) / "x.xlsx", "2026-12-27")
            parts.assert_called_once_with("BEAKEY", ["42"])
            self.assertIsNone(store.last_fetch(conn, "rpp_parts", "us"))
            conn.close()

    def test_crime_row_preserves_population_when_property_lacks_it(self):
        from tool.cli import _crime_row

        existing = {"geoid": "1", "agency_population": 5000, "violent_rate": 10.0}
        prop = {"violent_crimes": 40, "agency_population": None,
                "violent_rate": 500.0, "months_reported": 12,
                "participated_population": 5000}
        agency = {"ori": "PA0260100", "agency_name": "Dormont Police",
                  "agency_type": "Borough", "crime_scope": "city"}
        row = _crime_row(existing, {"geoid": "1"}, agency, 2024, None, prop)
        self.assertEqual(row["agency_population"], 5000)

    def test_places_home_controls_default_database(self):
        import contextlib
        import io
        import os
        import tempfile
        from pathlib import Path
        from unittest import mock
        from tool import cli, store

        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "data" / "places.sqlite"
            conn = store.connect(db)
            self._seed_place(conn, store)
            conn.close()
            with mock.patch.dict(os.environ, {"PLACES_HOME": d}, clear=False), contextlib.redirect_stdout(io.StringIO()):
                code = cli.main(["rank", "--states", "PA", "--min-pop", "0"])
            self.assertEqual(code, 0)
            with tempfile.TemporaryDirectory() as empty:
                err = io.StringIO()
                with mock.patch.dict(os.environ, {"PLACES_HOME": empty}, clear=False), contextlib.redirect_stderr(err):
                    code = cli.main(["rank", "--states", "PA", "--min-pop", "0"])
                self.assertEqual(code, 1)
                self.assertIn("database not found", err.getvalue())
