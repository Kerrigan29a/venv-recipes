"""Download, stage and check one SDK. Only the manager selects versions."""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import tempfile
import unicodedata
from contextlib import closing, contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from typing import IO, Generator
from urllib.parse import urlsplit

from ._binary import selected_entries
from ._parallel import ordered_map, worker_count
from ._progress import CHECK_FILES, CHECK_HASH, Progress, byte_counter
from ._sdk_policy import Target
from ._sdk_tree import (
    MAX_ENTRIES,
    MAX_SDK,
    MAX_TREE,
    MIB,
    FileRecord,
    Inventory,
    archive_entries,
    bounded,
    copy_hash,
    fingerprint,
)
from ._storage import private, redirected
from ._transfer import Redirects, download
from .archives import tar_reader

RECEIPT = ".venv-recipes.json"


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


def inventory_receipt(
    target: Target,
    archive: IO[bytes],
    folder: Path | None = None,
    progress: Progress | None = None,
) -> bytes:
    """Apply identical member, license and executable checks with or without a disk tree."""
    inventory = Inventory(
        folder, windows=target.tag.startswith("win"), progress=progress
    )
    with closing(archive_entries(target.url, archive)) as entries:
        payload = selected_entries(target.layout, entries) if target.layout else entries
        commands = inventory.write_tree(payload, target.root, target.executables)
    doc = {
        "archive": target.sha256,
        "commands": commands,
        "files": len(inventory.files),
        "tree": fingerprint(inventory.files, windows=inventory.windows),
    }
    return (json.dumps(doc, sort_keys=True, indent=2) + "\n").encode()


def check_receipt(raw: bytes, target: Target) -> None:
    if hashlib.sha256(raw).hexdigest() != target.receipt_sha256:
        raise ValueError("SDK receipt differs from the pinned installation")


@dataclass(frozen=True)
class _Receipt:
    commands: dict[str, str]
    files: int
    tree: str


def _read_receipt(directory: Path, target: Target) -> _Receipt:
    with private(directory / RECEIPT).open("rb") as stream:
        raw = bounded(stream, MIB)
    check_receipt(raw, target)
    info = json.loads(raw)
    if not isinstance(info, dict) or info.get("archive") != target.sha256:
        raise ValueError("Invalid SDK receipt")
    commands = info.get("commands")
    if (
        not isinstance(commands, dict)
        or set(commands) != set(target.executables)
        or not all(isinstance(value, str) for value in commands.values())
    ):
        raise ValueError("Invalid SDK command inventory")
    files, tree = info.get("files"), info.get("tree")
    if (
        type(files) is not int
        or not 1 <= files <= MAX_ENTRIES
        or not isinstance(tree, str)
    ):
        raise ValueError("Invalid SDK receipt")
    return _Receipt(commands, files, tree)


@contextmanager
def _partial_file(path: Path) -> Generator[tuple[IO[bytes], int], None, None]:
    """Keep the original file open through decoding. Preserve nonempty data on failure."""
    flags = os.O_RDWR | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    if path.exists():
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("Expected a private partial download")
    else:
        flags |= os.O_CREAT | os.O_EXCL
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
            yield partial, handle.st_size
            extracted = True
    finally:
        # Windows requires the handle to be closed before unlinking.
        if opened is not None and path.exists():
            saved = path.lstat()
            if os.path.samestat(opened, saved) and (extracted or not saved.st_size):
                path.unlink()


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
    with _partial_file(path) as (partial, size):
        # Even a complete cache hit must be authenticated before offline reuse.
        complete = False
        if size:
            report = byte_counter(progress, "Read cache", size)
            sha, _ = copy_hash(partial, None, MAX_SDK, report)
            partial.seek(0)
            complete = sha.hex() == target.sha256
        if not complete:
            receive(target, hosts, None, partial, progress)
        yield partial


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


def _executable(directory: Path, target: Target, name: str) -> Path:
    if name not in target.executables:
        raise ValueError(f"Unknown SDK command: {name}")
    path = private(directory / "bin" / target.executables[name])
    if not path.is_file() or not os.access(path, os.X_OK):
        raise ValueError(f"Missing SDK command: {name}")
    return path


def check_executable(
    directory: Path, target: Target, command: str, progress: Progress | None = None
) -> None:
    """Check only the requested command on a normal launch."""
    if progress is not None:
        progress.version = target.version
    receipt = _read_receipt(directory, target)
    path = _executable(directory, target, command)
    with path.open("rb") as stream:
        report = byte_counter(
            progress, "Check executable", os.fstat(stream.fileno()).st_size, defer=True
        )
        sha, _ = copy_hash(stream, None, MAX_TREE, report)
    if sha.hex() != receipt.commands[command]:
        raise ValueError(f"SDK command changed: {command}")


def check_installation(
    directory: Path,
    target: Target,
    *,
    progress: Progress | None = None,
    workers: int | None = None,
) -> None:
    """Verify all commands and the entire SDK tree in a single hashing pass."""
    if progress is not None:
        progress.version = target.version
        progress.update(CHECK_FILES)
    receipt = _read_receipt(directory, target)
    for name in target.executables:
        _executable(directory, target, name)
    files: dict[str, FileRecord] = {}
    jobs = worker_count(workers)
    checked_bytes = 0
    if progress is not None:
        progress.update(CHECK_FILES, 0, receipt.files, "files")
    for path, record in ordered_map(
        _hash_file, installed_paths(private(directory)), jobs
    ):
        relative = unicodedata.normalize("NFC", path.relative_to(directory).as_posix())
        if relative in files:
            raise ValueError("Duplicate SDK file")
        files[relative] = record
        if progress is not None:
            checked_bytes += record.size
            progress.update(
                CHECK_FILES,
                len(files),
                receipt.files,
                "files",
                file_bytes=checked_bytes,
            )
    # Reuse the fresh command hashes from this scan, never a previous check.
    for name, executable in target.executables.items():
        command = files.get(f"bin/{executable}")
        if command is None or command.sha256 != receipt.commands[name]:
            raise ValueError(f"SDK command changed: {name}")
    if (
        len(files) != receipt.files
        or fingerprint(files, windows=target.tag.startswith("win")) != receipt.tree
    ):
        raise ValueError("SDK files differ from the pinned installation")


def _hash_file(item: tuple[Path, int, int]) -> tuple[Path, FileRecord]:
    path, mode, size = item
    with path.open("rb") as stream:
        sha, count = copy_hash(stream, None, size)
    if count != size:
        raise ValueError("SDK file changed during verification")
    return path, FileRecord(sha.hex(), count, bool(mode & stat.S_IXUSR))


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
                if redirected(info):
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
