"""Download, stage and check one SDK. Only the manager selects versions."""

from __future__ import annotations

import hashlib
import io
import json
import os
import platform
import re
import stat
import sys
import tempfile
import unicodedata
from contextlib import closing, contextmanager
from dataclasses import dataclass, replace
from importlib import import_module
from pathlib import Path
from typing import IO, Generator
from urllib.parse import urlsplit

from ._binary import BinaryLayout, selected_entries
from ._parallel import ordered_map, worker_count
from ._progress import CHECK_FILES, CHECK_HASH, Progress, byte_counter
from ._sdk_tree import (
    MAX_ENTRIES,
    MAX_SDK,
    MAX_TREE,
    MIB,
    Reader,
    archive_entries,
    bounded,
    copy_hash,
    write_tree,
)
from ._transfer import Redirects, download
from .archives import tar_reader

RECEIPT = ".venv-recipes.json"


@dataclass(frozen=True)
class Target:
    tag: str
    url: str
    sha256: str
    root: str
    executables: dict[str, str]
    version: str
    receipt_sha256: str | None = None
    layout: BinaryLayout | None = None

    def lock(self) -> dict[str, str]:
        """Only fully measured installations can be exported or reused."""
        if self.receipt_sha256 is None:
            raise ValueError("Missing SDK receipt digest")
        return {
            "format": "venv-recipes-sdk-1",
            "version": self.version,
            "platform": self.tag,
            "url": self.url,
            "sha256": self.sha256,
            "receipt_sha256": self.receipt_sha256,
        }


def host_key(tag: str) -> str:
    """Map persistent platform identifiers in SDK locks to native host keys."""
    if re.fullmatch(r"macosx_[0-9]+_[0-9]+_(?:arm64|x86_64)", tag):
        cpu = tag.split("_", 3)[3]
        return "darwin-" + ("aarch64" if cpu == "arm64" else cpu)
    if re.fullmatch(r"linux_[a-z0-9]+(?:_[a-z0-9]+)*", tag):
        return "linux-" + tag.removeprefix("linux_")
    if match := re.fullmatch(
        r"manylinux_[0-9]+_[0-9]+_([a-z0-9]+(?:_[a-z0-9]+)*)", tag
    ):
        return "linux-" + match[1]
    if tag in ("win_amd64", "win_arm64", "win32"):
        return {
            "win_amd64": "windows-x86_64",
            "win_arm64": "windows-aarch64",
            "win32": "windows-i686",
        }[tag]
    raise ValueError(f"Unsupported manager platform tag: {tag}")


def select_host(hosts: dict[str, str]) -> str:
    machine = platform.machine().lower()
    cpu = {
        "amd64": "x86_64",
        "x86": "i686",
        "arm64": "aarch64",
        "i386": "i686",
        "i486": "i686",
        "i586": "i686",
        "armv8l": "armv7l",
    }.get(machine, machine)
    if sys.maxsize <= 2**32 and cpu == "x86_64":
        cpu = "i686"
    host = platform.system().lower() + "-" + cpu
    tag = hosts.get(host)
    if tag is None and host == "linux-armv7l":
        tag = hosts.get("linux-armv6l")
    if tag is None:
        raise ValueError(
            f"Unsupported host {host}. Supported hosts: {', '.join(sorted(hosts))}"
        )
    if tag.startswith("macosx_"):
        minimum = tuple(map(int, tag.split("_")[1:3]))
        current = tuple(map(int, platform.mac_ver()[0].split(".")[:2]))
        if current < minimum:
            raise ValueError(f"Requires macOS {minimum[0]}.{minimum[1]} or newer")
    return tag


