import json
import stat
import tempfile
import unittest
import zipfile
from pathlib import Path

from venv_recipes import BinaryTemplate, GitHubReleases
from venv_recipes.build import build
from venv_recipes.loader import load
from venv_recipes.manager import local_sdk, measure
from venv_recipes.platforms import is_windows
from venv_recipes.sources import MIB, digest
from venv_recipes.verify import verify


class ReleaseLayoutTests(unittest.TestCase):
    def test_rclone_release_layout(self) -> None:
        recipe = load(Path(__file__).parent)
        self.assertEqual(recipe.name, "venv-rclone")
        self.assertFalse(recipe.local_only)
        manager = recipe.manager
        assert manager
        self.assertEqual(
            manager.source, GitHubReleases("rclone/rclone", checksums="SHA256SUMS")
        )
        self.assertEqual(len(manager.targets), 11)
        self.assertEqual(len(manager.archives), 18)
        for tag, template in {**manager.targets, **manager.archives}.items():
            assert isinstance(template, BinaryTemplate)
            layout = template.layout("1.2.3")
            root = template.filename("1.2.3").removesuffix(".zip")
            command = "rclone.exe" if tag.startswith("win") else "rclone"
            self.assertEqual(layout.binary, f"{root}/{command}")
            self.assertEqual(layout.license_file, f"{root}/README.txt")
        runtime = recipe.runtime
        assert runtime
        self.assertEqual(runtime.directories["RCLONE_CACHE_DIR"], "data/rclone")
        self.assertEqual(runtime.directories["RCLONE_BISYNC_WORKDIR"], "state/bisync")

    def test_license_in_manager_and_local_wheel(self) -> None:
        recipe = load(Path(__file__).parent)
        manager = recipe.manager
        assert manager
        for tag in manager.targets:
            with self.subTest(tag=tag), tempfile.TemporaryDirectory() as work:
                source = Path(work)
                target = manager.target(tag, "1.2.3", "0" * 64)
                layout = target.layout
                assert layout
                eol = b"\r\n" if is_windows(tag) else b"\n"
                notice = eol.join([b"License", b"", b"Test notice", b""])
                readme = b"x" * MIB + eol + notice + b"Authors and contributors" + eol
                archive = source / target.url.rsplit("/", 1)[1]
                with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
                    member = zipfile.ZipInfo(layout.binary)
                    member.create_system = 3
                    member.external_attr = (stat.S_IFREG | 0o755) << 16
                    z.writestr(member, b"program")
                    z.writestr(layout.license_file, readme)
                sha = digest(archive.read_bytes())
                target = manager.target(tag, target.version, sha)
                self.assertIsNotNone(measure(target, (), source).receipt_sha256)
                package = local_sdk(recipe, [target])
                [(wheel, _)] = build(package, [tag], source, source / tag)
                self.assertEqual(
                    verify(
                        wheel,
                        archive,
                        layout.binary,
                        sha256=sha,
                        runtime_sha256=package.runtime_sha256,
                    ),
                    digest(wheel.read_bytes()),
                )
                with zipfile.ZipFile(wheel) as z:
                    stem = f"{package.name.replace('-', '_')}-{package.wheel_version}"
                    info = f"{stem}.dist-info"
                    self.assertEqual(
                        z.read(
                            f"{stem}.data/data/share/venv-recipes/{package.name}/bin/{layout.command}"
                        ),
                        b"program",
                    )
                    self.assertEqual(z.read(f"{info}/licenses/LICENSE"), notice)
                    evidence = json.loads(z.read(f"{info}/upstream.json"))[
                        "license_file"
                    ]
                    self.assertEqual(evidence["sha256"], digest(notice))
                    self.assertEqual(evidence["section"]["heading"], "License")
