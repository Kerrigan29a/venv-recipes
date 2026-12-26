"""Stream and validate upstream archives for measurement and installation."""

from __future__ import annotations

import hashlib
import io
import json
import posixpath
import re
import stat
import tarfile
import unicodedata
import zipfile
from collections.abc import Callable, Generator, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import IO, TYPE_CHECKING, NamedTuple, Protocol

from .archives import tar_reader

if TYPE_CHECKING:
    from ._progress import Progress

MIB = 1024 * 1024
MAX_SDK = 1024 * MIB
MAX_TREE = 6 * 1024 * MIB
MAX_ENTRIES = 60000


class Reader(Protocol):
    def read(self, size: int, /) -> bytes: ...


def copy_hash(
    source: Reader,
    dest: IO[bytes] | None,
    limit: int,
    progress: Callable[[int], None] | None = None,
) -> tuple[bytes, int]:
    sha = hashlib.sha256()
    size = 0
    for data in iter(lambda: source.read(MIB), b""):
        size += len(data)
        if size > limit:
            raise ValueError("File size limit exceeded")
        sha.update(data)
        if dest is not None:
            dest.write(data)
        if progress is not None:
            progress(size)
    return sha.digest(), size


def bounded(stream: Reader, limit: int) -> bytes:
    data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError(f"Input exceeds {limit} bytes")
    return data


def tar_member(tar: tarfile.TarFile, entry: tarfile.TarInfo) -> IO[bytes]:
    if not entry.isfile():
        raise ValueError(f"Not a regular file: {entry.name}")
    stream = tar.extractfile(entry)
    if stream is None:
        raise ValueError(f"Unreadable tar member: {entry.name}")
    return stream


@dataclass(frozen=True)
class Entry:
    name: str
    executable: bool = False
    stream: Reader | None = None
    link: str | None = None


def zip_entries(archive: IO[bytes]) -> Iterator[Entry]:
    total = 0
    with zipfile.ZipFile(archive) as source:
        if len(source.infolist()) > MAX_ENTRIES:
            raise ValueError("SDK archive exceeds limits")
        for item in source.infolist():
            total += item.file_size
            if total > MAX_TREE:
                raise ValueError("SDK archive exceeds limits")
            mode = item.external_attr >> 16
            kind = stat.S_IFMT(mode)
            if item.orig_filename != item.filename or item.flag_bits & 1:
                raise ValueError("Invalid SDK ZIP member")
            if item.is_dir():
                if kind not in (0, stat.S_IFDIR) or item.file_size:
                    raise ValueError("Invalid SDK directory")
                yield Entry(item.filename.removesuffix("/"))
            else:
                if kind not in (0, stat.S_IFREG):
                    raise ValueError(f"Unexpected SDK file type: {item.filename}")
                with source.open(item) as stream:
                    yield Entry(item.filename, bool(mode & 0o111), stream)


def tar_entries(tar: tarfile.TarFile) -> Iterator[Entry]:
    for i, member in enumerate(tar):
        if i >= MAX_ENTRIES or member.offset_data + member.size > MAX_TREE:
            raise ValueError("SDK archive exceeds limits")
        if member.isdir():
            yield Entry(member.name)
        elif member.issym() or member.islnk():
            dest = member.linkname
            if member.issym():
                dest = posixpath.join(posixpath.dirname(member.name), dest)
            yield Entry(member.name, link=posixpath.normpath(dest))
        elif member.isfile() and member.size >= 0:
            with tar_member(tar, member) as stream:
                yield Entry(member.name, bool(member.mode & 0o111), stream)
        else:
            raise ValueError(f"Unexpected SDK file type: {member.name}")


def archive_entries(name: str, source: IO[bytes]) -> Generator[Entry, None, None]:
    """The caller must validate the archive digest before decoding."""
    if name.endswith(".zip"):
        yield from zip_entries(source)
        return
    decode = tar_reader(name)
    with decode(source) as unpacked:
        with tarfile.open(fileobj=unpacked, mode="r|", bufsize=65536) as tar:
            yield from tar_entries(tar)


_WINDOWS_DEVICE = re.compile(
    r"(?:con|prn|aux|nul|conin\$|conout\$|(?:com|lpt)[0-9¹²³])", re.IGNORECASE
)


def check_windows_path(path: str) -> None:
    for part in path.split("/"):
        if (
            part.endswith((" ", "."))
            or any(c in part for c in '<>"|?*')
            or _WINDOWS_DEVICE.fullmatch(part.partition(".")[0].rstrip(" "))
        ):
            raise ValueError(f"Unsafe Windows SDK path: {path!r}")


def relative_path(root: str, path: str) -> str:
    parts = path.split("/")
    if (
        parts[0] != root
        or any(p in ("", ".", "..") for p in parts)
        or "\\" in path
        or ":" in path
        or not path.isprintable()
        or len(path) > 1024
    ):
        raise ValueError(f"Unsafe SDK path: {path!r}")
    return "/".join(parts[1:])