def receive(
    target: Target,
    hosts: tuple[str, ...],
    source: Path | None,
    dest: IO[bytes],
    progress: Progress | None = None,
) -> None:
    """Authenticate a private snapshot before passing any bytes to a decoder."""
    if source is None:
        if os.environ.get("VENV_RECIPES_OFFLINE") == "1":
            raise ValueError(
                "SDK missing in offline mode. Supply an archive with --archive."
            )
        guard = Redirects({urlsplit(target.url).netloc.lower(), *hosts})
        if progress is not None:
            progress.update("Connecting")
        download(target.url, target.sha256, dest, MAX_SDK, guard, 120, progress)
        return
    if not source.is_file():
        raise ValueError("Expected a regular SDK archive")
    with source.open("rb") as stream:
        length = os.fstat(stream.fileno()).st_size
        report = byte_counter(progress, "Read archive", length)
        sha, count = copy_hash(stream, dest, MAX_SDK, report)
    if progress is not None:
        progress.received(count, local=True)
        progress.update(CHECK_HASH)
    if sha.hex() != target.sha256:
        raise ValueError("SDK archive SHA-256 mismatch")
    dest.seek(0)


def private(path: Path) -> Path:
    if path.resolve() != path or path.is_symlink():
        raise ValueError(f"Refusing a redirected SDK path: {path}")
    return path


