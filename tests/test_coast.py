import unittest

from tool.coast import coast_distance_km, haversine_km


class CoastTests(unittest.TestCase):
    def test_haversine_identical_is_zero(self):
        self.assertEqual(haversine_km(40.0, -75.0, 40.0, -75.0), 0.0)

    def test_haversine_known_pair(self):
        self.assertTrue(250 < haversine_km(40.70, -74.02, 42.36, -71.06) < 350)

    def test_coast_distance_savannah_is_small(self):
        self.assertLess(coast_distance_km(32.08, -80.90), 20)

    def test_coast_distance_atlanta_is_inland(self):
        self.assertTrue(300 < coast_distance_km(33.75, -84.39) < 500)
