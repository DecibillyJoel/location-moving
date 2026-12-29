import unittest

from tool.sources import bea


class FakeResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code

    def json(self):
        return self._payload

    def raise_for_status(self):
        return None


class BeaTests(unittest.TestCase):
    def test_fetch_state_rpp_keeps_latest_year_per_state(self):
        payload = {
            "BEAAPI": {
                "Results": {
                    "Data": [
                        {"GeoName": "Georgia", "DataValue": "91.2", "TimePeriod": "2023"},
                        {"GeoName": "Georgia", "DataValue": "93.4", "TimePeriod": "2024"},
                        {"GeoName": "Pennsylvania", "DataValue": "97.1", "TimePeriod": "2024"},
                    ]
                }
            }
        }
        rows = bea.fetch_state_rpp("KEY", http=lambda *a, **k: FakeResponse(payload))
        got = {r["state"]: (r["rpp"], r["year"]) for r in rows}
        self.assertEqual(got["Georgia"], (93.4, "2024"))
        self.assertEqual(got["Pennsylvania"], (97.1, "2024"))

    def test_fetch_state_rpp_raises_on_api_error(self):
        payload = {"BEAAPI": {"Results": {"Error": {"APIErrorDescription": "This UserId is not active."}}}}
        with self.assertRaises(RuntimeError) as ctx:
            bea.fetch_state_rpp("KEY", http=lambda *a, **k: FakeResponse(payload))
        self.assertIn("not active", str(ctx.exception))


class FailingResponse(FakeResponse):
    def __init__(self, payload=None):
        super().__init__({}, status_code=500)

    def raise_for_status(self):
        raise RuntimeError("500 for https://apps.bea.gov/api/data?UserID=SECRET")


