import gzip
import io
import json
import os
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

from venv_recipes import SDK, Package, Runtime
from venv_recipes.archives import zstd_module
from venv_recipes.build import build
from venv_recipes.sdk import launcher
from venv_recipes.sources import digest
from venv_recipes.verify import verify

TAG = "linux_x86_64"


ExtraFiles = Sequence[tuple[str, bytes | str]]


COMMANDS = ("compiler", "formatter")


def archive(extra: ExtraFiles = ()) -> bytes:
    output = io.BytesIO()
    items = [("root/LICENSE", b"License"), ("root/lib/tool", b"library")]
    items.extend(("root/bin/" + name, b"command") for name in COMMANDS)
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

    def prepare(self, extra: ExtraFiles = (), zstd: bool = False) -> None:
        data = archive(extra)
        if zstd:
            data = zstd_module().compress(data)
        else:
            data = gzip.compress(data, mtime=0)
        self.path = self.root / ("test.tar.zst" if zstd else "test.tar.gz")
        self.path.write_bytes(data)
        self.sdk = SDK(
            "https://example.org/" + self.path.name, "root", COMMANDS, digest(data)
        )
        self.pkg = Package("local-test", "1.2.3", "MIT", {TAG: self.sdk})

    def build(self) -> tuple[Path, str]:
        (result,) = build(self.pkg, [TAG], self.root, self.out)
        return result

    def test_roundtrip_offline_and_inventory(self) -> None:
        self.prepare(extra=[("root/lib/copy", "tool"), ("root/ref", "lib/copy")])
        with patch("urllib.request.OpenerDirector.open", side_effect=AssertionError):
            wheel, sha = self.build()
            self.assertEqual(
                verify(wheel, self.path, sdk=COMMANDS, sha256=self.sdk.sha256), sha
            )
            with self.assertRaises(FileExistsError):
                self.build()
        with zipfile.ZipFile(wheel) as z:
            prefix = "local_test-1.2.3.data/"
            tree = prefix + "data/share/venv-recipes/local-test/"
            self.assertEqual(z.read(tree + "ref"), b"library")
            self.assertTrue(
                z.getinfo(tree + "bin/compiler").external_attr >> 16 & 0o111
            )
            self.assertFalse(z.getinfo(tree + "lib/tool").external_attr >> 16 & 0o111)
            self.assertIn(
                b'exec "$root/bin/compiler" "$@"', z.read(prefix + "scripts/compiler")
            )
            manifest = json.loads(z.read("local_test-1.2.3.dist-info/upstream.json"))
            self.assertEqual(manifest["files"], 6)
            self.assertEqual(manifest["links_copied"], 2)
            self.assertEqual(manifest["commands"]["formatter"], digest(b"command"))

    def test_independent_inputs_and_reconstruction(self) -> None:
        self.prepare()
        wheel, _ = self.build()
        with self.assertRaises(ValueError):
            verify(wheel, self.path, sdk=("unapproved",), sha256=self.sdk.sha256)
        with self.assertRaises(ValueError):
            verify(wheel, self.path, sdk=COMMANDS, sha256="0" * 64)
        with self.assertRaises(ValueError):
            verify(
                wheel,
                self.path,
                sdk=COMMANDS,
                binary="root/bin/compiler",
                sha256=self.sdk.sha256,
            )
        with zipfile.ZipFile(wheel, "a") as z:
            z.writestr("surprise.pth", b"import surprise")
        with self.assertRaisesRegex(ValueError, "canonical"):
            verify(wheel, self.path, sdk=COMMANDS, sha256=self.sdk.sha256)

    def test_wrapped_sdk_checks_both_commands_and_policy(self) -> None:
        self.prepare()
        self.pkg = replace(self.pkg, runtime=Runtime(always={"DEMO_ROOT": "{install}"}))
        wheel, sha = self.build()
        pin = self.pkg.runtime_sha256
        self.assertEqual(
            verify(
                wheel,
                self.path,
                sdk=COMMANDS,
                sha256=self.sdk.sha256,
                runtime_sha256=pin,
            ),
            sha,
        )
        for commands, runtime in (
            (COMMANDS, None),
            (COMMANDS, "0" * 64),
            (COMMANDS[::-1], pin),
        ):
            with self.assertRaises(ValueError):
                verify(
                    wheel,
                    self.path,
                    sdk=commands,
                    sha256=self.sdk.sha256,
                    runtime_sha256=runtime,
                )

    def test_https_uses_same_pinned_archive(self) -> None:
        self.prepare()
        local, _ = self.build()
        online = self.root / "other"

        def response(url: str) -> addinfourl:
            stream = io.BytesIO(self.path.read_bytes())
            return addinfourl(stream, Message(), url, 200)

        with patch(
            "urllib.request.OpenerDirector.open",
            return_value=response("http://example.org/"),
        ):
            with self.assertRaisesRegex(ValueError, "HTTPS"):
                list(build(self.pkg, [TAG], None, online))
        with patch(
            "urllib.request.OpenerDirector.open", return_value=response(self.sdk.url)
        ):
            [(remote, _)] = build(self.pkg, [TAG], None, online)
        self.assertEqual(local.read_bytes(), remote.read_bytes())
        with patch("urllib.request.OpenerDirector.open", side_effect=AssertionError):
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

    def test_commands_and_platform(self) -> None:
        self.prepare()
        for commands in [
            (),
            ("a", "A"),
            ("../bad",),
            ("cmd\nother",),
            ("bad;cmd",),
            ("x.exe",),
        ]:
            with self.subTest(commands=commands), self.assertRaises(ValueError):
                replace(self.sdk, commands=commands)
        with self.assertRaises(ValueError):
            replace(self.pkg, targets={"win_amd64": self.sdk})
        self.pkg = replace(
            self.pkg, targets={TAG: replace(self.sdk, commands=("missing",))}
        )
        with self.assertRaisesRegex(ValueError, "Missing executable"):
            self.build()

    def zip_sdk(self, extra: str | zipfile.ZipInfo | None = None) -> Package:
        self.path = self.root / "sdk.zip"
        with zipfile.ZipFile(self.path, "w", zipfile.ZIP_DEFLATED) as source:
            source.writestr("root/", b"")
            source.writestr("root/LICENSE", b"License")
            for cmd in COMMANDS:
                source.writestr(f"root/bin/{cmd}.exe", b"MZfixture")
            if extra is not None:
                source.writestr(extra, b"extra")
        self.sdk = SDK(
            "https://example.org/sdk.zip",
            "root",
            COMMANDS,
            digest(self.path.read_bytes()),
        )
        return Package("demo", "1.2", "MIT", {"win32": self.sdk}, runtime=Runtime())

    def test_windows_sdk_uses_native_executables_and_logical_entry_points(self) -> None:
        package = self.zip_sdk()
        for tag in ("win32", "win_amd64", "win_arm64"):
            with self.subTest(tag=tag):
                pkg = replace(package, targets={tag: self.sdk})
                [(wheel, sha)] = build(pkg, [tag], self.root, self.out)
                self.assertEqual(
                    verify(
                        wheel,
                        self.path,
                        sdk=COMMANDS,
                        sha256=self.sdk.sha256,
                        runtime_sha256=pkg.runtime_sha256,
                    ),
                    sha,
                )
                with zipfile.ZipFile(wheel) as z:
                    module = z.read("_venv_recipes_demo/__init__.py")
                    entries = z.read("demo-1.2.dist-info/entry_points.txt")
                    self.assertIn(b"launch('compiler.exe')", module)
                    self.assertIn(b"formatter = _venv_recipes_demo:run_1", entries)
                    self.assertNotIn(b".exe =", entries)
                    self.assertIn(
                        b"toolchain for Windows", z.read("demo-1.2.dist-info/METADATA")
                    )
                    self.assertEqual(
                        z.read(
                            "demo-1.2.data/data/share/venv-recipes/demo/bin/compiler.exe"
                        ),
                        b"MZfixture",
                    )

    def test_sdk_zip_rejects_special_files_and_unsafe_paths(self) -> None:
        link = zipfile.ZipInfo("root/link")
        link.create_system = 3
        link.external_attr = 0o120777 << 16
        for path in (
            "root/BIN/compiler.EXE",
            "root/bin/compiler.exe/child",
            "root/bin",
            "root/file.",
            "root/.. /escape",
            "root/nul.txt",
            "root/COM1",
            "root/../escape",
            "root/tmp:stream",
            "unrelated/entry",
            link,
        ):
            with self.subTest(path=path):
                pkg = self.zip_sdk(path)
                with self.assertRaises(ValueError):
                    list(build(pkg, ["win32"], self.root, self.out))
                self.assertEqual(list(self.out.iterdir()), [])

    def test_zip_bytes_are_verified_before_parsing(self) -> None:
        pkg = self.zip_sdk()
        self.path.write_bytes(b"corrupt")
        with patch("zipfile.ZipFile", wraps=zipfile.ZipFile) as reader:
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                list(build(pkg, ["win32"], self.root, self.out))
            self.assertEqual([call.args[1] for call in reader.call_args_list], ["w"])

    def test_zip_permissions_are_required_for_posix_commands(self) -> None:
        self.path = self.root / "posix.zip"
        with zipfile.ZipFile(self.path, "w") as archive:
            archive.writestr("root/LICENSE", b"License")
            member = zipfile.ZipInfo("root/bin/test")
            member.create_system = 3
            member.external_attr = 0o100644 << 16
            archive.writestr(member, b"program")
        sdk = SDK(
            "https://example.org/posix.zip",
            "root",
            ("test",),
            digest(self.path.read_bytes()),
        )
        pkg = Package("demo", "1.2", "MIT", {TAG: sdk})
        with self.assertRaisesRegex(ValueError, "Missing executable"):
            list(build(pkg, [TAG], self.root, self.out))

    def test_cli_and_requirements(self) -> None:
        self.prepare()
        wheel, sha = self.build()
        dest = self.root / "verified.txt"
        subprocess.run(
            [
                sys.executable,
                "-B",
                "-m",
                "venv_recipes",
                "verify",
                str(wheel),
                "--archive",
                str(self.path),
                "--sha256",
                self.sdk.sha256,
                "--sdk",
                ",".join(COMMANDS),
                "--requirements",
                str(dest),
            ],
            check=True,
            capture_output=True,
        )
        self.assertIn(sha, dest.read_text())

    def test_missing_zstd(self) -> None:
        self.prepare()
        compressed = SDK(
            "https://example.org/archive.tar.zst", "root", COMMANDS, "0" * 64
        )
        other = "linux_aarch64"
        self.pkg = replace(self.pkg, targets={TAG: self.sdk, other: compressed})
        with (
            patch(
                "venv_recipes.archives.import_module", side_effect=ImportError
            ) as load,
            patch("urllib.request.OpenerDirector.open", side_effect=AssertionError),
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
        self.prepare(zstd=True)
        wheel, sha = self.build()
        self.assertEqual(
            verify(wheel, self.path, sdk=COMMANDS, sha256=self.sdk.sha256), sha
        )

    @unittest.skipUnless(os.name == "posix", "POSIX launchers")
    def test_launchers(self) -> None:
        prefix = self.root / "test env"
        (prefix / "bin").mkdir(parents=True)
        for cmd in COMMANDS:
            name = "local-toolkit"
            exe = prefix / "share/venv-recipes" / name / "bin" / cmd
            exe.parent.mkdir(parents=True, exist_ok=True)
            exe.write_text('#!/bin/sh\necho "$0"\necho "$1"\n')
            exe.chmod(0o755)
            script = prefix / "bin" / cmd
            script.write_bytes(launcher(name, cmd))
            script.chmod(0o755)
            link = self.root / cmd
            link.symlink_to(script.relative_to(self.root))
            result = subprocess.check_output(
                [str(link), "one argument"], env={"PATH": os.defpath}, text=True
            ).splitlines()
            self.assertEqual(Path(result[0]), exe.resolve())
            self.assertEqual(result[1], "one argument")


if __name__ == "__main__":
    unittest.main()
