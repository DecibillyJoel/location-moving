import unittest

from tool import score


class ScoreTests(unittest.TestCase):
    def test_walkability_score_endpoints(self):
        self.assertAlmostEqual(score.walkability_score(1), 0.0)
        self.assertAlmostEqual(score.walkability_score(20), 100.0)
        self.assertAlmostEqual(score.walkability_score(10.5), 50.0)

    def test_crime_score_clamps(self):
        self.assertAlmostEqual(score.crime_score(0), 100.0)
        self.assertAlmostEqual(score.crime_score(125), 50.0)
        self.assertAlmostEqual(score.crime_score(250), 0.0)
        self.assertAlmostEqual(score.crime_score(5000), 0.0)

    def test_rent_score(self):
        self.assertAlmostEqual(score.rent_score(0, 936), 100.0)
        self.assertAlmostEqual(score.rent_score(468, 936), 50.0)
        self.assertAlmostEqual(score.rent_score(936, 936), 0.0)
        self.assertAlmostEqual(score.rent_score(1872, 936), 0.0)

    def test_coast_score(self):
        self.assertAlmostEqual(score.coast_score(0), 100.0)
        self.assertAlmostEqual(score.coast_score(500), 50.0)
        self.assertAlmostEqual(score.coast_score(1000), 0.0)
        self.assertAlmostEqual(score.coast_score(4000), 0.0)

    def test_total_score_is_weighted_sum(self):
        self.assertAlmostEqual(
            score.total_score(
                {
                    "walkability": 100,
                    "amenities": 0,
                    "commutability": 0,
                    "cost_of_living": 0,
                    "crime": 0,
                    "rent": 50,
                    "coast": 100,
                }
            ),
            24.5,
        )

    def test_rent_cap_for(self):
        self.assertAlmostEqual(score.rent_cap_for(18), 936.0)

    def test_available_total_renormalizes_missing_metric(self):
        got = score.available_total({"walkability": 100, "crime": None, "rent": 50, "coast": 100})
        self.assertAlmostEqual(got, (12 + 12.5) / 0.37)

    def test_default_weights(self):
        self.assertEqual(
            score.DEFAULT_WEIGHTS,
            {
                "walkability": 0.12,
                "amenities": 0.15,
                "commutability": 0.15,
                "cost_of_living": 0.15,
                "crime": 0.18,
                "rent": 0.25,
                "coast": 0.0,
            },
        )

    def test_amenity_score_reaches_100_at_targets(self):
        counts = {"coffee": 5, "food_drink": 10, "shops": 8, "fitness": 2, "parks": 2, "entertainment": 2}
        self.assertAlmostEqual(score.amenity_score(counts), 100.0)

    def test_amenity_score_zero_and_partial(self):
        self.assertAlmostEqual(score.amenity_score({}), 0.0)
        self.assertAlmostEqual(score.amenity_score({"coffee": 5}), 100.0 / 6)

    def test_commutability_score_all_parts(self):
        got = score.commutability_score(400.0, 400.0, 240.0, 5, 20.0)
        self.assertAlmostEqual(got, 100.0)
        self.assertAlmostEqual(
            score.commutability_score(800.0, 1600.0, 720.0, 2, 10.0),
            (30 * (100 * (20 - 10) / 15) + 15 * 0 + 20 * 40 + 15 * 50 + 20 * 50) / 100,
        )

    def test_commutability_walk_none_scores_zero(self):
        got = score.commutability_score(None, 400.0, 240.0, 5, 20.0)
        self.assertAlmostEqual(got, 70.0)

    def test_commutability_drops_missing_transit_freq(self):
        got = score.commutability_score(400.0, 400.0, 240.0, 5, None)
        self.assertAlmostEqual(got, 100.0)

    def test_commutability_none_when_all_missing(self):
        self.assertIsNone(score.commutability_score(None, None, None, None, None))

    def test_commutability_drops_missing_essentials(self):
        got = score.commutability_score(400.0, 400.0, 240.0, None, 20.0)
        self.assertAlmostEqual(got, 100.0)

    def test_cost_of_living_score_endpoints(self):
        self.assertAlmostEqual(score.cost_of_living_score(80), 100.0)
        self.assertAlmostEqual(score.cost_of_living_score(100), 50.0)
        self.assertAlmostEqual(score.cost_of_living_score(120), 0.0)
        self.assertAlmostEqual(score.cost_of_living_score(70), 100.0)
        self.assertAlmostEqual(score.cost_of_living_score(130), 0.0)
