import unittest
from pathlib import Path

from venv_recipes import JSONReleases, SDKTemplate
from venv_recipes.loader import load


class GoTests(unittest.TestCase):
    def test_toolchain_and_state(self) -> None:
        recipe = load(Path(__file__).parent)
        self.assertEqual(recipe.name, "venv-go")
        self.assertFalse(recipe.local_only)
        manager = recipe.manager
        assert manager
        self.assertEqual(
            manager.source,
            JSONReleases(
                "https://go.dev/dl/", "https://go.dev/dl/?mode=json&include=all", "go"
            ),
        )
        self.assertEqual(len(manager.targets), 14)
        self.assertEqual(len(manager.archives), 25)
        for tag, template in {**manager.targets, **manager.archives}.items():
            assert isinstance(template, SDKTemplate)
            self.assertEqual(template.commands, ("go", "gofmt"))
            target = manager.target(tag, "1.30rc1", "0" * 64)
            self.assertTrue(target.url.startswith("https://go.dev/dl/go1.30rc1."))
            self.assertEqual(target.url.endswith(".zip"), tag.startswith("win"))
            self.assertEqual(target.root, "go")
        runtime = recipe.runtime
        assert runtime
        self.assertEqual(
            runtime.always, {"GOROOT": "{install}", "GOTOOLCHAIN": "local"}
        )
        self.assertEqual(runtime.variables["GOBIN"], "")
        self.assertEqual(runtime.files["GOENV"], "config/env")
        self.assertEqual(runtime.directories["TEST_TELEMETRY_DIR"], "state/telemetry")
        self.assertTrue(runtime.writable_directories)
