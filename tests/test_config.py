import tempfile
import unittest
from pathlib import Path

from tool import config, score


class ConfigTests(unittest.TestCase):
    def _write(self, directory: str, text: str) -> Path:
        path = Path(directory) / "config.toml"
        path.write_text(text, encoding="utf-8")
        return path

    def test_default_config_weights_match_defaults(self):
        cfg = config.load_config()
        self.assertEqual(cfg.weights, score.DEFAULT_WEIGHTS)
        self.assertEqual(cfg.params.amenity_targets, score.AMENITY_TARGETS)
        self.assertEqual(cfg.crime_web["provider"], "file")

    def test_example_config_loads(self):
        root = Path(__file__).resolve().parent.parent
        cfg = config.load_config(root / "config.example.toml")
        self.assertEqual(cfg.weights, score.DEFAULT_WEIGHTS)
        self.assertEqual(cfg.params.crime_rate_ceiling, 325.0)
        self.assertEqual(cfg.params.amenity_targets["coffee"], 5.0)
        self.assertEqual(cfg.crime_web["file"], str(root / "data" / "crime_lookup.json"))

    def test_weight_override_and_disable(self):
        with tempfile.TemporaryDirectory() as d:
            path = self._write(d, "[weights]\nrent = 0.5\ncrime = 0\n")
            cfg = config.load_config(path)
        self.assertEqual(cfg.weights["rent"], 0.5)
        self.assertEqual(cfg.weights["crime"], 0.0)
        self.assertEqual(cfg.weights["walkability"], score.DEFAULT_WEIGHTS["walkability"])

    def test_scoring_and_amenity_overrides(self):
        with tempfile.TemporaryDirectory() as d:
            path = self._write(
                d,
                "[scoring]\ncrime_rate_plateau = 100\ncrime_rate_ceiling = 200\n"
                "[amenities]\ncoffee = 1\n",
            )
            cfg = config.load_config(path)
        self.assertAlmostEqual(score.crime_score(150, cfg.params), 50.0)
        self.assertAlmostEqual(score.amenity_score({"coffee": 1}, cfg.params), 100.0 / 12)

    def test_unknown_weight_raises(self):
        with tempfile.TemporaryDirectory() as d:
            path = self._write(d, "[weights]\nunknown_metric = 0.1\n")
            with self.assertRaises(config.ConfigError):
                config.load_config(path)

    def test_negative_weight_raises(self):
        with tempfile.TemporaryDirectory() as d:
            path = self._write(d, "[weights]\nrent = -0.1\n")
            with self.assertRaises(config.ConfigError):
                config.load_config(path)

    def test_unknown_section_raises(self):
        with tempfile.TemporaryDirectory() as d:
            path = self._write(d, "[extra]\nx = 1\n")
            with self.assertRaises(config.ConfigError):
                config.load_config(path)

    def test_missing_config_file_raises(self):
        with self.assertRaises(config.ConfigError):
            config.load_config("/nonexistent/config.toml")

    def test_invalid_toml_raises(self):
        with tempfile.TemporaryDirectory() as d:
            path = self._write(d, "[weights\n")
            with self.assertRaises(config.ConfigError):
                config.load_config(path)

    def test_crime_web_relative_file_resolves_from_config_dir(self):
        with tempfile.TemporaryDirectory() as d:
            path = self._write(d, '[crime_web]\nprovider = "file"\nfile = "lookup.json"\n')
            cfg = config.load_config(path)
        self.assertEqual(cfg.crime_web["file"], str(Path(d) / "lookup.json"))

    def test_command_provider_requires_command(self):
        with tempfile.TemporaryDirectory() as d:
            path = self._write(d, '[crime_web]\nprovider = "command"\n')
            with self.assertRaises(config.ConfigError):
                config.load_config(path)

    def test_agent_provider_modes_and_paths(self):
        with tempfile.TemporaryDirectory() as d:
            path = self._write(
                d,
                '[crime_web]\nprovider = "claude"\nclaude_path = "/opt/claude"\n',
            )
            cfg = config.load_config(path)
        self.assertEqual(cfg.crime_web["provider"], "claude")
        self.assertEqual(cfg.crime_web["claude_path"], "/opt/claude")
        with tempfile.TemporaryDirectory() as d:
            path = self._write(d, '[crime_web]\nprovider = "unknown"\n')
            with self.assertRaises(config.ConfigError):
                config.load_config(path)
        with tempfile.TemporaryDirectory() as d:
            path = self._write(d, '[crime_web]\npi_path = ""\n')
            with self.assertRaises(config.ConfigError):
                config.load_config(path)

    def test_unknown_amenity_raises(self):
        with tempfile.TemporaryDirectory() as d:
            path = self._write(d, "[amenities]\ncafes = 3\n")
            with self.assertRaises(config.ConfigError):
                config.load_config(path)

    def test_non_finite_numbers_raise(self):
        for text in ("[weights]\nrent = nan\n", "[scoring]\nrent_zero_share = inf\n"):
            with tempfile.TemporaryDirectory() as d:
                path = self._write(d, text)
                with self.assertRaises(config.ConfigError):
                    config.load_config(path)

    def test_timeout_must_be_positive_integer(self):
        for value in ("0", "-5", "1.5", '""'):
            with tempfile.TemporaryDirectory() as d:
                path = self._write(d, f"[crime_web]\ntimeout = {value}\n")
                with self.assertRaises(config.ConfigError):
                    config.load_config(path)
