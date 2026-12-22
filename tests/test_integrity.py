"""Verify complete disposable environments without starting their interpreters."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from wheel_recipes.integrity import audit, snapshot
from wheel_recipes.sources import digest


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
        self.library = self.venv / "var" / "wheel-recipes" / "demo" / "sdk" / "lib"
        self.library.mkdir(parents=True)
        (self.library / "file").write_bytes(b"library")
        self.baseline = self.root / "trusted.json"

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
        self.assertIn("removed 'var/wheel-recipes/demo/sdk/lib/file'", message)
        self.assertIn("added 'lib/site-packages/extra.pth'", message)
        self.assertEqual(sha, digest(self.baseline.read_bytes()))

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
            "wheel_recipes.integrity._hash", side_effect=PermissionError("read failed")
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
        from wheel_recipes.integrity import _hash

        info = self.launcher.lstat()
        copy = self.launcher.with_name("swap")
        copy.write_bytes(self.launcher.read_bytes())
        copy.replace(self.launcher)
        with self.assertRaisesRegex(ValueError, "changed before"):
            _hash(self.launcher, info)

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
        command = [sys.executable, "-m", "wheel_recipes"]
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
