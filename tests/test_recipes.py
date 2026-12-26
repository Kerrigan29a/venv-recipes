"""Public DSL, offline generator commands and the installed reader of a new manager."""

import io
import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from venv_recipes import GitHubReleases, Manager, Package, Runtime, SDKTemplate
from venv_recipes.__main__ import main
from venv_recipes.loader import load
from venv_recipes.manager import SCHEMA, build, manifest, render_manager, verify_manager
from venv_recipes.wheel import digest, pack

TAG = "win_amd64"
TEMPLATE = SDKTemplate("demo-{version}.zip", "demo", ("example",))
MANAGER = Manager(GitHubReleases("example/demo"), {TAG: TEMPLATE})
PACKAGE = Package("venv-demo", "1.2", "MIT", MANAGER, Runtime(), readme="Reviewed\n")


class RecipeTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.recipe = self.root / "recipe.py"
        self.write(PACKAGE)

    def write(self, package: Package) -> None:
        self.recipe.write_text(
            "from venv_recipes import GitHubReleases, Manager, Package, Runtime, SDKTemplate\n"
            f"recipe = {package!r}\n"
        )

    def cli(self, action: str, *args: str) -> str:
        stream = io.StringIO()
        with (
            patch("sys.argv", ["venv-recipes", action, str(self.root), *args]),
            patch("urllib.request.build_opener", side_effect=AssertionError),
            redirect_stdout(stream),
            redirect_stderr(io.StringIO()),
        ):
            main()
        return stream.getvalue().strip()

    def archive(self, version: str) -> tuple[Path, str]:
        path = self.root / TEMPLATE.filename(version)
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("demo/LICENSE", "License")
            archive.writestr("demo/bin/example.exe", b"fixture")
        return path, digest(path.read_bytes())

    def test_interrupted_generator_fetch_exits_with_status_130(self) -> None:
        with (
            patch("venv_recipes.__main__.resolve_sdks", side_effect=KeyboardInterrupt),
            self.assertRaises(SystemExit) as stopped,
        ):
            self.cli("fetch", "--platform", TAG)
        self.assertEqual(stopped.exception.code, 130)

    def test_build_only_produces_a_single_universal_wheel(self) -> None:
        output = self.root / "dist"
        self.assertEqual(self.cli("manager-hash"), digest(manifest(PACKAGE)))
        self.cli("build", "--out-dir", str(output))
        (wheel,) = output.iterdir()
        self.assertEqual(wheel.name, "venv_demo-1.2-py3-none-any.whl")
        with self.assertRaises(FileExistsError):
            build(PACKAGE, output)
        self.assertEqual(
            render_manager(replace(PACKAGE, revision=2))[0],
            "venv_demo-1.2.post2-py3-none-any.whl",
        )
        for flag in ("--all", "--manager", "--native", "--platform"):
            with self.subTest(flag=flag), self.assertRaises(SystemExit) as exc:
                self.cli("build", flag)
            self.assertEqual(exc.exception.code, 2)

    def test_offline_lock_matches_the_installed_reader_for_exact_tag_spellings(
        self,
    ) -> None:
        # A plain GitHub SDK gets the same release parser as every other manager.
        wheel, _ = build(PACKAGE, self.root)
        self.assertEqual(json.loads(manifest(PACKAGE))["schema"], SCHEMA)
        for version in ("1.09", "2.1rc1", "2.1-rc1"):
            with self.subTest(version=version):
                _, sha = self.archive(version)
                raw = self.cli(
                    "sdk-lock",
                    "--platform",
                    TAG,
                    "--from-dir",
                    str(self.root),
                    "--sdk-version",
                    version,
                    "--sha256",
                    sha,
                )
                lock = self.root / "approved.lock"
                lock.write_text(raw)
                expected = MANAGER.read_lock(TAG, lock).lock()
                result = subprocess.check_output(
                    [
                        sys.executable,
                        "-I",
                        "-B",
                        "-c",
                        "import sys, json; from pathlib import Path; sys.path.insert(0,sys.argv[1]); "
                        "from _venv_recipes_venv_demo import _commands; "
                        "print(json.dumps(_commands.manager.read_lock(sys.argv[2], Path(sys.argv[3])).lock()))",
                        str(wheel),
                        TAG,
                        str(lock),
                    ],
                    text=True,
                )
                self.assertEqual(json.loads(result), expected)
                self.assertEqual(expected["version"], version)

    def test_extra_archive_is_available_offline_without_overwriting(self) -> None:
        selector = "freebsd-amd64"
        extra = replace(
            PACKAGE, manager=replace(MANAGER, archives={selector: TEMPLATE})
        )
        self.assertEqual(manifest(extra), manifest(PACKAGE))
        self.assertEqual(render_manager(extra), render_manager(PACKAGE))
        self.write(extra)
        listing = self.cli("targets")
        self.assertIn(selector, listing)
        self.assertIn(TAG, listing)
        source, sha = self.archive("1.2")
        out = self.root / "inputs"
        args = [
            "--from-dir",
            str(self.root),
            "--platform",
            selector,
            "--out-dir",
            str(out),
            "--sdk-version",
            "1.2",
        ]
        for missing in ([], ["--sha256", "0" * 64]):
            with self.assertRaises(SystemExit):
                self.cli("fetch", *args, *missing)
            self.assertFalse((out / source.name).exists())
        self.assertIn(sha, self.cli("fetch", *args, "--sha256", sha))
        self.assertEqual(source.read_bytes(), (out / source.name).read_bytes())
        with self.assertRaises(SystemExit):
            self.cli("fetch", *args, "--sha256", sha)

    def test_unsupported_format_even_with_approved_manifest_fails_explicitly(
        self,
    ) -> None:
        wheel, _ = build(PACKAGE, self.root)
        with zipfile.ZipFile(wheel) as archive:
            info = "venv_demo-1.2.dist-info"
            data = {
                n: archive.read(n)
                for n in archive.namelist()
                if not n.endswith("/RECORD")
            }
        raw = json.dumps(
            {**json.loads(manifest(PACKAGE)), "schema": SCHEMA + 1}
        ).encode()
        data[f"{info}/upstream.json"] = raw
        wheel.write_bytes(pack(data, info))
        with self.assertRaisesRegex(ValueError, "Unsupported manager manifest"):
            verify_manager(wheel, digest(raw), "Reviewed\n")

    def test_only_documented_manager_packages_can_be_built(self) -> None:
        for name in ("../demo", "a_b", "demo\n", "a--b"):
            with self.assertRaises(ValueError):
                replace(PACKAGE, name=name)
        for version in ("1.0rc1", "01.2", "1.0\n"):
            with self.assertRaises(ValueError):
                replace(PACKAGE, version=version)
        for text in ("", " ", "line\r", "\0", "x" * 65537):
            with self.assertRaises(ValueError):
                replace(PACKAGE, readme=text)
        with self.assertRaises(ValueError):
            replace(PACKAGE, revision=-1)
        self.recipe.write_text("recipe = object()")
        with self.assertRaises(ValueError):
            load(self.recipe)
