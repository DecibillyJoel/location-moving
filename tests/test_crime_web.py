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

    def test_build_prompt_asks_the_model_to_stop_without_confidence(self):
        prompt = crime_web.build_prompt("Seven Fields borough, Pennsylvania", "PA", 2024)
        for text in (
            "confident",
            "Do not guess",
            "FBI Crime Data Explorer",
            "JavaScript",
            "internal data endpoints",
            "does not open",
            "proxy readers, viewer sites",
            "return null rates",
            "write the reason in notes, and stop",
            "county, or state police report that covers this place is acceptable",
            '{"error": "no web access tool available"}',
        ):
            self.assertIn(text, prompt)
        self.assertNotIn("at most", prompt)
        self.assertNotIn("web_search calls", prompt)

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
        self.assertEqual(
            command[command.index("--print") + 1:command.index("--print") + 3],
            ["--mode", "json"],
        )
        self.assertIn("--no-session", command)
        self.assertIn("--no-mcp", command)
        self.assertIn("--no-skills", command)
        self.assertIn("--no-prompt-templates", command)
        self.assertIn("--no-context-files", command)
        self.assertIn("--system-prompt", command)
        self.assertNotIn("--model", command)
        self.assertNotIn("--no-tools", command)
        self.assertNotIn("--tools", command)
        self.assertNotIn("web_search", " ".join(command))
        self.assertEqual(
            command[-1],
            crime_web.build_prompt("Savannah city, Georgia", "GA", 2024, 31.4, 1900.0),
        )

    def test_harness_commands_have_no_tool_whitelist(self):
        forbidden = (
            "--tools",
            "--no-tools",
            "--allowedTools",
            "--allowed-tools",
            "--allow-tool",
            "--available-tools",
            "--exclude-tools",
            "--excluded-tools",
        )
        expected = {
            "pi": ("pi", ["--print", "--mode", "json", "--no-session", "--system-prompt"]),
            "claude": (
                "claude",
                ["-p", "--system-prompt", "--no-session-persistence", "--output-format", "json"],
            ),
            "codex": ("codex", ["exec", "--json", "--ephemeral", "--skip-git-repo-check"]),
            "gemini": ("gemini", ["--prompt", "--output-format", "json"]),
            "opencode": ("opencode", ["run", "--format", "json"]),
            "cursor": ("agent", ["-p", "--output-format", "json", "--trust"]),
            "copilot": ("copilot", ["-p", "-s", "--no-ask-user"]),
            "aider": ("aider", ["--message", "--yes-always", "--dry-run"]),
            "goose": ("goose", ["run", "--no-session", "-q", "--system", "-t"]),
            "amp": ("amp", ["--execute", "--stream-json"]),
            "kimi": ("kimi", ["--prompt", "--output-format", "stream-json"]),
            "qwen": (
                "qwen",
                ["-p", "--output-format", "json", "--system-prompt", "--safe-mode"],
            ),
            "crush": ("crush", ["run", "--quiet"]),
        }
        self.assertEqual(set(crime_web.HARNESSES), set(expected))
        for name, (binary, flags) in expected.items():
            command = crime_web.agent_command(
                name, binary, "Savannah city, Georgia", "GA", 2024, 31.4, 1900.0
            )
            self.assertEqual(command[0], binary)
            for flag in flags:
                self.assertIn(flag, command)
            for flag in forbidden:
                self.assertNotIn(flag, command)
            self.assertNotIn("--model", command)
            joined = "\n".join(command)
            self.assertIn(crime_web.SYSTEM_PROMPT, joined)
            self.assertIn("Find the official police department", joined)

    def test_parse_result_error_json_has_error_status(self):
        got = crime_web.parse_result('{"error": "no web access tool available"}')
        self.assertEqual(got["status"], "error")
        self.assertEqual(got["notes"], "no web access tool available")
        self.assertIsNone(got["violent_rate_per_100k"])
        self.assertIsNone(got["property_rate_per_100k"])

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

    def test_lookup_place_uses_selected_harness_command(self):
        seen = {}

        def runner(command, timeout):
            seen["command"] = command
            return '{"violent_rate_per_100k": 100}'

        result = crime_web.lookup_place(
            "Savannah city, Georgia", "GA", 2024, 31.4, 1900.0,
            harness="claude", timeout=30, runner=runner,
        )
        self.assertEqual(result["violent_rate_per_100k"], 100.0)
        self.assertEqual(
            seen["command"],
            crime_web.agent_command(
                "claude", "claude", "Savannah city, Georgia", "GA", 2024, 31.4, 1900.0
            ),
        )

    def test_lookup_place_propagates_runner_error(self):
        def runner(command, timeout):
            raise RuntimeError("pi timed out after 30s")

        with self.assertRaises(RuntimeError):
            crime_web.lookup_place(
                "Savannah city, Georgia", "GA", 2024, 31.4, 1900.0,
                timeout=30, runner=runner,
            )

    def test_default_runner_reads_json_mode_answer(self):
        import json
        import sys

        script = (
            "import json, sys\n"
            "print('warning line', file=sys.stderr)\n"
            "print(json.dumps({'type': 'turn_end', 'message': {'stopReason': 'toolUse', 'content': []}}))\n"
            "answer = {'violent_rate_per_100k': 407.0}\n"
            "print(json.dumps({'type': 'turn_end', 'message': {'stopReason': 'stop', "
            "'content': [{'type': 'text', 'text': json.dumps(answer)}]}}))\n"
        )
        got = crime_web.default_runner([sys.executable, "-c", script], 10)
        self.assertEqual(json.loads(got), {"violent_rate_per_100k": 407.0})

    def test_default_runner_uses_utf8_and_resolves_windows_shim(self):
        import io
        from unittest import mock

        line = (
            '{"type": "turn_end", "message": {"stopReason": "stop", '
            '"content": [{"type": "text", "text": "answer"}]}}\n'
        )
        process = mock.Mock()
        process.stdout = io.StringIO(line)
        process.poll.return_value = 0
        process.returncode = 0
        process.wait.return_value = 0
        with mock.patch.object(
            crime_web,
            "resolve_executable",
            return_value=[r"C:\tools\pi.cmd", "--print", "--mode", "json"],
        ), mock.patch.object(
            crime_web.subprocess, "Popen", return_value=process
        ) as popen:
            got = crime_web.default_runner(["pi", "--print"], 5)
        self.assertEqual(got, "answer")
        kwargs = popen.call_args.kwargs
        self.assertEqual(kwargs["encoding"], "utf-8")
        self.assertEqual(kwargs["errors"], "replace")
        self.assertEqual(popen.call_args.args[0][0], r"C:\tools\pi.cmd")

    def test_json_command_inserts_json_mode(self):
        command = crime_web.pi_command("pi", "Savannah city, Georgia", "GA", 2024)
        cmd = crime_web._json_command(command)
        self.assertEqual(cmd[cmd.index("--print") + 1:cmd.index("--print") + 3],
                         ["--mode", "json"])
        self.assertEqual(crime_web._json_command(cmd), cmd)

    def test_default_runner_enforces_timeout(self):
        import sys

        with self.assertRaisesRegex(RuntimeError, "pi timed out after 1s"):
            crime_web.default_runner(
                [sys.executable, "-c", "import time; time.sleep(5)"], 1
            )

    def test_default_runner_stops_after_max_turns(self):
        import sys

        script = (
            "import json\n"
            "event = {'type': 'turn_end', 'message': {'stopReason': 'toolUse', 'content': []}}\n"
            "for _ in range(5):\n"
            "    print(json.dumps(event))\n"
        )
        with self.assertRaisesRegex(RuntimeError, "pi stopped after 2 turns"):
            crime_web.default_runner([sys.executable, "-c", script], 10, max_turns=2)

    def test_default_runner_raises_on_failed_process(self):
        import sys

        script = "import sys; print('boom', file=sys.stderr); sys.exit(1)"
        with self.assertRaisesRegex(RuntimeError, "pi exited with status 1: boom"):
            crime_web.default_runner([sys.executable, "-c", script], 10)

    def test_default_runner_raises_when_no_answer(self):
        import sys

        with self.assertRaisesRegex(RuntimeError, "pi returned no answer"):
            crime_web.default_runner([sys.executable, "-c", "pass"], 10)

    def _run_output(self, output: str, harness: str) -> str:
        import sys

        script = f"import sys\nsys.stdout.write({output!r})\n"
        return crime_web.default_runner(
            [sys.executable, "-c", script], 10, harness=harness
        )

    def test_default_runner_reads_result_json_harnesses(self):
        import json

        answer = '{"violent_rate_per_100k": 100}'
        result = json.dumps(
            {"type": "result", "is_error": False, "result": answer}
        )
        for harness in ("claude", "cursor", "amp"):
            self.assertEqual(self._run_output(result + "\n", harness), answer)
        qwen = json.dumps(
            [{"type": "system"}, {"type": "result", "result": answer}]
        )
        self.assertEqual(self._run_output(qwen + "\n", "qwen"), answer)

    def test_default_runner_raises_on_result_error(self):
        import json

        output = json.dumps(
            {"type": "result", "is_error": True, "result": "auth failed"}
        )
        with self.assertRaisesRegex(RuntimeError, "claude returned an error: auth failed"):
            self._run_output(output + "\n", "claude")

    def test_default_runner_reads_codex_and_kimi_jsonl(self):
        import json

        answer = '{"violent_rate_per_100k": 100}'
        codex = [
            {"type": "item.completed", "item": {"type": "agent_message", "text": "first"}},
            {"type": "item.completed", "item": {"type": "agent_message", "text": answer}},
            {"type": "turn.completed"},
        ]
        codex_output = "\n".join(json.dumps(event) for event in codex) + "\n"
        self.assertEqual(self._run_output(codex_output, "codex"), answer)
        kimi = [
            {"role": "assistant", "content": "checking", "tool_calls": [{"id": "1"}]},
            {"role": "tool", "content": "result"},
            {"role": "assistant", "content": answer},
        ]
        kimi_output = "\n".join(json.dumps(event) for event in kimi) + "\n"
        self.assertEqual(self._run_output(kimi_output, "kimi"), answer)

    def test_default_runner_reads_gemini_and_opencode_json(self):
        import json

        answer = '{"violent_rate_per_100k": 100}'
        gemini = json.dumps({"response": answer, "stats": {}}) + "\n"
        self.assertEqual(self._run_output(gemini, "gemini"), answer)
        opencode = (
            json.dumps({"type": "text", "part": {"text": "thinking"}}) + "\n"
            + json.dumps({"type": "text", "part": {"text": answer}}) + "\n"
        )
        self.assertEqual(self._run_output(opencode, "opencode"), answer)

    def test_default_runner_reads_text_harnesses(self):
        answer = '{"violent_rate_per_100k": 100}'
        for harness in ("aider", "copilot", "crush", "goose"):
            self.assertEqual(self._run_output(answer + "\n", harness), answer)
        with self.assertRaisesRegex(RuntimeError, "claude returned no answer"):
            self._run_output("", "claude")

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


