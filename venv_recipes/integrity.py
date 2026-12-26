"""Offline file integrity checks from an independent Python environment."""

import hashlib
import json
import os
import stat
import sys
import tempfile
import time
from collections.abc import Iterator
from itertools import chain
from pathlib import Path
from typing import IO

from ._parallel import ordered_map, worker_count
from ._progress import Progress, byte_counter
from ._sdk_tree import MIB, copy_hash

MAX_LINE = 256 * 1024
MAX_BASELINE = 128 * MIB
MAX_PATHS = 500_000


def _locations(venv: Path, baseline: Path) -> Path:
    if venv.is_symlink() or not venv.is_dir():
        raise ValueError("Expected a virtual environment directory")
    root = venv.resolve(strict=True)
    if Path(sys.prefix).resolve().is_relative_to(root):
        raise ValueError("Run the verifier from a separate trusted environment")
    if baseline.is_symlink() or baseline.resolve().is_relative_to(root):
        raise ValueError("Keep the baseline outside the virtual environment")
    return root


def _identity(info: os.stat_result) -> tuple[int, ...]:
    return (
        info.st_dev,
        info.st_ino,
        info.st_mode,
        info.st_size,
        info.st_mtime_ns,
        info.st_ctime_ns,
    )


def _hash(path: Path, info: os.stat_result) -> str:
    flags = (
        os.O_RDONLY
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_NONBLOCK", 0)
        | getattr(os, "O_BINARY", 0)
    )
    with os.fdopen(os.open(path, flags), "rb") as stream:
        # On Windows a pathname and an open handle can report different mode
        # and timestamp fields. Compare identity across sources, metadata within each.
        opened = os.fstat(stream.fileno())
        if not (
            os.path.samestat(info, opened)
            and stat.S_ISREG(opened.st_mode)
            and info.st_size == opened.st_size
        ):
            raise ValueError(f"File changed before reading {str(path)!r}")
        result = hashlib.file_digest(stream, "sha256").hexdigest()
        if _identity(os.fstat(stream.fileno())) != _identity(opened) or _identity(
            path.lstat()
        ) != _identity(info):
            raise ValueError(f"File changed while reading {str(path)!r}")
    return result


def _paths(root: Path) -> Iterator[tuple[Path, os.stat_result]]:
    """Depth first in exact component order. Never follow links into other trees."""
    visited = 0
    pending = [root]
    while pending:
        path = pending.pop()
        info = path.lstat()
        mode = info.st_mode
        visited += 1
        if stat.S_ISLNK(mode):
            yield path, info
            continue
        if getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError(f"Unsupported reparse point at {str(path)!r}")
        if stat.S_ISDIR(mode):
            children: list[str] = []
            with os.scandir(path) as entries:
                for entry in entries:
                    if len(pending) + len(children) + visited >= MAX_PATHS:
                        raise ValueError("Environment exceeds the inventory limit")
                    children.append(entry.name)
            pending.extend(path / name for name in sorted(children, reverse=True))
        elif not stat.S_ISREG(mode):
            raise ValueError(f"Unsupported file type at {str(path)!r}")
        yield path, info


def _entry(item: tuple[Path, os.stat_result]) -> tuple[Path, os.stat_result, str]:
    path, info = item
    mode = info.st_mode
    if stat.S_ISLNK(mode):
        value = "link " + hashlib.sha256(os.fsencode(os.readlink(path))).hexdigest()
    elif stat.S_ISREG(mode):
        value = "file " + _hash(path, info)
    else:
        value = "directory"
    return path, info, f"{stat.S_IMODE(mode):04o} {info.st_uid} {info.st_gid} {value}"


def _line(data: object) -> bytes:
    raw = (json.dumps(data, sort_keys=True, separators=(",", ":")) + "\n").encode(
        "ascii"
    )
    if len(raw) > MAX_LINE:
        raise ValueError("Inventory record exceeds the line limit")
    return raw


def _stamp(info: os.stat_result) -> list[int]:
    return [*_identity(info), info.st_uid, info.st_gid]


def _checkpoint(path: Path, resume: bool) -> IO[bytes]:
    flags = os.O_RDWR | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    if resume:
        info = path.lstat()
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_nlink != 1
            or path.resolve() != path
        ):
            raise ValueError("Expected a private checkpoint file")
    else:
        flags |= os.O_CREAT | os.O_EXCL
    return os.fdopen(os.open(path, flags, 0o600), "r+b")


def _records(
    root: Path, work: IO[bytes], workers: int, resume: bool
) -> Iterator[tuple[str, str]]:
    """Reuse only an unchanged prefix of an explicitly trusted checkpoint."""
    header = _line(
        {"checkpoint": 1, "root": hashlib.sha256(os.fsencode(root)).hexdigest()}
    )
    remaining = _paths(root)
    if resume:
        if work.readline(MAX_LINE + 1) != header:
            raise ValueError("Checkpoint belongs to another environment or format")
        for path, info in remaining:
            offset = work.tell()
            line = work.readline(MAX_LINE + 1)
            key = path.relative_to(root).as_posix()
            if line.endswith(b"\n"):
                row = json.loads(line)
                if (
                    isinstance(row, list)
                    and len(row) == 3
                    and row[0] == key
                    and row[1] == _stamp(info)
                    and isinstance(row[2], str)
                ):
                    yield key, row[2]
                    continue
            work.seek(offset)
            work.truncate()
            remaining = chain([(path, info)], remaining)
            break
        else:
            return
    else:
        work.write(header)
        work.flush()
        os.fsync(work.fileno())
    last = time.monotonic()
    for path, info, value in ordered_map(_entry, remaining, workers):
        key = path.relative_to(root).as_posix()
        work.write(_line([key, _stamp(info), value]))
        if time.monotonic() - last >= 1:
            work.flush()
            os.fsync(work.fileno())
            last = time.monotonic()
        yield key, value


