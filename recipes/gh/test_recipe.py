import unittest
from pathlib import Path

from venv_recipes import BinaryTemplate, GitHubReleases
from venv_recipes.loader import load
from venv_recipes.platforms import is_windows


class GitHubCLITests(unittest.TestCase):
    def test_release_layout_and_privacy_settings(self) -> None:
        recipe = load(Path(__file__).parent)
        self.assertEqual(recipe.name, "venv-gh")
        self.assertFalse(recipe.local_only)
        manager = recipe.manager
        assert manager
        self.assertEqual(
            manager.source,
            GitHubReleases("cli/cli", checksums="gh_{version}_checksums.txt"),
        )
        self.assertEqual(len(manager.targets), 9)
        for tag, template in manager.targets.items():
            assert isinstance(template, BinaryTemplate)
            target = manager.target(tag, "3.2.1", "f" * 64)
            self.assertIn("/releases/download/v3.2.1/gh_3.2.1_", target.url)
            layout = target.layout
            assert layout
            if is_windows(tag):
                self.assertEqual(layout.binary, "bin/gh.exe")
                self.assertEqual(layout.license_file, "LICENSE")
            else:
                root = (
                    target.url.rsplit("/", 1)[1]
                    .removesuffix(".tar.gz")
                    .removesuffix(".zip")
                )
                self.assertEqual(layout.binary, root + "/bin/gh")
                self.assertEqual(layout.license_file, root + "/LICENSE")
        runtime = recipe.runtime
        assert runtime
        self.assertEqual(runtime.directories["GH_CONFIG_DIR"], "config/gh")
        self.assertEqual(runtime.variables["GH_TELEMETRY"], "disabled")
        self.assertIn("keychain", runtime.cleanup_notice)