def fingerprint(files: dict[str, str]) -> str:
    raw = json.dumps(files, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


class Inventory:
    """Measure a verified archive, optionally materializing it in a new directory."""

    def __init__(
        self, root: Path | None, windows: bool, progress: Progress | None = None
    ) -> None:
        self.root = root
        self.windows = windows
        self.progress = progress
        self.total = 0
        self.hashes: dict[str, str] = {}
        self.sizes: dict[str, int] = {}
        self.phase = "Extract" if root else "Measure"
        if progress is not None:
            progress.update(self.phase, unit="files")

    def add(self, path: str, source: Reader | bytes, executable: bool) -> str:
        if isinstance(source, bytes):
            source = io.BytesIO(source)
        if self.root is None:
            sha, size = copy_hash(source, None, MAX_TREE - self.total)
        else:
            dest = self.root / path
            dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with dest.open("xb") as file:
                sha, size = copy_hash(source, file, MAX_TREE - self.total)
            dest.chmod(0o700 if executable else 0o600)
        if executable and not size:
            raise ValueError("Empty SDK executable")
        self.total += size
        self.sizes[path] = size
        mode = "x" if executable and not self.windows else "-"
        self.hashes[unicodedata.normalize("NFC", path)] = mode + sha.hex()
        if self.progress is not None:
            self.progress.update(
                self.phase, len(self.hashes), unit="files", file_bytes=self.total
            )
        return sha.hex()

    def copy(self, path: str, target: str, executable: bool) -> None:
        if self.root is None:
            self.total += self.sizes[target]
            if self.total > MAX_TREE:
                raise ValueError("File size limit exceeded")
            self.hashes[unicodedata.normalize("NFC", path)] = self.hashes[
                unicodedata.normalize("NFC", target)
            ]
            return
        with (self.root / target).open("rb") as source:
            self.add(path, source, executable)

    def receipt(self, archive: str, commands: dict[str, str]) -> bytes:
        doc = {
            "archive": archive,
            "commands": commands,
            "files": len(self.hashes),
            "tree": fingerprint(self.hashes),
        }
        return (json.dumps(doc, sort_keys=True, indent=2) + "\n").encode()


def inventory_receipt(
    target: Target,
    archive: IO[bytes],
    folder: Path | None = None,
    progress: Progress | None = None,
) -> bytes:
    """Apply identical member, license and executable checks with or without a disk tree."""
    files = Inventory(folder, target.tag.startswith("win"), progress)
    with closing(archive_entries(target.url, archive)) as entries:
        payload = selected_entries(target.layout, entries) if target.layout else entries
        commands = write_tree(
            files, payload, target.root, target.executables, files.windows
        )
    if progress is not None:
        progress.update(
            files.phase, len(files.hashes), unit="files", file_bytes=files.total
        )
    return files.receipt(target.sha256, commands)


def check_receipt(raw: bytes, target: Target) -> None:
    if hashlib.sha256(raw).hexdigest() != target.receipt_sha256:
        raise ValueError("SDK receipt differs from the pinned installation")


@contextmanager
def install_lock(root: Path) -> Generator[None, None, None]:
    """Keep the per-manager lock outside the tree that clean can remove on Windows."""
    path = private(root.with_name(f".{root.name}.lock"))
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with path.open("a+b") as lock:
        try:
            if os.name == "nt":
                api = import_module("msvcrt")
                lock.seek(0)
                api.locking(lock.fileno(), api.LK_NBLCK, 1)
            else:
                api = import_module("fcntl")
                api.flock(lock.fileno(), api.LOCK_EX | api.LOCK_NB)
        except OSError as exc:
            raise ValueError(
                "Cannot lock the SDK. Wait for installation or cleanup to finish."
            ) from exc
        yield


@contextmanager
def _archive(
    target: Target,
    hosts: tuple[str, ...],
    work: Path,
    source: Path | None,
    cache: Path | None,
    progress: Progress | None,
) -> Generator[IO[bytes], None, None]:
    if source is not None or cache is None:
        with tempfile.TemporaryFile(dir=work) as file:
            receive(target, hosts, source, file, progress)
            yield file
        return
    if not re.fullmatch("[0-9a-f]{64}", target.sha256):
        raise ValueError("Invalid archive SHA-256")
    path = private(cache / (target.sha256 + ".part"))
    flags = os.O_RDWR | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    if path.exists():
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("Expected a private partial download")
    else:
        flags |= os.O_CREAT | os.O_EXCL
    # Keep one handle from validation through decoding. Never save signed URLs.
    extracted = False
    opened: os.stat_result | None = None
    try:
        with os.fdopen(os.open(path, flags, 0o600), "r+b") as partial:
            handle = os.fstat(partial.fileno())
            if not (
                stat.S_ISREG(handle.st_mode)
                and handle.st_nlink == 1
                and os.path.samestat(handle, path.lstat())
            ):
                raise ValueError("Unsafe partial download")
            opened = handle
            # A previous process may have stopped after downloading every byte.
            # Recheck the file before any offline reuse, regardless of its name.
            complete = False
            if handle.st_size:
                report = byte_counter(progress, "Read cache", handle.st_size)
                sha, _ = copy_hash(partial, None, MAX_SDK, report)
                partial.seek(0)
                complete = sha.hex() == target.sha256
            if not complete:
                receive(target, hosts, None, partial, progress)
            yield partial
            extracted = True
    finally:
        # Windows requires the handle to be closed before unlinking.
        if opened is not None and path.exists():
            saved = path.lstat()
            if os.path.samestat(opened, saved) and (extracted or not saved.st_size):
                path.unlink()


def install(
    target: Target,
    directory: Path,
    hosts: tuple[str, ...],
    source: Path | None = None,
    progress: Progress | None = None,
    *,
    cache: Path | None = None,
) -> Target:
    """Stage an SDK and its lock together. Caller holds the installation lock."""
    if private(directory).exists():
        raise ValueError("Refusing to overwrite an installed SDK")
    if not target.url.endswith(".zip"):
        tar_reader(target.url)
    # Keep abandoned extraction trees within the normal cache cleanup boundary.
    staging = directory.parent
    if cache is not None:
        staging = private(cache)
        staging.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=staging, prefix=".pending-") as work:
        pending = Path(work) / "ready"
        folder = pending / "tree"
        folder.mkdir(mode=0o700, parents=True)
        with _archive(target, hosts, Path(work), source, cache, progress) as archive:
            if progress is not None:
                progress.verified()
            raw = inventory_receipt(target, archive, folder, progress)
        if target.receipt_sha256 is not None:
            check_receipt(raw, target)
        measured = replace(target, receipt_sha256=hashlib.sha256(raw).hexdigest())
        with (folder / RECEIPT).open("xb") as receipt:
            receipt.write(raw)
        with (pending / "lock.json").open("x", encoding="utf-8") as lock:
            json.dump(measured.lock(), lock, sort_keys=True, indent=2)
            lock.write("\n")
        pending.rename(directory)
    return measured


