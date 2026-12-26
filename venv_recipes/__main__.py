import argparse
import json
import tarfile
import zipfile
from http.client import HTTPException
from pathlib import Path

from . import BinaryTemplate
from ._parallel import workers
from ._progress import Progress
from ._runtime import exit_on_interrupt
from .integrity import audit as audit_environment
from .integrity import snapshot
from .loader import load
from .manager import (
    build,
    manifest,
    measure,
    resolve_sdks,
    save_sdk,
    verify_manager,
)
from .wheel import digest


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="venv-recipes")
    commands = parser.add_subparsers(dest="action", required=True)
    listing = commands.add_parser(
        "targets", help="List managed platforms and additional upstream archives"
    )
    listing.add_argument("recipe", type=Path)
    fetch = commands.add_parser("fetch", help="Save a verified upstream archive")
    fetch.add_argument("recipe", type=Path)
    fetch.add_argument(
        "--platform", required=True, help="Managed platform or archive selector"
    )
    fetch.add_argument("--from-dir", type=Path, help="Verify local inputs offline")
    fetch.add_argument("--out-dir", type=Path, default=Path("inputs"))
    pack = commands.add_parser(
        "build", help="Build one universal manager wheel from a trusted recipe offline"
    )
    pack.add_argument("recipe", type=Path)
    pack.add_argument("--out-dir", type=Path, default=Path("dist"))
    lock = commands.add_parser(
        "sdk-lock", help="Derive an SDK lock independently of the installed manager"
    )
    lock.add_argument("recipe", type=Path)
    lock.add_argument("--platform", required=True)
    lock.add_argument("--from-dir", type=Path, required=True)
    for action in (fetch, lock):
        action.add_argument(
            "--sdk-version",
            help="Upstream version (defaults to stable when fetching online)",
            required=action is lock,
        )
        action.add_argument(
            "--sha256",
            help="Require an independent SDK archive SHA-256",
            required=action is lock,
        )
    pins = commands.add_parser(
        "manager-hash", help="Print the trusted manager manifest SHA-256"
    )
    pins.add_argument("recipe", type=Path)
    bootstrap = commands.add_parser(
        "verify-manager", help="Reproduce a manager offline without running it"
    )
    bootstrap.add_argument("wheel", type=Path)
    bootstrap.add_argument(
        "--manifest-sha256",
        required=True,
        help="Independent manager manifest SHA-256",
    )
    bootstrap.add_argument("--readme", required=True, type=Path)
    bootstrap.add_argument(
        "--requirements", type=Path, help="Write a hashed local wheel requirement"
    )

    capture = commands.add_parser(
        "snapshot", help="Record an external inventory of a trusted virtual environment"
    )
    capture.add_argument("--venv", type=Path, required=True)
    capture.add_argument("--output", type=Path, required=True)
    scan = commands.add_parser(
        "audit", help="Detect changes to a virtual environment from outside it"
    )
    scan.add_argument("--venv", type=Path, required=True)
    scan.add_argument("--baseline", type=Path, required=True)
    scan.add_argument(
        "--sha256", required=True, help="Trusted SHA-256 of the baseline file"
    )

    for command in (capture, scan):
        command.add_argument(
            "--jobs",
            type=workers,
            default="auto",
            metavar="auto|N",
            help="File hashing threads (auto or 1-32)",
        )
    capture.add_argument(
        "--resume",
        action="store_true",
        help="Continue a trusted interrupted inventory from OUTPUT.partial",
    )
    return parser


def _archive_command(args: argparse.Namespace) -> str:
    """Resolve the same input for fetch and sdk-lock before saving or measuring it."""
    manager = load(args.recipe).manager
    with Progress(default="plain") as progress:
        if args.from_dir is None:
            progress.update("Resolving upstream release")
        (target,) = resolve_sdks(
            manager,
            [args.platform],
            args.sdk_version,
            args.sha256,
            offline=args.from_dir is not None,
        )
        if args.action == "fetch":
            path, sha = save_sdk(manager, target, args.out_dir, args.from_dir, progress)
            return f"{sha}  {path}"
        locked = measure(target, manager.redirect_hosts, args.from_dir, progress)
        return json.dumps(locked.lock(), indent=2, sort_keys=True)


@exit_on_interrupt()
def main() -> None:
    parser = _parser()
    args = parser.parse_args()
    try:
        if args.action == "snapshot":
            with Progress(default="plain") as progress:
                pin = snapshot(
                    args.venv,
                    args.output,
                    args.jobs,
                    resume=args.resume,
                    progress=progress,
                )
            print(pin)
        elif args.action == "audit":
            with Progress(default="plain") as progress:
                count = audit_environment(
                    args.venv, args.baseline, args.sha256, args.jobs, progress=progress
                )
            print(f"Verified {count} paths against the approved baseline.")
        elif args.action == "manager-hash":
            print(digest(manifest(load(args.recipe))))
        elif args.action == "targets":
            manager = load(args.recipe).manager
            for tag, template in manager.targets.items():
                label = (
                    "managed command"
                    if isinstance(template, BinaryTemplate)
                    else "managed SDK"
                )
                print(f"{tag:30} {label:18} {template.archive}")
            for selector, template in manager.archives.items():
                print(f"{selector:30} {'archive':18} {template.archive}")
        elif args.action in ("fetch", "sdk-lock"):
            print(_archive_command(args))
        elif args.action == "build":
            path, sha = build(load(args.recipe), args.out_dir)
            print(f"{sha}  {path}")
        elif args.action == "verify-manager":
            sha = verify_manager(
                args.wheel,
                args.manifest_sha256,
                args.readme.read_text(encoding="utf-8"),
            )
            print("Reproduced the manager from the approved manifest and README.")
            if args.requirements:
                with args.requirements.open("x", encoding="utf-8") as file:
                    file.write(
                        f"{args.wheel.absolute().as_uri()} --hash=sha256:{sha}\n"
                    )
            print(f"{sha}  {args.wheel}")
        else:
            raise ValueError(f"Unknown command: {args.action}")
    except (
        ValueError,
        KeyError,
        TypeError,
        OSError,
        HTTPException,
        EOFError,
        zipfile.BadZipFile,
        tarfile.TarError,
    ) as exc:
        parser.exit(1, f"venv-recipes: {exc}\n")


if __name__ == "__main__":
    main()
