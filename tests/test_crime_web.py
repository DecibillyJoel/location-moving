import unittest

from tool.sources import crime_web


class CrimeWebTests(unittest.TestCase):
    def test_build_prompt_contains_both_kinds_and_fbi_rates(self):
        prompt = crime_web.build_prompt("Savannah city, Georgia", "GA", 2024, 31.4, 1900.0)
        for text in ("31.4", "1900.0", "untrusted",
                     "violent_crimes", "violent_rate_per_100k", "violent_source_url",
                     "property_crimes", "property_rate_per_100k", "property_source_url",
                     "burglary", "larceny-theft", "motor vehicle theft"):
            self.assertIn(text, prompt)

    def test_prompt_summary_shows_both_fbi_rates(self):
        self.assertEqual(
            crime_web.prompt_summary("Savannah city, Georgia", "GA", 2024, 31.4, 1900.0),
            "violent and property crime 2024 for Savannah city, Georgia (GA)"
            " - FBI violent 31.4 - FBI property 1900.0",
        )
        self.assertEqual(
            crime_web.prompt_summary("Savannah city, Georgia", "GA", 2024, 31.4, None),
            "violent and property crime 2024 for Savannah city, Georgia (GA)"
            " - FBI violent 31.4",
        )
        self.assertEqual(
            crime_web.prompt_summary("Savannah city, Georgia", "GA", 2024, None, 1900.0),
            "violent and property crime 2024 for Savannah city, Georgia (GA)"
            " - FBI property 1900.0",
        )

    def test_pi_command_has_no_session_tools_and_no_model(self):
        command = crime_web.pi_command(
            "pi", "Savannah city, Georgia", "GA", 2024, 31.4, 1900.0
        )
        self.assertEqual(command[0], "pi")
        self.assertIn("--print", command)
        self.assertIn("--no-session", command)
        self.assertIn("--no-mcp", command)
        self.assertIn("--no-skills", command)
        self.assertIn("--no-tools", command)
        self.assertNotIn("--model", command)
        tools = command[command.index("--tools") + 1]
        self.assertEqual(tools, "web_search,fetch_content,get_search_content,source_check")
        self.assertEqual(
            command[-1],
            crime_web.build_prompt("Savannah city, Georgia", "GA", 2024, 31.4, 1900.0),
        )

    def test_parse_result_accepts_json_and_code_fence(self):
        text = (
            '```json\n{"violent_crimes": 984, "violent_population": 241780, '
            '"violent_rate_per_100k": 407.0, "violent_scope": "city", '
            '"violent_source_name": "SPD", '
            '"violent_source_url": "https://savannahpd.org/x.pdf", "notes": "annual report"}\n```'
        )
        got = crime_web.parse_result(text)
        self.assertEqual(got["violent_rate_per_100k"], 407.0)
        self.assertEqual(got["status"], "ok")
        self.assertEqual(got["violent_scope"], "city")
        self.assertEqual(got["violent_source_name"], "SPD")
        self.assertEqual(got["violent_source_url"], "https://savannahpd.org/x.pdf")
        self.assertEqual(got["notes"], "annual report")

    def test_parse_result_recomputes_both_rates(self):
        got = crime_web.parse_result(
            '{"violent_crimes": 984, "violent_population": 241780, '
            '"violent_rate_per_100k": 999, "property_crimes": 4000, '
            '"property_population": 200000, "property_rate_per_100k": 1}'
        )
        self.assertEqual(got["violent_rate_per_100k"], 407.0)
        self.assertEqual(got["property_rate_per_100k"], 2000.0)
        self.assertEqual(got["status"], "ok")

    def test_parse_result_ok_with_one_kind(self):
        got = crime_web.parse_result('{"property_rate_per_100k": 1800.0}')
        self.assertEqual(got["status"], "ok")
        self.assertIsNone(got["violent_rate_per_100k"])
        self.assertEqual(got["property_rate_per_100k"], 1800.0)

    def test_parse_result_rejects_bad_json(self):
        with self.assertRaises(ValueError):
            crime_web.parse_result("no json here")
        with self.assertRaises(ValueError):
            crime_web.parse_result("not json {broken}")

    def test_parse_result_rejects_out_of_range_rate(self):
        with self.assertRaises(ValueError):
            crime_web.parse_result('{"violent_rate_per_100k": 10001}')
        with self.assertRaises(ValueError):
            crime_web.parse_result('{"violent_rate_per_100k": -1}')

    def test_parse_result_rejects_out_of_range_property_rate(self):
        with self.assertRaises(ValueError):
            crime_web.parse_result('{"property_rate_per_100k": 10001}')
        with self.assertRaises(ValueError):
            crime_web.parse_result('{"property_rate_per_100k": -1}')

    def test_parse_result_rejects_non_finite_rates_and_counts(self):
        with self.assertRaises(ValueError):
            crime_web.parse_result('{"violent_rate_per_100k": NaN}')
        with self.assertRaises(ValueError):
            crime_web.parse_result('{"property_rate_per_100k": Infinity}')
        with self.assertRaises(ValueError):
            crime_web.parse_result(
                '{"violent_rate_per_100k": 100, "property_rate_per_100k": NaN}'
            )
        got = crime_web.parse_result(
            '{"violent_crimes": NaN, "violent_population": 1000, '
            '"violent_rate_per_100k": 100}'
        )
        self.assertIsNone(got["violent_crimes"])
        self.assertEqual(got["violent_rate_per_100k"], 100.0)

    def test_parse_result_no_data_and_field_limits(self):
        got = crime_web.parse_result(
            '{"violent_crimes": null, "violent_population": null, '
            '"violent_rate_per_100k": null, "violent_source_url": "ftp://x", '
            '"violent_source_name": "' + "a" * 250 + '", '
            '"notes": "' + "b" * 600 + '"}'
        )
        self.assertEqual(got["status"], "no_data")
        self.assertIsNone(got["violent_rate_per_100k"])
        self.assertIsNone(got["violent_source_url"])
        self.assertEqual(len(got["violent_source_name"]), 200)
        self.assertEqual(len(got["notes"]), 500)

    def test_parse_result_filters_scope_and_url(self):
        got = crime_web.parse_result(
            '{"violent_rate_per_100k": 100, "violent_scope": "county", '
            '"violent_source_url": "https://x"}'
        )
        self.assertEqual(got["violent_scope"], "county")
        self.assertEqual(got["violent_source_url"], "https://x")
        got = crime_web.parse_result(
            '{"violent_rate_per_100k": 100, "violent_scope": "region", '
            '"violent_source_url": "http://x"}'
        )
        self.assertIsNone(got["violent_scope"])
        self.assertEqual(got["violent_source_url"], "http://x")

    def test_parse_result_keeps_per_kind_sources(self):
        got = crime_web.parse_result(
            '{"violent_rate_per_100k": 100, "violent_scope": "city", '
            '"violent_source_url": "https://v", "property_rate_per_100k": 900, '
            '"property_scope": "county", "property_source_url": "ftp://p"}'
        )
        self.assertEqual(got["violent_scope"], "city")
        self.assertEqual(got["violent_source_url"], "https://v")
        self.assertEqual(got["property_scope"], "county")
        self.assertIsNone(got["property_source_url"])

    def test_lookup_place_uses_runner_and_parses(self):
        seen = {}

        def runner(command, timeout):
            seen["command"] = command
            seen["timeout"] = timeout
            return (
                '{"violent_rate_per_100k": 407.0, "property_rate_per_100k": 1654.4, '
                '"violent_source_url": "https://x"}'
            )

        result = crime_web.lookup_place(
            "Savannah city, Georgia", "GA", 2024, 31.4, 1900.0,
            pi_path="pi", timeout=30, runner=runner,
        )
        self.assertEqual(result["violent_rate_per_100k"], 407.0)
        self.assertEqual(result["property_rate_per_100k"], 1654.4)
        self.assertEqual(seen["timeout"], 30)
        self.assertEqual(
            seen["command"],
            crime_web.pi_command("pi", "Savannah city, Georgia", "GA", 2024, 31.4, 1900.0),
        )

    def test_lookup_place_propagates_runner_error(self):
        def runner(command, timeout):
            raise RuntimeError("pi timed out after 30s")

        with self.assertRaises(RuntimeError):
            crime_web.lookup_place(
                "Savannah city, Georgia", "GA", 2024, 31.4, 1900.0,
                timeout=30, runner=runner,
            )

    def test_default_runner_returns_stdout_and_raises_on_error(self):
        import subprocess
        from unittest import mock

        done = subprocess.CompletedProcess(
            ["pi"], 0, stdout='{"violent_rate_per_100k": 407.0}', stderr=""
        )
        with mock.patch.object(crime_web.subprocess, "run", return_value=done):
            self.assertEqual(
                crime_web.default_runner(["pi"], 5), '{"violent_rate_per_100k": 407.0}'
            )
        with mock.patch.object(
            crime_web.subprocess, "run", side_effect=subprocess.TimeoutExpired(["pi"], 5)
        ):
            with self.assertRaises(RuntimeError):
                crime_web.default_runner(["pi"], 5)
        failed = subprocess.CompletedProcess(["pi"], 1, stdout="", stderr="boom")
        with mock.patch.object(crime_web.subprocess, "run", return_value=failed):
            with self.assertRaises(RuntimeError):
                crime_web.default_runner(["pi"], 5)

    def test_row_for_maps_both_kinds(self):
        row = crime_web.row_for(
            "1302840", 2024,
            {"violent_crimes": 984, "violent_population": 241780,
             "violent_rate_per_100k": 407.0, "violent_scope": "city",
             "violent_source_name": "SPD", "violent_source_url": "https://v",
             "property_crimes": 4000, "property_population": 241780,
             "property_rate_per_100k": 1654.4, "property_scope": "city",
             "property_source_name": "SPD", "property_source_url": "https://p",
             "notes": "", "status": "ok"},
            "2026-12-28",
        )
        self.assertEqual(row["rate_per_100k"], 407.0)
        self.assertEqual(row["population"], 241780)
        self.assertEqual(row["property_rate_per_100k"], 1654.4)
        self.assertEqual(row["property_crimes"], 4000)
        self.assertEqual(row["property_population"], 241780)
        self.assertEqual(row["property_source_url"], "https://p")
        self.assertNotIn("violent_rate_per_100k", row)
