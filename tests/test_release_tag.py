"""Release tags must match the installed Python package version."""
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location(
    "release_tag", Path(__file__).resolve().parents[1] / "packaging" / "release_tag.py"
)
release_tag = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release_tag)


class ReleaseTagTests(unittest.TestCase):
    def test_beta_tag(self):
        self.assertEqual(release_tag.release_metadata("v0.7.0-beta.1", "0.7.0b1"),
                         {"version": "0.7.0-beta.1", "prerelease": "true"})

    def test_stable_and_other_prereleases(self):
        for tag, package, status in (
            ("v1.2.3", "1.2.3", "false"),
            ("v1.2.3-alpha.2", "1.2.3a2", "true"),
            ("v1.2.3-rc.3", "1.2.3rc3", "true"),
        ):
            with self.subTest(tag=tag):
                self.assertEqual(release_tag.release_metadata(tag, package)["prerelease"], status)

    def test_reject_mismatch_and_unrecognised_tags(self):
        for tag, package in (
            ("v0.7.0-beta.1", "0.6.0"),
            ("v0.7.0", "0.7.0b1"),
            ("v01.2.3", "1.2.3"),
            ("v1.2.3-beta.01", "1.2.3b1"),
            ("main", "1.2.3"),
            ("v1.2.3+local", "1.2.3"),
        ):
            with self.subTest(tag=tag):
                with self.assertRaises(ValueError):
                    release_tag.release_metadata(tag, package)
