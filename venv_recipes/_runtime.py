"""Standard-library launcher copied into a single distribution at build time."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import stat
import sys
from contextlib import nullcontext
from dataclasses import dataclass
from importlib import import_module
from pathlib import Path
from types import ModuleType

from ._download import install_lock
from ._storage import display, private_report, report_files, report_path


def state_path(prefix: Path, name: str) -> Path:
    if not (prefix / "pyvenv.cfg").is_file():
        raise SystemExit(
            "Local state requires an installation in a virtual environment"
        )
    root = prefix / "var" / "venv-recipes" / name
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

    def note_system_use(self, root: Path) -> None:
        """Remember the opt-out without collecting any settings or arguments."""
        try:
            (root / "system-used").touch(mode=0o600, exist_ok=False)
        except FileExistsError:
            pass

    def clean(self, argv: list[str] | None = None) -> None:
        parser = argparse.ArgumentParser(
            prog=f"{self.name} clean" if argv is not None else None,
            description="Report storage and preview cleanup offline. Stop the tool first.",
            allow_abbrev=False,
        )
        parser.add_argument(
            "--apply", action="store_true", help="Delete only items marked for removal"
        )
        group = parser.add_mutually_exclusive_group()
        group.add_argument(
            "--all",
            action="store_true",
            help="Include local settings, accounts, installed tools and inventories",
        )
        plugin = self.plugin()
        clean_project = getattr(plugin, "clean_project", None)
        if clean_project is not None:
            group.add_argument(
                "--project", type=Path, help="Review recorded outputs for this project"
            )
        args = parser.parse_args(argv)
        root = state_path(Path(sys.prefix).resolve(), self.name)
        if not args.apply:
            print("Preview only. Use --apply to delete.")
        try:
            with install_lock(root) if args.apply and root.exists() else nullcontext():
                project = None
                if clean_project is not None and args.project is not None:
                    project = args.project.resolve(strict=True)
                    if not project.is_dir():
                        parser.error("--project requires a directory")
                    clean_project(root, project, args.apply)
                    paths = []
                else:
                    paths = private_report(root, args.all, args.apply)
                    if args.all and paths:
                        print(
                            "Full cleanup removes the records used for external reports."
                        )
                    report_files(root)
                project_paths = getattr(plugin, "project_paths", None)
                if project_paths is not None:
                    for external in project_paths(root, project):
                        report_path(external, project=True)
                if (root / "system-used").exists():
                    print(
                        "Manual review (size unknown)  VENV_RECIPES_USE_SYSTEM=1 "
                        "was used. Check the tool's normal settings and caches."
                    )
                if self.cleanup_notice:
                    print(self.cleanup_notice)
                if args.apply:
                    for path in paths:
                        if self.writable_directories:
                            make_writable(path)
                        shutil.rmtree(path)
                        print(f"Removed  {display(path)}")
        except (OSError, ValueError) as error:
            raise SystemExit(f"{self.name} clean: {error}") from error
