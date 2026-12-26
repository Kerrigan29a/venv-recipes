"""Installed command entry points. Project files never select a version."""

from __future__ import annotations

import argparse
import json
import sys
import tarfile
import zipfile
from dataclasses import dataclass
from http.client import HTTPException
from pathlib import Path

from ._parallel import workers
from ._platforms import host_key
from ._progress import Progress
from ._runtime import Launcher, exit_on_interrupt
from ._sdk_policy import Manager, Target
from ._selection import Selection
from ._storage import state_path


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


def _list_versions(selection: Selection, args: argparse.Namespace) -> None:
    selected = selection.active()
    cached = selection.installed()
    if args.installed:
        for version in cached:
            print(version, "*" if version == selected else "")
        return
    latest = selection.manager.source.latest_version()
    for release in selection.manager.source.releases():
        if release.prerelease and not args.all:
            continue
        version = release.version
        name = selection.manager.filename(selection.tag, version)
        flags = []
        if release.prerelease:
            flags.append("prerelease")
        elif version == latest:
            flags.append("latest stable")
        if version == selected:
            flags.append("active")
        elif version in cached:
            flags.append("installed")
        if name not in release.assets:
            flags.append("no archive for this host")
        elif release.assets[name] is None:
            # Only resolution reads checksum lists and can require a user pin.
            flags.append("no archive digest in metadata")
        print(version, *flags, sep="\t")


@dataclass(frozen=True)
class Commands:
    launcher: Launcher
    manager: Manager

    def progress(self, selection: Selection) -> Progress:
        host, cpu = host_key(selection.tag).split("-", 1)
        system = "macOS" if host == "darwin" else host.title()
        name = self.manager.targets[selection.tag].commands[0]
        return Progress(name=name, host=f"{system} {cpu}")

    def _selection(self) -> Selection:
        root = state_path(Path(sys.prefix).resolve(), self.launcher.name)
        return Selection(self.manager, self.manager.host(), root)

    def _requested_lock(self, tag: str, file: Path | None) -> Target | None:
        if file is None:
            return None
        # Resolve linked parents (such as /tmp on macOS), keeping the final
        # component intact so read_lock can reject a linked file.
        path = file.parent.resolve(strict=True) / file.name
        return self.manager.read_lock(tag, path)

    def manage(self) -> None:
        # Cleanup has recipe-specific options. Both clean and --help must work
        # even when this host cannot run any of the managed binaries.
        if sys.argv[1:2] == ["clean"]:
            self.launcher.clean(sys.argv[2:])
            return
        args = arguments()
        selection = self._selection()
        if args.action == "list":
            _list_versions(selection, args)
        elif args.action == "current":
            print(selection.current().version)
        elif args.action == "info":
            release = self.manager.source.resolve(args.version)
            target = self.manager.resolve(selection.tag, release)
            print(f"{target.sha256}  {target.url}")
        elif args.action == "remove":
            selection.remove(args.version, apply=args.apply)
        elif args.action == "use":
            locked = self._requested_lock(selection.tag, args.lock)
            with self.progress(selection) as progress:
                target = selection.use(
                    locked or args.version,
                    progress,
                    archive=args.archive,
                    expected=args.sha256,
                )
            print(target.version)
        elif args.action == "check":
            locked = self._requested_lock(selection.tag, args.lock)
            with self.progress(selection) as progress:
                target = selection.check(progress, locked=locked, workers=args.jobs)
            print(f"Verified the complete SDK for {target.version} on {target.tag}.")
        elif args.action == "lock":
            with self.progress(selection) as progress:
                target = selection.check(progress)
            print(json.dumps(target.lock(), indent=2, sort_keys=True))
        else:
            raise ValueError(f"Unknown manager command: {args.action}")

    @exit_on_interrupt()
    def run(self, command: str | None = None) -> int:
        try:
            if command is None:
                self.manage()
                return 0
            selection = self._selection()
            with self.progress(selection) as progress:
                target = selection.launch_target(command, progress)
            sdk = selection.folder(target)
        except (
            OSError,
            EOFError,
            ValueError,
            HTTPException,
            tarfile.TarError,
            zipfile.BadZipFile,
        ) as exc:
            raise SystemExit(f"{self.launcher.name}: {exc}") from exc
        return self.launcher.launch(
            target.executables[command], sys.argv[1:], root=selection.root, sdk=sdk
        )