def snapshot(
    venv: Path,
    output: Path,
    workers: int | None = None,
    *,
    resume: bool = False,
    progress: Progress | None = None,
) -> str:
    """Stream a resumable inventory and expose only a completed reference."""
    jobs = worker_count(workers)
    root = _locations(venv, output)
    if output.exists():
        raise FileExistsError("Choose a new filename for each approved baseline")
    if not stat.S_ISREG((root / "pyvenv.cfg").lstat().st_mode):
        raise ValueError("Expected a regular pyvenv.cfg")
    output = output.resolve()
    partial = output.with_name(output.name + ".partial")
    if not resume and partial.exists():
        raise FileExistsError("A checkpoint exists. Use --resume only if you trust it.")
    sha = hashlib.sha256()
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        ready = Path(temp) / "inventory"
        with _checkpoint(partial, resume) as work, ready.open("xb") as file:

            def write(data: object) -> None:
                line = _line(data)
                if file.tell() + len(line) > MAX_BASELINE:
                    raise ValueError("Inventory exceeds the baseline size limit")
                sha.update(line)
                file.write(line)

            write({"venv-recipes-inventory": 1})
            count = 0
            if progress is not None:
                progress.update("Recording inventory", unit="paths")
            for key, value in _records(root, work, jobs, resume):
                write([key, value])
                count += 1
                if progress is not None:
                    progress.update("Recording inventory", count, unit="paths")
            write({"complete": count})
            file.flush()
            os.fsync(file.fileno())
        ready.chmod(0o600)
        os.link(ready, output)
    partial.unlink()
    return sha.hexdigest()


def _reference(file: IO[bytes]) -> Iterator[tuple[str, str]]:
    if file.readline(MAX_LINE + 1) not in (
        _line({"venv-recipes-inventory": 1}),
        _line({"wheel-recipes-inventory": 1}),  # Original format before the rename.
    ):
        raise ValueError("Invalid environment baseline")
    last: tuple[str, ...] | None = None
    count = 0
    while True:
        line = file.readline(MAX_LINE + 1)
        if not line.endswith(b"\n") or len(line) > MAX_LINE:
            raise ValueError("Incomplete environment baseline")
        if count and line == _line({"complete": count}) and not file.read(1):
            return
        row = json.loads(line)
        if (
            not isinstance(row, list)
            or len(row) != 2
            or not all(isinstance(s, str) for s in row)
            or count >= MAX_PATHS
        ):
            raise ValueError("Invalid baseline record")
        key, value = row
        order = _order(key)
        if (last is None and key != ".") or (last is not None and order <= last):
            raise ValueError("Out-of-order or duplicate inventory path")
        last = order
        count += 1
        yield key, value


def _order(key: str) -> tuple[str, ...]:
    return () if key == "." else tuple(key.split("/"))


def _differences(
    expected: Iterator[tuple[str, str]], current: Iterator[tuple[str, str]]
) -> Iterator[tuple[str, str]]:
    """Merge two inventories in component order, keeping just one row from each."""
    before = next(expected, None)
    for key, value in current:
        while before is not None and _order(before[0]) < _order(key):
            yield "removed", before[0]
            before = next(expected, None)
        if before is None or before[0] != key:
            yield "added", key
            continue
        if value != before[1]:
            yield "changed", key
        before = next(expected, None)
    while before is not None:
        yield "removed", before[0]
        before = next(expected, None)


def audit(
    venv: Path,
    baseline: Path,
    sha256: str,
    workers: int | None = None,
    *,
    progress: Progress | None = None,
) -> int:
    """Check all bytes from scratch, including files seen in past inventory runs."""
    jobs = worker_count(workers)
    root = _locations(venv, baseline)
    if not baseline.is_file():
        raise ValueError("Expected a regular baseline file")
    count = 0

    def current() -> Iterator[tuple[str, str]]:
        nonlocal count
        if progress is not None:
            progress.update("Checking environment", unit="paths")
        for path, _, value in ordered_map(_entry, _paths(root), jobs):
            yield path.relative_to(root).as_posix(), value
            count += 1
            if progress is not None:
                progress.update("Checking environment", count, unit="paths")

    with tempfile.TemporaryFile() as sealed:
        with baseline.open("rb") as stream:
            report = byte_counter(
                progress, "Checking baseline SHA-256", os.fstat(stream.fileno()).st_size
            )
            sha, _ = copy_hash(stream, sealed, MAX_BASELINE, report)
        if sha.hex() != sha256:
            raise ValueError("SHA-256 mismatch for environment baseline")
        sealed.seek(0)
        changes = 0
        sample = []
        for kind, key in _differences(_reference(sealed), current()):
            changes += 1
            if changes <= 30:
                sample.append(f"{kind} {ascii(key)}")
    if changes:
        message = "\n".join(sample)
        more = "\nOnly the first 30 differences are shown." if changes > 30 else ""
        raise ValueError(f"Environment differs at {changes} paths\n{message}{more}")
    return count
