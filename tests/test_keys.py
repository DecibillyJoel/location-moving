import tempfile
import unittest
from pathlib import Path

from tool.keys import MissingKeyError, parse_env_file, require_key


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
            with self.assertRaises(MissingKeyError) as ctx:
                require_key("CENSUS_API_KEY", path=p)
            self.assertIn("api.census.gov", str(ctx.exception))
