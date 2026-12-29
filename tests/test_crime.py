import unittest

from tool.sources import crime

MONTHS = ["01", "02", "03", "04", "05", "06", "07", "08", "09", "10", "11", "12"]


class FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return self._payload

    def raise_for_status(self):
        return None


def summarized_payload(counts, population, name="Pittsburgh Bureau of Police", participated=None):
    payload = {
        "offenses": {
            "actuals": {f"{name} Offenses": {f"{m}-2024": c for m, c in zip(MONTHS, counts)}}
        },
        "populations": {"population": {name: {f"{m}-2024": population for m in MONTHS}}},
    }
    if participated is not None:
        payload["populations"]["participated_population"] = {
            name: {f"{m}-2024": p for m, p in zip(MONTHS, participated)}
        }
    return payload


class CrimeTests(unittest.TestCase):
    def test_fetch_violent_sums_monthly_counts(self):
        payload = summarized_payload([1] * 12, 100000)
        got = crime.fetch_violent(
            "PA0260100",
            "Pittsburgh Bureau of Police",
            2024,
            "KEY",
            http=lambda *a, **k: FakeResponse(payload),
        )
        self.assertEqual(
            got,
            {
                "violent_crimes": 12,
                "agency_population": 100000,
                "violent_rate": 12.0,
                "months_reported": 12,
                "participated_population": None,
            },
        )

    def test_fetch_violent_counts_numeric_months_only(self):
        counts = [5, 4, None, None, 3, None, None, None, None, None, None, None]
        payload = summarized_payload(counts, 100000)
        got = crime.fetch_violent(
            "PA0260100",
            "Pittsburgh Bureau of Police",
            2024,
            "KEY",
            http=lambda *a, **k: FakeResponse(payload),
        )
        self.assertEqual(got["violent_crimes"], 12)
        self.assertEqual(got["months_reported"], 3)

    def test_fetch_violent_reads_participated_population(self):
        payload = summarized_payload([1] * 12, 120000, participated=[100000] * 12)
        got = crime.fetch_violent(
            "PA0260100",
            "Pittsburgh Bureau of Police",
            2024,
            "KEY",
            http=lambda *a, **k: FakeResponse(payload),
        )
        self.assertEqual(got["participated_population"], 100000)

    def test_fetch_violent_all_null_months(self):
        payload = summarized_payload([None] * 12, 100000)
        got = crime.fetch_violent(
            "PA0260100",
            "Pittsburgh Bureau of Police",
            2024,
            "KEY",
            http=lambda *a, **k: FakeResponse(payload),
        )
        self.assertIsNone(got["violent_crimes"])
        self.assertIsNone(got["violent_rate"])
        self.assertEqual(got["months_reported"], 0)

    def test_fetch_property_uses_property_endpoint(self):
        payload = summarized_payload([200] * 12, 100000)
        seen = {}

        def http(url, params, timeout):
            seen["url"] = url
            return FakeResponse(payload)

        got = crime.fetch_property(
            "PA0260100", "Pittsburgh Bureau of Police", 2024, "KEY", http=http
        )
        self.assertTrue(seen["url"].endswith("/summarized/agency/PA0260100/P"))
        self.assertEqual(got["violent_crimes"], 2400)
        self.assertEqual(got["violent_rate"], 2400.0)
        self.assertEqual(got["months_reported"], 12)

    def test_fetch_property_many_returns_property_rates(self):
        payload = summarized_payload([100] * 12, 50000)
        got = crime.fetch_property_many(
            {"PA0260100": "Pittsburgh Bureau of Police"},
            2024,
            "KEY",
            http=lambda *a, **k: FakeResponse(payload),
            workers=2,
            rounds=1,
        )
        self.assertEqual(got["PA0260100"]["violent_crimes"], 1200)

    def test_fetch_agencies_flattens_county_dict(self):
        payload = {
            "ALLEGHENY": [
                {
                    "ori": "PA0020100",
                    "agency_name": "Pittsburgh Bureau of Police",
                    "agency_type_name": "City",
                    "latitude": 40.44,
                    "longitude": -80.0,
                    "counties": "ALLEGHENY",
                }
            ]
        }
        agencies = crime.fetch_agencies("PA", "KEY", http=lambda *a, **k: FakeResponse(payload))
        self.assertEqual(agencies[0]["ori"], "PA0020100")
        self.assertEqual(agencies[0]["agency_type"], "City")

    def test_match_agency_prefers_city_name_match_in_same_county(self):
        agencies = [
            {"ori": "PITT", "agency_name": "Pittsburgh Bureau of Police", "agency_type": "City", "latitude": 40.44, "longitude": -80.0, "counties": "ALLEGHENY"},
            {"ori": "OTHER", "agency_name": "Pittsburgh Police Department", "agency_type": "City", "latitude": 41.0, "longitude": -77.0, "counties": "CLINTON"},
        ]
        got = crime.match_agency(
            "Pittsburgh city, Pennsylvania", 40.44, -80.0, agencies, county_name="Allegheny County"
        )
        self.assertEqual(got["ori"], "PITT")
        self.assertEqual(got["crime_scope"], "city")

    def test_match_agency_rejects_name_match_in_other_county(self):
        agencies = [
            {"ori": "EASTBANGOR", "agency_name": "East Bangor Police Department", "agency_type": "City", "latitude": 40.88, "longitude": -75.18, "counties": "NORTHAMPTON"},
            {"ori": "STATE", "agency_name": "State Police: Monroe County", "agency_type": "State Police", "latitude": 41.0, "longitude": -75.4, "counties": "MONROE"},
        ]
        got = crime.match_agency(
            "East Stroudsburg borough, Pennsylvania", 40.99, -75.18, agencies, county_name="Monroe County"
        )
        self.assertEqual(got["ori"], "STATE")
        self.assertEqual(got["crime_scope"], "state_police")

    def test_match_agency_falls_back_to_county_agency(self):
        agencies = [
            {"ori": "BERKS", "agency_name": "Berks County Sheriff's Office", "agency_type": "County", "latitude": 40.33, "longitude": -75.92, "counties": "BERKS"},
        ]
        got = crime.match_agency(
            "Kutztown borough, Pennsylvania", 40.52, -75.78, agencies, county_name="Berks County"
        )
        self.assertEqual(got["ori"], "BERKS")
        self.assertEqual(got["crime_scope"], "county")

    def test_match_agency_falls_back_to_state_police(self):
        agencies = [
            {"ori": "PA024SP00", "agency_name": "State Police: Elk County", "agency_type": "State Police", "latitude": 41.42, "longitude": -78.65, "counties": "ELK"},
        ]
        got = crime.match_agency("Ridgway borough, Pennsylvania", 41.42, -78.73, agencies, county_name="Elk County")
        self.assertEqual(got["ori"], "PA024SP00")
        self.assertEqual(got["crime_scope"], "state_police")

    def test_match_agency_returns_none_without_match(self):
        agencies = [
            {"ori": "SOMEWHERE", "agency_name": "Other City Police Department", "agency_type": "City", "latitude": 40.44, "longitude": -80.0, "counties": "ALLEGHENY"},
        ]
        got = crime.match_agency(
            "Kutztown borough, Pennsylvania", 40.52, -75.78, agencies, county_name="Berks County"
        )
        self.assertIsNone(got)

    def test_place_key_strips_type_suffix(self):
        self.assertEqual(crime.place_key("Pittsburgh city, Pennsylvania"), "pittsburgh")
        self.assertEqual(crime.place_key("East Stroudsburg borough, Pennsylvania"), "east stroudsburg")

    def test_agency_key_cuts_at_police_word(self):
        self.assertEqual(crime.agency_key("Pittsburgh Bureau of Police"), "pittsburgh")
        self.assertEqual(crime.agency_key("Kutztown Police Department"), "kutztown")
        self.assertEqual(crime.agency_key("Penn Township Police Department, York County"), "penn")

    def test_normalize_county_strips_suffix(self):
        self.assertEqual(crime.normalize_county("Allegheny County"), "ALLEGHENY")
        self.assertEqual(crime.normalize_county("BERKS"), "BERKS")


