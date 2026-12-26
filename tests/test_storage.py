"""Cleanup and external observations on each native CI runner."""

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from typing import ContextManager, Iterator
from unittest.mock import Mock, patch

from venv_recipes import Runtime
from venv_recipes._runtime import Launcher
from venv_recipes._storage import Usage, display, measure, report_path, state_path


def link_directory(link: Path, target: Path) -> None:
    if os.name == "nt":
        subprocess.run(
            ["cmd.exe", "/d", "/c", "mklink", "/J", str(link), str(target)],
            capture_output=True,
            check=True,
        )
    else:
        link.symlink_to(target, target_is_directory=True)


class StorageTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name).resolve()
        self.prefix = self.work / "private environment"
        self.prefix.mkdir()
        (self.prefix / "pyvenv.cfg").touch()
        self.root = state_path(self.prefix, "venv-sample")
        runtime = Runtime(writable_directories=True)
        self.launcher = Launcher.from_settings(
            "venv-sample", json.dumps(runtime.settings()), False
        )
        self.launcher.environment(self.root)

    def clean(self, *args: str) -> str:
        stream = io.StringIO()
        with patch.object(sys, "prefix", str(self.prefix)), redirect_stdout(stream):
            self.launcher.clean(list(args))
        return stream.getvalue()

    def test_counts_survivors_and_opt_out_without_touching_other_packages(self) -> None:
        sibling = self.root.parent / "other"
        sibling.write_bytes(b"untouched")
        scratch = self.root / "tmp" / "temporary"
        scratch.write_bytes(b"123")
        cache = self.root / "cache" / "read only"
        cache.write_bytes(b"4567")
        cache.chmod(0o400)
        settings = self.root / "config" / "preferences"
        settings.write_bytes(b"retained")
        self.launcher.note_system_use(self.root)
        self.launcher.note_system_use(self.root)
        preview = self.clean()
        self.assertIn("7 B selected, 8 B kept", preview)
        self.assertIn("VENV_RECIPES_USE_SYSTEM=1", preview)
        self.assertIn("size unknown", preview)
        self.assertEqual(preview, self.clean())
        self.assertTrue(scratch.exists())
        self.clean("--apply")
        self.assertFalse(scratch.exists())
        self.assertFalse(cache.exists())
        self.assertEqual(settings.read_bytes(), b"retained")
        self.assertIn("0 B selected, 8 B kept", self.clean())
        self.assertIn("8 B selected, 0 B kept", self.clean("--all", "--apply"))
        self.assertFalse(self.root.exists())
        self.assertEqual(sibling.read_bytes(), b"untouched")

    def test_redirected_target_aborts_before_any_removal(self) -> None:
        outside = self.work / "external"
        outside.mkdir()
        marker = outside / "precious"
        marker.write_bytes(b"secret")
        temporary = self.root / "tmp"
        temporary.rmdir()
        link_directory(temporary, outside)
        cache = self.root / "cache" / "first"
        cache.write_bytes(b"one")
        with self.assertRaisesRegex(SystemExit, "redirected"):
            self.clean("--apply")
        self.assertTrue(cache.exists())
        self.assertIn("3 B selected", self.clean("--all", "--apply"))
        self.assertEqual(marker.read_bytes(), b"secret")

    def test_nested_redirect_is_not_followed_or_counted(self) -> None:
        outside = self.work / "external"
        outside.mkdir()
        marker = outside / "untouched"
        marker.write_bytes(b"external")
        shortcut = self.root / "cache" / "shortcut"
        link_directory(shortcut, outside)
        self.assertIn("0 B selected", self.clean("--apply"))
        self.assertFalse(shortcut.exists())
        self.assertEqual(marker.read_bytes(), b"external")

    def test_incomplete_measurement_is_never_reported_as_empty(self) -> None:
        cache = self.root / "cache"
        (cache / "payload").write_text("data")
        temporary = self.root / "tmp" / "partial"
        temporary.touch()
        original = os.scandir

        def denied(path: Path) -> ContextManager[Iterator[os.DirEntry[str]]]:
            if Path(path) == cache:
                raise PermissionError("test")
            return original(path)

        with patch("os.scandir", side_effect=denied):
            self.assertEqual(str(measure(cache, cache.stat().st_dev)), "size unknown")
            with self.assertRaisesRegex(SystemExit, "Nothing removed"):
                self.clean("--apply")
        self.assertTrue((cache / "payload").exists())
        self.assertTrue(temporary.exists())
        self.assertIn("incomplete", str(Usage(4, incomplete=True)))

    def test_incomplete_kept_directory_only_blocks_full_cleanup(self) -> None:
        settings = self.root / "config"
        scratch = self.root / "cache" / "scratch"
        scratch.write_bytes(b"abc")

        def partial(path: Path, device: int) -> Usage:
            if path == settings:
                return Usage(incomplete=True)
            return measure(path, device)

        with patch("venv_recipes._storage.measure", side_effect=partial):
            with self.assertRaisesRegex(SystemExit, "Nothing removed"):
                self.clean("--all", "--apply")
            self.assertTrue(scratch.exists())
            self.assertIn("3 B selected, size unknown kept", self.clean("--apply"))
            self.assertFalse(scratch.exists())
            self.assertTrue(settings.is_dir())

    def test_plugin_exit_zero_finishes_the_command_without_observation(self) -> None:
        plugin = SimpleNamespace(run=Mock(return_value=0), watch_files=Mock())
        with (
            patch.dict(os.environ, VENV_RECIPES_USE_SYSTEM="0"),
            patch.object(Launcher, "plugin", return_value=plugin),
        ):
            result = self.launcher.launch(
                "demo", [], root=self.root, sdk=self.root / "sdk"
            )
        self.assertEqual(result, 0)
        plugin.run.assert_called_once()
        plugin.watch_files.assert_not_called()

    def test_report_changed_files_only_and_recheck_current_sizes(self) -> None:
        unchanged = self.work / "unchanged"
        unchanged.touch()
        observed = self.work / "user file"
        private = self.root / "data" / "inside"
        secret = "sensitive argument"
        arguments = [
            "-I",
            "-B",
            "-c",
            "import sys; from pathlib import Path; "
            "Path(sys.argv[1]).write_bytes(b'123'); Path(sys.argv[2]).touch(); "
            "raise SystemExit(12)",
            str(observed),
            str(private),
            secret,
        ]

        def delegate(
            name: str, args: list[str], env: dict[str, str], root: Path
        ) -> None:
            args[0] = sys.executable

        plugin = SimpleNamespace(
            run=delegate, watch_files=lambda *_: [observed, unchanged, private]
        )
        with (
            patch.object(sys, "prefix", str(self.prefix)),
            patch.dict(os.environ, VENV_RECIPES_USE_SYSTEM="0"),
            patch.object(Launcher, "plugin", return_value=plugin),
            patch("os.execve", side_effect=AssertionError("Must record after exit")),
        ):
            result = self.launcher.launch(
                "demo", arguments, root=self.root, sdk=self.root / "sdk"
            )
        self.assertEqual(result, 12)
        (record,) = self.root.glob("observed-*.json")
        self.assertEqual(json.loads(record.read_text()), str(observed))
        observed.write_bytes(b"new contents")
        output = self.clean()
        self.assertIn(f"12 B  {observed}", output)
        self.assertNotIn(secret, output)
        self.assertNotIn(str(unchanged), output)
        self.clean("--apply")
        self.assertIn(str(observed), self.clean())
        observed.unlink()
        self.assertNotIn(str(observed), self.clean())
        observed.write_bytes(b"replacement")
        observed.rename(self.work / "backup")
        observed.mkdir()
        (observed / "personal").write_bytes(b"Hi")
        self.assertIn("size unknown", self.clean("--all", "--apply"))
        self.assertTrue((observed / "personal").exists())

    def test_unknown_records_cannot_select_an_outside_file_for_deletion(self) -> None:
        outside = self.work / "unrelated"
        outside.write_bytes(b"safe")
        (self.root / "observed-fake.json").write_text(json.dumps(str(outside)))
        (self.root / "observed-broken.json").write_text("{")
        output = self.clean("--all", "--apply")
        self.assertEqual(output.count("Invalid record"), 2)
        self.assertNotIn(str(outside), output)
        self.assertEqual(outside.read_bytes(), b"safe")

    def test_project_redirects_and_control_characters(self) -> None:
        target = self.work / "other"
        target.mkdir()
        (target / "private").write_bytes(b"data")
        link = self.work / "link"
        link_directory(link, target)
        stream = io.StringIO()
        with redirect_stdout(stream):
            report_path(link / "private", project=True)
        self.assertIn("size unknown", stream.getvalue())
        self.assertNotIn("4 B", stream.getvalue())
        self.assertNotIn("\n", display(Path("test\nfile")))
