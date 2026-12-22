"""Standard-library launcher copied into a single distribution at build time."""

from __future__ import annotations

import argparse
import errno
import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path


def state_path(prefix: Path, name: str) -> Path:
    if not (prefix / "pyvenv.cfg").is_file():
        raise SystemExit(
            "Local state requires an installation in a virtual environment"
        )
    root = prefix / "var" / "wheel-recipes" / name
    if root.resolve() != root:
        raise SystemExit("Refusing a redirected state directory")
    return root


def environment(root: Path, profile: str) -> dict[str, str]:
    """Override storage locations for this child process and its descendants."""
    paths = {
        "HOME": "home",
        "XDG_CONFIG_HOME": "config",
        "XDG_DATA_HOME": "data",
        "XDG_STATE_HOME": "state",
        "XDG_CACHE_HOME": "cache",
        "TMPDIR": "tmp",
        "TMP": "tmp",
        "TEMP": "tmp",
    }
    if os.name == "nt":
        paths.update(USERPROFILE="home", APPDATA="config", LOCALAPPDATA="data")
    files: dict[str, str] = {}
    if profile == "gh":
        paths.update(GH_CONFIG_DIR="config/gh")
    elif profile == "rclone":
        files.update(RCLONE_CONFIG="config/rclone.conf")
        paths.update(
            RCLONE_CACHE_DIR="cache/rclone",
            RCLONE_TEMP_DIR="tmp",
            RCLONE_BISYNC_WORKDIR="cache/rclone/bisync",
        )
    elif profile == "go":
        paths.update(
            GOPATH="data/go",
            GOMODCACHE="cache/mod",
            GOCACHE="cache/build",
            GOTMPDIR="tmp",
            TEST_TELEMETRY_DIR="state/telemetry",
        )
        files.update(GOENV="config/env")
    elif profile == "lean":
        paths.update(
            LAKE_CACHE_DIR="cache/lake",
            MATHLIB_CACHE_DIR="cache/mathlib",
            ELAN_HOME="data/elan",
        )
        files.update(LAKE_CONFIG="config/lake.toml")

    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    env = os.environ.copy()
    for key, rel in {**paths, **files}.items():
        path = root / rel
        if path.resolve() != path:
            raise SystemExit(f"Refusing a redirected path for {key}")
        if key in paths:
            path.mkdir(mode=0o700, parents=True, exist_ok=True)
        env[key] = str(path)
    if profile == "gh":
        env.update(
            GH_TELEMETRY="disabled",
            GH_NO_UPDATE_NOTIFIER="1",
            GH_NO_EXTENSION_UPDATE_NOTIFIER="1",
        )
    return env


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
        for parent, _, names in os.walk(base, followlinks=False):
            directory = Path(parent)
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


def run_lake(args: list[str], env: dict[str, str], root: Path) -> int:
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


def launch(name: str, profile: str, command: str) -> int:
    prefix = Path(sys.prefix).resolve()
    install = prefix / "share" / "wheel-recipes" / name
    args = [str(install / "bin" / command), *sys.argv[1:]]
    env = os.environ.copy()
    if env.get("WHEEL_RECIPES_USE_SYSTEM") != "1":
        root = state_path(prefix, name)
        env = environment(root, profile)
        if command == "lake":
            return run_lake(args, env, root)
    if profile == "go":
        env.update(GOROOT=str(install), GOTOOLCHAIN="local")
    if os.name == "nt":
        return subprocess.call(args, env=env)
    os.execve(args[0], args, env)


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


def clean(name: str, profile: str) -> None:
    parser = argparse.ArgumentParser(
        description="Preview or delete tool state. Stop the tool first."
    )
    parser.add_argument("--apply", action="store_true", help="Delete the listed paths")
    parser.add_argument(
        "--all",
        action="store_true",
        help="Include local settings, accounts, installed tools and inventories",
    )
    if profile == "lean":
        parser.add_argument(
            "--project",
            type=Path,
            help="Only clean unchanged Lake outputs recorded for this project",
        )
    args = parser.parse_args()
    root = state_path(Path(sys.prefix).resolve(), name)
    if not args.apply:
        print("Preview only. Use --apply to delete.")
    if profile == "lean" and args.project is not None:
        if args.all:
            parser.error("--project and --all are separate operations")
        clean_project(root, args.project.resolve(strict=True), args.apply)
        return
    if profile == "gh" and args.all:
        print(
            "Log out of gh before removing settings. OS keychain entries are separate."
        )
    for path in [root] if args.all else [root / "cache", root / "tmp"]:
        if path.resolve() != path:
            raise SystemExit("Refusing a redirected cleanup path")
        if not path.is_dir():
            continue
        print(path)
        if args.apply:
            if profile == "go":
                # Downloaded Go module directories can be read-only.
                for parent, _, _ in os.walk(path, followlinks=False):
                    os.chmod(parent, 0o700)
            shutil.rmtree(path)
