"""Exercise an otherwise unknown project through the public extension API."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from venv_recipes import Package, Runtime, read_plugin
from venv_recipes.loader import load
from venv_recipes.manager import build, manifest, verify_manager
from venv_recipes.wheel import digest


class PluginTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.archive = self.root / "sample.zip"
        with zipfile.ZipFile(self.archive, "w") as archive:
            command = zipfile.ZipInfo("bin/sample")
            command.create_system = 3
            command.external_attr = 0o100755 << 16
            archive.writestr(command, b"sample")
            archive.writestr("LICENSE", b"MIT")
        self.sha = digest(self.archive.read_bytes())
        self.directory = self.root / "new-project"
        self.directory.mkdir()
        self.recipe = self.directory / "recipe.py"
        self.recipe.write_text(
            "from venv_recipes import BinaryTemplate, GitHubReleases, Manager, Package, Runtime, read_plugin\n"
            "binary = BinaryTemplate('sample.zip', 'bin/sample', 'LICENSE')\n"
            "manager = Manager(GitHubReleases('example/sample'), {tag: binary for tag in ('linux_x86_64', 'linux_aarch64', 'macosx_13_0_x86_64', 'macosx_13_0_arm64')})\n"
            "recipe = Package('venv-sample', '1.0', 'MIT', manager, readme='Demo', "
            "runtime=Runtime(variables={'SAMPLE': 'private'}, plugin=read_plugin(__file__)))\n"
        )
        self.marker = self.root / "imported"
        self.plugin = self.directory / "plugin.py"
        self.plugin.write_text(
            "from pathlib import Path\n"
            f"Path({str(self.marker)!r}).touch()\n"
            "def run(command, args, env, root):\n"
            "    print(command, args[1], env['SAMPLE'], root.name)\n"
            "    return 17\n"
            "def clean_project(root, project, apply):\n"
            "    print(root.name, project.name, apply)\n"
        )
        self.package = load(self.directory)
        self.pin = digest(manifest(self.package))

    def generate(self, package: Package, destination: str = "out") -> Path:
        wheel, _ = build(package, self.root / destination)
        return wheel

    def test_build_and_verify_without_importing_the_plugin(self) -> None:
        wheel = self.generate(self.package)
        pin = subprocess.check_output(
            [
                sys.executable,
                "-B",
                "-m",
                "venv_recipes",
                "manager-hash",
                str(self.directory),
            ],
            text=True,
        ).strip()
        self.assertEqual(self.pin, pin)
        self.recipe.unlink()
        self.plugin.unlink()
        with patch("ast.parse", side_effect=AssertionError):
            self.assertEqual(
                verify_manager(wheel, pin, "Demo"),
                digest(wheel.read_bytes()),
            )
        self.assertFalse(self.marker.exists())
        with zipfile.ZipFile(wheel) as z:
            self.assertIn("_venv_recipes_venv_sample/plugin.py", z.namelist())
            self.assertFalse(any(path.endswith("/recipe.py") for path in z.namelist()))

    def test_changed_plugin_settings_or_removed_hook_cannot_reuse_pin(self) -> None:
        runtime = self.package.runtime
        assert runtime and runtime.plugin
        for i, changed in enumerate(
            (
                replace(
                    runtime, plugin=runtime.plugin.replace("return 17", "return 18")
                ),
                replace(runtime, variables={"SAMPLE": "other"}),
                replace(runtime, plugin=None),
            )
        ):
            with self.subTest(runtime=i):
                # Even a complete rebuild with a fresh manifest and RECORD must fail.
                wheel = self.generate(replace(self.package, runtime=changed), str(i))
                with self.assertRaisesRegex(ValueError, "manifest"):
                    verify_manager(wheel, self.pin, "Demo")
        self.assertFalse(self.marker.exists())

    def test_reject_tampered_plugin_file(self) -> None:
        wheel = self.generate(self.package)
        with zipfile.ZipFile(wheel) as z:
            files = {path: z.read(path) for path in z.namelist()}
        files["_venv_recipes_venv_sample/plugin.py"] += b"\n# modified"
        with zipfile.ZipFile(wheel, "w") as z:
            for path, data in files.items():
                z.writestr(path, data)
        with self.assertRaisesRegex(ValueError, "plugin.py"):
            verify_manager(wheel, self.pin, "Demo")
        self.assertFalse(self.marker.exists())

    @unittest.skipUnless(os.name == "posix", "POSIX sample command")
    def test_only_the_installed_package_supplies_hooks(self) -> None:
        wheel = self.generate(self.package)
        (self.root / "pyvenv.cfg").touch()
        (self.root / "plugin.py").write_text("raise AssertionError('wrong module')")
        self.plugin.unlink()

        def run(entry: str, *args: str) -> subprocess.CompletedProcess[str]:
            code = (
                f"import sys; sys.prefix={str(self.root)!r}; sys.path.insert(0, {str(wheel)!r}); "
                f"from _venv_recipes_venv_sample import {entry}; sys.exit({entry}())"
            )
            return subprocess.run(
                [sys.executable, "-B", "-c", code, *args],
                cwd=self.root,
                env={**os.environ, "VENV_RECIPES_USE_SYSTEM": "0"},
                capture_output=True,
                text=True,
            )

        self.assertFalse(self.marker.exists())
        install = run(
            "manage", "use", "1.0", "--archive", str(self.archive), "--sha256", self.sha
        )
        self.assertEqual(install.returncode, 0, install.stderr)
        self.assertFalse(self.marker.exists())
        result = run("run_0", "hello")
        self.assertEqual(result.returncode, 17, result.stderr)
        self.assertEqual(result.stdout.strip(), "sample hello private venv-sample")
        self.assertTrue(self.marker.exists())
        for flags, expected in [((), "False"), (("--apply",), "True")]:
            result = run("cleanup", "--project", str(self.directory), *flags)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(f"venv-sample new-project {expected}", result.stdout)
        self.assertNotEqual(run("cleanup", "--project", ".", "--all").returncode, 0)

    def test_reject_missing_oversize_or_redirected_plugin(self) -> None:
        self.plugin.unlink()
        with self.assertRaises(ValueError):
            read_plugin(self.recipe)
        self.plugin.symlink_to(self.recipe)
        with self.assertRaises(ValueError):
            read_plugin(self.recipe)
        self.plugin.unlink()
        for text in ("# empty", "def run(", "#" * 65537):
            self.plugin.write_text(text)
            with self.assertRaises(ValueError):
                read_plugin(self.recipe)

    def test_policy_is_order_independent_and_bound_to_package(self) -> None:
        one = Runtime(variables={"FIRST": "a", "SECOND": "b"})
        two = Runtime(variables={"SECOND": "b", "FIRST": "a"})
        self.assertEqual(
            manifest(replace(self.package, runtime=one)),
            manifest(replace(self.package, runtime=two)),
        )
        self.assertNotEqual(
            manifest(self.package), manifest(replace(self.package, name="other"))
        )
        first = self.generate(replace(self.package, runtime=one), "a")
        second = self.generate(replace(self.package, runtime=two), "b")
        self.assertEqual(first.read_bytes(), second.read_bytes())
        with zipfile.ZipFile(first) as z:
            policy = json.loads(z.read("venv_sample-1.0.dist-info/upstream.json"))
        self.assertIsNone(policy["runtime"]["plugin_sha256"])