def check_installation(
    directory: Path,
    target: Target,
    command: str | None,
    progress: Progress | None = None,
    workers: int | None = None,
) -> None:
    """Check the selected executable on launch, or the complete tree on request."""
    if progress is not None:
        progress.version = target.version
        if command is None:
            progress.update(CHECK_FILES)
    with private(directory / RECEIPT).open("rb") as stream:
        raw = bounded(stream, MIB)
    check_receipt(raw, target)
    info = json.loads(raw)
    if not isinstance(info, dict) or info.get("archive") != target.sha256:
        raise ValueError("Invalid SDK receipt")
    commands = info.get("commands")
    if not isinstance(commands, dict) or set(commands) != set(target.executables):
        raise ValueError("Invalid SDK command inventory")
    if command is not None and command not in target.executables:
        raise ValueError(f"Unknown SDK command: {command}")
    for name, executable in target.executables.items():
        if command is not None and name != command:
            continue
        path = private(directory / "bin" / executable)
        if not path.is_file() or not os.access(path, os.X_OK):
            raise ValueError(f"Missing SDK command: {name}")
        if command is not None:
            with path.open("rb") as stream:
                report = byte_counter(
                    progress,
                    "Check executable",
                    os.fstat(stream.fileno()).st_size,
                    defer=True,
                )
                sha, _ = copy_hash(stream, None, MAX_TREE, report)
            if sha.hex() != commands[name]:
                raise ValueError(f"SDK command changed: {name}")
            return
    hashes: dict[str, str] = {}
    jobs = worker_count(workers)
    checked_bytes = 0
    if progress is not None:
        progress.update(CHECK_FILES, 0, info["files"], "files")
    for path, mode, sha_hex, size in ordered_map(
        _hash_file, installed_paths(private(directory)), jobs
    ):
        relative = unicodedata.normalize("NFC", path.relative_to(directory).as_posix())
        if relative in hashes:
            raise ValueError("Duplicate SDK file")
        can_run = bool(mode & stat.S_IXUSR) and not target.tag.startswith("win")
        hashes[relative] = ("x" if can_run else "-") + sha_hex
        if progress is not None:
            checked_bytes += size
            progress.update(
                CHECK_FILES,
                len(hashes),
                info["files"],
                "files",
                file_bytes=checked_bytes,
            )
    # The full scan already read the commands. Strip the mode marker to
    # compare their fresh digests with the independent command inventory.
    for name, executable in target.executables.items():
        if hashes.get(f"bin/{executable}", "")[1:] != commands[name]:
            raise ValueError(f"SDK command changed: {name}")
    if len(hashes) != info.get("files") or fingerprint(hashes) != info.get("tree"):
        raise ValueError("SDK files differ from the pinned installation")


def _hash_file(item: tuple[Path, int, int]) -> tuple[Path, int, str, int]:
    path, mode, size = item
    with path.open("rb") as stream:
        sha, count = copy_hash(stream, None, size)
    if count != size:
        raise ValueError("SDK file changed during verification")
    return path, mode, sha.hex(), count


def installed_paths(directory: Path) -> Generator[tuple[Path, int, int], None, None]:
    # Apply the total size limit before scheduling any file for hashing.
    total = 0
    count = 0
    # Check every path component once. Propagate unreadable directories and
    # reject Windows junctions as well as symlinks before descending.
    remaining = [directory]
    while remaining:
        with os.scandir(remaining.pop()) as children:
            for entry in children:
                info = entry.stat(follow_symlinks=False)
                if stat.S_ISLNK(info.st_mode) or (
                    getattr(info, "st_file_attributes", 0)
                    & stat.FILE_ATTRIBUTE_REPARSE_POINT
                ):
                    raise ValueError(f"Refusing a redirected SDK path: {entry.path}")
                if stat.S_ISDIR(info.st_mode):
                    remaining.append(Path(entry.path))
                else:
                    path = Path(entry.path)
                    if path == directory / RECEIPT:
                        continue
                    count += 1
                    total += info.st_size
                    if (
                        not stat.S_ISREG(info.st_mode)
                        or count > MAX_ENTRIES
                        or total > MAX_TREE
                    ):
                        raise ValueError("Unexpected SDK file or size limit exceeded")
                    yield path, info.st_mode, info.st_size
