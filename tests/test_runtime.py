import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from venv_recipes import BinaryTemplate, GitHubReleases, Manager, Package, Runtime
from venv_recipes._runtime import Launcher
from venv_recipes._storage import install_lock, make_writable, state_path
from venv_recipes.manager import render_manager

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
            "venv-demo", json.dumps(POLICY.settings()), False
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

    def test_cleanup_respects_the_lock_before_the_first_install_creates_state(
        self,
    ) -> None:
        with install_lock(self.root):
            self.assertFalse(self.root.exists())
            self.assertIn("0 B selected", self.clean())
            for args in (("--apply",), ("--all", "--apply")):
                with (
                    self.subTest(args=args),
                    self.assertRaisesRegex(SystemExit, "lock"),
                ):
                    self.clean(*args)
            self.assertFalse(self.root.exists())

    def test_refuse_redirected_paths(self) -> None:
        outside = self.prefix.parent / "other"
        outside.mkdir()
        marker = outside / "file"
        marker.touch()
        with self.assertRaises(SystemExit):
            state_path(outside, "venv-demo")
        self.root.mkdir(parents=True)
        (self.root / "cache").symlink_to(outside, target_is_directory=True)
        with self.assertRaises(SystemExit):
            self.clean("--apply")
        with self.assertRaises(SystemExit):
            self.launcher.environment(self.root)
        self.clean("--all", "--apply")
        self.assertTrue(marker.exists())

    def test_interrupted_cleanup_scan_releases_the_lock_and_keeps_files(self) -> None:
        self.launcher.environment(self.root)
        cached = self.root / "cache" / "keep"
        cached.touch()
        with (
            patch(
                "venv_recipes._runtime.preview_private_cleanup",
                side_effect=KeyboardInterrupt,
            ),
            self.assertRaises(SystemExit) as stopped,
        ):
            self.clean("--apply")
        self.assertEqual(stopped.exception.code, 130)
        self.assertTrue(cached.exists())
        self.clean("--apply")
        self.assertFalse(cached.exists())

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
        with patch("venv_recipes._storage.os") as system:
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

    def test_editing_exported_settings_preserves_the_next_manifest(self) -> None:
        runtime = Runtime(directories={"CACHE": "cache/demo"})
        settings = runtime.settings()
        paths = settings["directories"]
        assert isinstance(paths, dict)
        paths.clear()
        self.assertEqual(runtime.manifest()["directories"], {"CACHE": "cache/demo"})

    def test_script_boundary(self) -> None:
        tag = "win_amd64"
        spec = BinaryTemplate("demo.zip", "demo.exe", "LICENSE")
        manager = Manager(GitHubReleases("example/demo"), {tag: spec})
        package = Package("venv-demo", "1.2", "MIT", manager, Runtime(), readme="Demo")
        _, data = render_manager(package)
        with zipfile.ZipFile(io.BytesIO(data)) as wheel:
            scripts = wheel.read("venv_demo-1.2.dist-info/entry_points.txt")
            self.assertIn(b"demo = _venv_recipes_venv_demo:run_0", scripts)
            self.assertIn(b"venv-demo-clean =", scripts)
            compile(
                wheel.read("_venv_recipes_venv_demo/__init__.py"), "launcher", "exec"
            )
            self.assertFalse(any("plugin.py" in path for path in wheel.namelist()))
        conflict = BinaryTemplate("demo.zip", "venv-demo-clean.exe", "LICENSE")
        with self.assertRaisesRegex(ValueError, "cleanup"):
            Package(
                package.name,
                "1.2",
                "MIT",
                Manager(manager.source, {tag: conflict}),
                Runtime(),
            )

    @unittest.skipUnless(os.name == "posix", "POSIX process replacement")
    def test_real_launcher(self) -> None:
        exe = self.root / "versions/1.2/tree/bin/demo"
        exe.parent.mkdir(parents=True)
        exe.write_text(
            '#!/bin/sh\necho "$1"\necho "$DEMO_CONFIG"\necho "$DEMO_ROOT"\necho "$DEMO_TOOLS"\necho "$DEMO_UPDATE"\nexit 12\n'
        )
        exe.chmod(0o755)
        command = (
            "from pathlib import Path; from venv_recipes._runtime import Launcher; "
            "import sys; "
            f"launcher = Launcher.from_settings('venv-demo', {json.dumps(POLICY.settings())!r}, False); "
            f"sys.exit(launcher.launch('demo', sys.argv[1:], root=Path({str(self.root)!r}), sdk=Path({str(exe.parent.parent)!r})))"
        )
        for optout in ("0", "1"):
            result = subprocess.run(
                [sys.executable, "-c", command, "one argument"],
                env={
                    **os.environ,
                    "VENV_RECIPES_USE_SYSTEM": optout,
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
