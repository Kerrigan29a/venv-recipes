import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import chdir, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from wheel_recipes import Asset, Package
from wheel_recipes._runtime import clean, environment, ledger, run_lake, state_path
from wheel_recipes.runtime import runtime_files


class RuntimeTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.prefix = Path(tmp.name).resolve() / "environment with spaces"
        self.prefix.mkdir()
        (self.prefix / "pyvenv.cfg").touch()

    def clean(self, profile: str, *args: str) -> str:
        stream = io.StringIO()
        with (
            patch.object(sys, "prefix", str(self.prefix)),
            patch.object(sys, "argv", ["clean", *args]),
            redirect_stdout(stream),
        ):
            clean("local-" + profile, profile)
        return stream.getvalue()

    def test_scoped_paths(self) -> None:
        cases = {
            "gh": ("GH_CONFIG_DIR", "XDG_DATA_HOME", "XDG_STATE_HOME"),
            "go": (
                "GOPATH",
                "GOMODCACHE",
                "GOCACHE",
                "GOENV",
                "TEST_TELEMETRY_DIR",
                "GOTMPDIR",
            ),
            "lean": ("ELAN_HOME", "MATHLIB_CACHE_DIR", "LAKE_CONFIG", "LAKE_CACHE_DIR"),
            "rclone": ("RCLONE_CONFIG", "RCLONE_CACHE_DIR", "RCLONE_TEMP_DIR"),
            "gum": ("TMPDIR", "TMP", "TEMP"),
        }
        original = dict(os.environ)
        for profile, keys in cases.items():
            root = state_path(self.prefix, "local-" + profile)
            env = environment(root, profile)
            for key in (*keys, "HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "TMPDIR"):
                self.assertTrue(Path(env[key]).is_relative_to(root))
        self.assertEqual(original, dict(os.environ))

    def test_preview_cache_and_all(self) -> None:
        root = state_path(self.prefix, "local-rclone")
        env = environment(root, "rclone")
        settings = Path(env["RCLONE_CONFIG"])
        settings.write_text("test")
        cache = Path(env["RCLONE_CACHE_DIR"]) / "scratch"
        cache.touch()
        self.assertIn("Preview", self.clean("rclone"))
        self.assertTrue(cache.exists())
        self.clean("rclone", "--apply")
        self.assertTrue(settings.exists())
        self.assertFalse(cache.exists())
        self.clean("rclone", "--all", "--apply")
        self.assertFalse(root.exists())
        self.assertTrue(self.prefix.exists())

    def test_refuse_redirected_paths(self) -> None:
        outside = self.prefix.parent / "other"
        outside.mkdir()
        marker = outside / "file"
        marker.touch()
        with self.assertRaises(SystemExit):
            state_path(outside, "local-go")
        root = state_path(self.prefix, "local-go")
        root.mkdir(parents=True)
        (root / "cache").symlink_to(outside, target_is_directory=True)
        with self.assertRaises(SystemExit):
            self.clean("go", "--apply")
        with self.assertRaises(SystemExit):
            environment(root, "go")
        self.clean("go", "--all", "--apply")
        self.assertTrue(marker.exists())

    def test_record_only_new_unchanged_lake_files_in_this_project(self) -> None:
        root = state_path(self.prefix, "local-lean")
        env = environment(root, "lean")
        project = self.prefix.parent / "project"
        build = project / ".lake/build"
        build.mkdir(parents=True)
        previous = build / "existing"
        previous.touch()
        outside = project / "user-file"
        outside.touch()
        (build / "link").symlink_to(outside)
        args = [
            sys.executable,
            "-c",
            "from pathlib import Path; Path('.lake/build/new').touch(); Path('.lake/build/edit').touch()",
        ]
        with chdir(project):
            self.assertEqual(run_lake(args, env, root), 0)
        changed = build / "edit"
        changed.write_text("updated")
        journal = ledger(root, project)
        entries = json.loads(journal.read_text())
        self.assertEqual(set(entries), {".lake/build/new", ".lake/build/edit"})
        entries[str(outside)] = entries[".lake/build/new"]
        journal.write_text(json.dumps(entries))
        self.clean("lean", "--project", str(project))
        self.assertTrue((build / "new").exists())
        self.clean("lean", "--project", str(project), "--apply")
        self.assertFalse((build / "new").exists())
        self.assertEqual(changed.read_text(), "updated")
        self.assertTrue(previous.exists())
        self.assertTrue(outside.exists())
        self.assertTrue((build / "link").is_symlink())

    def test_only_new_empty_lake_directories_are_removed(self) -> None:
        root = state_path(self.prefix, "local-lean")
        env = environment(root, "lean")
        project = self.prefix.parent / "project"
        project.mkdir()
        args = [
            sys.executable,
            "-c",
            "from pathlib import Path; Path('.lake/config/sub').mkdir(parents=True)",
        ]
        with chdir(project):
            self.assertEqual(run_lake(args, env, root), 0)
        self.clean("lean", "--project", str(project), "--apply")
        self.assertFalse((project / ".lake").exists())

    def test_script_boundary(self) -> None:
        tag = "win_amd64"
        asset = Asset("https://example.org/demo.zip", "gh.exe", "LICENSE", "0" * 64)
        with self.assertRaises(ValueError):
            Package("local-gh", "1.2", "MIT", {tag: asset}, runtime="gum")
        package = Package("local-gh", "1.2", "MIT", {tag: asset}, runtime="gh")
        files = runtime_files(package, tag, "info")
        self.assertIn(
            b"gh = _wheel_recipes_local_gh:run_0", files["info/entry_points.txt"]
        )
        self.assertIn(b"local-gh-clean =", files["info/entry_points.txt"])
        compile(files["_wheel_recipes_local_gh.py"], "launcher", "exec")

    @unittest.skipUnless(os.name == "posix", "POSIX process replacement")
    def test_real_launcher(self) -> None:
        exe = self.prefix / "share/wheel-recipes/local-gh/bin/gh"
        exe.parent.mkdir(parents=True)
        exe.write_text('#!/bin/sh\necho "$1"\necho "$GH_CONFIG_DIR"\nexit 12\n')
        exe.chmod(0o755)
        command = (
            "import sys; from wheel_recipes._runtime import launch; "
            f"sys.prefix = {str(self.prefix)!r}; launch('local-gh', 'gh', 'gh')"
        )
        for optout in ("0", "1"):
            result = subprocess.run(
                [sys.executable, "-c", command, "one argument"],
                env={
                    **os.environ,
                    "WHEEL_RECIPES_USE_SYSTEM": optout,
                    "GH_CONFIG_DIR": "outside",
                },
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 12, result.stderr)
            arg, config = result.stdout.splitlines()
            self.assertEqual(arg, "one argument")
            self.assertEqual(config == "outside", optout == "1")
            if optout == "0":
                self.assertTrue(Path(config).is_relative_to(self.prefix))
