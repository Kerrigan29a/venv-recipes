"""Observe Lake builds and clean only the recorded outputs for one project."""

from __future__ import annotations

import errno
import hashlib
import json
import os
import stat
import subprocess
import tempfile
from pathlib import Path


def lake_entries(project: Path) -> dict[str, list[int]]:
    """Only inspect generated build and configuration trees in this project."""
    files: dict[str, list[int]] = {}
    lake = project / ".lake"
    if not lake.is_dir() or lake.resolve() != lake:
        return files
    # Directory timestamps change with each child. Only remove empty directories
    # that still have their original identity.
    info = lake.stat()
    files[".lake"] = [info.st_dev, info.st_ino]
    for folder in ("build", "config"):
        base = project / ".lake" / folder
        if not base.is_dir() or base.resolve() != base:
            continue
        for parent, directories, names in os.walk(base, followlinks=False):
            directory = Path(parent)
            if directory.resolve() != directory:
                directories.clear()
                continue
            info = directory.lstat()
            files[str(directory.relative_to(project))] = [info.st_dev, info.st_ino]
            for name in names:
                path = Path(parent) / name
                info = path.lstat()
                if stat.S_ISREG(info.st_mode):
                    files[str(path.relative_to(project))] = [
                        info.st_dev,
                        info.st_ino,
                        info.st_size,
                        info.st_mtime_ns,
                        info.st_ctime_ns,
                    ]
    return files


def ledger(root: Path, project: Path) -> Path:
    key = hashlib.sha256(os.fsencode(project)).hexdigest()
    return root / ("lake-" + key + ".json")


def read_ledger(path: Path) -> dict[str, list[int]]:
    if path.is_symlink():
        raise SystemExit("Refusing a redirected Lake inventory")
    if not path.exists():
        return {}
    files = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(files, dict):
        raise SystemExit("Invalid Lake inventory")
    return files


def run(command: str, args: list[str], env: dict[str, str], root: Path) -> int | None:
    if command not in ("lake", "lake.exe"):
        return None
    project = Path.cwd()
    path = ledger(root, project)
    known = read_ledger(path)
    before = lake_entries(project)
    result = subprocess.run(args, env=env)
    after = lake_entries(project)
    # Keep an existing file only if our previous observation still matched it.
    owned = {
        name: stamp
        for name, stamp in after.items()
        if name not in before or known.get(name) == before[name]
    }
    if owned or known:
        with tempfile.NamedTemporaryFile(dir=root, mode="w", delete=False) as out:
            json.dump(owned, out)
        os.replace(out.name, path)
    return result.returncode


def clean_project(root: Path, project: Path, apply: bool) -> None:
    path = ledger(root, project)
    known = read_ledger(path)
    # Derive paths from a fresh scan. Never use a filename supplied by the ledger.
    entries = lake_entries(project)
    for name, stamp in reversed(entries.items()):
        if name not in known:
            continue
        target = project / name
        if stamp != known[name]:
            print(f"Keeping changed file {target}")
            continue
        if len(stamp) == 2:
            if not apply:
                print(f"If empty after cleanup: {target}")
                continue
            try:
                target.rmdir()
            except OSError as error:
                if error.errno not in (errno.ENOTEMPTY, errno.EEXIST):
                    raise
                continue
        elif apply:
            target.unlink()
        print(target)
    if apply:
        path.unlink(missing_ok=True)
