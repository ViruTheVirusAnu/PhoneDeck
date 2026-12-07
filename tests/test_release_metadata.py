"""Guards the version metadata that the release workflow checks."""

import re
import unittest
from pathlib import Path

from phonedeck import __version__

ROOT = Path(__file__).resolve().parents[1]


class ReleaseMetadataTests(unittest.TestCase):
    def test_package_pyproject_and_changelog_agree(self):
        pyproject = (ROOT / "pyproject.toml").read_text()
        match = re.search(r'(?m)^version = "([^"]+)"$', pyproject)
        self.assertIsNotNone(match, "pyproject.toml has no project version")
        self.assertEqual(match.group(1), __version__)

        changelog = (ROOT / "CHANGELOG.md").read_text()
        self.assertRegex(
            changelog,
            rf"(?m)^## \[{re.escape(__version__)}\]",
            "add a changelog section for the version being released",
        )


if __name__ == "__main__":
    unittest.main()
