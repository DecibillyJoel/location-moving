import unittest

from tool.sources import crime_web


class CrimeWebTests(unittest.TestCase):
    def test_build_prompt_contains_place_year_and_fbi_rate(self):
        prompt = crime_web.build_prompt("Savannah city, Georgia", "GA", 2024, 31.4)
        self.assertIn("Savannah city, Georgia", prompt)
        self.assertIn("GA", prompt)
        self.assertIn("2024", prompt)
        self.assertIn("31.4", prompt)
        self.assertIn("untrusted", prompt.lower())
        for field in (
            "violent_crimes", "population", "rate_per_100k", "scope",
            "source_name", "source_url", "notes",
        ):
            self.assertIn(field, prompt)

    def test_prompt_summary_formats_rate(self):
        self.assertEqual(
            crime_web.prompt_summary("Savannah city, Georgia", "GA", 2024, 31.4),
            "violent crime rate 2024 for Savannah city, Georgia (GA) - FBI 31.4",
        )
        self.assertEqual(
            crime_web.prompt_summary("Savannah city, Georgia", "GA", 2024, None),
            "violent crime rate 2024 for Savannah city, Georgia (GA)",
        )

    def test_pi_command_has_no_session_tools_and_no_model(self):
        command = crime_web.pi_command("pi", "Savannah city, Georgia", "GA", 2024, 31.4)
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
            crime_web.build_prompt("Savannah city, Georgia", "GA", 2024, 31.4),
        )

    def test_parse_result_accepts_json_and_code_fence(self):
        text = (
            '```json\n{"violent_crimes": 984, "population": 241780, '
            '"rate_per_100k": 407.0, "scope": "city", "source_name": "SPD", '
            '"source_url": "https://savannahpd.org/x.pdf", "notes": "annual report"}\n```'
        )
        got = crime_web.parse_result(text)
        self.assertEqual(got["rate_per_100k"], 407.0)
        self.assertEqual(got["status"], "ok")
        self.assertEqual(got["scope"], "city")
        self.assertEqual(got["source_name"], "SPD")
        self.assertEqual(got["source_url"], "https://savannahpd.org/x.pdf")
        self.assertEqual(got["notes"], "annual report")

    def test_parse_result_recomputes_rate_from_counts(self):
        got = crime_web.parse_result(
            '{"violent_crimes": 984, "population": 241780, "rate_per_100k": 999}'
        )
        self.assertEqual(got["rate_per_100k"], 407.0)
        self.assertEqual(got["status"], "ok")

    def test_parse_result_rejects_bad_json(self):
        with self.assertRaises(ValueError):
            crime_web.parse_result("no json here")
        with self.assertRaises(ValueError):
            crime_web.parse_result("not json {broken}")

    def test_parse_result_rejects_out_of_range_rate(self):
        with self.assertRaises(ValueError):
            crime_web.parse_result('{"rate_per_100k": 10001}')
        with self.assertRaises(ValueError):
            crime_web.parse_result('{"rate_per_100k": -1}')

    def test_parse_result_rejects_non_finite_numbers(self):
        got = crime_web.parse_result('{"rate_per_100k": NaN}')
        self.assertIsNone(got["rate_per_100k"])
        self.assertEqual(got["status"], "no_data")
        got = crime_web.parse_result('{"rate_per_100k": Infinity}')
        self.assertIsNone(got["rate_per_100k"])
        got = crime_web.parse_result(
            '{"violent_crimes": NaN, "population": 1000, "rate_per_100k": 100}'
        )
        self.assertIsNone(got["violent_crimes"])
        self.assertEqual(got["rate_per_100k"], 100.0)

    def test_parse_result_no_data_and_field_limits(self):
        got = crime_web.parse_result(
            '{"violent_crimes": null, "population": null, "rate_per_100k": null, '
            '"source_url": "ftp://x", "source_name": "' + "a" * 250 + '", '
            '"notes": "' + "b" * 600 + '"}'
        )
        self.assertEqual(got["status"], "no_data")
        self.assertIsNone(got["rate_per_100k"])
        self.assertIsNone(got["source_url"])
        self.assertEqual(len(got["source_name"]), 200)
        self.assertEqual(len(got["notes"]), 500)

    def test_parse_result_filters_scope_and_url(self):
        got = crime_web.parse_result(
            '{"rate_per_100k": 100, "scope": "county", "source_url": "https://x"}'
        )
        self.assertEqual(got["scope"], "county")
        self.assertEqual(got["source_url"], "https://x")
        got = crime_web.parse_result(
            '{"rate_per_100k": 100, "scope": "region", "source_url": "http://x"}'
        )
        self.assertIsNone(got["scope"])
        self.assertEqual(got["source_url"], "http://x")

    def test_lookup_place_uses_runner_and_parses(self):
        seen = {}

        def runner(command, timeout):
            seen["command"] = command
            seen["timeout"] = timeout
            return '{"rate_per_100k": 407.0, "source_url": "https://x"}'

        result = crime_web.lookup_place(
            "Savannah city, Georgia", "GA", 2024, 31.4, pi_path="pi", timeout=30, runner=runner
        )
        self.assertEqual(result["rate_per_100k"], 407.0)
        self.assertEqual(seen["timeout"], 30)
        self.assertEqual(
            seen["command"],
            crime_web.pi_command("pi", "Savannah city, Georgia", "GA", 2024, 31.4),
        )

    def test_lookup_place_propagates_runner_error(self):
        def runner(command, timeout):
            raise RuntimeError("pi timed out after 30s")

        with self.assertRaises(RuntimeError):
            crime_web.lookup_place(
                "Savannah city, Georgia", "GA", 2024, 31.4, timeout=30, runner=runner
            )

    def test_default_runner_returns_stdout_and_raises_on_error(self):
        import subprocess
        from unittest import mock

        done = subprocess.CompletedProcess(["pi"], 0, stdout='{"rate_per_100k": 407.0}', stderr="")
        with mock.patch.object(crime_web.subprocess, "run", return_value=done):
            self.assertEqual(crime_web.default_runner(["pi"], 5), '{"rate_per_100k": 407.0}')
        with mock.patch.object(
            crime_web.subprocess, "run", side_effect=subprocess.TimeoutExpired(["pi"], 5)
        ):
            with self.assertRaises(RuntimeError):
                crime_web.default_runner(["pi"], 5)
        failed = subprocess.CompletedProcess(["pi"], 1, stdout="", stderr="boom")
        with mock.patch.object(crime_web.subprocess, "run", return_value=failed):
            with self.assertRaises(RuntimeError):
                crime_web.default_runner(["pi"], 5)

    def test_row_for_shapes_row(self):
        row = crime_web.row_for(
            "1302840",
            2024,
            {
                "violent_crimes": 984, "population": 241780, "rate_per_100k": 407.0,
                "scope": "city", "source_name": "SPD",
                "source_url": "https://savannahpd.org/x.pdf", "notes": "", "status": "ok",
            },
            "2026-12-28",
        )
        self.assertEqual(
            row,
            {
                "geoid": "1302840", "year": "2024", "violent_crimes": 984,
                "population": 241780, "rate_per_100k": 407.0, "scope": "city",
                "source_name": "SPD", "source_url": "https://savannahpd.org/x.pdf",
                "notes": "", "status": "ok", "fetched_at": "2026-12-28",
            },
        )
