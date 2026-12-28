import io
import unittest
import zipfile

from tool.sources import fcc

CSV_TEXT = (
    "area_data_type,geography_type,geography_id,geography_desc,geography_desc_full,total_units,biz_res,technology,speed_02_02,speed_10_1,speed_25_3,speed_100_20,speed_250_25,speed_1000_10\n"
    "Total,Census Place,4200100,Aaronsburg,Aaronsburg CDP,100,X,Cable/Fiber,0.9000,0.8500,0.8000,0.6000,0.1000,0.0000\n"
    "Total,Census Place,4200100,Aaronsburg,Aaronsburg CDP,100,X,All Technologies,0.9500,0.9000,0.8500,0.6500,0.1500,0.0000\n"
    "Rural,Census Place,4200100,Aaronsburg,Aaronsburg CDP,20,X,Cable/Fiber,0.1000,0.1000,0.1000,0.0000,0.0000,0.0000\n"
)


class FakeResponse:
    def __init__(self, payload=None, content=b"", status_code=200):
        self._payload = payload
        self.content = content
        self.status_code = status_code

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class FccTests(unittest.TestCase):
    def test_parse_place_summary_picks_cable_or_fiber_row(self):
        rows = fcc.parse_place_summary(CSV_TEXT.encode())
        self.assertEqual(rows, [{"geoid": "4200100", "wired_share": 0.9, "fast_share": 0.6}])

    def test_parse_place_summary_reads_zip(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("summary.csv", CSV_TEXT)
        rows = fcc.parse_place_summary(buffer.getvalue())
        self.assertEqual(rows, [{"geoid": "4200100", "wired_share": 0.9, "fast_share": 0.6}])

    def test_parse_place_summary_prefers_residential_only_row(self):
        text = (
            "area_data_type,geography_type,geography_id,biz_res,technology,speed_02_02,speed_100_20\n"
            "Total,Census Place,4200100,X,Cable/Fiber,0.9000,0.6000\n"
            "Total,Census Place,4200100,R,Cable/Fiber,0.7000,0.5000\n"
        )
        rows = fcc.parse_place_summary(text.encode())
        self.assertEqual(rows, [{"geoid": "4200100", "wired_share": 0.7, "fast_share": 0.5}])

    def test_parse_place_summary_keeps_leading_zero_geoid(self):
        text = (
            "area_data_type,geography_type,geography_id,biz_res,technology,speed_02_02,speed_100_20\n"
            "Total,Census Place,901150,R,Cable/Fiber,0.8000,0.7000\n"
        )
        rows = fcc.parse_place_summary(text.encode())
        self.assertEqual(rows[0]["geoid"], "0901150")

    def test_parse_place_summary_empty_share_is_none(self):
        text = (
            "area_data_type,geography_type,geography_id,biz_res,technology,speed_02_02,speed_100_20\n"
            "Total,Census Place,4200100,R,Cable/Fiber,,0.7000\n"
        )
        rows = fcc.parse_place_summary(text.encode())
        self.assertIsNone(rows[0]["wired_share"])
        self.assertEqual(rows[0]["fast_share"], 0.7)

    def test_latest_as_of_date_picks_newest(self):
        payload = {"data": [{"as_of_date": "2025-12-31"}, {"as_of_date": "2026-06-30"}]}
        http = lambda url, **kwargs: FakeResponse(payload=payload)
        self.assertEqual(fcc.latest_as_of_date("user", "hash", http=http), "2026-06-30")

    def test_latest_as_of_date_ignores_non_availability_dates(self):
        payload = {
            "data": [
                {"data_type": "availability", "as_of_date": "2026-06-30"},
                {"data_type": "challenge", "as_of_date": "2026-11-30"},
            ]
        }
        http = lambda url, **kwargs: FakeResponse(payload=payload)
        self.assertEqual(fcc.latest_as_of_date("user", "hash", http=http), "2026-06-30")

    def test_list_state_files_filters_to_place_summary(self):
        # live entries use category Summary and subcategory Summary by Geography Type - Census Place
        payload = {
            "data": [
                {"file_id": 11, "state_fips": "42", "category": "Fixed Broadband Summary by Geography Type - Census Place", "file_name": "bdc_pennsylvania_fixed_broadband_summary_by_geography_place_J26_08dec2026.zip"},
                {"file_id": 12, "state_fips": "13", "category": "Fixed Broadband Summary by Geography Type - Census Place", "file_name": "bdc_georgia_fixed_broadband_summary_by_geography_place_J26_08dec2026.zip"},
                {"file_id": 13, "state_fips": "42", "category": "Provider Summary - Fixed Broadband", "file_name": "bdc_pennsylvania_provider_summary_fixed_J26.zip"},
            ]
        }
        http = lambda url, **kwargs: FakeResponse(payload=payload)
        got = fcc.list_state_files("2026-06-30", "user", "hash", http=http)
        self.assertEqual(got, {"42": 11, "13": 12})

    def test_fetch_state_places_downloads_and_parses(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("summary.csv", CSV_TEXT)
        calls = []

        def http(url, **kwargs):
            calls.append(url)
            self.assertEqual(kwargs["headers"], {"username": "user", "hash_value": "hash"})
            return FakeResponse(content=buffer.getvalue())

        rows = fcc.fetch_state_places(11, "user", "hash", http=http)
        self.assertEqual(rows, [{"geoid": "4200100", "wired_share": 0.9, "fast_share": 0.6}])
        self.assertIn(f"{fcc.BASE_URL}/downloads/downloadFile/availability/11/1", calls[0])

    def test_errors_hide_credentials(self):
        http = lambda url, **kwargs: FakeResponse(status_code=401)
        with self.assertRaises(RuntimeError) as ctx:
            fcc.latest_as_of_date("user", "hash", http=http)
        self.assertIn("401", str(ctx.exception))
        self.assertNotIn("hash", str(ctx.exception))

    def test_connection_error_is_runtime_error_without_credentials(self):
        def http(url, **kwargs):
            raise ConnectionError("boom hash_value")

        with self.assertRaises(RuntimeError) as ctx:
            fcc.latest_as_of_date("user", "hash", http=http)
        self.assertNotIn("hash", str(ctx.exception))
