import unittest

from tool import score


class ScoreTests(unittest.TestCase):
    def test_walkability_score_endpoints(self):
        self.assertAlmostEqual(score.walkability_score(1), 0.0)
        self.assertAlmostEqual(score.walkability_score(20), 100.0)
        self.assertAlmostEqual(score.walkability_score(10.5), 50.0)

    def test_crime_score_clamps(self):
        self.assertAlmostEqual(score.crime_score(0), 100.0)
        self.assertAlmostEqual(score.crime_score(400), 50.0)
        self.assertAlmostEqual(score.crime_score(800), 0.0)
        self.assertAlmostEqual(score.crime_score(5000), 0.0)

    def test_rent_score(self):
        self.assertAlmostEqual(score.rent_score(0, 936), 100.0)
        self.assertAlmostEqual(score.rent_score(936, 936), 50.0)
        self.assertAlmostEqual(score.rent_score(1872, 936), 0.0)

    def test_coast_score(self):
        self.assertAlmostEqual(score.coast_score(0), 100.0)
        self.assertAlmostEqual(score.coast_score(500), 50.0)
        self.assertAlmostEqual(score.coast_score(1000), 0.0)
        self.assertAlmostEqual(score.coast_score(4000), 0.0)

    def test_total_score_is_weighted_sum(self):
        self.assertAlmostEqual(
            score.total_score({"walkability": 100, "crime": 0, "rent": 50, "coast": 100}), 57.5
        )

    def test_rent_cap_for(self):
        self.assertAlmostEqual(score.rent_cap_for(18), 936.0)

    def test_available_total_renormalizes_missing_metric(self):
        got = score.available_total({"walkability": 100, "crime": None, "rent": 50, "coast": 100})
        self.assertAlmostEqual(got, (35 + 12.5 + 10) / 0.70)
