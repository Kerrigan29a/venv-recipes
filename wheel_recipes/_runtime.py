"""Standard-library launcher copied into a single distribution at build time."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import stat
import subprocess
import sys
from dataclasses import dataclass
from importlib import import_module
from pathlib import Path
from types import ModuleType


def state_path(prefix: Path, name: str) -> Path:
    if not (prefix / "pyvenv.cfg").is_file():
        raise SystemExit(
            "Local state requires an installation in a virtual environment"
        )
    root = prefix / "var" / "wheel-recipes" / name
    if root.resolve() != root:
        raise SystemExit("Refusing a redirected state directory")
    return root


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


@dataclass(frozen=True)
class Launcher:
    name: str
    directories: dict[str, str]
    files: dict[str, str]
    variables: dict[str, str]
    always: dict[str, str]
    cleanup_notice: str
    writable_directories: bool
    has_plugin: bool

    @classmethod
    def from_settings(cls, name: str, settings: str, has_plugin: bool) -> Launcher:
        return cls(name=name, has_plugin=has_plugin, **json.loads(settings))

    def plugin(self) -> ModuleType | None:
        # Only a relative import from the installed package, never the project.
        return import_module(".plugin", __package__) if self.has_plugin else None

    def environment(self, root: Path) -> dict[str, str]:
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
        paths.update(self.directories)
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        env = os.environ.copy()
        for key, rel in {**paths, **self.files}.items():
            path = root / rel
            if path.resolve() != path:
                raise SystemExit(f"Refusing a redirected path for {key}")
            directory = path.parent if key in self.files else path
            directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            env[key] = str(path)
        env.update(self.variables)
        return env

    def launch(self, command: str) -> int:
        prefix = Path(sys.prefix).resolve()
        install = prefix / "share" / "wheel-recipes" / self.name
        args = [str(install / "bin" / command), *sys.argv[1:]]
        root = None
        if os.environ.get("WHEEL_RECIPES_USE_SYSTEM") == "1":
            env = os.environ.copy()
        else:
            root = state_path(prefix, self.name)
            env = self.environment(root)
        for key, value in self.always.items():
            env[key] = value.replace("{install}", str(install))
        if root is not None:
            run = getattr(self.plugin(), "run", None)
            if run is not None:
                result = run(command, args, env, root)
                if result is not None:
                    if type(result) is not int:
                        raise TypeError("Plugin run must return an exit code or None")
                    return result
        if os.name == "nt":
            return subprocess.call(args, env=env)
        os.execve(args[0], args, env)

    def clean(self) -> None:
        parser = argparse.ArgumentParser(
            description="Preview or delete tool state. Stop the tool first."
        )
        parser.add_argument(
            "--apply", action="store_true", help="Delete the listed paths"
        )
        group = parser.add_mutually_exclusive_group()
        group.add_argument(
            "--all",
            action="store_true",
            help="Include local settings, accounts, installed tools and inventories",
        )
        clean_project = getattr(self.plugin(), "clean_project", None)
        if clean_project is not None:
            group.add_argument(
                "--project", type=Path, help="Review recorded outputs for this project"
            )
        args = parser.parse_args()
        root = state_path(Path(sys.prefix).resolve(), self.name)
        if not args.apply:
            print("Preview only. Use --apply to delete.")
        if clean_project is not None and args.project is not None:
            clean_project(root, args.project.resolve(strict=True), args.apply)
            return
        if args.all and self.cleanup_notice:
            print(self.cleanup_notice)
        for path in [root] if args.all else [root / "cache", root / "tmp"]:
            if path.resolve() != path:
                raise SystemExit("Refusing a redirected cleanup path")
            if not path.is_dir():
                continue
            print(path)
            if args.apply:
                if self.writable_directories:
                    make_writable(path)
                shutil.rmtree(path)
