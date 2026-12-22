"""Discover catalog checks without a registry of tool names or runtime profiles."""

import json
import tempfile
import unittest
from importlib import import_module
from pathlib import Path

from scripts.review import review
from venv_recipes._runtime import Launcher
from venv_recipes.loader import load

RECIPES = Path(__file__).resolve().parents[1] / "recipes"


def load_tests(
    loader: unittest.TestLoader, tests: unittest.TestSuite, pattern: str | None
) -> unittest.TestSuite:
    for path in sorted(RECIPES.glob("*/test_*.py")):
        module = import_module(f"recipes.{path.parent.name}.{path.stem}")
        tests.addTests(loader.loadTestsFromModule(module))
    return tests


class CatalogTests(unittest.TestCase):
    def test_release_examples_commands_and_pins(self) -> None:
        diff = review(RECIPES)
        self.assertFalse(diff, diff)

    def test_reference_locks_match_their_recipe_and_path(self) -> None:
        for path in sorted(RECIPES.glob("*/locks/*/*.json")):
            with self.subTest(lock=path.relative_to(RECIPES)):
                manager = load(path.parents[2]).manager
                self.assertIn(path.stem, manager.targets)
                target = manager.read_lock(path.stem, path)
                self.assertEqual(target.version, path.parent.name)
                self.assertIsNotNone(target.receipt_sha256)

    def test_distribution_names_are_unique(self) -> None:
        # A PR can change just one recipe and collide with an unchanged one.
        owners: dict[str, Path] = {}
        for path in sorted(RECIPES.glob("*/recipe.py")):
            name = load(path).name
            if name in owners:
                self.fail(f"{path} and {owners[name]} both define {name}")
            owners[name] = path

    def test_recipe_settings(self) -> None:
        for path in sorted(RECIPES.glob("*/recipe.py")):
            with (
                self.subTest(recipe=path.parent.name),
                tempfile.TemporaryDirectory() as tmp,
            ):
                package = load(path)
                runtime = package.runtime
                launcher = Launcher.from_settings(
                    package.name,
                    json.dumps(runtime.settings()),
                    runtime.plugin is not None,
                )
                root = Path(tmp).resolve()
                env = launcher.environment(root)
                for key in (
                    *runtime.directories,
                    *runtime.files,
                    "HOME",
                    "XDG_DATA_HOME",
                    "XDG_CONFIG_HOME",
                    "XDG_CACHE_HOME",
                    "XDG_STATE_HOME",
                    "TMPDIR",
                    "TMP",
                    "TEMP",
                ):
                    self.assertTrue(Path(env[key]).is_relative_to(root))
                for key in runtime.variables:
                    self.assertEqual(env[key], runtime.variables[key])
