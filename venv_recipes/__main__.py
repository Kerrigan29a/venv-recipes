import argparse
import json
import subprocess
import tarfile
import tempfile
import zipfile
from dataclasses import replace
from http.client import HTTPException
from pathlib import Path

from . import BinaryTemplate, filename
from ._parallel import workers
from .build import build, native_package
from .integrity import audit as audit_environment
from .integrity import snapshot
from .loader import load
from .manager import (
    local_sdk,
    manifest,
    measure,
    resolve_sdks,
    save_sdk,
    sdk_hash,
    verify_manager,
)
from .platforms import index_platform, native_tag
from .sources import digest as sha256_digest
from .sources import download
from .verify import verify


def main() -> None:
    parser = argparse.ArgumentParser(prog="venv-recipes")
    commands = parser.add_subparsers(dest="action", required=True)
    listing = commands.add_parser(
        "targets", help="List a trusted recipe's wheel tags and archive selectors"
    )
    listing.add_argument("recipe", type=Path)
    fetch = commands.add_parser(
        "fetch", help="Save a verified upstream archive and its pinned evidence"
    )
    fetch.add_argument("recipe", type=Path)
    fetch.add_argument(
        "--platform", required=True, help="Wheel tag or archive selector"
    )
    fetch.add_argument("--from-dir", type=Path, help="Verify local inputs offline")
    fetch.add_argument("--out-dir", type=Path, default=Path("inputs"))
    pack = commands.add_parser(
        "build", help="Execute a trusted Python recipe and create wheels"
    )
    pack.add_argument("recipe", type=Path)
    targets = pack.add_mutually_exclusive_group(required=True)
    targets.add_argument("--platform", help="Exact wheel platform tag")
    targets.add_argument(
        "--manager", action="store_true", help="Build just the Python SDK manager"
    )
    targets.add_argument(
        "--native", metavar="SELECTOR", help="Build an archive for this host only"
    )
    targets.add_argument(
        "--all", action="store_true", help="Build all fixed wheel targets"
    )
    pack.add_argument(
        "--from-dir", type=Path, help="Read local files instead of fetching URLs"
    )
    pack.add_argument("--out-dir", type=Path, default=Path("dist"))

    policy = commands.add_parser(
        "runtime-hash",
        help="Execute a trusted recipe and print its launcher policy SHA-256",
    )
    policy.add_argument("recipe", type=Path)
    receipt = commands.add_parser(
        "sdk-hash", help="Derive an SDK receipt digest from a verified local archive"
    )
    receipt.add_argument("recipe", type=Path)
    receipt.add_argument("--platform", required=True)
    receipt.add_argument("--from-dir", type=Path, required=True)
    lock = commands.add_parser(
        "sdk-lock", help="Derive an SDK lock independently of the installed manager"
    )
    lock.add_argument("recipe", type=Path)
    lock.add_argument("--platform", required=True)
    lock.add_argument("--from-dir", type=Path, required=True)
    for action in (pack, fetch, lock):
        action.add_argument(
            "--sdk-version",
            help="Manager SDK version or stable for local use",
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

    audit = commands.add_parser(
        "verify", help="Reconstruct a wheel without running its recipe"
    )
    audit.add_argument("wheel", type=Path)
    audit.add_argument(
        "--archive", required=True, type=Path, help="Original upstream archive"
    )
    audit.add_argument(
        "--readme",
        type=Path,
        help="Compare the package description with a trusted README.md",
    )
    audit.add_argument(
        "--runtime-sha256",
        help="Independent policy digest for a wrapped command or SDK",
    )
    kind = audit.add_mutually_exclusive_group(required=True)
    kind.add_argument("--binary", help="Expected executable path inside the archive")
    kind.add_argument(
        "--sdk",
        metavar="COMMANDS",
        help="Ordered comma-separated SDK commands (requires --sha256)",
    )
    trust = audit.add_mutually_exclusive_group(required=True)
    trust.add_argument("--sha256", help="Independently obtained SHA-256 of the archive")
    trust.add_argument("--checksums", type=Path, help="Trusted local SHA-256 list")
    trust.add_argument(
        "--identity", help="Expected GitHub Actions signer of the list (needs cosign)"
    )
    audit.add_argument(
        "--release", help="Expected OWNER/REPO@TAG, required with --identity"
    )
    audit.add_argument(
        "--trusted-root", type=Path, help="Offline Sigstore root for cosign"
    )
    audit.add_argument(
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
    args = parser.parse_args()
    try:
        if args.action == "snapshot":
            print(snapshot(args.venv, args.output, args.jobs, resume=args.resume))
        elif args.action == "audit":
            count = audit_environment(args.venv, args.baseline, args.sha256, args.jobs)
            print(f"Verified {count} paths against the approved baseline.")
        elif args.action == "runtime-hash":
            pin = load(args.recipe).runtime_sha256
            if pin is None:
                raise ValueError("This recipe has no runtime")
            print(pin)
        elif args.action == "sdk-hash":
            print(sdk_hash(load(args.recipe), args.platform, args.from_dir))
        elif args.action == "sdk-lock":
            package = load(args.recipe)
            if not package.manager:
                raise ValueError("An SDK lock requires a manager recipe")
            (target,) = resolve_sdks(
                package.manager,
                [args.platform],
                args.sdk_version,
                args.sha256,
                offline=True,
            )
            locked = measure(target, package.manager.redirect_hosts, args.from_dir)
            print(json.dumps(locked.lock(), indent=2, sort_keys=True))
        elif args.action == "manager-hash":
            print(sha256_digest(manifest(load(args.recipe))))
        elif args.action == "targets":
            package = load(args.recipe)
            if package.manager:
                print(f"{'any':30} {'manager':18} {package.name}")
                for tag, template in package.manager.targets.items():
                    label = (
                        "managed command"
                        if isinstance(template, BinaryTemplate)
                        else "managed SDK"
                    )
                    print(f"{tag:30} {label:18} {template.archive}")
                for selector, template in package.manager.archives.items():
                    print(f"{selector:30} {'archive':18} {template.archive}")
            for tag, asset in package.targets.items():
                public = (
                    not package.local_only
                    and not package.manager
                    and index_platform(tag)
                )
                label = "index candidate" if public else "local wheel"
                print(f"{tag:30} {label:18} {filename(asset.url)}")
            for selector, asset in package.archives.items():
                print(f"{selector:30} {'archive':18} {filename(asset.url)}")
        elif args.action == "fetch":
            package = load(args.recipe)
            if package.manager:
                (target,) = resolve_sdks(
                    package.manager,
                    [args.platform],
                    args.sdk_version,
                    args.sha256,
                    args.from_dir is not None,
                )
                files = [save_sdk(package.manager, target, args.out_dir, args.from_dir)]
            else:
                if args.sha256 or args.sdk_version:
                    raise ValueError(
                        "Only manager SDKs accept --sdk-version or --sha256"
                    )
                files = download(package, [args.platform], args.out_dir, args.from_dir)
            for path, digest in files:
                print(f"{digest}  {path}")
        elif args.action == "build":
            package = load(args.recipe)
            if args.native and not package.manager:
                package = native_package(package, args.native)
            with tempfile.TemporaryDirectory() as work:
                source = args.from_dir
                if package.manager and not args.manager:
                    host_tag = None
                    if args.native:
                        if args.native not in package.manager.archives:
                            raise ValueError(f"Unknown archive selector: {args.native}")
                        host_tag = native_tag(args.native)
                    elif args.platform in package.manager.archives:
                        raise ValueError(
                            "Use fetch --platform or build --native for an archive"
                        )
                    platforms = (
                        list(package.manager.targets)
                        if args.all
                        else [args.native or args.platform]
                    )
                    resolved = resolve_sdks(
                        package.manager,
                        platforms,
                        args.sdk_version,
                        args.sha256,
                        source is not None,
                    )
                    if source is None:
                        source = Path(work)
                        for target in resolved:
                            save_sdk(package.manager, target, source, None)
                    if host_tag:
                        platforms = [host_tag]
                        resolved = [replace(resolved[0], tag=host_tag)]
                    package = local_sdk(package, resolved)
                else:
                    if args.sha256 or args.sdk_version:
                        raise ValueError(
                            "Only local manager SDKs accept --sdk-version or --sha256"
                        )
                    if args.manager:
                        platforms = ["any"]
                    elif args.all or args.native:
                        platforms = list(package.targets)
                    else:
                        platforms = [args.platform]
                for path, digest in build(package, platforms, source, args.out_dir):
                    print(f"{digest}  {path}")
        else:
            if args.action == "verify-manager":
                digest = verify_manager(
                    args.wheel,
                    args.manifest_sha256,
                    args.readme.read_text(encoding="utf-8"),
                )
                print(
                    "OK: reproduced the manager from the approved manifest and README."
                )
            else:
                digest = verify(
                    args.wheel,
                    args.archive,
                    args.binary,
                    sdk=tuple(args.sdk.split(",")) if args.sdk is not None else None,
                    runtime_sha256=args.runtime_sha256,
                    readme=args.readme.read_text(encoding="utf-8")
                    if args.readme
                    else None,
                    sha256=args.sha256,
                    checksums=args.checksums,
                    identity=args.identity,
                    release=args.release,
                    trusted_root=args.trusted_root,
                )
                print(
                    f"OK: {args.binary or args.sdk} matches the archive and the entire wheel was reproduced."
                )
            if args.requirements:
                with args.requirements.open("x", encoding="utf-8") as file:
                    file.write(
                        f"{args.wheel.absolute().as_uri()} --hash=sha256:{digest}\n"
                    )
            print(f"{digest}  {args.wheel}")
    except (
        ValueError,
        KeyError,
        TypeError,
        OSError,
        HTTPException,
        EOFError,
        zipfile.BadZipFile,
        tarfile.TarError,
        subprocess.SubprocessError,
    ) as exc:
        parser.exit(1, f"venv-recipes: {exc}\n")


if __name__ == "__main__":
    main()
