"""Offline file integrity checks from an independent Python environment."""

import hashlib
import json
import os
import stat
import sys
from collections.abc import Iterator
from pathlib import Path

from ._parallel import ordered_map
from .sources import MIB, check, digest, local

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
    """Record link text without opening its target. Never import from the venv."""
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
        elif getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError(f"Unsupported reparse point at {str(path)!r}")
        elif stat.S_ISDIR(mode):
            with os.scandir(path) as entries:
                for entry in entries:
                    if len(pending) + visited >= MAX_PATHS:
                        raise ValueError("Environment exceeds the inventory limit")
                    pending.append(Path(entry.path))
        elif not stat.S_ISREG(mode):
            raise ValueError(f"Unsupported file type at {str(path)!r}")
        yield path, info


def _entry(item: tuple[Path, os.stat_result]) -> tuple[Path, str]:
    path, info = item
    mode = info.st_mode
    if stat.S_ISLNK(mode):
        value = "link " + digest(os.fsencode(os.readlink(path)))
    elif stat.S_ISREG(mode):
        value = "file " + _hash(path, info)
    else:
        value = "directory"
    return path, f"{stat.S_IMODE(mode):04o} {info.st_uid} {info.st_gid} {value}"


def _inventory(root: Path, workers: int) -> dict[str, str]:
    return {
        path.relative_to(root).as_posix(): value
        for path, value in ordered_map(_entry, _paths(root), workers)
    }


def snapshot(venv: Path, output: Path, workers: int = 1) -> str:
    """Create a new baseline. Never overwrite an earlier observation."""
    root = _locations(venv, output)
    if output.exists():
        raise FileExistsError("Choose a new filename for each approved baseline")
    if not stat.S_ISREG((root / "pyvenv.cfg").lstat().st_mode):
        raise ValueError("Expected a regular pyvenv.cfg")
    inventory = _inventory(root, workers)
    raw = (
        json.dumps({"schema": 1, "paths": inventory}, sort_keys=True, indent=2) + "\n"
    ).encode()
    if len(raw) > MAX_BASELINE:
        raise ValueError("Inventory exceeds the baseline size limit")
    with os.fdopen(
        os.open(
            output,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0),
            0o600,
        ),
        "wb",
    ) as stream:
        stream.write(raw)
    return digest(raw)


def audit(venv: Path, baseline: Path, sha256: str, workers: int = 1) -> int:
    """Authenticate the reference before comparing any paths. Return the path count."""
    root = _locations(venv, baseline)
    if not baseline.is_file():
        raise ValueError("Expected a regular baseline file")
    raw = local(baseline, MAX_BASELINE)
    check(raw, sha256, "environment baseline")
    reference = json.loads(raw)
    if (
        not isinstance(reference, dict)
        or reference.get("schema") != 1
        or not isinstance(reference.get("paths"), dict)
    ):
        raise ValueError("Invalid environment baseline")
    expected = reference["paths"]
    found = _inventory(root, workers)
    if found != expected:
        differences = []
        for key in sorted(found.keys() | expected.keys()):
            if key not in found:
                kind = "removed"
            elif key not in expected:
                kind = "added"
            elif found[key] != expected[key]:
                kind = "changed"
            else:
                continue
            differences.append(f"{kind} {ascii(key)}")
        sample = "\n".join(differences[:30])
        more = (
            "\nOnly the first 30 differences are shown."
            if len(differences) > 30
            else ""
        )
        raise ValueError(
            f"Environment differs at {len(differences)} paths\n{sample}{more}"
        )
    return len(found)
