import tempfile
import unittest
from pathlib import Path

from recipes.go.plugin import watch_files
from venv_recipes import JSONReleases, SDKTemplate
from venv_recipes.loader import load


class GoTests(unittest.TestCase):
    def test_toolchain_and_state(self) -> None:
        recipe = load(Path(__file__).parent)
        self.assertEqual(recipe.name, "venv-go")
        self.assertFalse(recipe.local_only)
        manager = recipe.manager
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
        self.assertEqual(
            runtime.always, {"GOROOT": "{install}", "GOTOOLCHAIN": "local"}
        )
        self.assertEqual(runtime.variables["GOBIN"], "")
        self.assertEqual(runtime.files["GOENV"], "config/env")
        self.assertEqual(runtime.directories["TEST_TELEMETRY_DIR"], "state/telemetry")
        self.assertTrue(runtime.writable_directories)


class GoStorageTests(unittest.TestCase):
    def test_only_explicit_build_output_files_are_watched(self) -> None:
        with tempfile.TemporaryDirectory() as work:
            root = Path(work).resolve()
            (root / "go.mod").touch()
            (root / "out").mkdir()
            module_files = [root / "go.mod", root / "go.sum"]
            for arguments, output in (
                (["build", "-o=app"], "app"),
                (["build", "-v", "-o", "out/app"], "out/app"),
                (["build", "--", "-o", "app"], None),
                (["build", "-o", "out"], None),
                (["build", "-o", "missing/"], None),
                (["build", "-o"], None),
                (["run", ".", "-o", "child"], None),
            ):
                with self.subTest(arguments=arguments):
                    args = ["go", "-C", str(root), *arguments]
                    files = watch_files("go", args, {"GOWORK": "off"})
                    expected = [root / output] if output else []
                    self.assertEqual(files, module_files + expected)

    def test_module_and_workspace_can_be_in_different_directories(self) -> None:
        with tempfile.TemporaryDirectory() as work:
            root = Path(work).resolve()
            module = root / "module"
            src = module / "src"
            src.mkdir(parents=True)
            (root / "go.work").touch()
            (module / "go.mod").touch()
            files = watch_files("go.exe", ["go", "-C", str(src), "build"], {})
            self.assertEqual(
                set(files),
                {
                    module / "go.mod",
                    module / "go.sum",
                    root / "go.work",
                    root / "go.work.sum",
                },
            )
            args = ["go", f"-C={src}", "mod", "init"]
            files = watch_files("go", args, {"GOWORK": "off"})
            self.assertIn(src / "go.mod", files)
            self.assertNotIn(root / "go.work", files)
            self.assertIn(
                src / "program",
                watch_files(
                    "go", ["go", "-C", str(src), "build", "-o", "program", "."], {}
                ),
            )
            self.assertEqual(watch_files("gofmt", ["gofmt", "demo.go"], {}), [])
            self.assertEqual(watch_files("go", ["go", "version"], {}), [])
