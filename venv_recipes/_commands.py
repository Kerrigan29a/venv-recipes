"""Installed command entry points. Project files never select a version."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tarfile
import zipfile
from dataclasses import dataclass
from http.client import HTTPException
from pathlib import Path

from ._parallel import workers
from ._platforms import host_key
from ._progress import Progress
from ._runtime import Launcher, state_path
from ._sdk_policy import Manager
from ._selection import Selection
from ._storage import observe_files


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Manage SDKs in this virtual environment. First launch selects the upstream stable release.",
    )
    actions = parser.add_subparsers(dest="action", required=True)
    listing = actions.add_parser(
        "list", help="List stable upstream versions for this platform"
    )
    kind = listing.add_mutually_exclusive_group()
    kind.add_argument("--all", action="store_true", help="Include prereleases")
    kind.add_argument(
        "--installed", action="store_true", help="List local SDKs offline"
    )
    actions.add_parser(
        "current", help="Print the selected version without network access"
    )
    info = actions.add_parser(
        "info", help="Show the upstream SHA-256 and URL without installing"
    )
    info.add_argument("version", nargs="?", default="stable")
    choose = actions.add_parser(
        "use", help="Install or select an exact version, stable or a trusted SDK lock"
    )
    source = choose.add_mutually_exclusive_group(required=True)
    source.add_argument("version", nargs="?", help="An exact version or stable")
    source.add_argument(
        "--lock", type=Path, help="Use an approved platform-specific SDK lock"
    )
    choose.add_argument("--archive", type=Path, help="Read a local SDK archive")
    choose.add_argument(
        "--sha256", help="Require an independently obtained archive digest"
    )
    check = actions.add_parser("check", help="Verify all files of the selected SDK")
    check.add_argument(
        "--jobs",
        type=workers,
        default="auto",
        metavar="auto|N",
        help="File hashing threads (auto or 1-32)",
    )
    check.add_argument(
        "--lock", type=Path, help="Also require an independently approved lock"
    )
    actions.add_parser(
        "lock", help="Verify the selected SDK and print its lock as JSON"
    )
    remove = actions.add_parser(
        "remove", allow_abbrev=False, help="Preview removal of an inactive SDK"
    )
    remove.add_argument("version")
    remove.add_argument(
        "--apply", action="store_true", help="Remove this inactive version"
    )
    actions.add_parser("clean", help="Report storage and preview cleanup offline")
    return parser.parse_args()


@dataclass(frozen=True)
class Commands:
    launcher: Launcher
    manager: Manager

    def progress(self, selection: Selection) -> Progress:
        host, cpu = host_key(selection.tag).split("-", 1)
        system = "macOS" if host == "darwin" else host.title()
        name = self.manager.targets[selection.tag].commands[0]
        return Progress(name=name, host=f"{system} {cpu}")

    def manage(self, selection: Selection, args: argparse.Namespace) -> None:
        if args.action == "list":
            selection.list_versions(args.installed, args.all)
        elif args.action == "current":
            print(selection.current().version)
        elif args.action == "info":
            release = self.manager.source.resolve(args.version)
            target = self.manager.resolve(selection.tag, release)
            print(f"{target.sha256}  {target.url}")
        elif args.action == "remove":
            selection.remove(args.version, args.apply)
        else:
            lock = getattr(args, "lock", None)
            # A user-supplied path can start in a linked directory (such as
            # /tmp on macOS) or include "..". Keep the lock itself link-free.
            locked = None
            if lock is not None:
                path = lock.parent.resolve(strict=True) / lock.name
                locked = self.manager.read_lock(selection.tag, path)
            with self.progress(selection) as progress:
                if args.action == "use":
                    target = selection.use(
                        locked.version if locked else args.version,
                        progress,
                        archive=args.archive,
                        expected=args.sha256,
                        locked=locked,
                    )
                else:
                    target = selection.check(
                        progress, locked, getattr(args, "jobs", None)
                    )
            if args.action == "lock":
                print(json.dumps(target.lock(), indent=2, sort_keys=True))
            elif args.action == "check":
                print(
                    f"Verified the complete SDK for {target.version} on {target.tag}."
                )
            else:
                print(target.version)

    def run(self, command: str | None = None) -> int:
        try:
            if command is None and sys.argv[1:2] == ["clean"]:
                self.launcher.clean(sys.argv[2:])
                return 0
            args = arguments() if command is None else None
            root = state_path(Path(sys.prefix).resolve(), self.launcher.name)
            selection = Selection(self.manager, self.manager.host(), root)
            if command is None:
                assert args is not None
                self.manage(selection, args)
                return 0
            with self.progress(selection) as progress:
                target = selection.launch_target(command, progress)
            folder = selection.folder(target)
        except (
            OSError,
            EOFError,
            ValueError,
            HTTPException,
            tarfile.TarError,
            zipfile.BadZipFile,
        ) as exc:
            raise SystemExit(f"{self.launcher.name}: {exc}") from exc
        return self.launch(target.executables[command], root, folder)

    def launch(self, executable: str, root: Path, folder: Path) -> int:
        args = [str(folder / "bin" / executable), *sys.argv[1:]]
        system = os.environ.get("VENV_RECIPES_USE_SYSTEM") == "1"
        env = os.environ.copy() if system else self.launcher.environment(root)
        if system:
            self.launcher.note_system_use(root)
        # SDK tools often invoke sibling commands by name, even when called
        # through an absolute launcher path in an inactive virtual environment.
        env["PATH"] = str(folder / "bin") + os.pathsep + env.get("PATH", os.defpath)
        for key, value in self.launcher.always.items():
            env[key] = value.replace("{install}", str(folder))
        if not system:
            plugin = self.launcher.plugin()
            hook = getattr(plugin, "run", None)
            if hook is not None:
                result = hook(executable, args, env, root)
                if result is not None:
                    if type(result) is not int:
                        raise TypeError("Plugin run must return an exit code or None")
                    return result
            watch = getattr(plugin, "watch_files", None)
            if watch is not None:
                result = observe_files(root, watch(executable, args, env), args, env)
                if result is not None:
                    return result
        if os.name == "nt":
            return subprocess.call(args, env=env)
        os.execve(args[0], args, env)
