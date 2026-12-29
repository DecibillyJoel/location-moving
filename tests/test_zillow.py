import unittest

from tool.sources import zillow

ITEMS = [
    {"_type": "propertyGroup", "url": "https://z/group"},
    {"_type": "property", "bedrooms": 1, "price": {"value": 875}, "url": "https://z/875"},
    {"_type": "property", "bedrooms": 1, "price": {"value": 750}, "url": "https://z/750"},
    {"_type": "property", "bedrooms": 2, "price": {"value": 600}, "url": "https://z/2br"},
    {"_type": "property", "bedrooms": 1, "price": {}, "url": "https://z/noprice"},
    {"_type": "property", "bedrooms": 1, "price": {"value": 950.0}, "url": "https://z/950"},
    {"_type": "property", "bedrooms": 1, "price": {"value": True}, "url": "https://z/bool"},
]


class FakeResponse:
    def __init__(self, payload=None, status_code=200):
        self._payload = payload
        self.status_code = status_code

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class ZillowTests(unittest.TestCase):
    def test_search_name_strips_suffix_and_parenthetical(self):
        cases = [
            ("Dormont borough, Pennsylvania", "PA", "Dormont, PA"),
            ("Aaronsburg CDP (Centre County), Pennsylvania", "PA", "Aaronsburg, PA"),
            ("Mount Lebanon township, Pennsylvania", "PA", "Mount Lebanon, PA"),
            ("Princeton, New Jersey", "NJ", "Princeton, NJ"),
        ]
        for place_name, state, expected in cases:
            with self.subTest(place_name=place_name):
                self.assertEqual(zillow.search_name(place_name, state), expected)

    def test_actor_input_matches_filters(self):
        self.assertEqual(
            zillow.actor_input("Dormont borough, Pennsylvania", "PA"),
            {
                "operation": "rent",
                "sortBy": "bedrooms",
                "minBeds": 1,
                "maxBeds": 1,
                "minBaths": 1,
                "space": "entirePlace",
                "minPrice": 500,
                "apartmentCommunity": False,
                "locations": ["Dormont, PA"],
                "locationType": "city",
                "maxItems": 8,
                "flattenOutput": True,
            },
        )

    def test_pick_prices_keeps_one_bedroom_priced_listings_only(self):
        self.assertEqual(
            zillow.pick_prices(ITEMS),
            [
                {"price": 750.0, "url": "https://z/750"},
                {"price": 875.0, "url": "https://z/875"},
                {"price": 950.0, "url": "https://z/950"},
            ],
        )

    def test_pick_prices_reads_flattened_price_value(self):
        items = [
            {"_type": "property", "bedrooms": 1, "price.value": 750, "url": "https://z/750"},
            {"_type": "property", "bedrooms": 1, "price.value": 875, "url": "https://z/875"},
            {"_type": "propertyGroup", "minPrice": 895, "url": "https://z/group"},
        ]
        self.assertEqual(
            zillow.pick_prices(items),
            [
                {"price": 750.0, "url": "https://z/750"},
                {"price": 875.0, "url": "https://z/875"},
            ],
        )

    def test_pick_prices_reads_scalar_price(self):
        items = [
            {"_type": "property", "bedrooms": 1, "price": 900, "url": "https://z/900"}
        ]
        self.assertEqual(
            zillow.pick_prices(items),
            [{"price": 900.0, "url": "https://z/900"}],
        )

    def test_row_for_uses_two_cheapest(self):
        self.assertEqual(
            zillow.row_for("4219576", ITEMS, "2026-12-28"),
            {
                "geoid": "4219576",
                "rent_1br": 812.5,
                "low_1br": 750.0,
                "high_1br": 875.0,
                "listings_1br": 3,
                "url": "https://z/750",
                "fetched_at": "2026-12-28",
            },
        )

    def test_row_for_one_price_and_no_price(self):
        one = zillow.row_for(
            "1", [{"_type": "property", "bedrooms": 1, "price": {"value": 900}, "url": "u"}], "2026-12-28"
        )
        self.assertEqual(one["rent_1br"], 900.0)
        self.assertIsNone(one["high_1br"])
        self.assertEqual(one["listings_1br"], 1)
        cards_only = zillow.row_for(
            "2", [{"_type": "propertyGroup", "url": "g"}], "2026-12-28"
        )
        self.assertIsNone(cards_only["rent_1br"])
        self.assertIsNone(cards_only["low_1br"])
        self.assertIsNone(cards_only["url"])
        self.assertEqual(cards_only["listings_1br"], 0)

    def test_fetch_place_rentals_posts_input_and_hides_key(self):
        seen = {}

        def http(url, **kwargs):
            seen["url"] = url
            seen.update(kwargs)
            return FakeResponse(payload=ITEMS)

        items = zillow.fetch_place_rentals("Dormont borough, Pennsylvania", "PA", "SECRETKEY", http=http)
        self.assertEqual(items, ITEMS)
        self.assertEqual(seen["url"], zillow.ACTOR_URL)
        self.assertEqual(seen["headers"], {"Authorization": "Bearer SECRETKEY"})
        self.assertEqual(seen["params"], {"timeout": 180})
        self.assertEqual(seen["json"]["locations"], ["Dormont, PA"])
        self.assertEqual(seen["json"]["maxItems"], 8)

        with self.assertRaises(RuntimeError) as caught:
            zillow.fetch_place_rentals(
                "Dormont borough, Pennsylvania",
                "PA",
                "SECRETKEY",
                http=lambda url, **kwargs: FakeResponse(status_code=401),
            )
        self.assertIn("401", str(caught.exception))
        self.assertNotIn("SECRETKEY", str(caught.exception))

        with self.assertRaises(RuntimeError):
            zillow.fetch_place_rentals(
                "Dormont borough, Pennsylvania",
                "PA",
                "SECRETKEY",
                http=lambda url, **kwargs: FakeResponse(payload={"error": "x"}),
            )

    def test_pick_prices_rejects_non_finite_non_positive_and_bad_urls(self):
        items = [
            {"_type": "property", "bedrooms": 1, "price": {"value": float("nan")}, "url": "https://z/nan"},
            {"_type": "property", "bedrooms": 1, "price": {"value": float("inf")}, "url": "https://z/inf"},
            {"_type": "property", "bedrooms": 1, "price": {"value": 0}, "url": "https://z/zero"},
            {"_type": "property", "bedrooms": 1, "price": {"value": -5}, "url": "https://z/neg"},
            {"_type": "property", "bedrooms": 1, "price": {"value": 800}, "url": "javascript:alert(1)"},
        ]
        self.assertEqual(
            zillow.pick_prices(items),
            [{"price": 800.0, "url": None}],
        )