class BeaErrorTests(unittest.TestCase):
    def test_http_error_hides_key(self):
        with self.assertRaises(RuntimeError) as ctx:
            bea.fetch_state_rpp("SECRET", http=lambda *a, **k: FailingResponse({}))
        self.assertNotIn("SECRET", str(ctx.exception))
        self.assertIn("500", str(ctx.exception))

    def test_fetch_rpp_parts_merges_components_and_levels(self):
        def payload(rows):
            return {"BEAAPI": {"Results": {"Data": rows}}}

        def row(geo, name, value):
            return {"GeoFips": geo, "GeoName": name, "DataValue": value, "TimePeriod": "2024"}

        def http(url, params=None, timeout=None):
            table, geo, line = params["TableName"], params["GeoFIPS"], params["LineCode"]
            if table == "MARPP" and geo == "MSA":
                values = {"2": "93.782", "4": "96.663", "5": "(D)"}
                return FakeResponse(payload([row("12060", "Atlanta", values[line])]))
            if table == "PARPP" and geo == "13999":
                values = {"2": "96.330", "4": "88.078", "5": "98.463"}
                return FakeResponse(payload([row("13999", "Georgia (Nonmetropolitan Portion)", values[line])]))
            if table == "SARPP" and geo == "STATE":
                values = {"2": "99.0", "4": "100.0", "5": "101.0"}
                return FakeResponse(payload([row("13000", "Georgia", values[line])]))
            return FakeResponse(payload([]))

        rows = bea.fetch_rpp_parts("KEY", ["13"], http=http, sleep=lambda seconds: None)
        by_key = {(r["level"], r["geo_fips"]): r for r in rows}
        self.assertEqual(by_key[("msa", "12060")]["goods"], 93.782)
        self.assertAlmostEqual(by_key[("msa", "12060")]["utilities"], 96.663)
        self.assertIsNone(by_key[("msa", "12060")]["services_other"])
        self.assertEqual(by_key[("msa", "12060")]["year"], "2024")
        self.assertEqual(by_key[("portion", "13999")]["name"], "Georgia (Nonmetropolitan Portion)")
        self.assertAlmostEqual(by_key[("portion", "13999")]["goods"], 96.33)
        self.assertAlmostEqual(by_key[("state", "13000")]["services_other"], 101.0)

    def test_fetch_rpp_parts_retries_503(self):
        calls = {"n": 0}

        def http(url, params=None, timeout=None):
            calls["n"] += 1
            if calls["n"] == 1:
                return FakeResponse({}, status_code=503)
            return FakeResponse({"BEAAPI": {"Results": {"Data": [
                {"GeoFips": "13000", "GeoName": "Georgia", "DataValue": "1", "TimePeriod": "2024"}
            ]}}})

        rows = bea.fetch_rpp_parts("KEY", ["13"], http=http, sleep=lambda seconds: None)
        self.assertEqual(rows[0]["geo_fips"], "13000")
        self.assertEqual(calls["n"] > 1, True)


    def test_fetch_rpp_parts_keeps_other_rows_when_one_table_has_no_rows(self):
        def payload(rows):
            return {"BEAAPI": {"Results": {"Data": rows}}}

        def row(geo, name, value):
            return {"GeoFips": geo, "GeoName": name, "DataValue": value, "TimePeriod": "2024"}

        def http(url, params=None, timeout=None):
            table, geo, line = params["TableName"], params["GeoFIPS"], params["LineCode"]
            if table == "MARPP" and geo == "MSA":
                return FakeResponse(payload([row("12060", "Atlanta", "95.0")]))
            if table == "PARPP" and geo == "13999":
                return FakeResponse(payload([]))
            if table == "SARPP" and geo == "STATE":
                return FakeResponse(payload([row("13000", "Georgia", "99.0")]))
            return FakeResponse(payload([]))

        rows = bea.fetch_rpp_parts("KEY", ["13"], http=http, sleep=lambda seconds: None)
        by_key = {(r["level"], r["geo_fips"]): r for r in rows}
        self.assertIn(("msa", "12060"), by_key)
        self.assertIn(("state", "13000"), by_key)
        self.assertNotIn(("portion", "13999"), by_key)


    def test_rpp_parts_error_names_last_http_status(self):
        def http(url, params=None, timeout=None):
            return FakeResponse({}, status_code=503)

        with self.assertRaises(RuntimeError) as ctx:
            bea.fetch_rpp_parts("KEY", ["13"], http=http, sleep=lambda seconds: None)
        self.assertIn("503", str(ctx.exception))

    def test_fetch_state_rpp_skips_malformed_and_non_finite_rows(self):
        payload = {
            "BEAAPI": {
                "Results": {
                    "Data": [
                        {"GeoName": "Georgia", "DataValue": "not-a-number", "TimePeriod": "2024"},
                        {"GeoName": "Georgia", "DataValue": "NaN", "TimePeriod": "2024"},
                        {"GeoName": "Georgia", "DataValue": "94.5", "TimePeriod": "2024"},
                        {"GeoName": "Georgia", "DataValue": "93.0", "TimePeriod": "2023"},
                    ]
                }
            }
        }
        rows = bea.fetch_state_rpp("KEY", http=lambda *a, **k: FakeResponse(payload))
        got = {r["state"]: (r["rpp"], r["year"]) for r in rows}
        self.assertEqual(got["Georgia"], (94.5, "2024"))

    def test_fetch_rpp_parts_ignores_other_state_rows(self):
        def payload(rows):
            return {"BEAAPI": {"Results": {"Data": rows}}}

        def row(geo, name, value="95.0"):
            return {"GeoFips": geo, "GeoName": name, "DataValue": value, "TimePeriod": "2024"}

        def http(url, params=None, timeout=None):
            table, geo = params["TableName"], params["GeoFIPS"]
            if table == "PARPP" and geo == "42999":
                return FakeResponse(payload([row("42999", "PA portion"), row("13999", "GA portion")]))
            if table == "SARPP" and geo == "STATE":
                return FakeResponse(payload([row("42000", "Pennsylvania"), row("13000", "Georgia")]))
            return FakeResponse(payload([]))

        rows = bea.fetch_rpp_parts("KEY", ["42"], http=http, sleep=lambda seconds: None)
        keys = {(r["level"], r["geo_fips"]) for r in rows}
        self.assertIn(("portion", "42999"), keys)
        self.assertIn(("state", "42000"), keys)
        self.assertNotIn(("portion", "13999"), keys)
        self.assertNotIn(("state", "13000"), keys)

    def test_fetch_state_rpp_retries_then_reports_permanent_error_without_key(self):
        responses = [FakeResponse({}, status_code=503), FakeResponse({}, status_code=403)]
        calls = []

        def http(url, params=None, timeout=None):
            calls.append(1)
            return responses[len(calls) - 1]

        with self.assertRaises(RuntimeError) as ctx:
            bea.fetch_state_rpp("SECRETKEY", http=http, sleep=lambda seconds: None)
        self.assertEqual(len(calls), 2)
        self.assertIn("403", str(ctx.exception))
        self.assertNotIn("SECRETKEY", str(ctx.exception))
