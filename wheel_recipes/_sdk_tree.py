"""Streaming, validated SDK members shared by bundled wheels and downloaders."""

from __future__ import annotations

import hashlib
import posixpath
import re
import stat
import tarfile
import unicodedata
import zipfile
from collections.abc import Callable, Generator, Iterator
from dataclasses import dataclass
from typing import IO, Protocol

from .archives import tar_reader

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


class TreeWriter(Protocol):
    def add(self, path: str, source: Reader | bytes, executable: bool) -> str: ...

    def copy(self, path: str, target: str, executable: bool) -> None: ...


def write_tree(
    writer: TreeWriter,
    entries: Iterator[Entry],
    root: str,
    executables: dict[str, str],
    windows: bool,
    prefix: str = "",
) -> tuple[dict[str, bytes], dict[str, str], int, int]:
    seen = set()
    directories: set[str] = set()
    leaves: set[str] = set()
    links = {}
    files = {}
    licenses = {}
    for entry in entries:
        path = relative_path(root, entry.name)
        if windows:
            check_windows_path(path)
        key = unicodedata.normalize("NFC", path).casefold()
        if key in seen:
            raise ValueError(f"Duplicate SDK path: {path}")
        seen.add(key)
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
        if entry.link is not None:
            links[path] = relative_path(root, entry.link)
            continue
        assert entry.stream is not None
        executable = entry.executable or (windows and path.lower().endswith(".exe"))
        if path in ("LICENSE", "LICENSES", "PATENTS"):
            licenses[path] = bounded(entry.stream, MIB)
            sha = writer.add(prefix + path, licenses[path], executable)
        else:
            sha = writer.add(prefix + path, entry.stream, executable)
        files[path] = (executable, sha)

    # Wheel installers have no portable symlink support. Only copy files from
    # inside this verified archive, and reject cycles, directories and escapes.
    for path, target in links.items():
        chain = {path}
        while target in links:
            if target in chain or len(chain) > 40:
                raise ValueError("Invalid SDK link chain")
            chain.add(target)
            target = links[target]
        if target not in files:
            raise ValueError(f"Missing SDK link target: {target}")
        executable, sha = files[target]
        writer.copy(prefix + path, prefix + target, executable)
        files[path] = (executable, sha)

    if not licenses.get("LICENSE"):
        raise ValueError("Missing SDK license")
    commands = {}
    for cmd, exe in executables.items():
        path = f"bin/{exe}"
        if path not in files or not files[path][0]:
            raise ValueError(f"Missing executable SDK command: {cmd}")
        commands[cmd] = files[path][1]
    return licenses, commands, len(files), len(links)
