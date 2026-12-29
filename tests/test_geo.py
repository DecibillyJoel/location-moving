import unittest

from tool.geo import haversine_km


class GeoTests(unittest.TestCase):
    def test_haversine_identical_is_zero(self):
        self.assertEqual(haversine_km(40.0, -75.0, 40.0, -75.0), 0.0)

    def test_haversine_known_pair(self):
        self.assertTrue(250 < haversine_km(40.70, -74.02, 42.36, -71.06) < 350)

    def test_haversine_is_finite_for_antipodal_points(self):
        from tool.geo import haversine_km

        value = haversine_km(0.0, 0.0, 0.0, 180.0)
        self.assertTrue(0.0 <= value < 20050.0)
