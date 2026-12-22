import unittest
from pathlib import Path

from venv_recipes import SDK
from venv_recipes.loader import load


class GoTests(unittest.TestCase):
    def test_toolchain_and_state(self) -> None:
        recipe = load(Path(__file__).parent)
        self.assertTrue(recipe.local_only)
        self.assertEqual(len(recipe.targets), 14)
        self.assertEqual(len(recipe.archives), 25)
        for target in recipe.targets.values():
            assert isinstance(target, SDK)
            self.assertEqual(target.commands, ("go", "gofmt"))
        runtime = recipe.runtime
        assert runtime
        self.assertEqual(
            runtime.always, {"GOROOT": "{install}", "GOTOOLCHAIN": "local"}
        )
        self.assertEqual(runtime.files["GOENV"], "config/env")
        self.assertEqual(runtime.directories["TEST_TELEMETRY_DIR"], "state/telemetry")
        self.assertTrue(runtime.writable_directories)
