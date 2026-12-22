import json
import tempfile
import unittest
import zipfile
from dataclasses import replace
from pathlib import Path

from venv_recipes import Asset
from venv_recipes.build import build
from venv_recipes.loader import load
from venv_recipes.platforms import is_windows
from venv_recipes.sources import MIB, digest
from venv_recipes.verify import verify


class ReleaseLayoutTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_rclone_release_layout(self) -> None:
        recipe = load(Path(__file__).parent)
        self.assertTrue(recipe.local_only)
        self.assertEqual(len(recipe.targets), 11)
        self.assertEqual(len(recipe.archives), 18)
        self.assertEqual(recipe.name, "rclone-binary")
        assert recipe.checksums is not None
        self.assertTrue(recipe.checksums.url.endswith("/SHA256SUMS"))
        for tag, asset in recipe.targets.items():
            assert isinstance(asset, Asset)
            root = asset.url.rsplit("/", 1)[1].removesuffix(".zip")
            windows = is_windows(tag)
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
            [(wheel, _)] = build(package, [tag], self.root, self.root / tag)
            self.assertEqual(
                verify(
                    wheel,
                    archive,
                    asset.binary,
                    checksums=sums,
                    runtime_sha256=package.runtime_sha256,
                ),
                digest(wheel.read_bytes()),
            )
            with zipfile.ZipFile(wheel) as z:
                stem = f"rclone_binary-{recipe.wheel_version}"
                info = f"{stem}.dist-info"
                self.assertEqual(
                    z.read(
                        f"{stem}.data/data/share/venv-recipes/{recipe.name}/bin/{command}"
                    ),
                    b"program",
                )
                self.assertEqual(z.read(f"{info}/licenses/LICENSE"), notice)
                self.assertEqual(z.read(f"{info}/upstream.sha256"), sums.read_bytes())
                evidence = json.loads(z.read(f"{info}/upstream.json"))["license_file"]
                self.assertEqual(evidence["sha256"], digest(notice))
                self.assertEqual(evidence["section"]["heading"], "License")
