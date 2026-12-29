import unittest

from tool import score


class ScoreTests(unittest.TestCase):
    def test_walkability_score_endpoints(self):
        self.assertAlmostEqual(score.walkability_score(1), 0.0)
        self.assertAlmostEqual(score.walkability_score(20), 100.0)
        self.assertAlmostEqual(score.walkability_score(10.5), 50.0)

    def test_crime_score_clamps(self):
        self.assertAlmostEqual(score.crime_score(0), 100.0)
        self.assertAlmostEqual(score.crime_score(150), 100.0)
        self.assertAlmostEqual(score.crime_score(237.5), 50.0)
        self.assertAlmostEqual(score.crime_score(325), 0.0)
        self.assertAlmostEqual(score.crime_score(5000), 0.0)

    def test_property_crime_score_endpoints(self):
        self.assertAlmostEqual(score.property_crime_score(0), 100.0)
        self.assertAlmostEqual(score.property_crime_score(750), 100.0)
        self.assertAlmostEqual(score.property_crime_score(1200), 50.0)
        self.assertAlmostEqual(score.property_crime_score(1650), 0.0)
        self.assertAlmostEqual(score.property_crime_score(5000), 0.0)

    def test_rent_score(self):
        self.assertAlmostEqual(score.rent_score(0, 936), 100.0)
        self.assertAlmostEqual(score.rent_score(500, 936), 100.0)
        self.assertAlmostEqual(score.rent_score(936, 936), 100.0)
        self.assertAlmostEqual(score.rent_score(1248, 936), 50.0)
        self.assertAlmostEqual(score.rent_score(1560, 936), 0.0)
        self.assertAlmostEqual(score.rent_score(1872, 936), 0.0)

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
                "demographics": 0,
                "well_roundedness": 20,
            }
        )
        expected = (
            100 * w["walkability"]
            + 50 * w["rent"]
            + 20 * w["well_roundedness"]
        )
        self.assertAlmostEqual(got, expected)

    def test_rent_cap_for(self):
        self.assertAlmostEqual(score.rent_cap_for(18), 936.0)

    def test_available_total_treats_missing_as_zero(self):
        w = score.DEFAULT_WEIGHTS
        got = score.available_total({"walkability": 100, "crime": None, "rent": 50})
        expected = 100 * w["walkability"] + 50 * w["rent"]
        self.assertAlmostEqual(got, expected)

    def test_default_weights(self):
        self.assertEqual(
            score.DEFAULT_WEIGHTS,
            {
                "well_roundedness": 0.20,
                "walkability": 0.0125,
                "amenities": 0.0125,
                "commutability": 0.05,
                "cost_of_living": 0.20,
                "crime": 0.20,
                "property_crime": 0.10,
                "rent": 0.20,
                "internet": 0.0125,
                "demographics": 0.0125,
            },
        )

    def test_weights_sum_and_target_weights(self):
        self.assertAlmostEqual(sum(score.DEFAULT_WEIGHTS.values()), 1.0, places=5)
        self.assertEqual(score.DEFAULT_WEIGHTS["well_roundedness"], 0.20)
        self.assertEqual(score.DEFAULT_WEIGHTS["rent"], 0.20)
        self.assertEqual(score.DEFAULT_WEIGHTS["cost_of_living"], 0.20)
        self.assertEqual(score.DEFAULT_WEIGHTS["crime"], 0.20)
        self.assertEqual(score.DEFAULT_WEIGHTS["property_crime"], 0.10)
        self.assertEqual(score.DEFAULT_WEIGHTS["commutability"], 0.05)
        self.assertEqual(score.DEFAULT_WEIGHTS["demographics"], 0.0125)

    def test_disabled_metric_is_excluded_from_total_and_well_roundedness(self):
        weights = dict(score.DEFAULT_WEIGHTS)
        weights["crime"] = 0.0
        scores = {key: 100.0 for key in weights if key != "well_roundedness"}
        scores["crime"] = 0.0
        scores["well_roundedness"] = 100.0
        self.assertAlmostEqual(score.well_roundedness_score(scores, weights), 100.0)
        expected = sum(scores[key] * weight for key, weight in weights.items() if weight > 0)
        self.assertAlmostEqual(score.total_score(scores, weights), expected)
        self.assertAlmostEqual(score.available_total(scores, weights), expected)

    def test_total_score_ignores_disabled_missing_metric(self):
        weights = dict(score.DEFAULT_WEIGHTS)
        weights["crime"] = 0.0
        got = score.available_total({"rent": 50.0}, weights)
        self.assertAlmostEqual(got, 50.0 * weights["rent"])

    def test_well_roundedness_is_lowest_weighted_score(self):
        scores = {
            "walkability": 80,
            "amenities": 40,
            "commutability": 70,
            "cost_of_living": 70,
            "crime": 55,
            "property_crime": 30,
            "rent": 65,
            "internet": 90,
            "demographics": 60,
            "well_roundedness": 99,
        }
        self.assertAlmostEqual(score.well_roundedness_score(scores), 30.0)
        scores["crime"] = 25
        self.assertAlmostEqual(score.well_roundedness_score(scores), 25.0)
        scores["crime"] = None
        self.assertAlmostEqual(score.well_roundedness_score(scores), 0.0)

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
        counts = {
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
        }
        self.assertAlmostEqual(score.amenity_score(counts), 100.0)

    def test_amenity_score_zero_and_partial(self):
        self.assertAlmostEqual(score.amenity_score({}), 0.0)
        self.assertAlmostEqual(score.amenity_score({"coffee": 5}), 100.0 / 12)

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

    def test_age_score_ramps_and_plateau(self):
        self.assertAlmostEqual(score.age_score(25), 0.0)
        self.assertAlmostEqual(score.age_score(29), 50.0)
        self.assertAlmostEqual(score.age_score(33), 100.0)
        self.assertAlmostEqual(score.age_score(36.5), 100.0)
        self.assertAlmostEqual(score.age_score(40), 100.0)
        self.assertAlmostEqual(score.age_score(45), 50.0)
        self.assertAlmostEqual(score.age_score(50), 0.0)
        self.assertAlmostEqual(score.age_score(18), 0.0)
        self.assertIsNone(score.age_score(None))

    def test_population_density(self):
        self.assertAlmostEqual(score.population_density(300000, 25.0), 12000.0)
        self.assertIsNone(score.population_density(1000, 0))
        self.assertIsNone(score.population_density(None, 5.0))
        self.assertIsNone(score.population_density(1000, None))

    def test_density_score_ramps_and_plateau(self):
        self.assertAlmostEqual(score.density_score(3000), 0.0)
        self.assertAlmostEqual(score.density_score(4500), 50.0)
        self.assertAlmostEqual(score.density_score(6000), 100.0)
        self.assertAlmostEqual(score.density_score(11000), 100.0)
        self.assertAlmostEqual(score.density_score(15000), 100.0)
        self.assertAlmostEqual(score.density_score(18500), 50.0)
        self.assertAlmostEqual(score.density_score(22000), 0.0)
        self.assertAlmostEqual(score.density_score(3000), 0.0)
        self.assertAlmostEqual(score.density_score(25000), 0.0)
        self.assertIsNone(score.density_score(None))

    def test_demographics_score_means_present_parts(self):
        self.assertAlmostEqual(score.demographics_score(40, 10000), 100.0)
        self.assertAlmostEqual(score.demographics_score(29, 10000), 75.0)
        self.assertAlmostEqual(score.demographics_score(33, 4500), 75.0)
        self.assertAlmostEqual(score.demographics_score(None, 4500), 50.0)
        self.assertIsNone(score.demographics_score(None, None))

    def test_cost_of_living_score_endpoints(self):
        self.assertAlmostEqual(score.cost_of_living_score(80), 100.0)
        self.assertAlmostEqual(score.cost_of_living_score(100), 83.33, places=2)
        self.assertAlmostEqual(score.cost_of_living_score(200), 0.0)
        self.assertAlmostEqual(score.cost_of_living_score(70), 100.0)
        self.assertAlmostEqual(score.cost_of_living_score(210), 0.0)

    def test_non_finite_inputs_do_not_produce_high_scores(self):
        import math

        self.assertEqual(score.clamp(float("nan")), 0.0)
        self.assertEqual(score.clamp(float("inf")), 0.0)
        self.assertEqual(score.crime_score(float("nan")), 0.0)
        self.assertEqual(score.property_crime_score(float("inf")), 0.0)
        self.assertEqual(score.rent_score(float("nan"), 1000), 0.0)
        self.assertEqual(score.walkability_score(float("nan")), 0.0)
        self.assertEqual(score.amenity_score({"coffee": float("nan")}), 0.0)
        self.assertEqual(score.internet_score(-1.0, -1.0, None, None), 0.0)
        got = score.commutability_score(-1.0, -1.0, -1.0, -5, -10)
        self.assertGreaterEqual(got, 0.0)
        self.assertLessEqual(got, 100.0)
        self.assertTrue(math.isfinite(score.available_total({"rent": float("nan")})))
        self.assertTrue(math.isfinite(score.well_roundedness_score({"rent": float("nan")})))
