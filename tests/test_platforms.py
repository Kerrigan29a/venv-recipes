"""Archives without portable wheel tags remain available with verified inputs."""

import io
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from scripts.catalog import filenames
from scripts.release import platforms
from venv_recipes import Asset, Package, Pin
from venv_recipes.__main__ import main
from venv_recipes.build import build, native_package
from venv_recipes.platforms import index_platform, native_tag, wheel_platform
from venv_recipes.sources import digest, download
from venv_recipes.verify import verify


class PlatformTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.out = self.root / "inputs"
        self.archive = self.root / "tool.zip"
        with zipfile.ZipFile(self.archive, "w") as z:
            z.writestr("tool", b"unexecuted program")
            z.writestr("LICENSE", b"license")
        raw = self.archive.read_bytes()
        self.sha = digest(raw)
        self.sums = self.root / "SHA256SUMS"
        self.sums.write_text(f"{self.sha}  tool.zip\n", encoding="ascii")
        self.asset = Asset("https://example.org/tool.zip", "tool", "LICENSE")
        self.package = Package(
            "toolkit",
            "1.0",
            "MIT",
            targets={"linux_armv6l": self.asset, "linux_x86_64": self.asset},
            archives={"freebsd-amd64": self.asset},
            checksums=Pin(
                "https://example.org/SHA256SUMS", digest(self.sums.read_bytes())
            ),
        )

    def test_planner_and_catalog_share_the_index_boundary(self) -> None:
        for tag in (
            "win32",
            "win_arm64",
            "manylinux_2_17_i686",
            "manylinux_2_17_ppc64",
            "manylinux_2_17_ppc64le",
            "manylinux_2_17_s390x",
            "manylinux_2_27_riscv64",
            "musllinux_1_2_armv7l",
            "linux_armv6l",
            "linux_armv7l",
        ):
            with self.subTest(tag=tag):
                self.assertTrue(index_platform(tag))
                self.assertEqual(
                    filenames("demo", "1.0", tag), {f"demo-1.0-py3-none-{tag}.whl"}
                )
        self.assertEqual(platforms(self.package), ["linux_armv6l"])
        self.assertEqual(platforms(replace(self.package, local_only=True)), [])
        for tag in (
            "linux_loongarch64",
            "linux_armv5tel",
            "freebsd_14_2_release_amd64",
            "musllinux_1_2_ppc64",
            "manylinux_2_17_mips",
            "any,win32",
            "freebsd-amd64",
            "win32/../win32",
        ):
            with self.subTest(tag=tag), self.assertRaises(ValueError):
                filenames("demo", "1.0", tag)
        self.assertFalse(wheel_platform("any"))
        self.assertEqual(filenames("demo", "1.0", "any"), {"demo-1.0-py3-none-any.whl"})
        with self.assertRaisesRegex(ValueError, "platform"):
            replace(self.package, targets={"any": self.asset})

    def test_native_build_uses_local_interpreter_tag(self) -> None:
        with (
            patch("platform.system", return_value="FreeBSD"),
            patch("platform.machine", return_value="amd64"),
            patch("sys.maxsize", 2**63 - 1),
            patch("sysconfig.get_platform", return_value="freebsd-14.2-RELEASE-amd64"),
        ):
            bound = native_package(self.package, "freebsd-amd64")
            with self.assertRaises(ValueError):
                native_tag("freebsd-arm64")
            with self.assertRaises(ValueError):
                native_tag("netbsd-amd64")
        self.assertEqual(list(bound.targets), ["freebsd_14_2_release_amd64"])
        self.assertTrue(bound.local_only)
        self.assertFalse(platforms(bound))
        [(wheel, sha)] = build(bound, list(bound.targets), self.root, self.out)
        self.assertEqual(verify(wheel, self.archive, "tool", checksums=self.sums), sha)

    def test_mips_byte_order_is_checked_and_unknown_hosts_fail_closed(self) -> None:
        with (
            patch("platform.system", return_value="Linux"),
            patch("platform.machine", return_value="mips"),
            patch("sys.byteorder", "little"),
            patch("sys.maxsize", 2**31 - 1),
            patch("sysconfig.get_platform", return_value="linux-mips"),
        ):
            self.assertEqual(native_tag("linux-mipsle"), "linux_mips")
            for key in ("linux-mips", "linux-mips64le", "plan9-386"):
                with self.subTest(key=key), self.assertRaises(ValueError):
                    native_tag(key)

    def test_verified_download_includes_evidence_and_never_overwrites(self) -> None:
        with patch("urllib.request.OpenerDirector.open", side_effect=AssertionError):
            result = download(self.package, ["freebsd-amd64"], self.out, self.root)
            self.assertEqual(result[-1], (self.out / "tool.zip", self.sha))
            for path, sha in result:
                self.assertEqual(digest(path.read_bytes()), sha)
            self.assertEqual(
                (self.out / self.sums.name).read_bytes(), self.sums.read_bytes()
            )
            with self.assertRaises(FileExistsError):
                download(self.package, ["freebsd-amd64"], self.out, self.root)
            with self.assertRaisesRegex(ValueError, "fetch"):
                list(build(self.package, ["freebsd-amd64"], self.root, self.out))

    def test_corruption_and_ambiguous_names_leave_no_output(self) -> None:
        for selectors in (["bad"], ["linux_x86_64", "freebsd-amd64"]):
            with self.assertRaises(ValueError):
                download(self.package, selectors, self.out, self.root)
        self.archive.write_bytes(b"corrupt")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            download(self.package, ["freebsd-amd64"], self.out, self.root)
        self.assertEqual(list(self.out.iterdir()), [])
        self.sums.write_bytes(b"wrong")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            download(self.package, ["linux_armv6l"], self.out, self.root)
        self.assertEqual(list(self.out.iterdir()), [])

    def test_targets_and_offline_fetch_cli(self) -> None:
        def run(*args: str) -> str:
            output = io.StringIO()
            with (
                patch.object(sys, "argv", ["venv-recipes", *args]),
                patch("venv_recipes.__main__.load", return_value=self.package),
                redirect_stdout(output),
            ):
                main()
            return output.getvalue()

        listing = run("targets", "recipe")
        for text in ("index candidate", "local wheel", "freebsd-amd64", "archive"):
            self.assertIn(text, listing)
        result = run(
            "fetch",
            "recipe",
            "--platform",
            "freebsd-amd64",
            "--from-dir",
            str(self.root),
            "--out-dir",
            str(self.out),
        )
        self.assertIn(self.sha, result)

    def test_selectors_cannot_collide_with_wheels(self) -> None:
        for selector in ("linux_armv6l", "../archive", "name\nother"):
            with self.subTest(selector=selector), self.assertRaises(ValueError):
                replace(self.package, archives={selector: self.asset})
