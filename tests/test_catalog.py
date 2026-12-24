"""Discover catalog checks without a registry of tool names or runtime profiles."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from importlib import import_module
from pathlib import Path
from unittest.mock import patch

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


class CatalogStorageTests(unittest.TestCase):
    def test_child_files_and_temporary_directories_stay_private(self) -> None:
        for path in sorted(RECIPES.glob("*/recipe.py")):
            with (
                self.subTest(recipe=path.parent.name),
                tempfile.TemporaryDirectory() as work,
            ):
                root = Path(work).resolve()
                outside = root / "host"
                outside.mkdir()
                state = root / "venv" / "var" / "venv-recipes" / path.parent.name
                package = load(path)
                runtime = package.runtime
                launcher = Launcher.from_settings(
                    package.name,
                    json.dumps(runtime.settings()),
                    runtime.plugin is not None,
                )
                keys = [
                    "HOME",
                    "XDG_DATA_HOME",
                    "XDG_CONFIG_HOME",
                    "XDG_STATE_HOME",
                    "XDG_CACHE_HOME",
                    "TMP",
                    "TEMP",
                    "TMPDIR",
                    *runtime.directories,
                ]
                if os.name == "nt":
                    keys.extend(["USERPROFILE", "APPDATA", "LOCALAPPDATA"])
                inherited = dict.fromkeys([*keys, *runtime.files], str(outside))
                with patch.dict(os.environ, inherited):
                    env = launcher.environment(state)
                    for key in inherited:
                        self.assertEqual(os.environ[key], str(outside))
                child = """
import json, os, sys, tempfile
from pathlib import Path
root = Path(sys.argv[1])
dirs, files = json.loads(sys.argv[2])
paths = [Path.home(), Path(tempfile.gettempdir()), *(Path(os.environ[k]) for k in dirs)]
for folder in paths:
    assert folder.resolve().is_relative_to(root), folder
    (folder / "test-output").write_bytes(b"fixture")
for key in files:
    path = Path(os.environ[key])
    assert path.resolve().is_relative_to(root), path
    path.write_bytes(b"fixture")
"""
                subprocess.run(
                    [
                        sys.executable,
                        "-I",
                        "-B",
                        "-c",
                        child,
                        str(state),
                        json.dumps([keys, list(runtime.files)]),
                    ],
                    cwd=root,
                    env=env,
                    check=True,
                )
                self.assertEqual(list(outside.iterdir()), [])
                self.assertTrue((state / "tmp" / "test-output").is_file())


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
