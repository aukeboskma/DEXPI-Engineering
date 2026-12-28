"""Portable launcher backend and CLI dispatch tests using fictional data."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from urllib.request import urlopen
from unittest.mock import patch

from dexpi_engineering.launcher import LocalSession, demo_paths, main, review_target

DEMO = Path(__file__).resolve().parents[1] / "examples" / "parallel-routes"


class LauncherTests(unittest.TestCase):
    def test_demo_loopback_and_unique_review_output(self):
        p, m = DEMO / "project.json", DEMO / "matrix.json"
        original = (p.read_bytes(), m.read_bytes())
        with TemporaryDirectory() as t:
            first, second = review_target(t), review_target(t)
            self.assertNotEqual(first, second)
            self.assertFalse(first.exists())
            session = LocalSession(p, m, t)
            try:
                self.assertEqual(session.server.server_address[0], "127.0.0.1")
                with urlopen(session.url, timeout=5) as response:
                    self.assertEqual(response.status, 200)
                    self.assertIn(b"DEXPI Engineering", response.read())
                self.assertFalse(session.target.exists())
            finally:
                session.close()
            self.assertFalse(session.thread.is_alive())
        self.assertEqual(original, (p.read_bytes(), m.read_bytes()))

    def test_invalid_project_does_not_create_output(self):
        p = DEMO / "project.json"
        with TemporaryDirectory() as t:
            bad = Path(t) / "bad.json"
            bad.write_text(json.dumps({}), encoding="utf-8")
            with self.assertRaises((ValueError, KeyError)):
                LocalSession(bad, None, t)
            self.assertEqual(list(Path(t).iterdir()), [bad])
            with self.assertRaisesRegex(ValueError, "existing folder"):
                LocalSession(p, None, Path(t)/"missing")

    def test_frozen_demo_resolves_next_to_executable(self):
        import shutil
        with TemporaryDirectory() as t:
            base = Path(t)
            shutil.copytree(DEMO, base / "demo")
            with patch("dexpi_engineering.launcher.sys.frozen", True, create=True), patch("dexpi_engineering.launcher.sys.executable", str(base / "DEXPI-Engineering.exe")):
                self.assertEqual(demo_paths(), (base / "demo" / "project.json", base / "demo" / "matrix.json"))

    def test_arguments_dispatch_only_to_cli(self):
        with patch("dexpi_engineering.cli.main", return_value=2) as cli, patch("dexpi_engineering.launcher.desktop") as ui:
            self.assertEqual(main(["matrix-check-routes", "project.json", "matrix.json"]), 2)
            cli.assert_called_once_with(["matrix-check-routes", "project.json", "matrix.json"])
            ui.assert_not_called()
        with patch("dexpi_engineering.launcher.desktop", return_value=0) as ui:
            self.assertEqual(main([]), 0)
            ui.assert_called_once_with()
