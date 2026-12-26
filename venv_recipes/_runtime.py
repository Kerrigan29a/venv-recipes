"""Standard-library launcher copied into a single distribution at build time."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Generator
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from importlib import import_module
from pathlib import Path
from types import ModuleType

from ._storage import (
    display,
    file_stamps,
    install_lock,
    make_writable,
    preview_private_cleanup,
    record_changes,
    report_files,
    report_path,
    state_path,
)


@contextmanager
def exit_on_interrupt() -> Generator[None, None, None]:
    """Translate Ctrl+C only after progress, partial downloads and locks unwind."""
    try:
        yield
    except KeyboardInterrupt:
        raise SystemExit(130) from None


def _cleanup_parser(
    prog: str | None, *, project_cleanup: bool
) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=prog,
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
    if project_cleanup:
        group.add_argument(
            "--project", type=Path, help="Review recorded outputs for this project"
        )
    return parser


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

    def launch(
        self, executable: str, arguments: list[str], *, root: Path, sdk: Path
    ) -> int:
        """Run the verified command once, delegating to a recipe hook when present."""
        args = [str(sdk / "bin" / executable), *arguments]
        system = os.environ.get("VENV_RECIPES_USE_SYSTEM") == "1"
        env = os.environ.copy() if system else self.environment(root)
        if system:
            self.note_system_use(root)
        # SDK tools often invoke sibling commands by name, even in an inactive venv.
        env["PATH"] = str(sdk / "bin") + os.pathsep + env.get("PATH", os.defpath)
        for key, value in self.always.items():
            env[key] = value.replace("{install}", str(sdk))

        plugin = None if system else self.plugin()
        run = getattr(plugin, "run", None)
        if run is not None:
            result = run(executable, args, env, root)
            if result is not None:
                if type(result) is not int:
                    raise TypeError("Plugin run must return an exit code or None")
                return result

        watch = getattr(plugin, "watch_files", None)
        before = {}
        if watch is not None:
            candidates = watch(executable, args, env)
            before = file_stamps(candidates, prefix=Path(sys.prefix).resolve())
        # POSIX can replace this process only when no post-run work remains.
        if os.name != "nt" and not before:
            os.execve(args[0], args, env)
        try:
            return subprocess.call(args, env=env)
        finally:
            if before:
                record_changes(root, before)

    @exit_on_interrupt()
    def clean(self, argv: list[str] | None = None) -> None:
        plugin = self.plugin()
        clean_project = getattr(plugin, "clean_project", None)
        parser = _cleanup_parser(
            f"{self.name} clean" if argv is not None else None,
            project_cleanup=clean_project is not None,
        )
        args = parser.parse_args(argv)
        root = state_path(Path(sys.prefix).resolve(), self.name)
        if not args.apply:
            print("Preview only. Use --apply to delete.")
        try:
            # The first installer acquires the lock before it creates root.
            with install_lock(root) if args.apply else nullcontext():
                if clean_project is not None and args.project is not None:
                    project = args.project.resolve(strict=True)
                    if not project.is_dir():
                        parser.error("--project requires a directory")
                    clean_project(root, project, args.apply)
                    self._report_external(root, plugin, project)
                    return

                plan = preview_private_cleanup(root, everything=args.all)
                if args.apply and plan.incomplete:
                    raise ValueError(
                        "Cannot safely inspect all selected paths. Nothing removed."
                    )
                if args.all and plan.targets:
                    print("Full cleanup removes the records used for external reports.")
                self._report_external(root, plugin)
                if not args.apply:
                    return
                for path in plan.targets:
                    if self.writable_directories:
                        make_writable(path)
                    shutil.rmtree(path)
                    print(f"Removed  {display(path)}")
        except (OSError, ValueError) as error:
            raise SystemExit(f"{self.name} clean: {error}") from error

    def _report_external(
        self, root: Path, plugin: ModuleType | None, project: Path | None = None
    ) -> None:
        if project is None:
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
