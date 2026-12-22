import base64
import csv
import gzip
import io
import json
import runpy
import subprocess
import sys
import tarfile
import tempfile
import unittest
import zipfile
from dataclasses import replace
from email.message import Message
from pathlib import Path
from unittest.mock import patch
from urllib.response import addinfourl

from wheel_recipes import Asset, LicenseSection, Package, Pin
from wheel_recipes.archives import zstd_module
from wheel_recipes.build import build, record
from wheel_recipes.sources import MIB, digest, license_excerpt, lookup, members
from wheel_recipes.verify import verify

PLATFORM = "macosx_13_0_x86_64"
BASE = "https://github.com/acme/demo/releases/download/v1.2.3/"
EXE = "folder/demo"


def tar_bytes(link: bool = False) -> bytes:
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w") as tar:
        for name, body in [(EXE, b"example"), ("LICENSE", b"License text")]:
            member = tarfile.TarInfo(name)
            if link and name == EXE:
                member.type = tarfile.SYMTYPE
                member.linkname = "/bin/sh"
            else:
                member.size = len(body)
            tar.addfile(member, io.BytesIO(body))
    return gzip.compress(data.getvalue(), mtime=0)


class Tests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.archive = self.root / "demo.tar.gz"
        self.archive.write_bytes(tar_bytes())
        self.sha = digest(self.archive.read_bytes())
        self.sums = self.root / "checksums.txt"
        self.sums.write_text(f"{self.sha}  demo.tar.gz\n")
        self.asset = Asset(BASE + self.archive.name, EXE, "LICENSE")
        self.package = Package(
            "local-demo",
            "1.2.3",
            "MIT",
            {PLATFORM: self.asset},
            checksums=Pin(BASE + self.sums.name, digest(self.sums.read_bytes())),
        )

    def generate(self, package: Package | None = None, out: str = "one") -> Path:
        package = package or self.package
        [(wheel, sha)] = build(
            package, list(package.targets), self.root, self.root / out
        )
        self.assertEqual(digest(wheel.read_bytes()), sha)
        return wheel

    def test_roundtrip(self) -> None:
        with patch("urllib.request.urlopen", side_effect=AssertionError):
            wheel = self.generate()
            self.assertEqual(wheel.read_bytes(), self.generate(out="two").read_bytes())
            self.assertEqual(
                verify(wheel, self.archive, EXE, checksums=self.sums),
                digest(wheel.read_bytes()),
            )
            with self.assertRaises(FileExistsError):
                self.generate()
        with zipfile.ZipFile(wheel) as z:
            self.assertEqual(len(z.namelist()), 7)
            (script,) = [i for i in z.infolist() if ".data/scripts/" in i.filename]
            self.assertTrue(script.external_attr >> 16 & 0o111)
            self.assertEqual(z.read(script), b"example")
            meta = z.read("local_demo-1.2.3.dist-info/METADATA")
            self.assertNotIn(b"Requires-Dist", meta)
            info = json.loads(z.read("local_demo-1.2.3.dist-info/upstream.json"))
            self.assertEqual(info["binary"]["sha256"], digest(b"example"))
            rows = csv.reader(
                io.StringIO(z.read("local_demo-1.2.3.dist-info/RECORD").decode())
            )
            for path, sha, size in rows:
                if path.endswith("/RECORD"):
                    self.assertEqual((sha, size), ("", ""))
                else:
                    self.assertEqual(int(size), len(z.read(path)))
                    self.assertEqual(
                        base64.urlsafe_b64decode(sha.split("=")[1] + "=").hex(),
                        digest(z.read(path)),
                    )

    def test_zstd_command(self) -> None:
        if sys.version_info < (3, 14):
            try:
                zstd_module()
            except ValueError as exc:
                self.skipTest(str(exc))
        path = self.root / "demo.tar.zst"
        data = zstd_module().compress(gzip.decompress(self.archive.read_bytes()))
        path.write_bytes(data)
        sha = digest(data)
        asset = replace(self.asset, url=BASE + path.name, sha256=sha)
        package = replace(self.package, targets={PLATFORM: asset}, checksums=None)
        wheel = self.generate(package)
        self.assertEqual(
            verify(wheel, path, EXE, sha256=sha), digest(wheel.read_bytes())
        )
        with zipfile.ZipFile(wheel) as z:
            self.assertNotIn(
                b"Requires-Dist", z.read("local_demo-1.2.3.dist-info/METADATA")
            )
        path.write_bytes(b"invalid archive")
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
            self.generate(package, "corrupt")
        with self.assertRaisesRegex(ValueError, "Invalid Zstandard input"):
            members(asset, path.read_bytes())

    def test_zip_direct_pin_and_post(self) -> None:
        path = self.root / "demo.zip"
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("bin/demo.exe", b"Windows")
            z.writestr("LICENSE", b"Other license")
        sha = digest(path.read_bytes())
        asset = Asset(BASE + path.name, "bin/demo.exe", "LICENSE", sha)
        package = replace(
            self.package, targets={"win_amd64": asset}, checksums=None, revision=2
        )
        wheel = self.generate(package)
        self.assertEqual(wheel.name, "local_demo-1.2.3.post2-py3-none-win_amd64.whl")
        verify(wheel, path, "bin/demo.exe", sha256=sha)
        with self.assertRaises(ValueError):
            verify(wheel, path, "bin/demo.exe", sha256="0" * 64)

    def test_rclone_release_layout(self) -> None:
        recipe: Package = runpy.run_path(
            str(Path(__file__).resolve().parents[1] / "recipes/rclone/recipe.py")
        )["recipe"]
        self.assertEqual(recipe.name, "local-rclone")
        assert recipe.checksums is not None
        self.assertTrue(recipe.checksums.url.endswith("/SHA256SUMS"))
        for tag, asset in recipe.targets.items():
            assert isinstance(asset, Asset)
            root = asset.url.rsplit("/", 1)[1].removesuffix(".zip")
            windows = tag.startswith("win_")
            command = "rclone.exe" if windows else "rclone"
            self.assertEqual(asset.binary, f"{root}/{command}")
            self.assertEqual(asset.license_file, f"{root}/README.txt")
            eol = b"\r\n" if windows else b"\n"
            notice = eol.join([b"License", b"", b"Test notice", b""])
            readme = b"x" * MIB + eol + notice + b"Authors and contributors" + eol
            archive = self.root / f"{root}.zip"
            with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
                z.writestr(asset.binary, b"program")
                z.writestr(asset.license_file, readme)
            sums = self.root / "SHA256SUMS"
            entry = f"{digest(archive.read_bytes())}  {archive.name}\n"
            sums.write_bytes(
                b"-----BEGIN PGP SIGNED MESSAGE-----\nHash: SHA256\n\n"
                + entry.encode()
                + b"-----BEGIN PGP SIGNATURE-----\nfixture\n-----END PGP SIGNATURE-----\n"
            )
            package = replace(
                recipe,
                targets={tag: asset},
                checksums=replace(recipe.checksums, sha256=digest(sums.read_bytes())),
            )
            wheel = self.generate(package, tag)
            self.assertEqual(
                verify(wheel, archive, asset.binary, checksums=sums),
                digest(wheel.read_bytes()),
            )
            with zipfile.ZipFile(wheel) as z:
                stem = f"local_rclone-{recipe.wheel_version}"
                info = f"{stem}.dist-info"
                self.assertEqual(
                    z.read(
                        f"{stem}.data/data/share/wheel-recipes/local-rclone/bin/{command}"
                    ),
                    b"program",
                )
                self.assertEqual(z.read(f"{info}/licenses/LICENSE"), notice)
                self.assertEqual(z.read(f"{info}/upstream.sha256"), sums.read_bytes())
                evidence = json.loads(z.read(f"{info}/upstream.json"))["license_file"]
                self.assertEqual(evidence["sha256"], digest(notice))
                self.assertEqual(evidence["section"]["heading"], "License")

    def test_license_section_rejects_ambiguous_or_empty_text(self) -> None:
        section = LicenseSection("License", "Credits")
        for data in (
            b"License\nText",
            b"Credits\nText\nLicense",
            b"License\nText\nLicense\nCredits",
            b"License\nText\nCredits\nCredits",
            b"License\n\nCredits",
            b"License\n" + b"x" * MIB + b"\nCredits",
        ):
            with self.subTest(prefix=data[:24]), self.assertRaises(ValueError):
                license_excerpt(data, section)
        for heading in ("", " ", "Credits", "License\nCredits"):
            with self.subTest(heading=heading), self.assertRaises(ValueError):
                LicenseSection(heading, "Credits")

    def test_invalid_inputs(self) -> None:
        for kwargs in (
            {"checksums": None},
            {"name": "../x"},
            {"version": "latest"},
            {"targets": {"any": self.asset}},
            {"license": "MIT\nRequires-Dist: x"},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                replace(self.package, **kwargs)
        for binary in ("./demo", "../demo"):
            with self.subTest(binary=binary), self.assertRaises(ValueError):
                replace(self.asset, binary=binary)
        with self.assertRaises(ValueError):
            replace(self.asset, license_file="/LICENSE")
        for url in (
            "file:///tmp/file.zip",
            "https://example.org/../x.zip",
            BASE + "demo.tar.unknown",
        ):
            with self.subTest(url=url), self.assertRaises(ValueError):
                replace(self.asset, url=url)

    def test_archive_and_list_must_match(self) -> None:
        self.archive.write_bytes(b"bad")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            self.generate()
        self.sums.write_bytes(b"only trust me")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            self.generate()
        self.assertFalse(list(self.root.rglob("*.whl")))

    def test_https_transport_matches_local_build(self) -> None:
        def fake_download(url: str, timeout: int) -> addinfourl:
            self.assertEqual(timeout, 60)
            assert self.package.checksums is not None
            self.assertIn(url, (self.asset.url, self.package.checksums.url))
            response = io.BytesIO((self.root / url.split("/")[-1]).read_bytes())
            return addinfourl(response, Message(), url)

        with patch("urllib.request.urlopen", side_effect=fake_download):
            [(wheel, _)] = build(self.package, [PLATFORM], None, self.root / "network")
        self.assertEqual(wheel.read_bytes(), self.generate().read_bytes())

    def test_direct_and_list_pins_must_agree(self) -> None:
        asset = replace(self.asset, sha256="0" * 64)
        with self.assertRaisesRegex(ValueError, "disagree"):
            self.generate(replace(self.package, targets={PLATFORM: asset}))

    def test_ambiguous_checksums_and_links(self) -> None:
        with self.assertRaises(ValueError):
            lookup(self.sums.read_bytes() * 2, self.archive.name)
        with self.assertRaises(ValueError):
            members(self.asset, tar_bytes(link=True))

    def test_reject_tampering_even_after_record_is_recomputed(self) -> None:
        wheel = self.generate()
        with zipfile.ZipFile(wheel) as z:
            original = {name: z.read(name) for name in z.namelist()}
            perms = {i.filename: i.external_attr for i in z.infolist()}
        rec = "local_demo-1.2.3.dist-info/RECORD"
        for name in [
            "unexpected.pth",
            "local_demo-1.2.3.dist-info/METADATA",
            "local_demo-1.2.3.data/scripts/demo",
        ]:
            files = {**original, name: b"replaced"}
            del files[rec]
            files[rec] = record(files, rec)
            with zipfile.ZipFile(wheel, "w") as z:
                for key, value in files.items():
                    info = zipfile.ZipInfo(key)
                    info.external_attr = perms.get(key, 0o100644 << 16)
                    z.writestr(info, value)
            with (
                self.subTest(name=name),
                self.assertRaisesRegex(ValueError, "canonical"),
            ):
                verify(wheel, self.archive, EXE, sha256=self.sha)

    def test_no_implicit_trust(self) -> None:
        wheel = self.generate()
        with self.assertRaises(ValueError):
            verify(wheel, self.archive, EXE)
        with self.assertRaises(ValueError):
            verify(wheel, self.archive, "other", checksums=self.sums)
        with self.assertRaises(ValueError):
            verify(
                wheel, self.archive, EXE, identity="issuer", release="acme/demo@v1.2.3"
            )

    def test_cosign_requires_external_policy_and_propagates_failure(self) -> None:
        (self.root / "demo.bundle").write_bytes(b"dummy")
        wheel = self.generate(
            replace(self.package, signature=Pin(BASE + "demo.bundle", digest(b"dummy")))
        )
        error = subprocess.CalledProcessError(1, ["cosign"])
        with patch("subprocess.run", side_effect=error) as run:
            with self.assertRaises(ValueError):
                verify(
                    wheel,
                    self.archive,
                    EXE,
                    identity="expected",
                    release="acme/demo@v1.2.4",
                )
            run.assert_not_called()
            with self.assertRaises(subprocess.CalledProcessError):
                verify(
                    wheel,
                    self.archive,
                    EXE,
                    identity="expected",
                    release="acme/demo@v1.2.3",
                )
            cmd = run.call_args.args[0]
            self.assertIn("expected", cmd)
            self.assertIn("acme/demo", cmd)
            self.assertIn("refs/tags/v1.2.3", cmd)

    def test_cli_build_and_verify_without_recipe(self) -> None:
        script = self.root / "recipe.py"
        script.write_text(
            "from wheel_recipes import Package, Pin, Asset\n"
            f"recipe = {self.package!r}\n"
        )
        cli = [sys.executable, "-B", "-m", "wheel_recipes"]
        subprocess.run(
            cli
            + [
                "build",
                str(script),
                "--from-dir",
                str(self.root),
                "--all",
                "--out-dir",
                str(self.root),
            ],
            check=True,
            capture_output=True,
        )
        script.unlink()
        (wheel,) = self.root.glob("*.whl")
        requirement = self.root / "verified.txt"
        result = subprocess.run(
            cli
            + [
                "verify",
                str(wheel),
                "--archive",
                str(self.archive),
                "--binary",
                EXE,
                "--sha256",
                self.sha,
                "--requirements",
                str(requirement),
            ],
            capture_output=True,
            check=True,
        )
        self.assertIn(digest(wheel.read_bytes()).encode(), result.stdout)
        self.assertEqual(
            requirement.read_text(),
            f"{wheel.as_uri()} --hash=sha256:{digest(wheel.read_bytes())}\n",
        )

    def test_sample_recipes(self) -> None:
        for name, count in (("gum", 5), ("gh", 6), ("rclone", 6)):
            path = Path(__file__).resolve().parents[1] / "recipes" / name / "recipe.py"
            recipe = runpy.run_path(str(path))["recipe"]
            self.assertEqual(len(recipe.targets), count)


if __name__ == "__main__":
    unittest.main()
