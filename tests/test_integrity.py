"""Verify complete disposable environments without starting their interpreters."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from venv_recipes import integrity
from venv_recipes._parallel import default_workers, workers
from venv_recipes.integrity import audit, snapshot
from venv_recipes.wheel import digest


class IntegrityTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.venv = self.root / "project venv"
        self.launcher = self.venv / "bin" / "tool"
        self.launcher.parent.mkdir(parents=True)
        self.launcher.write_bytes(b"original")
        (self.venv / "pyvenv.cfg").touch()
        self.package = self.venv / "lib" / "site-packages"
        self.package.mkdir(parents=True)
        self.library = self.venv / "var" / "venv-recipes" / "demo" / "sdk" / "lib"
        self.library.mkdir(parents=True)
        (self.library / "file").write_bytes(b"library")
        self.baseline = self.root / "trusted.jsonl"

    def test_detect_added_removed_and_replaced(self) -> None:
        sha = snapshot(self.venv, self.baseline)
        self.assertEqual(sha, digest(self.baseline.read_bytes()))
        self.assertGreater(audit(self.venv, self.baseline, sha), 3)
        info = self.launcher.stat()
        self.launcher.write_bytes(b"modified")
        os.utime(self.launcher, ns=(info.st_atime_ns, info.st_mtime_ns))
        (self.library / "file").unlink()
        (self.package / "extra.pth").write_text("import sys\n")
        with self.assertRaises(ValueError) as error:
            audit(self.venv, self.baseline, sha)
        message = str(error.exception)
        self.assertIn("changed 'bin/tool'", message)
        self.assertIn("removed 'var/venv-recipes/demo/sdk/lib/file'", message)
        self.assertIn("added 'lib/site-packages/extra.pth'", message)
        self.assertEqual(sha, digest(self.baseline.read_bytes()))

    def test_audit_compares_path_components_and_counts_beyond_the_sample(self) -> None:
        sha = snapshot(self.venv, self.baseline)
        self.launcher.unlink()
        # A depth-first walk finishes bin/ before visiting its sibling bin-extra.
        (self.venv / "bin-extra").touch()
        for i in range(30):
            (self.package / f"{i:02}").touch()
        with self.assertRaises(ValueError) as error:
            audit(self.venv, self.baseline, sha, workers=2)
        lines = str(error.exception).splitlines()
        self.assertEqual(lines[0], "Environment differs at 32 paths")
        self.assertEqual(lines[1:3], ["removed 'bin/tool'", "added 'bin-extra'"])
        self.assertEqual(lines[-2], "added 'lib/site-packages/27'")
        self.assertEqual(lines[-1], "Only the first 30 differences are shown.")

    def test_parallel_results_are_identical_and_failures_propagate(self) -> None:
        for i in range(257):
            (self.package / str(i)).write_bytes(str(i).encode() * 1024)
        sha = snapshot(self.venv, self.baseline, 1)
        for jobs in (2, 4, 8):
            with self.subTest(jobs=jobs):
                other = self.root / f"snapshot-{jobs}.json"
                self.assertEqual(snapshot(self.venv, other, jobs), sha)
                self.assertEqual(other.read_bytes(), self.baseline.read_bytes())
                audit(self.venv, other, sha, jobs)
        with patch(
            "venv_recipes.integrity._hash", side_effect=PermissionError("read failed")
        ):
            with self.assertRaises(PermissionError):
                audit(self.venv, self.baseline, sha, 4)
        for invalid in (0, -1, 33):
            with self.assertRaisesRegex(ValueError, "workers"):
                audit(self.venv, self.baseline, sha, invalid)
        self.launcher.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "bin/tool"):
            audit(self.venv, self.baseline, sha, 4)

    def test_detect_file_replaced_after_open(self) -> None:
        from venv_recipes.integrity import _hash

        info = self.launcher.lstat()
        copy = self.launcher.with_name("swap")
        copy.write_bytes(self.launcher.read_bytes())
        copy.replace(self.launcher)
        with self.assertRaisesRegex(ValueError, "changed before"):
            _hash(self.launcher, info)

    def test_resume_only_trusted_complete_records(self) -> None:
        new_file = self.package / "later.py"
        new_file.write_bytes(b"later")
        part = self.baseline.with_name(self.baseline.name + ".partial")
        original = integrity._hash

        def interrupt(path: Path, info: os.stat_result) -> str:
            if path == new_file:
                raise KeyboardInterrupt
            return original(path, info)

        with (
            patch("venv_recipes.integrity._hash", side_effect=interrupt),
            self.assertRaises(KeyboardInterrupt),
        ):
            snapshot(self.venv, self.baseline)
        self.assertFalse(self.baseline.exists())
        self.assertIn(b"bin/tool", part.read_bytes())
        with self.assertRaisesRegex(ValueError, "baseline"):
            audit(self.venv, part, digest(part.read_bytes()))
        with self.assertRaisesRegex(FileExistsError, "resume"):
            snapshot(self.venv, self.baseline)
        with part.open("ab") as file:
            file.write(b'["unfinished')
        with patch("venv_recipes.integrity._hash", wraps=original) as hashed:
            sha = snapshot(self.venv, self.baseline, 4, resume=True)
            self.assertNotIn(
                self.launcher, [call.args[0] for call in hashed.call_args_list]
            )
            self.assertIn(new_file, [call.args[0] for call in hashed.call_args_list])
        self.assertFalse(part.exists())
        self.assertEqual(sha, snapshot(self.venv, self.root / "fresh.jsonl"))
        with patch("venv_recipes.integrity._hash", wraps=original) as hashed:
            audit(self.venv, self.baseline, sha, 4)
            self.assertIn(
                self.launcher, [call.args[0] for call in hashed.call_args_list]
            )

    def test_changed_files_invalidate_checkpoint_and_partial_cannot_approve(
        self,
    ) -> None:
        with (
            patch(
                "venv_recipes.integrity._hash",
                side_effect=["0" * 64, KeyboardInterrupt],
            ),
            self.assertRaises(KeyboardInterrupt),
        ):
            snapshot(self.venv, self.baseline, workers=1)
        self.launcher.write_bytes(b"replacement with a new size")
        sha = snapshot(self.venv, self.baseline, resume=True)
        audit(self.venv, self.baseline, sha)
        lines = self.baseline.read_bytes().splitlines(keepends=True)
        self.assertEqual(json.loads(lines[0]), {"venv-recipes-inventory": 1})
        for altered in (
            lines[:-1],
            [lines[0], lines[1], *lines[1:]],
            [*lines, b"{}\n"],
        ):
            self.baseline.write_bytes(b"".join(altered))
            with self.assertRaises(ValueError):
                audit(self.venv, self.baseline, digest(self.baseline.read_bytes()))

    def test_automatic_workers_use_available_cpu_and_gil(self) -> None:
        with (
            patch("os.process_cpu_count", return_value=12, create=True),
            patch("os.sched_getaffinity", return_value=set(range(10)), create=True),
        ):
            with patch("sys._is_gil_enabled", return_value=True, create=True):
                self.assertEqual(default_workers(), 5)
                self.assertEqual(workers("auto"), 5)
            with patch("sys._is_gil_enabled", return_value=False, create=True):
                self.assertEqual(default_workers(), 10)
        with patch("os.process_cpu_count", return_value=1, create=True):
            self.assertEqual(default_workers(), 1)
        self.assertEqual(workers("7"), 7)
        with self.assertRaises(ValueError):
            workers("0")

    def test_worker_count_fallback_rounding_and_cap(self) -> None:
        for available, gil, expected in (
            (None, True, 1),
            (3, True, 2),
            (3, False, 3),
            (8, True, 4),
            (8, False, 8),
            (48, True, 24),
            (48, False, 32),
            (128, True, 32),
        ):
            with (
                self.subTest(available=available, gil=gil),
                patch("os.process_cpu_count", return_value=available, create=True),
                patch("os.sched_getaffinity", side_effect=OSError, create=True),
                patch("sys._is_gil_enabled", return_value=gil, create=True),
            ):
                self.assertEqual(workers("auto"), expected)

    def test_python_api_uses_the_same_automatic_policy_as_the_cli(self) -> None:
        with patch("venv_recipes._parallel.default_workers", return_value=3) as auto:
            sha = snapshot(self.venv, self.baseline)
            audit(self.venv, self.baseline, sha)
            self.assertEqual(auto.call_count, 2)
            audit(self.venv, self.baseline, sha, workers=1)
            self.assertEqual(auto.call_count, 2)
        other = self.root / "invalid.jsonl"
        with self.assertRaisesRegex(ValueError, "workers"):
            snapshot(self.venv, other, workers=-1)
        self.assertFalse(other.with_name(other.name + ".partial").exists())

    def test_external_reference_and_independent_interpreter(self) -> None:
        with self.assertRaisesRegex(ValueError, "outside"):
            snapshot(self.venv, self.venv / "inventory.json")
        with (
            patch("sys.prefix", str(self.venv)),
            self.assertRaisesRegex(ValueError, "separate"),
        ):
            snapshot(self.venv, self.baseline)
        sha = snapshot(self.venv, self.baseline)
        with self.assertRaises(FileExistsError):
            snapshot(self.venv, self.baseline)
        self.baseline.write_text("invalid json")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            audit(self.venv, self.baseline, sha)

    @unittest.skipIf(os.name == "nt", "POSIX file modes, symlinks and special files")
    def test_links_permissions_and_special_files(self) -> None:
        other = self.root / "outside"
        other.mkdir()
        (other / "secret").touch()
        link = self.package / "external"
        link.symlink_to(other, target_is_directory=True)
        sha = snapshot(self.venv, self.baseline)
        self.assertNotIn("secret", self.baseline.read_text())
        (other / "secret").write_bytes(b"changed")
        audit(self.venv, self.baseline, sha)
        link.unlink()
        link.symlink_to(self.root / "missing")
        self.launcher.chmod(0o700)
        with self.assertRaises(ValueError) as caught:
            audit(self.venv, self.baseline, sha)
        self.assertIn("changed 'lib/site-packages/external'", str(caught.exception))
        self.assertIn("changed 'bin/tool'", str(caught.exception))
        os.mkfifo(self.package / "pipe")
        with self.assertRaisesRegex(ValueError, "Unsupported file"):
            audit(self.venv, self.baseline, sha)

    def test_cli_fails_closed_and_never_runs_the_target(self) -> None:
        command = [sys.executable, "-m", "venv_recipes"]
        venv = ["--venv", str(self.venv)]
        self.launcher.write_bytes(b"raise RuntimeError('never run')\n")
        sha = subprocess.check_output(
            [*command, "snapshot", *venv, "--output", str(self.baseline)], text=True
        ).strip()
        args = [
            *command,
            "audit",
            *venv,
            "--baseline",
            str(self.baseline),
            "--sha256",
            sha,
        ]
        self.assertIn("Verified", subprocess.check_output(args, text=True))
        self.launcher.unlink()
        result = subprocess.run(args, capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("removed 'bin/tool'", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
