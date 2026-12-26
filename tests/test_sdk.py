"""The generator and the installed manager must interpret the same bytes identically."""

import gzip
import io
import json
import tarfile
import tempfile
import unittest
import zipfile
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import IO
from unittest.mock import patch

from venv_recipes import BinaryTemplate, GitHubReleases, Manager, SDKTemplate
from venv_recipes._download import check_installation, install, inventory_receipt
from venv_recipes._sdk_policy import Target
from venv_recipes._sdk_tree import Entry, archive_entries
from venv_recipes.archives import zstd_module
from venv_recipes.manager import measure
from venv_recipes.wheel import digest

SOURCE = GitHubReleases("example/sdk")
TAG = "linux_x86_64"


ExtraFiles = Sequence[tuple[str, bytes | str | None]]


COMMANDS = ("compiler", "formatter")


def archive(extra: ExtraFiles = ()) -> bytes:
    """Bytes hold file contents, strings name link targets and None marks a directory."""
    output = io.BytesIO()
    items = [("root/LICENSE", b"License"), ("root/lib/tool", b"library")]
    items.extend(("root/bin/" + name, b"command") for name in COMMANDS)
    with tarfile.open(fileobj=output, mode="w") as tar:
        for path, data in [*items, *extra]:
            entry = tarfile.TarInfo(path)
            if data is None:
                entry.type = tarfile.DIRTYPE
            elif isinstance(data, str):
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
        self.root = Path(temp.name).resolve()
        self.destination = self.root / "installed"

    def target(self, tag: str, template: BinaryTemplate | SDKTemplate) -> Target:
        manager = Manager(SOURCE, {tag: template})
        return manager.target(tag, "1.2.3", digest(self.path.read_bytes()))

    def prepare(self, extra: ExtraFiles = (), zstd: bool = False) -> Target:
        tar = archive(extra)
        self.path = self.root / ("test.tar.zst" if zstd else "test.tar.gz")
        data = zstd_module().compress(tar) if zstd else gzip.compress(tar, mtime=0)
        self.path.write_bytes(data)
        return self.target(TAG, SDKTemplate(self.path.name, "root", COMMANDS))

    def reject(self, target: Target, pattern: str = ".") -> None:
        with self.assertRaisesRegex(ValueError, pattern):
            measure(target, (), self.root)
        with self.assertRaisesRegex(ValueError, pattern):
            install(target, self.destination, (), self.path)
        self.assertFalse(self.destination.exists())

    def roundtrip(self, target: Target) -> None:
        approved = measure(target, (), self.root)
        installed = install(approved, self.destination, (), self.path)
        self.assertEqual(installed, approved)
        check_installation(self.destination / "tree", installed)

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
            with self.subTest(path=path):
                self.reject(self.prepare(extra=[(path, contents)]))
        target = self.prepare()
        self.path.write_bytes(b"bad")
        self.reject(target, "SHA-256")

    def test_commands(self) -> None:
        for commands in [
            (),
            ("a", "A"),
            ("../bad",),
            ("cmd\nother",),
            ("bad;cmd",),
            ("x.exe",),
        ]:
            with self.subTest(commands=commands), self.assertRaises(ValueError):
                SDKTemplate("demo.tar.gz", "root", commands)
        self.prepare()
        target = self.target(TAG, SDKTemplate(self.path.name, "root", ("missing",)))
        self.reject(target, "Missing executable")

    def test_explicit_directory_can_follow_its_children_only_once(self) -> None:
        self.reject(
            self.prepare([("root/lib", None), ("root/LIB", None)]),
            "Duplicate SDK path",
        )
        self.roundtrip(self.prepare([("root/lib", None)]))

    def test_a_link_cannot_be_a_parent_in_either_order(self) -> None:
        link = ("root/alias", "lib/tool")
        child = ("root/alias/child", b"file")
        self.reject(self.prepare([link, child]), "SDK file used as directory")
        self.reject(self.prepare([child, link]), "Expected SDK directory")

    def test_link_to_a_later_link_becomes_a_regular_file(self) -> None:
        links = [("root/first", "second"), ("root/second", "lib/tool")]
        self.roundtrip(self.prepare(links))
        for name in ("first", "second"):
            copy = self.destination / "tree" / name
            self.assertFalse(copy.is_symlink())
            self.assertEqual(copy.read_bytes(), b"library")

    def test_a_link_copy_must_match_the_file_read_from_the_archive(self) -> None:
        target = self.prepare([("root/copy", "lib/tool")])
        self.destination.mkdir()

        def changed_source(name: str, source: IO[bytes]) -> Iterator[Entry]:
            yield from archive_entries(name, source)
            # Simulate the staged file changing before deferred links are copied.
            (self.destination / "lib/tool").write_bytes(b"changed")

        with (
            self.path.open("rb") as archive,
            patch("venv_recipes._download.archive_entries", changed_source),
            self.assertRaisesRegex(ValueError, "link target changed"),
        ):
            inventory_receipt(target, archive, self.destination)

    def zip_sdk(self, extra: str | zipfile.ZipInfo | None = None) -> Target:
        self.path = self.root / "sdk.zip"
        with zipfile.ZipFile(self.path, "w", zipfile.ZIP_DEFLATED) as source:
            source.writestr("root/", b"")
            source.writestr("root/LICENSE", b"License")
            for cmd in COMMANDS:
                source.writestr(f"root/bin/{cmd}.exe", b"MZfixture")
            if extra is not None:
                source.writestr(extra, b"extra")
        return self.target("win32", SDKTemplate(self.path.name, "root", COMMANDS))

    def assert_tree_digest(self, target: Target, tree: dict[str, str]) -> None:
        """SDK locks bind the original compact JSON with one mode marker per file."""
        expected = json.dumps(tree, sort_keys=True, separators=(",", ":"))
        with self.path.open("rb") as source:
            receipt = json.loads(inventory_receipt(target, source))
        self.assertEqual(receipt["tree"], digest(expected.encode()))

    def test_windows_sdk(self) -> None:
        target = self.zip_sdk()
        self.assertEqual(target.executables, {name: name + ".exe" for name in COMMANDS})
        self.assert_tree_digest(
            target,
            {
                "LICENSE": "-" + digest(b"License"),
                "bin/compiler.exe": "-" + digest(b"MZfixture"),
                "bin/formatter.exe": "-" + digest(b"MZfixture"),
            },
        )
        self.roundtrip(target)

    def test_posix_receipt_preserves_executable_bits_and_normalizes_link_names(
        self,
    ) -> None:
        target = self.prepare([("root/cafe\u0301", "lib/tool")])
        self.assert_tree_digest(
            target,
            {
                "LICENSE": "-" + digest(b"License"),
                "lib/tool": "-" + digest(b"library"),
                "café": "-" + digest(b"library"),
                "bin/compiler": "x" + digest(b"command"),
                "bin/formatter": "x" + digest(b"command"),
            },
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
                self.reject(self.zip_sdk(path))

    def test_zip_bytes_are_verified_before_parsing(self) -> None:
        target = self.zip_sdk()
        self.path.write_bytes(b"corrupt")
        with patch("zipfile.ZipFile", side_effect=AssertionError):
            self.reject(target, "SHA-256")

    def test_zip_permissions_are_required_for_posix_commands(self) -> None:
        self.path = self.root / "posix.zip"
        with zipfile.ZipFile(self.path, "w") as archive:
            archive.writestr("root/LICENSE", b"License")
            member = zipfile.ZipInfo("root/bin/test")
            member.create_system = 3
            member.external_attr = 0o100644 << 16
            archive.writestr(member, b"program")
        for template in (
            SDKTemplate("posix.zip", "root", ("test",)),
            BinaryTemplate("posix.zip", "root/bin/test", "root/LICENSE"),
        ):
            with self.subTest(template=template):
                self.reject(self.target(TAG, template), "executable")

    def test_load_only_the_requested_decoder(self) -> None:
        target = self.prepare()
        with patch(
            "venv_recipes.archives.import_module", side_effect=ImportError
        ) as load:
            measure(target, (), self.root)
            load.assert_not_called()
            self.path = self.root / "test.tar.zst"
            self.path.write_bytes(b"unread")
            compressed = self.target(TAG, SDKTemplate(self.path.name, "root", COMMANDS))
            self.reject(compressed, "zstd")

    def test_zstd(self) -> None:
        try:
            zstd_module()
        except ValueError as exc:
            self.skipTest(str(exc))
        self.roundtrip(self.prepare(zstd=True))
