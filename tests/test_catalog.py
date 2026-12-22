"""Discover catalog checks without a registry of tool names or runtime profiles."""

import json
import tempfile
import unittest
from importlib import import_module
from pathlib import Path

from wheel_recipes._runtime import Launcher
from wheel_recipes.downloader import manifest
from wheel_recipes.loader import load
from wheel_recipes.sources import digest

RECIPES = Path(__file__).resolve().parents[1] / "recipes"


def load_tests(
    loader: unittest.TestLoader, tests: unittest.TestSuite, pattern: str | None
) -> unittest.TestSuite:
    for path in sorted(RECIPES.glob("*/test_*.py")):
        module = import_module(f"recipes.{path.parent.name}.{path.stem}")
        tests.addTests(loader.loadTestsFromModule(module))
    return tests


class CatalogTests(unittest.TestCase):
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
                if package.downloader:
                    self.assertIn(
                        f"--manifest-sha256 {digest(manifest(package))}",
                        package.readme or "",
                    )
                runtime = package.runtime
                if runtime is None:
                    continue
                if package.readme and "--runtime-sha256" in package.readme:
                    self.assertIn(
                        f"--runtime-sha256 {package.runtime_sha256}", package.readme
                    )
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
