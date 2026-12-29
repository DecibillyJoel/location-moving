import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tool import files, net, paths, providers, states


class FakeResponse:
    def __init__(self, status_code=200, payload=None, headers=None):
        self.status_code = status_code
        self._payload = payload
        self.headers = headers or {}
        self.closed = False

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def close(self):
        self.closed = True


class PathsTests(unittest.TestCase):
    def test_places_home_overrides_cwd(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.dict(os.environ, {paths.HOME_ENV: d}, clear=True):
                self.assertEqual(paths.home(), Path(d))
                self.assertEqual(paths.default_db(), Path(d) / "data" / "places.sqlite")
                self.assertEqual(paths.default_config_file(), Path(d) / "config.toml")
                self.assertEqual(paths.default_crime_lookup(), Path(d) / "data" / "crime_lookup.json")

    def test_places_home_defaults_to_cwd(self):
        with tempfile.TemporaryDirectory() as d:
            old = os.getcwd()
            os.chdir(d)
            try:
                with mock.patch.dict(os.environ, {}, clear=True):
                    self.assertEqual(paths.home(), Path(d))
            finally:
                os.chdir(old)

    def test_env_file_override(self):
        with tempfile.TemporaryDirectory() as d:
            target = Path(d) / "keys.env"
            env = {paths.HOME_ENV: d, "PLACES_ENV_FILE": str(target)}
            with mock.patch.dict(os.environ, env, clear=True):
                self.assertEqual(paths.default_key_file(), target)


class StateTests(unittest.TestCase):
    def test_parse_states_strips_uppercases_and_deduplicates(self):
        self.assertEqual(states.parse_states(" pa, DE,pa "), ["PA", "DE"])

    def test_parse_states_accepts_all_states_and_dc(self):
        self.assertEqual(states.parse_states("CA, NY, DC"), ["CA", "NY", "DC"])
        self.assertEqual(states.parse_states(states.DEFAULT_STATES_TEXT), list(states.DEFAULT_STATE_CODES))

    def test_state_meta_covers_all_states_and_dc(self):
        self.assertEqual(len(states.STATE_META), 51)
        self.assertEqual(states.STATE_META["DC"]["fips"], "11")
        self.assertEqual(states.DEFAULT_STATE_CODES, ("CT", "DE", "GA", "MD", "NJ", "NC", "PA", "RI", "SC", "TN", "VA"))

    def test_parse_states_rejects_empty_and_unknown(self):
        with self.assertRaises(states.StateError):
            states.parse_states("")
        with self.assertRaises(states.StateError):
            states.parse_states("PA,,DE")
        with self.assertRaises(states.StateError) as ctx:
            states.parse_states("PA,ZZ")
        self.assertIn("ZZ", str(ctx.exception))
        self.assertIn("PA", str(ctx.exception))


class NetTests(unittest.TestCase):
    def test_request_retries_retryable_status_then_succeeds(self):
        sleeps = []
        responses = [FakeResponse(503), FakeResponse(200, payload=[1])]

        calls = []

        def fake_http(url, **kwargs):
            calls.append(url)
            return responses[len(calls) - 1]

        got = net.request_with_retry(
            "https://example.test/api",
            http=fake_http,
            attempts=3,
            label="Test request",
            sleep=sleeps.append,
        )
        self.assertEqual(got.status_code, 200)
        self.assertEqual(len(calls), 2)
        self.assertEqual(len(sleeps), 1)

    def test_request_honors_retry_after(self):
        sleeps = []
        responses = [
            FakeResponse(429, headers={"Retry-After": "7"}),
            FakeResponse(200),
        ]
        calls = []

        def http(url, **kwargs):
            calls.append(url)
            return responses[len(calls) - 1]

        net.request_with_retry(
            "https://example.test/api",
            http=http,
            attempts=2,
            label="Test request",
            sleep=sleeps.append,
        )
        self.assertEqual(sleeps, [7.0])

    def test_request_does_not_retry_permanent_status(self):
        calls = []

        def http(url, **kwargs):
            calls.append(1)
            return FakeResponse(400)

        with self.assertRaises(net.HttpRequestError) as ctx:
            net.request_with_retry(
                "https://example.test/api",
                http=http,
                attempts=4,
                label="Test request",
                sleep=lambda seconds: None,
            )
        self.assertEqual(len(calls), 1)
        self.assertFalse(ctx.exception.retryable)
        self.assertEqual(ctx.exception.status, 400)

    def test_request_hides_url_and_secret_in_transport_error(self):
        def http(url, **kwargs):
            raise ConnectionError("failed https://example.test?key=TOPSECRET TOPSECRET")

        with self.assertRaises(RuntimeError) as ctx:
            net.request_with_retry(
                "https://example.test/api?key=TOPSECRET",
                http=http,
                attempts=1,
                label="Test request",
                secrets=("TOPSECRET",),
                sleep=lambda seconds: None,
            )
        message = str(ctx.exception)
        self.assertNotIn("TOPSECRET", message)
        self.assertNotIn("https://", message)

    def test_backoff_delay_is_capped_and_uses_retry_after(self):
        self.assertEqual(net.backoff_delay(0, retry_after=5.0, rand=lambda: 0.0), 5.0)
        self.assertEqual(net.backoff_delay(20, rand=lambda: 1.0), net.MAX_RETRY_DELAY)
        self.assertGreaterEqual(net.backoff_delay(1, rand=lambda: 0.0), 1.0)

    def test_clean_text_strips_ansi_and_controls(self):
        self.assertEqual(net.clean_text("\x1b[31m bad\x00  text\n", 20), "bad text")
        self.assertEqual(net.clean_text("a" * 10, 4), "aaaa")
        self.assertIsNone(net.clean_text(None))
        self.assertIsNone(net.clean_text("   "))

    def test_clean_url_accepts_http_and_rejects_bad_urls(self):
        self.assertEqual(net.clean_url("https://example.gov/a.pdf"), "https://example.gov/a.pdf")
        self.assertIsNone(net.clean_url("javascript:alert(1)"))
        self.assertIsNone(net.clean_url("https://example.gov/a b"))
        self.assertIsNone(net.clean_url("https://" + "a" * 600))
        self.assertEqual(net.clean_url("https://x/\x1b[31m"), "https://x/")

    def test_scrub_secrets_removes_values_and_query_params(self):
        text = "error key=SECRET123 at https://x?api_key=ABC&token=DEF"
        got = net.scrub_secrets(text, secrets=("SECRET123",))
        self.assertNotIn("SECRET123", got)
        self.assertNotIn("ABC", got)
        self.assertNotIn("DEF", got)

    def test_clean_child_env_removes_project_key_variables(self):
        env = {
            "PATH": "/bin",
            "CENSUS_API_KEY": "secret",
            "OPENROUTER_API_KEY": "keep",
            "CUSTOM_API_TOKEN": "token",
            "OTHER": "value",
        }
        with mock.patch.dict(os.environ, env, clear=True):
            got = net.clean_child_env()
        self.assertNotIn("CENSUS_API_KEY", got)
        self.assertEqual(got["OPENROUTER_API_KEY"], "keep")
        self.assertEqual(got["CUSTOM_API_TOKEN"], "token")
        self.assertEqual(got["PATH"], "/bin")
        self.assertEqual(got["OTHER"], "value")

    def test_clean_child_env_matches_project_names_without_case(self):
        env = {"census_api_key": "secret", "PATH": "/bin"}
        with mock.patch("tool.net.os.environ", env):
            got = net.clean_child_env(extra_remove=("path",))
        self.assertNotIn("census_api_key", got)
        self.assertNotIn("PATH", got)

    def test_kill_process_tree_stops_child(self):
        process = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(30)"],
            start_new_session=True,
        )
        try:
            net.kill_process_tree(process)
            process.wait(timeout=5)
            self.assertIsNotNone(process.poll())
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()

    def test_kill_process_tree_uses_taskkill_on_windows(self):
        process = mock.Mock()
        process.pid = 4321
        process.poll.return_value = None
        with mock.patch.object(net.os, "name", "nt"), mock.patch.object(
            net.subprocess, "run"
        ) as run:
            net.kill_process_tree(process)
        run.assert_called_once()
        args, kwargs = run.call_args
        program = args[0][0].replace("\\", "/").rsplit("/", 1)[-1].lower()
        self.assertIn(program, {"taskkill", "taskkill.exe"})
        self.assertEqual(args[0][1:], ["/PID", "4321", "/T", "/F"])
        self.assertFalse(kwargs["check"])
        process.kill.assert_called_once()

    def test_kill_process_tree_falls_back_when_taskkill_fails(self):
        process = mock.Mock()
        process.pid = 4321
        process.poll.return_value = None
        with mock.patch.object(net.os, "name", "nt"), mock.patch.object(
            net.subprocess, "run", side_effect=OSError("taskkill missing")
        ):
            net.kill_process_tree(process)
        process.kill.assert_called_once()

    def test_kill_process_tree_skips_exited_process(self):
        process = mock.Mock()
        process.poll.return_value = 0
        with mock.patch.object(net.os, "name", "nt"), mock.patch.object(
            net.subprocess, "run"
        ) as run:
            net.kill_process_tree(process)
        run.assert_not_called()
        process.kill.assert_not_called()

    def test_kill_process_tree_prefers_system32_taskkill(self):
        process = mock.Mock()
        process.pid = 4321
        process.poll.return_value = None
        with tempfile.TemporaryDirectory() as d:
            system32 = Path(d) / "System32"
            system32.mkdir()
            (system32 / "taskkill.exe").write_bytes(b"")
            with mock.patch.dict(os.environ, {"SystemRoot": d}), mock.patch.object(
                net.os, "name", "nt"
            ), mock.patch.object(net.subprocess, "run") as run:
                net.kill_process_tree(process)
        args, _ = run.call_args
        self.assertEqual(args[0][0], str(system32 / "taskkill.exe"))