class CrimeProviderTests(unittest.TestCase):
    def test_file_provider_reads_json_by_geoid_and_year(self):
        import json
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "lookup.json"
            path.write_text(
                json.dumps(
                    [
                        {
                            "geoid": "4219576",
                            "year": "2024",
                            "violent_crimes": 984,
                            "violent_population": 241780,
                            "property_rate_per_100k": 1654.4,
                            "violent_source_url": "https://x",
                        }
                    ]
                ),
                encoding="utf-8",
            )
            provider = crime_web.FileProvider(path)
            got = provider.lookup("4219576", "Dormont borough, Pennsylvania", "PA", 2024)
            self.assertEqual(got["violent_rate_per_100k"], 407.0)
            self.assertEqual(got["property_rate_per_100k"], 1654.4)
            self.assertEqual(got["status"], "ok")
            self.assertEqual(provider.lookup("1", "Nowhere town", "PA", 2024)["status"], "no_data")
            self.assertEqual(
                provider.lookup("4219576", "Dormont borough, Pennsylvania", "PA", 2023)["status"],
                "no_data",
            )

    def test_file_provider_reads_csv_and_row_aliases(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "lookup.csv"
            path.write_text(
                "geoid,year,rate_per_100k,population,source_name\n"
                "4219576,2024,300,10000,Local PD\n",
                encoding="utf-8",
            )
            provider = crime_web.FileProvider(path)
            got = provider.lookup("4219576", "Dormont borough, Pennsylvania", "PA", 2024)
            self.assertEqual(got["violent_rate_per_100k"], 300.0)
            self.assertEqual(got["violent_population"], 10000)
            self.assertEqual(got["violent_source_name"], "Local PD")

    def test_file_provider_matches_name_and_state(self):
        import json
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "lookup.json"
            path.write_text(
                json.dumps([{"name": "Dormont borough, Pennsylvania", "state": "PA", "year": 2024, "violent_rate_per_100k": 250}]),
                encoding="utf-8",
            )
            provider = crime_web.FileProvider(path)
            got = provider.lookup(None, "Dormont borough, Pennsylvania", "PA", 2024)
            self.assertEqual(got["violent_rate_per_100k"], 250.0)

    def test_command_provider_renders_template_and_parses_stdout(self):
        import sys

        script = (
            "import json, sys\n"
            "print(json.dumps({'violent_rate_per_100k': float(sys.argv[1]), "
            "'violent_source_name': sys.argv[2]}))\n"
        )
        provider = crime_web.CommandProvider(
            [sys.executable, "-c", script, "{fbi_violent}", "{geoid}"], timeout=10
        )
        got = provider.lookup("42", "Town", "PA", 2024, 300.0, None)
        self.assertEqual(got["violent_rate_per_100k"], 300.0)
        self.assertEqual(got["violent_source_name"], "42")

    def test_command_provider_unknown_placeholder_raises(self):
        provider = crime_web.CommandProvider(["echo", "{missing}"], timeout=10)
        with self.assertRaises(RuntimeError):
            provider.lookup("1", "Town", "PA", 2024)

    def test_build_provider_modes(self):
        from tool.providers import ProviderError

        self.assertEqual(crime_web.build_provider({"provider": "none"}).mode, "none")
        self.assertEqual(crime_web.build_provider({"provider": "file", "file": "/tmp/x.json"}).mode, "file")
        command = crime_web.build_provider({"provider": "command", "command": ["echo", "x"]})
        self.assertEqual(command.mode, "command")
        for name, spec in crime_web.HARNESSES.items():
            provider = crime_web.build_provider({"provider": name})
            self.assertEqual(provider.mode, name)
            self.assertEqual(provider.binary, spec.binary)
        custom = crime_web.build_provider({"provider": "claude", "claude_path": "/opt/claude"})
        self.assertEqual(custom.binary, "/opt/claude")
        with self.assertRaises(ProviderError):
            crime_web.build_provider({"provider": "command"})
        with self.assertRaises(ProviderError):
            crime_web.build_provider({"provider": "unknown"})

    def test_parse_zero_counts_give_zero_rate(self):
        got = crime_web.parse_data({"violent_crimes": 0, "violent_population": 5000})
        self.assertEqual(got["violent_rate_per_100k"], 0.0)
        self.assertEqual(got["status"], "ok")
        with self.assertRaises(ValueError):
            crime_web.parse_data({"violent_crimes": -1, "violent_population": 5000})
        with self.assertRaises(ValueError):
            crime_web.parse_data({"violent_crimes": 1, "violent_population": -1})

    def test_parse_sanitizes_source_text_and_url(self):
        got = crime_web.parse_data(
            {
                "violent_source_name": "\x1b[31mLocal PD\x00",
                "violent_source_url": "javascript:alert(1)",
                "notes": "x" * 1000,
            }
        )
        self.assertEqual(got["violent_source_name"], "Local PD")
        self.assertIsNone(got["violent_source_url"])
        self.assertEqual(len(got["notes"]), 500)

    def test_file_provider_rejects_geoid_and_state_mismatch(self):
        import json
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "lookup.json"
            path.write_text(
                json.dumps([
                    {"geoid": "1", "name": "Dormont borough, Pennsylvania", "state": "PA",
                     "year": 2024, "violent_rate_per_100k": 100}
                ]),
                encoding="utf-8",
            )
            provider = crime_web.FileProvider(path)
            self.assertEqual(
                provider.lookup("2", "Dormont borough, Pennsylvania", "PA", 2024)["status"],
                "no_data",
            )
            self.assertEqual(
                provider.lookup(None, "Dormont borough, Pennsylvania", "GA", 2024)["status"],
                "no_data",
            )

    def test_file_provider_loads_once_when_called_concurrently(self):
        import json
        import tempfile
        from concurrent.futures import ThreadPoolExecutor
        from pathlib import Path
        from unittest import mock

        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "lookup.json"
            path.write_text(json.dumps([]), encoding="utf-8")
            provider = crime_web.FileProvider(path)
            calls = []

            def fake_read_table(target):
                calls.append(target)
                return [{"geoid": "1", "year": 2024, "violent_rate_per_100k": 100}]

            with mock.patch.object(crime_web, "read_table", side_effect=fake_read_table):
                with ThreadPoolExecutor(max_workers=8) as pool:
                    results = list(pool.map(lambda _: provider._load(), range(8)))
            self.assertEqual(len(calls), 1)
            self.assertTrue(all(result is results[0] for result in results))

    def test_default_runner_removes_api_keys_from_child_environment(self):
        import json
        import os
        import sys
        from unittest import mock

        script = (
            "import json, os\n"
            "value = os.environ.get('CENSUS_API_KEY', 'missing')\n"
            "answer = json.dumps({'violent_rate_per_100k': 1, 'violent_source_name': value})\n"
            "print(json.dumps({'type': 'turn_end', 'message': {'stopReason': 'stop', "
            "'content': [{'type': 'text', 'text': answer}]}}))\n"
        )
        with mock.patch.dict(os.environ, {"CENSUS_API_KEY": "SECRET"}, clear=False):
            text = crime_web.default_runner([sys.executable, "-c", script], 10)
        self.assertEqual(json.loads(text)["violent_source_name"], "missing")

    def test_noise_buffer_is_bounded_and_scrubbed(self):
        noise = crime_web._Noise(limit=30)
        for index in range(100):
            noise.add(f"line {index} " + "x" * 100)
        self.assertLessEqual(len(noise.text()), 30)
