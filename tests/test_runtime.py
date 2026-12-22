import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from wheel_recipes import Asset, Package, Runtime
from wheel_recipes._runtime import Launcher, make_writable, state_path
from wheel_recipes.runtime import runtime_files

POLICY = Runtime(
    directories={"DEMO_CACHE": "cache/demo"},
    files={"DEMO_CONFIG": "settings/nested/file.ini"},
    variables={"DEMO_UPDATE": "off"},
    always={"DEMO_ROOT": "{install}", "DEMO_TOOLS": "local"},
    cleanup_notice="Remember the external store.",
    writable_directories=True,
)


class RuntimeTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.prefix = Path(tmp.name).resolve() / "environment with spaces"
        self.prefix.mkdir()
        (self.prefix / "pyvenv.cfg").touch()
        self.launcher = Launcher.from_settings(
            "local-demo", json.dumps(POLICY.settings()), False
        )
        self.root = state_path(self.prefix, self.launcher.name)

    def clean(self, *args: str) -> str:
        stream = io.StringIO()
        with (
            patch.object(sys, "prefix", str(self.prefix)),
            patch.object(sys, "argv", ["clean", *args]),
            redirect_stdout(stream),
        ):
            self.launcher.clean()
        return stream.getvalue()

    def test_preview_cache_and_all(self) -> None:
        original = dict(os.environ)
        env = self.launcher.environment(self.root)
        self.assertEqual(original, dict(os.environ))
        settings = Path(env["DEMO_CONFIG"])
        self.assertFalse(settings.exists())
        settings.write_text("test")
        cache = Path(env["DEMO_CACHE"]) / "scratch"
        cache.touch()
        cache.parent.chmod(0o500)
        self.assertIn("Preview", self.clean())
        self.assertTrue(cache.exists())
        self.clean("--apply")
        self.assertTrue(settings.exists())
        self.assertFalse(cache.exists())
        self.assertIn("external store", self.clean("--all", "--apply"))
        self.assertFalse(self.root.exists())
        self.assertTrue(self.prefix.exists())

    def test_refuse_redirected_paths(self) -> None:
        outside = self.prefix.parent / "other"
        outside.mkdir()
        marker = outside / "file"
        marker.touch()
        with self.assertRaises(SystemExit):
            state_path(outside, "local-demo")
        self.root.mkdir(parents=True)
        (self.root / "cache").symlink_to(outside, target_is_directory=True)
        with self.assertRaises(SystemExit):
            self.clean("--apply")
        with self.assertRaises(SystemExit):
            self.launcher.environment(self.root)
        self.clean("--all", "--apply")
        self.assertTrue(marker.exists())

    def test_writable_cache_skips_redirects_and_shared_files(self) -> None:
        cache = self.root / "cache"
        cache.mkdir(parents=True)
        outside = self.prefix.parent / "other"
        outside.mkdir()
        marker = outside / "original"
        marker.touch()
        marker.chmod(0o400)
        shared = cache / "shared"
        os.link(marker, shared)
        link = cache / "link"
        link.symlink_to(outside, target_is_directory=True)
        private = cache / "private"
        private.touch()
        private.chmod(0o400)
        branches = ["child"]
        # Simulate a Windows walk that enters a junction despite followlinks=False.
        with patch("wheel_recipes._runtime.os") as system:
            system.name = "nt"
            system.walk.return_value = [
                (str(cache), ["link"], ["private", "shared"]),
                (str(link), branches, ["original"]),
            ]
            make_writable(cache)
        self.assertEqual(branches, [])
        self.assertEqual(marker.stat().st_mode & 0o200, 0)
        self.assertTrue(private.stat().st_mode & 0o200)

    def test_reject_unsafe_settings(self) -> None:
        for path in (
            "",
            "../escape",
            "/tmp/file",
            "cache//tmp",
            "C:/file",
            r"cache\file",
            "x/./a",
            "path/..",
        ):
            with self.subTest(path=path), self.assertRaises(ValueError):
                Runtime(files={"OUT": path})
        with self.assertRaises(ValueError):
            Runtime(files={"NO=VALUE": "file"})
        with self.assertRaises(ValueError):
            Runtime(directories={"DIR": "one"}, files={"DIR": "two"})
        with self.assertRaises(ValueError):
            Runtime(variables={"VALUE": "a\x00b"})

    def test_script_boundary(self) -> None:
        tag = "win_amd64"
        asset = Asset("https://example.org/demo.zip", "demo.exe", "LICENSE", "0" * 64)
        package = Package("local-demo", "1.2", "MIT", {tag: asset}, runtime=Runtime())
        files = runtime_files(package, tag, "info")
        self.assertIn(
            b"demo = _wheel_recipes_local_demo:run_0", files["info/entry_points.txt"]
        )
        self.assertIn(b"local-demo-clean =", files["info/entry_points.txt"])
        compile(files["_wheel_recipes_local_demo/__init__.py"], "launcher", "exec")
        self.assertFalse(any("plugin.py" in path for path in files))
        conflict = Asset(asset.url, "local-demo-clean.exe", "LICENSE", "0" * 64)
        with self.assertRaisesRegex(ValueError, "cleanup"):
            Package(package.name, "1.2", "MIT", {tag: conflict}, runtime=Runtime())

    @unittest.skipUnless(os.name == "posix", "POSIX process replacement")
    def test_real_launcher(self) -> None:
        exe = self.prefix / "share/wheel-recipes/local-demo/bin/demo"
        exe.parent.mkdir(parents=True)
        exe.write_text(
            '#!/bin/sh\necho "$1"\necho "$DEMO_CONFIG"\necho "$DEMO_ROOT"\necho "$DEMO_TOOLS"\necho "$DEMO_UPDATE"\nexit 12\n'
        )
        exe.chmod(0o755)
        command = (
            "import sys; from wheel_recipes._runtime import Launcher; "
            f"sys.prefix = {str(self.prefix)!r}; "
            f"Launcher.from_settings('local-demo', {json.dumps(POLICY.settings())!r}, False).launch('demo')"
        )
        for optout in ("0", "1"):
            result = subprocess.run(
                [sys.executable, "-c", command, "one argument"],
                env={
                    **os.environ,
                    "WHEEL_RECIPES_USE_SYSTEM": optout,
                    "DEMO_CONFIG": "outside",
                    "DEMO_UPDATE": "on",
                },
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 12, result.stderr)
            arg, config, root, tools, update = result.stdout.splitlines()
            self.assertEqual(arg, "one argument")
            self.assertEqual(config == "outside", optout == "1")
            self.assertEqual(Path(root), exe.parent.parent)
            self.assertEqual(tools, "local")
            self.assertEqual(update, "on" if optout == "1" else "off")
            if optout == "0":
                self.assertTrue(Path(config).is_relative_to(self.prefix))
