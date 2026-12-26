"""Observe Lake builds. Only an explicit project argument can authorize removal."""

from __future__ import annotations

import errno
import hashlib
import json
import os
import stat
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path

Entries = dict[str, list[int]]


def _link(info: os.stat_result) -> bool:
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def _stamp(info: os.stat_result) -> list[int]:
    """Record identity for directories. Files also carry size and timestamps."""
    stamp = [info.st_dev, info.st_ino]
    if stat.S_ISREG(info.st_mode):
        stamp.extend([info.st_size, info.st_mtime_ns, info.st_ctime_ns])
    return stamp


def _raise_walk_error(error: OSError) -> None:
    # os.walk otherwise hides inaccessible subtrees as if they were empty.
    raise error


def lake_entries(project: Path, *, before: bool = False) -> Entries:
    """Only inspect generated build and configuration trees in this project."""
    files: Entries = {}
    device = project.stat().st_dev

    def directory_info(path: Path) -> os.stat_result | None:
        try:
            info = path.lstat()
        except FileNotFoundError:
            return None
        if _link(info) or not stat.S_ISDIR(info.st_mode) or info.st_dev != device:
            if before:
                # The path could later expose a different, pre-existing tree.
                raise OSError("Unobservable Lake directory")
            return None
        return info

    lake = project / ".lake"
    info = directory_info(lake)
    if info is None:
        return files
    # Directory timestamps change with each child. Only remove empty directories
    # that still have their original identity.
    files[".lake"] = _stamp(info)
    for folder in ("build", "config"):
        base = lake / folder
        if directory_info(base) is None:
            continue
        for parent, directories, names in os.walk(
            base, followlinks=False, onerror=_raise_walk_error
        ):
            directory = Path(parent)
            info = directory_info(directory)
            if info is None:
                directories.clear()
                continue
            directories[:] = [
                name
                for name in directories
                if directory_info(directory / name) is not None
            ]
            files[str(directory.relative_to(project))] = _stamp(info)
            for name in names:
                path = directory / name
                meta = path.lstat()
                # Previously shared files must not become "new" when another
                # hard link is removed during the build.
                if before or (
                    stat.S_ISREG(meta.st_mode)
                    and not _link(meta)
                    and meta.st_nlink == 1
                ):
                    files[str(path.relative_to(project))] = _stamp(meta)
    return files


def ledger(root: Path, project: Path) -> Path:
    key = hashlib.sha256(os.fsencode(project)).hexdigest()
    return root / ("lake-" + key + ".json")


def read_ledger(path: Path) -> tuple[Path | None, Entries]:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None, {}
    if _link(info) or not stat.S_ISREG(info.st_mode) or info.st_size > 64 * 1024**2:
        raise ValueError("Invalid or redirected Lake inventory")
    doc = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(doc, dict):
        raise ValueError("Invalid Lake inventory")
    if "project" not in doc:
        # Legacy inventories contain only a mapping. The project's name was hashed.
        return None, doc
    if not isinstance(doc["project"], str) or not isinstance(doc.get("entries"), dict):
        raise ValueError("Invalid Lake inventory")
    project = Path(doc["project"])
    if not project.is_absolute() or ledger(path.parent, project) != path:
        raise ValueError("Lake inventory does not match the project")
    return project, doc["entries"]


def _save(path: Path, project: Path, entries: Entries) -> None:
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as out:
        json.dump({"project": str(project), "entries": entries}, out)
    os.replace(out.name, path)


def _recorded_projects(root: Path) -> Iterator[Path]:
    for record in sorted(root.glob("lake-*.json")):
        try:
            location, _ = read_ledger(record)
        except (OSError, ValueError, RecursionError):
            print(
                f"Manual review  size unknown  Invalid Lake inventory {str(record)!r}"
            )
            continue
        if location is None:
            print(
                "Manual review  size unknown  Older Lake inventory. "
                "Run venv-lean4 clean --project DIR in the original project."
            )
        else:
            yield location


def project_paths(root: Path, project: Path | None) -> Iterator[Path]:
    """Report shared locations without making them eligible for deletion."""
    projects = (project,) if project is not None else _recorded_projects(root)
    for location in projects:
        yield location / ".lake" / "build"
        yield location / ".lake" / "config"
        yield location / ".lake" / "packages"
        yield location / "lake-manifest.json"


def _project(args: list[str]) -> Path:
    # Only interpret the leading Lake option, never arguments to a child program.
    if len(args) > 2 and args[1] in ("-d", "--dir"):
        return Path(args[2]).resolve()
    if len(args) > 1 and args[1].startswith(("-d=", "--dir=")):
        return Path(args[1].partition("=")[2]).resolve()
    return Path.cwd()


def _observe(project: Path, *, before: bool) -> Entries | None:
    try:
        return lake_entries(project, before=before)
    except OSError:
        print(
            f"Incomplete Lake inventory for {str(project)!r}. "
            "No new project files will be eligible for cleanup.",
            file=sys.stderr,
        )
        return None


def run(command: str, args: list[str], env: dict[str, str], root: Path) -> int | None:
    if command not in ("lake", "lake.exe"):
        return None
    project = _project(args)
    if not project.is_dir():
        return None
    path = ledger(root, project)
    _, known = read_ledger(path)
    before = _observe(project, before=True)
    try:
        return subprocess.call(args, env=env)
    finally:
        after = _observe(project, before=False) if before is not None else None
        if before is None or after is None:
            _save(path, project, known)
        elif after or known or (project / "lake-manifest.json").exists():
            # Keep an existing file only if our previous observation still matched it.
            owned = {
                name: stamp
                for name, stamp in after.items()
                if name not in before or known.get(name) == before[name]
            }
            _save(path, project, owned)


def _remove_if_empty(directory: Path) -> bool:
    try:
        directory.rmdir()
    except OSError as error:
        if error.errno in (errno.ENOTEMPTY, errno.EEXIST):
            return False
        raise
    return True


def _unlink_if_unchanged(path: Path, stamp: list[int]) -> bool:
    # The file may have changed since the walk. Recheck just before unlinking.
    info = path.lstat()
    if _link(info) or info.st_nlink != 1 or _stamp(info) != stamp:
        return False
    path.unlink()
    return True


def clean_project(root: Path, project: Path, apply: bool) -> None:
    path = ledger(root, project)
    _, known = read_ledger(path)
    # Derive paths from a fresh scan. Never use a filename supplied by the ledger.
    entries = lake_entries(project)
    selected = 0
    for name, stamp in reversed(entries.items()):
        if name not in known:
            continue
        target = project / name
        if stamp != known[name]:
            print(f"Keeping changed file {str(target)!r}")
            continue
        if len(stamp) == 2:  # Directory stamps contain only device and inode.
            if not apply:
                print(f"If empty after cleanup  {str(target)!r}")
                continue
            if not _remove_if_empty(target):
                continue
        else:
            if apply and not _unlink_if_unchanged(target, stamp):
                print(f"Keeping changed file {str(target)!r}")
                continue
            selected += stamp[2]
        print(f"{'Removed' if apply else 'Remove'}  {str(target)!r}")
    print(
        f"Recorded Lake files  {selected:,} bytes {'removed' if apply else 'selected'}"
    )
    if apply and path.exists():
        if (project / ".lake").exists() or (project / "lake-manifest.json").exists():
            _save(path, project, {})
        else:
            path.unlink()