class StatusResponse(FakeResponse):
    def __init__(self, status, payload):
        super().__init__(payload)
        self.status_code = status


class CrimeResilienceTests(unittest.TestCase):
    def test_match_agency_ct_planning_region_city(self):
        agencies = [
            {
                "ori": "CT0010400",
                "agency_name": "Suffield Police Department",
                "agency_type": "City",
                "latitude": 41.986,
                "longitude": -72.688,
                "counties": "CAPITOL PLANNING REGION",
            }
        ]
        got = crime.match_agency(
            "Suffield town, Connecticut", 41.986, -72.688, agencies, county_name="Hartford County"
        )
        self.assertEqual(got["ori"], "CT0010400")

    def test_match_agency_ct_state_police_unmapped_county(self):
        agencies = [
            {
                "ori": "CT000SP00",
                "agency_name": "Connecticut State Police",
                "agency_type": "State Police",
                "latitude": 41.57,
                "longitude": -72.73,
                "counties": "UNMAPPED COUNTY",
            }
        ]
        got = crime.match_agency(
            "Norfolk town, Connecticut", 41.99, -73.2, agencies, county_name="Litchfield County"
        )
        self.assertEqual(got["crime_scope"], "state_police")

    def test_fetch_agencies_retries_503(self):
        from unittest.mock import patch

        payload = {
            "ALLEGHENY": [
                {
                    "ori": "PA0020100",
                    "agency_name": "Pittsburgh Bureau of Police",
                    "agency_type_name": "City",
                    "latitude": 40.44,
                    "longitude": -80.0,
                    "counties": "ALLEGHENY",
                }
            ]
        }
        responses = [StatusResponse(503, {}), StatusResponse(200, payload)]
        calls = []

        def http(*a, **k):
            calls.append(1)
            return responses[len(calls) - 1]

        with patch("tool.sources.crime.time.sleep"):
            got = crime.fetch_agencies("PA", "SECRET", http=http)
        self.assertEqual(len(calls), 2)
        self.assertEqual(got[0]["ori"], "PA0020100")

    def test_fetch_agencies_error_hides_key(self):
        with self.assertRaises(RuntimeError) as ctx:
            crime.fetch_agencies("PA", "SECRET", http=lambda *a, **k: StatusResponse(400, {}))
        self.assertNotIn("SECRET", str(ctx.exception))


