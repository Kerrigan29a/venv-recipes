"""Install a generated manager into disposable interpreters without using an index."""

import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

from venv_recipes import (
    BinaryTemplate,
    GitHubReleases,
    Manager,
    Package,
    Runtime,
    SDKTemplate,
)
from venv_recipes._storage import install_lock
from venv_recipes.integrity import audit, snapshot
from venv_recipes.manager import render_manager
from venv_recipes.wheel import digest


def demo_package(*, single_command: bool) -> Package:
    def template(platform: str) -> SDKTemplate | BinaryTemplate:
        if single_command:
            command = "demo.exe" if platform.startswith("win") else "demo"
            return BinaryTemplate(
                "demo-{version}.zip",
                "demo-{version}/bin/" + command,
                "demo-{version}/LICENSE",
            )
        return SDKTemplate("demo-{version}.zip", "demo-{version}", ("demo",))

    manager = Manager(
        GitHubReleases("example/tool"),
        {
            platform: template(platform)
            for platform in (
                "linux_x86_64",
                "linux_aarch64",
                "win_amd64",
                "macosx_13_0_arm64",
                "macosx_13_0_x86_64",
            )
        },
    )
    return Package(
        "demo-manager",
        "0.1.0",
        "MIT",
        manager=manager,
        runtime=Runtime(),
        readme="Offline test.\n",
    )


def write_archive(root: Path) -> Path:
    archive = root / "demo-2.0.0.zip"
    exe = "demo.exe" if os.name == "nt" else "demo"
    with zipfile.ZipFile(archive, "w") as out:
        out.writestr("demo-2.0.0/LICENSE", "Fixture")
        out.writestr("demo-2.0.0/lib/file", "Library")
        command = zipfile.ZipInfo("demo-2.0.0/bin/" + exe)
        command.create_system = 3
        command.external_attr = (stat.S_IFREG | 0o755) << 16
        # The placeholder is checked as data, never executed.
        out.writestr(command, b"fixture")
    return archive


