"""Guards the version metadata that the release workflow checks."""

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from phonedeck import __version__  # noqa: E402


class ReleaseMetadataTests(unittest.TestCase):
    def test_package_pyproject_and_changelog_agree(self):
        pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        match = re.search(r'(?m)^version = "([^"]+)"$', pyproject)
        self.assertIsNotNone(match, "pyproject.toml has no project version")
        self.assertEqual(match.group(1), __version__)

        changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertRegex(
            changelog,
            rf"(?m)^## \[{re.escape(__version__)}\]",
            "add a changelog section for the version being released",
        )


if __name__ == "__main__":
    unittest.main()