class FetchManyTests(unittest.TestCase):
    def test_fetch_violent_many_retries_failed_ori(self):
        from unittest.mock import patch

        payload = summarized_payload([1] * 12, 100000, name="Agency PD")
        calls = {"n": 0}

        def http(*a, **k):
            calls["n"] += 1
            if calls["n"] == 1:
                return StatusResponse(503, {})
            return StatusResponse(200, payload)

        with patch("tool.sources.crime.time.sleep"):
            got = crime.fetch_violent_many(
                {"ORI1": "Agency PD"}, 2024, "KEY", http=http, workers=1, rounds=2
            )
        self.assertIn("ORI1", got)
        self.assertEqual(got["ORI1"]["violent_rate"], 12.0)

    def test_fetch_violent_many_omits_permanent_failure(self):
        from unittest.mock import patch

        with patch("tool.sources.crime.time.sleep"):
            got = crime.fetch_violent_many(
                {"ORI1": "Agency PD"},
                2024,
                "KEY",
                http=lambda *a, **k: StatusResponse(503, {}),
                workers=1,
                rounds=2,
            )
        self.assertEqual(got, {})

    def test_fetch_offenses_many_rejects_unknown_kind(self):
        calls = []

        def http(*a, **k):
            calls.append(1)
            return StatusResponse(200, {})

        with self.assertRaises(ValueError) as ctx:
            crime.fetch_offenses_many(
                {"ORI1": "Agency PD"},
                2024,
                "KEY",
                kind="bogus",
                http=http,
                workers=1,
                rounds=2,
            )
        self.assertEqual(str(ctx.exception), "unknown offense kind: bogus")
        self.assertEqual(calls, [])


class UnreportedCrimeTests(unittest.TestCase):
    def test_all_null_months_give_no_rate(self):
        payload = {
            "offenses": {"actuals": {"Agency PD Offenses": {f"{m}-2024": None for m in MONTHS}}},
            "populations": {"population": {"Agency PD": {f"{m}-2024": 5000 for m in MONTHS}}},
        }
        got = crime.fetch_violent(
            "ORI1", "Agency PD", 2024, "KEY", http=lambda *a, **k: FakeResponse(payload)
        )
        self.assertIsNone(got["violent_crimes"])
        self.assertIsNone(got["violent_rate"])
        self.assertEqual(got["agency_population"], 5000)

    def test_reported_zero_months_give_zero_rate(self):
        payload = summarized_payload([0] * 12, 5000, name="Agency PD")
        got = crime.fetch_violent(
            "ORI1", "Agency PD", 2024, "KEY", http=lambda *a, **k: FakeResponse(payload)
        )
        self.assertEqual(got["violent_crimes"], 0)
        self.assertEqual(got["violent_rate"], 0.0)

class CrimeHardeningTests(unittest.TestCase):
    def test_fetch_offenses_many_does_not_retry_permanent_4xx(self):
        calls = []

        def http(*a, **k):
            calls.append(1)
            return StatusResponse(400, {})

        got = crime.fetch_offenses_many(
            {"ORI1": "Agency PD"}, 2024, "KEY", http=http, workers=1, rounds=3
        )
        self.assertEqual(got, {})
        self.assertEqual(len(calls), 1)

    def test_fetch_offenses_rejects_bool_population_and_non_finite_counts(self):
        payload = {
            "offenses": {
                "actuals": {
                    "Agency PD Offenses": {
                        "01-2024": None,
                        "02-2024": "bad",
                        "03-2024": True,
                        "04-2024": float("nan"),
                        "05-2024": -3,
                    }
                }
            },
            "populations": {
                "population": {"Agency PD": {"01-2024": True, "02-2024": float("inf")}}
            },
        }
        got = crime.fetch_violent(
            "ORI1", "Agency PD", 2024, "KEY", http=lambda *a, **k: FakeResponse(payload)
        )
        self.assertIsNone(got["violent_crimes"])
        self.assertIsNone(got["violent_rate"])
        self.assertEqual(got["agency_population"], 0)
        self.assertEqual(got["months_reported"], 0)
