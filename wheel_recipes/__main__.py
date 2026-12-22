import argparse
import subprocess
import tarfile
import zipfile
from pathlib import Path

from . import filename
from ._parallel import workers
from .build import build, native_package
from .downloader import manifest, sdk_hash, verify_downloader
from .integrity import audit as audit_environment
from .integrity import snapshot
from .loader import load
from .platforms import index_platform
from .sources import digest as sha256_digest
from .sources import download
from .verify import verify


def main() -> None:
    parser = argparse.ArgumentParser(prog="wheel-recipes")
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
        "--downloader", action="store_true", help="Build just the Python SDK downloader"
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
    pins = commands.add_parser(
        "downloader-hash", help="Print the trusted downloader manifest SHA-256"
    )
    pins.add_argument("recipe", type=Path)
    bootstrap = commands.add_parser(
        "verify-downloader", help="Reproduce a downloader offline without running it"
    )
    bootstrap.add_argument("wheel", type=Path)
    bootstrap.add_argument(
        "--manifest-sha256",
        required=True,
        help="Independent downloader manifest SHA-256",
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
        elif args.action == "downloader-hash":
            print(sha256_digest(manifest(load(args.recipe))))
        elif args.action == "targets":
            package = load(args.recipe)
            if package.downloader:
                print(f"{'any':30} {'downloader':18} {package.name}")
            for tag, asset in package.targets.items():
                public = (
                    not package.local_only
                    and not package.downloader
                    and index_platform(tag)
                )
                label = "index candidate" if public else "local wheel"
                print(f"{tag:30} {label:18} {filename(asset.url)}")
            for selector, asset in package.archives.items():
                print(f"{selector:30} {'archive':18} {filename(asset.url)}")
        elif args.action == "fetch":
            files = download(
                load(args.recipe), [args.platform], args.out_dir, args.from_dir
            )
            for path, digest in files:
                print(f"{digest}  {path}")
        elif args.action == "build":
            package = load(args.recipe)
            if args.native:
                package = native_package(package, args.native)
            if args.downloader:
                platforms = ["any"]
            elif args.all or args.native:
                platforms = list(package.targets)
            else:
                platforms = [args.platform]
            for path, digest in build(package, platforms, args.from_dir, args.out_dir):
                print(f"{digest}  {path}")
        else:
            if args.action == "verify-downloader":
                digest = verify_downloader(
                    args.wheel,
                    args.manifest_sha256,
                    args.readme.read_text(encoding="utf-8"),
                )
                print(
                    "OK: reproduced the downloader from the approved manifest and README."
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
        EOFError,
        zipfile.BadZipFile,
        tarfile.TarError,
        subprocess.SubprocessError,
    ) as exc:
        parser.exit(1, f"wheel-recipes: {exc}\n")


if __name__ == "__main__":
    main()
