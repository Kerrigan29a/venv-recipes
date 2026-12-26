"""Protect private storage and report disk usage without following links."""

from __future__ import annotations

import hashlib
import json
import os
import stat
import subprocess
import sys
import tempfile
from collections.abc import Generator, Iterable
from contextlib import contextmanager
from dataclasses import dataclass
from importlib import import_module
from pathlib import Path

from ._progress import size


def state_path(prefix: Path, name: str) -> Path:
    if not (prefix / "pyvenv.cfg").is_file():
        raise SystemExit(
            "Local state requires an installation in a virtual environment"
        )
    root = prefix / "var" / "venv-recipes" / name
    if root.resolve() != root:
        raise SystemExit("Refusing a redirected state directory")
    return root


def private(path: Path) -> Path:
    if path.resolve() != path or path.is_symlink():
        raise ValueError(f"Refusing a redirected SDK path: {path}")
    return path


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


def display(path: Path) -> str:
    """Keep control characters in a filename from changing the report."""
    name = str(path)
    return name if name.isprintable() else repr(name)


def redirected(info: os.stat_result) -> bool:
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


@dataclass
class Usage:
    total: int = 0
    incomplete: bool = False

    def add(self, other: Usage) -> None:
        self.total += other.total
        self.incomplete |= other.incomplete

    def __str__(self) -> str:
        text = size(self.total)
        if self.total >= 1024:
            text += f" ({self.total:,} bytes)"
        if self.incomplete:
            return f"at least {text} (incomplete)" if self.total else "size unknown"
        return text


def measure(path: Path, device: int) -> Usage:
    """Count logical bytes once per regular path. Skip links, including junctions."""
    result = Usage()
    pending = [path]
    while pending:
        current = pending.pop()
        try:
            info = current.lstat()
            if redirected(info):
                continue
            if info.st_dev != device:
                result.incomplete = True
            elif stat.S_ISREG(info.st_mode):
                result.total += info.st_size
            elif stat.S_ISDIR(info.st_mode):
                with os.scandir(current) as children:
                    for child in children:
                        meta = child.stat(follow_symlinks=False)
                        if redirected(meta):
                            continue
                        if stat.S_ISDIR(meta.st_mode):
                            pending.append(Path(child.path))
                        elif stat.S_ISREG(meta.st_mode):
                            result.total += meta.st_size
        except OSError:
            result.incomplete = True
    return result


@dataclass(frozen=True)
class CleanupPlan:
    """Incomplete scans block removal only for paths selected by this command."""

    targets: tuple[Path, ...]
    incomplete: bool


def preview_private_cleanup(root: Path, *, everything: bool) -> CleanupPlan:
    """Report usage and return the selected roots, including any scan uncertainty."""
    selected = Usage()
    kept = Usage()
    files = Usage()
    targets = []
    print(f"Private state  {display(root)}")
    if root.exists():
        device = root.parent.stat().st_dev
        if root.lstat().st_dev != device or not root.is_dir():
            raise ValueError("Refusing an unexpected state directory")
        for path in sorted(root.iterdir()):
            info = path.lstat()
            remove = everything or path.name in ("cache", "tmp")
            if remove and not everything:
                if redirected(info) or not stat.S_ISDIR(info.st_mode):
                    raise ValueError("Refusing a redirected cleanup path")
                targets.append(path)
            usage = measure(path, device)
            (selected if remove else kept).add(usage)
            if not stat.S_ISDIR(info.st_mode):
                files.add(usage)
            elif usage.total or usage.incomplete or (remove and not everything):
                action = "Remove" if remove else "Keep"
                print(f"  {action:<6}  {display(Path(path.name))}/  {usage}")
        if files.total or files.incomplete:
            action = "Remove" if everything else "Keep"
            print(f"  {action:<6}  Top-level files  {files}")
        if everything:
            targets.append(root)
    print(f"Logical size  {selected} selected, {kept} kept")
    return CleanupPlan(tuple(targets), selected.incomplete)


