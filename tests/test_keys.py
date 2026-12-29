import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tool.keys import (
    DEFAULT_KEY_FILE,
    MissingKeyError,
    load_keys,
    parse_env_file,
    require_key,
)


class KeyTests(unittest.TestCase):
    def test_parse_env_file_ignores_comments_and_quotes(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "api.env"
            p.write_text("# comment\nA=1\nB='two'\n\n", encoding="utf-8")
            self.assertEqual(parse_env_file(p), {"A": "1", "B": "two"})

    def test_require_key_missing_lists_signup(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "api.env"
            p.write_text("", encoding="utf-8")
            with mock.patch.dict(os.environ, {}, clear=True):
                with self.assertRaises(MissingKeyError) as ctx:
                    require_key("CENSUS_API_KEY", path=p)
            self.assertIn("api.census.gov", str(ctx.exception))
            self.assertIn(str(p), str(ctx.exception))

    def test_default_key_file_is_project_env(self):
        self.assertEqual(DEFAULT_KEY_FILE, Path(__file__).resolve().parent.parent / ".env")
        self.assertNotIn(".pi", str(DEFAULT_KEY_FILE))

    def test_environment_overrides_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "api.env"
            p.write_text("A=from-file\n", encoding="utf-8")
            with mock.patch.dict(os.environ, {"A": "from-env"}, clear=True):
                self.assertEqual(load_keys(p)["A"], "from-env")

    def test_default_key_file_loads_project_env(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / ".env"
            p.write_text("BEA_API_KEY=local\n", encoding="utf-8")
            with mock.patch.dict(os.environ, {"PLACES_ENV_FILE": str(p)}, clear=True):
                self.assertEqual(require_key("BEA_API_KEY"), "local")

    def test_parse_env_file_handles_export_quotes_and_inline_comments(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "api.env"
            p.write_text(
                "export A=one # comment\n"
                "B=\"two # not comment\" # tail\n"
                "C='three # kept'\n"
                "D=plain#kept\n",
                encoding="utf-8",
            )
            self.assertEqual(
                parse_env_file(p),
                {"A": "one", "B": "two # not comment", "C": "three # kept", "D": "plain#kept"},
            )

    def test_parse_env_file_handles_unreadable_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "api.env"
            p.write_text("A=1\n", encoding="utf-8")
            with mock.patch.object(Path, "read_text", side_effect=OSError("denied")):
                self.assertEqual(parse_env_file(p), {})

    def test_require_key_checks_environment_before_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "api.env"
            p.write_text("BEA_API_KEY=from-file\n", encoding="utf-8")
            with mock.patch.dict(os.environ, {"BEA_API_KEY": "from-env"}, clear=True):
                self.assertEqual(require_key("BEA_API_KEY", path=p), "from-env")

    @unittest.skipIf(os.name != "posix", "permission bits apply only on POSIX")
    def test_permission_warning_prints_once(self):
        import io
        from contextlib import redirect_stderr

        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "api.env"
            p.write_text("BEA_API_KEY=local\n", encoding="utf-8")
            p.chmod(0o644)
            from tool import keys as keys_module

            keys_module.WARNED_FILES.clear()
            out = io.StringIO()
            with redirect_stderr(out):
                load_keys(p)
                load_keys(p)
            self.assertEqual(out.getvalue().count("chmod 600"), 1)