class ProviderTests(unittest.TestCase):
    def test_render_command_rejects_unmatched_quote(self):
        with self.assertRaises(providers.ProviderError):
            providers.render_command('python "script.py', {"geoid": "1"})
        with self.assertRaises(providers.ProviderError):
            providers.render_command('python "script.py', {"geoid": "1"}, windows=True)

    def test_render_command_parses_posix_quotes(self):
        got = providers.render_command(
            'python "crime lookup.py" --geoid {geoid}', {"geoid": "1"}, windows=False
        )
        self.assertEqual(got, ["python", "crime lookup.py", "--geoid", "1"])

    def test_render_command_parses_windows_quotes(self):
        template = (
            '"C:\\Program Files\\Python312\\python.exe" '
            '"C:\\tools\\crime lookup.py" --geoid {geoid} --prompt="city {name}"'
        )
        got = providers.render_command(
            template, {"geoid": "13001", "name": "Savannah"}, windows=True
        )
        self.assertEqual(
            got,
            [
                "C:\\Program Files\\Python312\\python.exe",
                "C:\\tools\\crime lookup.py",
                "--geoid",
                "13001",
                "--prompt=city Savannah",
            ],
        )

    def test_render_command_parses_windows_escaped_quote(self):
        got = providers.render_command(
            'tool.exe --quote="say \\"hi\\"" {geoid}', {"geoid": "1"}, windows=True
        )
        self.assertEqual(got, ["tool.exe", '--quote=say "hi"', "1"])

    def test_render_command_rejects_empty_executable(self):
        for template in ('"" arg1', "   ", ["", "arg1"], ["   "]):
            with self.subTest(template=template):
                with self.assertRaises(providers.ProviderError):
                    providers.render_command(template, {})

    def test_resolve_executable_uses_which_on_windows(self):
        with mock.patch.object(
            providers.shutil, "which", return_value=r"C:\tools\pi.cmd"
        ) as which:
            got = providers.resolve_executable(["pi", "--print"], windows=True)
        self.assertEqual(got, [r"C:\tools\pi.cmd", "--print"])
        which.assert_called_once_with("pi")

    def test_resolve_executable_keeps_command_on_posix(self):
        with mock.patch.object(providers.shutil, "which") as which:
            got = providers.resolve_executable(["pi", "--print"], windows=False)
        self.assertEqual(got, ["pi", "--print"])
        which.assert_not_called()

    def test_run_command_uses_utf8_popen_encoding(self):
        class FakeProcess:
            returncode = 0

            def communicate(self, timeout=None):
                return ('{"rate_per_100k": 1}', "")

        with mock.patch.object(
            providers.subprocess, "Popen", return_value=FakeProcess()
        ) as popen:
            providers.run_command([sys.executable, "-c", "pass"], timeout=5)
        kwargs = popen.call_args.kwargs
        self.assertEqual(kwargs["encoding"], "utf-8")
        self.assertEqual(kwargs["errors"], "replace")

    def test_run_command_removes_keys_from_child_environment(self):
        script = "import os; print(os.environ.get('CENSUS_API_KEY', 'missing'))"
        with mock.patch.dict(os.environ, {"CENSUS_API_KEY": "SECRET"}, clear=False):
            out = providers.run_command([sys.executable, "-c", script], timeout=10)
        self.assertEqual(out.strip(), "missing")

    def test_run_command_scrubs_secret_from_error(self):
        script = "import sys; print('failed key SECRETVALUE', file=sys.stderr); sys.exit(1)"
        with mock.patch.dict(os.environ, {"CENSUS_API_KEY": "SECRETVALUE"}, clear=False):
            with self.assertRaises(providers.ProviderError) as ctx:
                providers.run_command([sys.executable, "-c", script], timeout=10)
        self.assertNotIn("SECRETVALUE", str(ctx.exception))

    def test_run_command_timeout_kills_child(self):
        with self.assertRaises(providers.ProviderError) as ctx:
            providers.run_command(
                [sys.executable, "-c", "import time; time.sleep(5)"], timeout=1
            )
        self.assertIn("timed out", str(ctx.exception))


class FilesTests(unittest.TestCase):
    def test_atomic_write_text_replaces_file_and_leaves_no_temp(self):
        with tempfile.TemporaryDirectory() as d:
            target = Path(d) / "out.csv"
            target.write_text("old", encoding="utf-8")
            files.atomic_write_text(target, "new")
            self.assertEqual(target.read_text(encoding="utf-8"), "new")
            self.assertEqual(list(Path(d).iterdir()), [target])

    def test_atomic_write_bytes_cleans_temp_on_replace_error(self):
        with tempfile.TemporaryDirectory() as d:
            target = Path(d) / "out.bin"
            with mock.patch.object(Path, "replace", side_effect=OSError("boom")):
                with self.assertRaises(OSError):
                    files.atomic_write_bytes(target, b"data")
            self.assertFalse(target.exists())
            self.assertEqual(list(Path(d).iterdir()), [])