def make_writable(root: Path) -> None:
    """Prepare a private cache for removal without changing redirected paths."""
    for parent, directories, files in os.walk(root, followlinks=False):
        directory = Path(parent)
        # Older Windows interpreters can walk through a directory junction.
        if directory.resolve() != directory:
            directories.clear()
            continue
        directory.chmod(0o700)
        if os.name == "nt":
            # Windows also requires clearing the read-only flag on files.
            for name in files:
                path = directory / name
                info = path.lstat()
                if (
                    stat.S_ISREG(info.st_mode)
                    and not info.st_mode & stat.S_IWRITE
                    and info.st_nlink == 1
                    and path.resolve() == path
                ):
                    path.chmod(stat.S_IREAD | stat.S_IWRITE)


def _record(root: Path, path: Path) -> Path:
    key = hashlib.sha256(os.fsencode(path)).hexdigest()
    return root / f"observed-{key}.json"


def _local_info(path: Path) -> os.stat_result:
    """Only stat local paths. Never open the observed file."""
    if not path.is_absolute() or ".." in path.parts or path.drive.startswith("\\"):
        raise ValueError("Expected a local absolute path")
    for parent in reversed(path.parents):
        if redirected(parent.lstat()):
            raise ValueError("Redirected directory")
    info = path.lstat()
    if redirected(info):
        raise ValueError("Redirected path")
    return info


def _stamp(path: Path) -> tuple[int, ...] | None:
    try:
        info = _local_info(path)
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("Expected a regular file")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def observe_files(
    root: Path, candidates: Iterable[Path], args: list[str], env: dict[str, str]
) -> int | None:
    """Supervise only commands with known external file outputs."""
    before: dict[Path, tuple[int, ...] | None] = {}
    prefix = Path(sys.prefix).resolve()
    for candidate in candidates:
        path = Path(os.path.abspath(candidate))
        if path.is_relative_to(prefix):
            continue
        try:
            before[path] = _stamp(path)
        except (OSError, ValueError):
            print(f"Cannot observe  {display(path)}", file=sys.stderr)
    if not before:
        return None
    try:
        return subprocess.call(args, env=env)
    finally:
        for path, previous in before.items():
            try:
                stamp = _stamp(path)
                if stamp is None or stamp == previous:
                    continue
                with tempfile.NamedTemporaryFile(
                    dir=root, mode="w", delete=False
                ) as out:
                    json.dump(str(path), out)
                os.replace(out.name, _record(root, path))
            except (OSError, ValueError):
                print(f"Cannot record  {display(path)}", file=sys.stderr)


def report_files(root: Path) -> None:
    """Records are hints for manual review. They never authorize a deletion."""
    for record in sorted(root.glob("observed-*.json")):
        try:
            info = record.lstat()
            if (
                redirected(info)
                or not stat.S_ISREG(info.st_mode)
                or info.st_size > 65536
            ):
                raise ValueError("Invalid record")
            value = json.loads(record.read_text(encoding="utf-8"))
            if not isinstance(value, str) or _record(root, Path(value)) != record:
                raise ValueError("Invalid path")
        except (OSError, ValueError, RecursionError):
            print(f"Manual review  size unknown  Invalid record {display(record)}")
            continue
        report_path(Path(value))


def report_path(path: Path, *, project: bool = False) -> None:
    """Only a reviewed recipe can request a directory scan."""
    try:
        info = _local_info(path)
        if stat.S_ISREG(info.st_mode):
            usage = Usage(info.st_size)
        elif project and stat.S_ISDIR(info.st_mode):
            usage = measure(path, path.parent.stat().st_dev)
        else:
            usage = Usage(incomplete=True)
    except FileNotFoundError:
        return
    except (OSError, ValueError):
        usage = Usage(incomplete=True)
    label = "Project (may include shared files)" if project else "Manual review"
    print(f"{label}  {usage}  {display(path)}")
