import unittest
from pathlib import Path

from wheel_recipes import Asset
from wheel_recipes.loader import load
from wheel_recipes.platforms import is_windows


class GitHubCLITests(unittest.TestCase):
    def test_release_layout_and_privacy_settings(self) -> None:
        recipe = load(Path(__file__).parent)
        self.assertEqual(len(recipe.targets), 9)
        for tag, target in recipe.targets.items():
            assert isinstance(target, Asset)
            if is_windows(tag):
                self.assertEqual(target.binary, "bin/gh.exe")
            else:
                self.assertTrue(target.binary.endswith("/bin/gh"))
        runtime = recipe.runtime
        assert runtime
        self.assertEqual(runtime.directories["GH_CONFIG_DIR"], "config/gh")
        self.assertEqual(runtime.variables["GH_TELEMETRY"], "disabled")
        self.assertIn("keychain", runtime.cleanup_notice)
