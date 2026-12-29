import unittest

from tool import access


def way(nodes, coords):
    return {"nodes": nodes, "coords": coords}


TRIANGLE = [
    way([1, 2, 3], [(0.0, 0.0), (0.0, 0.001), (0.0, 0.002)]),
    way([2, 4], [(0.0, 0.001), (0.0009, 0.001)]),
]


class ClassifyTests(unittest.TestCase):
    def test_categories(self):
        cases = [
            ({"amenity": "cafe"}, "coffee"),
            ({"shop": "coffee"}, "coffee"),
            ({"cuisine": "coffee_shop"}, "coffee"),
            ({"amenity": "restaurant"}, "food_drink"),
            ({"amenity": "bar"}, "nightlife"),
            ({"amenity": "pub"}, "nightlife"),
            ({"amenity": "nightclub"}, "nightlife"),
            ({"amenity": "community_centre"}, "social"),
            ({"amenity": "conference_centre"}, "social"),
            ({"amenity": "events_venue"}, "social"),
            ({"amenity": "social_centre"}, "social"),
            ({"amenity": "exhibition_centre"}, "social"),
            ({"leisure": "community_centre"}, "social"),
            ({"shop": "music"}, "music"),
            ({"shop": "musical_instrument"}, "music"),
            ({"amenity": "music_school"}, "music"),
            ({"amenity": "music_venue"}, "music"),
            ({"shop": "video_games"}, "gaming"),
            ({"shop": "games"}, "gaming"),
            ({"leisure": "amusement_arcade"}, "gaming"),
            ({"leisure": "escape_game"}, "gaming"),
            ({"shop": "electronics"}, "tech"),
            ({"shop": "computer"}, "tech"),
            ({"craft": "electronics_repair"}, "tech"),
            ({"office": "coworking"}, "tech"),
            ({"amenity": "coworking_space"}, "tech"),
            ({"shop": "books"}, "nerd"),
            ({"shop": "comics"}, "nerd"),
            ({"shop": "anime"}, "nerd"),
            ({"shop": "hobby"}, "nerd"),
            ({"shop": "model"}, "nerd"),
            ({"shop": "art"}, "nerd"),
            ({"amenity": "public_bookcase"}, "nerd"),
            ({"shop": "supermarket"}, "grocery"),
            ({"shop": "bakery"}, "grocery"),
            ({"amenity": "pharmacy"}, "pharmacy"),
            ({"healthcare": "pharmacy"}, "pharmacy"),
            ({"amenity": "bank"}, "essential:bank"),
            ({"shop": "hardware"}, "essential:hardware"),
            ({"leisure": "fitness_centre"}, "fitness"),
            ({"sport": "fitness"}, "fitness"),
            ({"leisure": "park"}, "parks"),
            ({"amenity": "cinema"}, "entertainment"),
            ({"tourism": "museum"}, "entertainment"),
            ({"highway": "bus_stop"}, "transit"),
            ({"railway": "station"}, "transit"),
            ({"shop": "clothes"}, "shops"),
        ]
        for tags, token in cases:
            self.assertEqual(access.classify(tags), {token}, tags)
        self.assertEqual(access.classify({"amenity": "bench"}), set())

    def test_first_match_wins(self):
        self.assertEqual(access.classify({"amenity": "cafe", "shop": "clothes"}), {"coffee"})
        self.assertEqual(access.classify({"shop": "supermarket", "amenity": "bank"}), {"grocery"})
        self.assertEqual(access.classify({"shop": "hardware"}), {"essential:hardware"})

    def test_is_walkable(self):
        self.assertTrue(access.is_walkable({"highway": "residential"}))
        self.assertFalse(access.is_walkable({"highway": "residential", "foot": "no"}))
        self.assertFalse(access.is_walkable({"highway": "motorway"}))


class WalkshedTests(unittest.TestCase):
    def setUp(self):
        self.graph = access.build_graph(TRIANGLE)
        self.pois = [
            {"tokens": {"coffee"}, "lat": 0.0001, "lon": 0.0001, "way_nodes": None},
            {"tokens": {"grocery"}, "lat": 0.0, "lon": 0.0021, "way_nodes": None},
            {"tokens": {"essential:bank"}, "lat": 0.0009, "lon": 0.0011, "way_nodes": None},
            {"tokens": {"essential:bank"}, "lat": 0.0009, "lon": 0.0011, "way_nodes": None},
            {"tokens": {"essential:post_office"}, "lat": 0.0009, "lon": 0.0009, "way_nodes": None},
        ]

    def test_nearest_within_limit(self):
        got = self.graph.nearest(0.0, 0.00005)
        self.assertEqual(got[0], 1)
        self.assertIsNone(self.graph.nearest(1.0, 1.0))

    def test_nearest_checks_outer_rings(self):
        graph = access.build_graph([way([1, 2], [(0.0, 0.0013), (0.0, -0.0001)])])
        got = graph.nearest(0.0, 0.0)
        self.assertEqual(got[0], 2)
        self.assertAlmostEqual(got[1], 11.1, places=1)

    def test_measure_counts_and_walk_metres(self):
        got = access.Walkshed(self.graph, self.pois).measure(0.00005, 0.00005)
        self.assertEqual(got["coffee"], 1)
        self.assertEqual(got["essentials"], 2)
        self.assertEqual(got["shops"], 0)
        self.assertAlmostEqual(got["grocery_walk_m"], 222.39, places=1)
        self.assertIsNone(got["pharmacy_walk_m"])
        self.assertIsNone(got["transit_walk_m"])

    def test_measure_none_without_road(self):
        self.assertIsNone(access.Walkshed(self.graph, self.pois).measure(1.0, 1.0))

    def test_measure_respects_reach(self):
        got = access.Walkshed(self.graph, self.pois).measure(0.0001, 0.0001, reach_m=150.0)
        self.assertEqual(got["coffee"], 1)
        self.assertIsNone(got["grocery_walk_m"])
        self.assertEqual(got["essentials"], 0)

    def test_way_poi_counts_once(self):
        park = {"tokens": {"parks"}, "lat": None, "lon": None, "way_nodes": [1, 2, 3]}
        got = access.Walkshed(self.graph, [park]).measure(0.0, 0.00005)
        self.assertEqual(got["parks"], 1)
        self.assertEqual(
            access.Walkshed(self.graph, self.pois + [park]).measure(0.0, 0.00005)["parks"], 1
        )


    def test_way_poi_without_graph_nodes_uses_centroid(self):
        park = {"tokens": {"parks"}, "lat": 0.0001, "lon": 0.0001, "way_nodes": [98, 99]}
        got = access.Walkshed(self.graph, [park]).measure(0.0, 0.00005)
        self.assertEqual(got["parks"], 1)

    def test_nearest_checks_wider_longitude_ring_at_high_latitude(self):
        graph = access.build_graph([way([1, 2], [(75.0, 0.0045), (75.0, 0.005)])])
        got = graph.nearest(75.0, 0.0)
        self.assertIsNotNone(got)
        self.assertEqual(got[0], 1)

    def test_empty_way_node_list_is_skipped(self):
        poi = {"tokens": {"parks"}, "lat": None, "lon": None, "way_nodes": []}
        got = access.Walkshed(self.graph, [poi]).measure(0.0, 0.00005)
        self.assertEqual(got["parks"], 0)
