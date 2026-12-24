import stat
import tempfile
import unittest
import zipfile
from pathlib import Path

from recipes.rclone.plugin import watch_files
from venv_recipes import BinaryTemplate, GitHubReleases
from venv_recipes._download import check_installation, install
from venv_recipes._sdk_tree import MIB
from venv_recipes.loader import load
from venv_recipes.manager import measure
from venv_recipes.wheel import digest


class RcloneStorageTests(unittest.TestCase):
    def test_only_named_local_files_are_observed(self) -> None:
        env = {"RCLONE_LOG_FILE": "inherited.log"}
        self.assertEqual(
            watch_files("rclone", ["rclone", "ls", "private:folder"], env),
            [Path("inherited.log")],
        )
        args = [
            "rclone",
            "copy",
            "photos",
            "remote:dest",
            "--config",
            "my config",
            "--log-file=run.log",
            "--",
            "--config=not-a-flag",
        ]
        self.assertEqual(
            set(watch_files("rclone.exe", args, env)),
            {Path("run.log"), Path("my config")},
        )


class ReleaseLayoutTests(unittest.TestCase):
    def test_rclone_release_layout(self) -> None:
        recipe = load(Path(__file__).parent)
        self.assertEqual(recipe.name, "venv-rclone")
        self.assertFalse(recipe.local_only)
        manager = recipe.manager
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
        self.assertEqual(runtime.directories["RCLONE_CACHE_DIR"], "data/rclone")
        self.assertEqual(runtime.directories["RCLONE_BISYNC_WORKDIR"], "state/bisync")

    def test_license_in_measured_and_installed_release(self) -> None:
        recipe = load(Path(__file__).parent)
        manager = recipe.manager
        for tag in manager.targets:
            with self.subTest(tag=tag), tempfile.TemporaryDirectory() as work:
                source = Path(work).resolve()
                target = manager.target(tag, "1.2.3", "0" * 64)
                layout = target.layout
                assert layout
                eol = b"\r\n" if tag.startswith("win") else b"\n"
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
                measured = measure(target, (), source)
                destination = source / "installed"
                self.assertEqual(install(measured, destination, (), archive), measured)
                tree = destination / "tree"
                check_installation(tree, measured, None)
                self.assertEqual(
                    (tree / "bin" / layout.command).read_bytes(), b"program"
                )
                self.assertEqual((tree / "LICENSE").read_bytes(), notice)
                self.assertFalse((tree / "README.txt").exists())
