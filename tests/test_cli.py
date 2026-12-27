import unittest

from tool.report import COLUMNS, format_table

PITTSBURGH = {
    "geoid": "4261000",
    "name": "Pittsburgh city, Pennsylvania",
    "state": "PA",
    "population": 300000,
    "median_rent": 1200.0,
    "median_income": 60000.0,
    "lat": 40.44,
    "lon": -80.0,
    "nat_walk_ind": 16.3,
    "violent_rate": 100.0,
    "crime_scope": "city",
    "acs_year": "2024",
    "crime_year": "2024",
}


class CliTests(unittest.TestCase):
    def test_rank_rows_have_all_report_columns(self):
        from tool.cli import build_rank_rows

        rows = build_rank_rows([PITTSBURGH], wage=18, hours=40, rent_share=0.30)
        self.assertEqual(set(rows[0].keys()), set(COLUMNS))
        r = rows[0]
        self.assertAlmostEqual(r["walkability_score"], (16.3 - 1) / 19 * 100, places=1)
        self.assertAlmostEqual(r["crime_score"], 60.0, places=1)
        self.assertAlmostEqual(r["rent_score"], 100 * (1 - 1200 / (2 * 936)), places=1)
        expected = (
            0.14 * r["walkability_score"]
            + 0.20 * r["crime_score"]
            + 0.30 * r["rent_score"]
        ) / 0.64
        self.assertAlmostEqual(r["total_score"], round(expected, 2), places=1)
        self.assertFalse(r["partial"])

    def test_rank_keeps_row_with_missing_crime_and_renormalizes(self):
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

    def test_rank_ignores_missing_zero_weight_coast(self):
        from tool.cli import build_rank_rows

        place = dict(PITTSBURGH, geoid="2", name="No Point town, Georgia", lat=None, lon=None)
        rows = build_rank_rows([place], wage=18, hours=40, rent_share=0.30)
        self.assertFalse(rows[0]["partial"])
        self.assertIsNone(rows[0]["coast_score"])

    def test_format_table_aligns_columns(self):
        out = format_table([{"name": "A", "total_score": 50.0}], ["name", "total_score"])
        self.assertIn("A", out)
        self.assertIn("50.0", out)
