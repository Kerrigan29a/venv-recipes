import gzip
import io
import json
import os
import runpy
import subprocess
import sys
import tarfile
import tempfile
import unittest
import zipfile
from collections.abc import Sequence
from dataclasses import replace
from email.message import Message
from pathlib import Path
from unittest.mock import patch
from urllib.response import addinfourl

from wheel_recipes import SDK, Package
from wheel_recipes.archives import zstd_module
from wheel_recipes.build import build
from wheel_recipes.sdk import launcher
from wheel_recipes.sources import digest
from wheel_recipes.verify import verify

TAG = "linux_x86_64"


ExtraFiles = Sequence[tuple[str, bytes | str]]


def archive(profile: str = "go", extra: ExtraFiles = ()) -> bytes:
    output = io.BytesIO()
    commands = (
        ["go", "gofmt"]
        if profile == "go"
        else [
            "lean",
            "lake",
            "leanc",
            "leanchecker",
            "leanmake",
        ]
    )
    items = [("root/LICENSE", b"License"), ("root/lib/tool", b"library")]
    items.extend(("root/bin/" + name, b"command") for name in commands)
    with tarfile.open(fileobj=output, mode="w") as tar:
        for path, data in [*items, *extra]:
            entry = tarfile.TarInfo(path)
            if isinstance(data, str):
                entry.type = tarfile.SYMTYPE
                entry.linkname = data
            else:
                entry.mode = 0o755 if "/bin/" in path else 0o644
                entry.size = len(data)
            tar.addfile(entry, io.BytesIO(data) if isinstance(data, bytes) else None)
    return output.getvalue()


class SDKTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.out = self.root / "dist"

    def prepare(
        self, profile: str = "go", extra: ExtraFiles = (), zstd: bool = False
    ) -> None:
        data = archive(profile, extra)
        if zstd:
            data = zstd_module().compress(data)
        else:
            data = gzip.compress(data, mtime=0)
        self.path = self.root / ("test.tar.zst" if zstd else "test.tar.gz")
        self.path.write_bytes(data)
        self.sdk = SDK(
            "https://example.org/" + self.path.name, "root", profile, digest(data)
        )
        self.pkg = Package("local-test", "1.2.3", "MIT", {TAG: self.sdk})

    def build(self) -> tuple[Path, str]:
        (result,) = build(self.pkg, [TAG], self.root, self.out)
        return result

    def test_roundtrip_offline_and_inventory(self) -> None:
        self.prepare(extra=[("root/lib/copy", "tool"), ("root/ref", "lib/copy")])
        with patch("urllib.request.urlopen", side_effect=AssertionError):
            wheel, sha = self.build()
            self.assertEqual(
                verify(wheel, self.path, sdk="go", sha256=self.sdk.sha256), sha
            )
            with self.assertRaises(FileExistsError):
                self.build()
        with zipfile.ZipFile(wheel) as z:
            prefix = "local_test-1.2.3.data/"
            tree = prefix + "data/share/wheel-recipes/local-test/"
            self.assertEqual(z.read(tree + "ref"), b"library")
            self.assertTrue(z.getinfo(tree + "bin/go").external_attr >> 16 & 0o111)
            self.assertFalse(z.getinfo(tree + "lib/tool").external_attr >> 16 & 0o111)
            self.assertIn(b"GOTOOLCHAIN=local", z.read(prefix + "scripts/go"))
            manifest = json.loads(z.read("local_test-1.2.3.dist-info/upstream.json"))
            self.assertEqual(manifest["files"], 6)
            self.assertEqual(manifest["links_copied"], 2)
            self.assertEqual(manifest["commands"]["gofmt"], digest(b"command"))

    def test_independent_inputs_and_reconstruction(self) -> None:
        self.prepare()
        wheel, _ = self.build()
        with self.assertRaises(ValueError):
            verify(wheel, self.path, sdk="lean", sha256=self.sdk.sha256)
        with self.assertRaises(ValueError):
            verify(wheel, self.path, sdk="go", sha256="0" * 64)
        with self.assertRaises(ValueError):
            verify(
                wheel, self.path, sdk="go", binary="root/bin/go", sha256=self.sdk.sha256
            )
        with zipfile.ZipFile(wheel, "a") as z:
            z.writestr("surprise.pth", b"import surprise")
        with self.assertRaisesRegex(ValueError, "canonical"):
            verify(wheel, self.path, sdk="go", sha256=self.sdk.sha256)

    def test_https_uses_same_pinned_archive(self) -> None:
        self.prepare()
        local, _ = self.build()
        online = self.root / "other"

        def response(url: str) -> addinfourl:
            stream = io.BytesIO(self.path.read_bytes())
            return addinfourl(stream, Message(), url)

        with patch(
            "urllib.request.urlopen", return_value=response("http://example.org/")
        ):
            with self.assertRaisesRegex(ValueError, "HTTPS"):
                list(build(self.pkg, [TAG], None, online))
        with patch("urllib.request.urlopen", return_value=response(self.sdk.url)):
            [(remote, _)] = build(self.pkg, [TAG], None, online)
        self.assertEqual(local.read_bytes(), remote.read_bytes())
        with patch("urllib.request.urlopen", side_effect=AssertionError):
            with self.assertRaises(FileExistsError):
                list(build(self.pkg, [TAG], None, online))

    def test_bad_archive_and_unsafe_paths(self) -> None:
        cases: ExtraFiles = [
            ("root/../escape", b"x"),
            ("wrong/file", b"x"),
            ("root/lib/TOOL", b"x"),
            ("root/abs", "/tmp/bad"),
            ("root/outside", "../bad"),
            ("root/cycle", "cycle"),
            ("root/absent", "missing"),
            ("root/bad\\path", b"x"),
        ]
        for path, contents in cases:
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.prepare(extra=[(path, contents)])
                self.build()
        self.prepare()
        self.path.write_bytes(b"bad")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            self.build()
        self.assertEqual(list(self.out.iterdir()), [])

    def test_profile_and_platform(self) -> None:
        self.prepare()
        with self.assertRaises(ValueError):
            replace(self.sdk, profile="other")
        with self.assertRaises(ValueError):
            replace(self.pkg, targets={"win_amd64": self.sdk})
        self.pkg = replace(self.pkg, targets={TAG: replace(self.sdk, profile="lean")})
        with self.assertRaisesRegex(ValueError, "Missing executable"):
            self.build()

    def test_cli_and_requirements(self) -> None:
        self.prepare("lean")
        wheel, sha = self.build()
        dest = self.root / "verified.txt"
        subprocess.run(
            [
                sys.executable,
                "-B",
                "-m",
                "wheel_recipes",
                "verify",
                str(wheel),
                "--archive",
                str(self.path),
                "--sha256",
                self.sdk.sha256,
                "--sdk",
                "lean",
                "--requirements",
                str(dest),
            ],
            check=True,
            capture_output=True,
        )
        self.assertIn(sha, dest.read_text())

    def test_missing_zstd(self) -> None:
        self.prepare("go")
        lean = SDK("https://example.org/lean.tar.zst", "root", "lean", "0" * 64)
        other = "linux_aarch64"
        self.pkg = replace(self.pkg, targets={TAG: self.sdk, other: lean})
        with (
            patch(
                "wheel_recipes.archives.import_module", side_effect=ImportError
            ) as load,
            patch("urllib.request.urlopen", side_effect=AssertionError),
        ):
            self.build()
            load.assert_not_called()
            with self.assertRaisesRegex(ValueError, "zstd"):
                list(build(self.pkg, [TAG, other], None, self.root / "all"))
            self.assertFalse((self.root / "all").exists())

    def test_zstd(self) -> None:
        if sys.version_info < (3, 14):
            try:
                zstd_module()
            except ValueError as exc:
                self.skipTest(str(exc))
        self.prepare("lean", zstd=True)
        wheel, sha = self.build()
        self.assertEqual(
            verify(wheel, self.path, sdk="lean", sha256=self.sdk.sha256), sha
        )

    @unittest.skipUnless(os.name == "posix", "POSIX launchers")
    def test_launchers(self) -> None:
        prefix = self.root / "test env"
        (prefix / "bin").mkdir(parents=True)
        for profile, cmd, var in (
            ("go", "go", "GOCACHE"),
            ("lean", "lake", "LAKE_CACHE_DIR"),
        ):
            name = "local-" + profile
            exe = prefix / "share/wheel-recipes" / name / "bin" / cmd
            exe.parent.mkdir(parents=True)
            exe.write_text('#!/bin/sh\necho "$' + var + '"\necho "$1"\n')
            exe.chmod(0o755)
            script = prefix / "bin" / cmd
            script.write_bytes(launcher(name, profile, cmd))
            script.chmod(0o755)
            link = self.root / cmd
            link.symlink_to(script.relative_to(self.root))
            result = subprocess.check_output(
                [str(link), "one argument"], env={"PATH": os.defpath}, text=True
            ).splitlines()
            self.assertTrue(result[0].startswith(str(prefix.resolve() / "var")))
            self.assertEqual(result[1], "one argument")

    def test_real_recipes(self) -> None:
        for name in ("go", "lean"):
            recipe = runpy.run_path(
                str(
                    Path(__file__).resolve().parents[1] / "recipes" / name / "recipe.py"
                )
            )["recipe"]
            self.assertEqual(len(recipe.targets), 4)
            self.assertEqual({a.profile for a in recipe.targets.values()}, {name})


if __name__ == "__main__":
    unittest.main()
