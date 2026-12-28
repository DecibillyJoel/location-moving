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

    def test_property_crime_score_endpoints(self):
        self.assertAlmostEqual(score.property_crime_score(0), 100.0)
        self.assertAlmostEqual(score.property_crime_score(800), 50.0)
        self.assertAlmostEqual(score.property_crime_score(1600), 0.0)
        self.assertAlmostEqual(score.property_crime_score(5000), 0.0)

    def test_rent_score(self):
        self.assertAlmostEqual(score.rent_score(0, 936), 100.0)
        self.assertAlmostEqual(score.rent_score(500, 936), 100.0)
        self.assertAlmostEqual(score.rent_score(936, 936), 100.0)
        self.assertAlmostEqual(score.rent_score(1248, 936), 50.0)
        self.assertAlmostEqual(score.rent_score(1560, 936), 0.0)
        self.assertAlmostEqual(score.rent_score(1872, 936), 0.0)

    def test_coast_score(self):
        self.assertAlmostEqual(score.coast_score(0), 100.0)
        self.assertAlmostEqual(score.coast_score(500), 50.0)
        self.assertAlmostEqual(score.coast_score(1000), 0.0)
        self.assertAlmostEqual(score.coast_score(4000), 0.0)

    def test_total_score_is_weighted_sum(self):
        w = score.DEFAULT_WEIGHTS
        got = score.total_score(
            {
                "walkability": 100,
                "amenities": 0,
                "commutability": 0,
                "cost_of_living": 0,
                "crime": 0,
                "property_crime": 0,
                "rent": 50,
                "internet": 0,
                "coast": 100,
                "well_roundedness": 20,
            }
        )
        expected = (
            100 * w["walkability"]
            + 50 * w["rent"]
            + 100 * w["coast"]
            + 20 * w["well_roundedness"]
        )
        self.assertAlmostEqual(got, expected)

    def test_rent_cap_for(self):
        self.assertAlmostEqual(score.rent_cap_for(18), 936.0)

    def test_available_total_renormalizes_missing_metric(self):
        w = score.DEFAULT_WEIGHTS
        got = score.available_total({"walkability": 100, "crime": None, "rent": 50, "coast": 100})
        expected = (100 * w["walkability"] + 50 * w["rent"]) / (
            w["walkability"] + w["rent"] + w["coast"]
        )
        self.assertAlmostEqual(got, expected)

    def test_default_weights(self):
        self.assertEqual(
            score.DEFAULT_WEIGHTS,
            {
                "well_roundedness": 0.5,
                "walkability": 0.020576,
                "amenities": 0.026749,
                "commutability": 0.080247,
                "cost_of_living": 0.080247,
                "crime": 0.088477,
                "property_crime": 0.088477,
                "rent": 0.053498,
                "internet": 0.061728,
                "coast": 0.0,
            },
        )

    def test_weights_sum_and_property_equals_violent(self):
        self.assertAlmostEqual(sum(score.DEFAULT_WEIGHTS.values()), 1.0, places=5)
        self.assertEqual(
            score.DEFAULT_WEIGHTS["property_crime"], score.DEFAULT_WEIGHTS["crime"]
        )
        self.assertEqual(score.DEFAULT_WEIGHTS["well_roundedness"], 0.5)

    def test_well_roundedness_is_lowest_present_weighted_score(self):
        scores = {
            "walkability": 80,
            "amenities": 40,
            "coast": 10,
            "crime": None,
            "property_crime": None,
            "well_roundedness": 99,
        }
        self.assertAlmostEqual(score.well_roundedness_score(scores), 40.0)
        scores = {
            "walkability": 80,
            "amenities": 40,
            "coast": 10,
            "crime": 55,
            "property_crime": 30,
            "well_roundedness": 99,
        }
        self.assertAlmostEqual(score.well_roundedness_score(scores), 30.0)
        scores["crime"] = 25
        self.assertAlmostEqual(score.well_roundedness_score(scores), 25.0)
        self.assertIsNone(score.well_roundedness_score({"coast": 10, "crime": None}))

    def test_internet_score_all_parts_max(self):
        self.assertAlmostEqual(score.internet_score(1.0, 1.0, 20.0, 1000), 100.0)

    def test_internet_score_renormalizes_missing_parts(self):
        self.assertAlmostEqual(score.internet_score(0.8, 0.6, None, None), 70.0)

    def test_internet_score_none_when_all_missing(self):
        self.assertIsNone(score.internet_score(None, None, None, None))

    def test_internet_score_latency_and_tests(self):
        self.assertAlmostEqual(score.internet_score(0.5, 0.0, 50.0, 0), 27.5)

    def test_internet_score_clamps(self):
        self.assertAlmostEqual(score.internet_score(1.5, 1.0, 5.0, 5000), 100.0)
        self.assertAlmostEqual(score.internet_score(0.0, 0.0, 100.0, 0), 0.0)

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