@unittest.skipUnless(shutil.which("uv"), "Needs uv for isolated wheel installation")
class InstalledManagerTests(unittest.TestCase):
    def test_installed_manager(self) -> None:
        if sys.platform not in ("linux", "darwin", "win32"):
            self.skipTest("Host outside the fixture targets")
        interpreters = [sys.executable]
        if older := os.environ.get("VENV_RECIPES_TEST_PYTHON"):
            interpreters.append(older)
        for interpreter in interpreters:
            for single_command in (False, True):
                with (
                    self.subTest(python=interpreter, single_command=single_command),
                    tempfile.TemporaryDirectory() as work,
                ):
                    self.exercise(Path(work).resolve(), interpreter, single_command)

    def exercise(self, root: Path, interpreter: str, single_command: bool) -> None:
        package = demo_package(single_command=single_command)
        filename, raw = render_manager(package)
        wheel = root / filename
        wheel.write_bytes(raw)
        archive = write_archive(root)
        sha = digest(archive.read_bytes())

        venv = root / "private venv"
        scripts = venv / ("Scripts" if os.name == "nt" else "bin")
        suffix = ".exe" if os.name == "nt" else ""
        python = scripts / ("python" + suffix)
        manager_cli = scripts / (package.name + suffix)
        clean = scripts / (package.name + "-clean" + suffix)
        env = dict(
            os.environ,
            VENV_RECIPES_OFFLINE="1",
            PYTHONDONTWRITEBYTECODE="1",
            UV_CACHE_DIR=str(root / "installer cache"),
        )
        for variable in ("VIRTUAL_ENV", "PYTHONPATH", "PYTHONHOME"):
            env.pop(variable, None)

        def invoke(*args: str | Path) -> subprocess.CompletedProcess[str]:
            return subprocess.run(
                args, cwd=root, env=env, capture_output=True, text=True, timeout=90
            )

        def run(*args: str | Path, ok: bool = True) -> str:
            result = invoke(*args)
            if ok:
                self.assertEqual(result.returncode, 0, result.stderr)
                return result.stdout.strip()
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("Traceback", result.stderr)
            return result.stderr

        run("uv", "--no-config", "--offline", "venv", "--python", interpreter, venv)
        run(
            "uv",
            "--no-config",
            "--offline",
            "pip",
            "install",
            "--python",
            python,
            "--no-index",
            "--no-deps",
            wheel,
        )

        self.assertIn("offline", run(manager_cli, "use", "stable", ok=False))
        self.assertIn(
            "SHA-256",
            run(
                manager_cli,
                "use",
                "2.0.0",
                "--archive",
                archive,
                "--sha256",
                "0" * 64,
                ok=False,
            ),
        )
        self.assertEqual(
            run(manager_cli, "use", "2.0.0", "--archive", archive, "--sha256", sha),
            "2.0.0",
        )
        self.assertEqual(run(manager_cli, "current"), "2.0.0")
        lock = root / "sdk.lock"
        lock.write_text(run(manager_cli, "lock"), encoding="utf-8")
        manager = package.manager
        self.assertEqual(manager.read_lock(manager.host(), lock).sha256, sha)
        self.assertIn(
            "Verified", run(manager_cli, "check", "--lock", lock, "--jobs", "2")
        )

        folder = venv / "var" / "venv-recipes" / package.name
        scratch = folder / "cache" / "example.part"
        scratch.parent.mkdir(exist_ok=True)
        scratch.write_bytes(b"x" * 2048)
        preview = run(manager_cli, "clean")
        self.assertIn("2.0 KiB (2,048 bytes) selected", preview)
        self.assertEqual(preview, run(clean))
        for option in ("--a", "--ap", "--al"):
            run(manager_cli, "clean", option, ok=False)
        run(manager_cli, "remove", "2.0.0", "--a", ok=False)
        with install_lock(folder):
            self.assertIn("lock", run(manager_cli, "clean", "--apply", ok=False))
            self.assertIn("lock", run(clean, "--all", "--apply", ok=False))
        self.assertTrue(scratch.is_file())
        run(manager_cli, "clean", "--apply")
        self.assertFalse(scratch.exists())
        self.assertEqual(run(manager_cli, "current"), "2.0.0")

        baseline = root / "venv.jsonl"
        pin = snapshot(venv, baseline, 2)
        audit(venv, baseline, pin, 4)
        tree = folder / "versions/2.0.0/tree"
        self.assertEqual((tree / "lib/file").exists(), not single_command)
        changed = "LICENSE" if single_command else "lib/file"
        (tree / changed).write_bytes(b"Changed")
        self.assertIn("SDK files", run(manager_cli, "check", ok=False))
        with self.assertRaisesRegex(ValueError, changed):
            audit(venv, baseline, pin)

        run(manager_cli, "clean", "--all", "--apply")
        self.assertFalse(folder.exists())
        self.assertIn("0 B selected", run(manager_cli, "clean"))
        self.assertFalse(folder.exists())
        self.assertEqual(
            run(manager_cli, "use", "--lock", lock, "--archive", archive), "2.0.0"
        )
        self.assertIn("Verified", run(manager_cli, "check"))
        run(clean, "--all", "--apply")

        # Two separate processes exercise the installed Python 3.9 code too.
        fixture = Path(__file__).with_name("transfer_fixture.py").resolve()
        script = (python, "-I", "-B", fixture, package.name, archive, lock)
        interrupted = invoke(*script, "interrupt")
        self.assertEqual(interrupted.returncode, 130, interrupted.stderr)
        self.assertEqual(interrupted.stdout, "")
        self.assertEqual(interrupted.stderr, "")
        part = folder / "cache/downloads" / (sha + ".part")
        data = archive.read_bytes()
        self.assertEqual(part.read_bytes(), data[: len(data) // 2])
        self.assertFalse((folder / "active").exists())
        self.assertEqual(run(*script, "resume"), "2.0.0")
        self.assertFalse(part.exists())
        self.assertIn("Verified", run(manager_cli, "check", "--lock", lock))