def _checked_members(
    entries: Iterator[Entry], root: str, windows: bool
) -> Iterator[tuple[str, Entry]]:
    """Yield only files and links. Check directory conflicts before writing each one."""
    # A child implies its parents exist, but the archive can still name each
    # parent explicitly once, even after the child.
    explicit = set()
    directories: set[str] = set()
    leaves: set[str] = set()
    for entry in entries:
        path = relative_path(root, entry.name)
        if windows:
            check_windows_path(path)
        key = unicodedata.normalize("NFC", path).casefold()
        if key in explicit:
            raise ValueError(f"Duplicate SDK path: {path}")
        explicit.add(key)
        parent = posixpath.dirname(key)
        while parent:
            if parent in leaves:
                raise ValueError(f"SDK file used as directory: {path}")
            directories.add(parent)
            parent = posixpath.dirname(parent)
        if entry.stream is None and entry.link is None:
            directories.add(key)
            continue
        if not path or key in directories:
            raise ValueError(f"Expected SDK directory: {entry.name}")
        leaves.add(key)
        yield path, entry


def _link_source(path: str, links: dict[str, str]) -> str:
    chain = {path}
    target = links[path]
    while target in links:
        if target in chain or len(chain) > 40:
            raise ValueError("Invalid SDK link chain")
        chain.add(target)
        target = links[target]
    return target


class FileRecord(NamedTuple):
    sha256: str
    size: int
    executable: bool


def fingerprint(files: dict[str, FileRecord], *, windows: bool) -> str:
    """Preserve the SDK lock format. Windows records no POSIX execute bit."""
    records = {
        unicodedata.normalize("NFC", path): (
            ("x" if file.executable and not windows else "-") + file.sha256
        )
        for path, file in files.items()
    }
    encoder = json.JSONEncoder(sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256()
    for chunk in encoder.iterencode(records):
        digest.update(chunk.encode())
    return digest.hexdigest()


class Inventory:
    """Measure a verified archive, optionally materializing it in a new directory."""

    def __init__(
        self,
        destination: Path | None,
        *,
        windows: bool,
        progress: Progress | None = None,
    ) -> None:
        self.destination = destination
        self.windows = windows
        self.progress = progress
        self.total = 0
        self.files: dict[str, FileRecord] = {}
        self.phase = "Extract" if destination is not None else "Measure"
        if progress is not None:
            progress.update(self.phase, unit="files")

    def _add(self, path: str, source: Reader | bytes, executable: bool) -> None:
        if isinstance(source, bytes):
            source = io.BytesIO(source)
        if self.destination is None:
            sha, size = copy_hash(source, None, MAX_TREE - self.total)
        else:
            dest = self.destination / path
            dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with dest.open("xb") as file:
                sha, size = copy_hash(source, file, MAX_TREE - self.total)
            dest.chmod(0o700 if executable else 0o600)
        if executable and not size:
            raise ValueError("Empty SDK executable")
        self.total += size
        self.files[path] = FileRecord(sha.hex(), size, executable)
        self._report_progress()

    def _report_progress(self) -> None:
        if self.progress is not None:
            self.progress.update(
                self.phase, len(self.files), unit="files", file_bytes=self.total
            )

    def _copy(self, path: str, target: str) -> None:
        original = self.files[target]
        if self.destination is None:
            self.total += original.size
            if self.total > MAX_TREE:
                raise ValueError("File size limit exceeded")
            self.files[path] = original
            return
        with (self.destination / target).open("rb") as source:
            self._add(path, source, original.executable)
        if self.files[path] != original:
            raise ValueError(f"SDK link target changed during extraction: {target}")

    def write_tree(
        self, entries: Iterator[Entry], root: str, executables: dict[str, str]
    ) -> dict[str, str]:
        """Read each member once, then materialize links and check all commands."""
        links: dict[str, str] = {}
        has_license = False
        for path, entry in _checked_members(entries, root, self.windows):
            if entry.link is not None:
                links[path] = relative_path(root, entry.link)
                continue
            assert entry.stream is not None
            executable = entry.executable or (
                self.windows and path.lower().endswith(".exe")
            )
            if path in ("LICENSE", "LICENSES", "PATENTS"):
                license_data = bounded(entry.stream, MIB)
                if path == "LICENSE":
                    has_license = bool(license_data)
                self._add(path, license_data, executable)
            else:
                self._add(path, entry.stream, executable)

        # A link can precede its target. Always copy from a regular archive member.
        for path in links:
            target = _link_source(path, links)
            if target not in self.files:
                raise ValueError(f"Missing SDK link target: {target}")
            self._copy(path, target)

        if not has_license:
            raise ValueError("Missing SDK license")
        commands = {}
        for cmd, exe in executables.items():
            file = self.files.get(f"bin/{exe}")
            if file is None or not file.executable:
                raise ValueError(f"Missing executable SDK command: {cmd}")
            commands[cmd] = file.sha256
        # Include links copied without reading extra bytes during measurement.
        self._report_progress()
        return commands
