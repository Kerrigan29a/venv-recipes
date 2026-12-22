import argparse
import subprocess
import tarfile
import zipfile
from pathlib import Path

from . import filename
from .build import build, native_package
from .loader import load
from .platforms import index_platform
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

    args = parser.parse_args()
    try:
        if args.action == "runtime-hash":
            pin = load(args.recipe).runtime_sha256
            if pin is None:
                raise ValueError("This recipe has no runtime")
            print(pin)
        elif args.action == "targets":
            package = load(args.recipe)
            for tag, asset in package.targets.items():
                public = not package.local_only and index_platform(tag)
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
            platforms = (
                list(package.targets) if args.all or args.native else [args.platform]
            )
            for path, digest in build(package, platforms, args.from_dir, args.out_dir):
                print(f"{digest}  {path}")
        else:
            digest = verify(
                args.wheel,
                args.archive,
                args.binary,
                sdk=tuple(args.sdk.split(",")) if args.sdk is not None else None,
                runtime_sha256=args.runtime_sha256,
                readme=args.readme.read_text(encoding="utf-8") if args.readme else None,
                sha256=args.sha256,
                checksums=args.checksums,
                identity=args.identity,
                release=args.release,
                trusted_root=args.trusted_root,
            )
            if args.requirements:
                with args.requirements.open("x", encoding="utf-8") as file:
                    file.write(
                        f"{args.wheel.absolute().as_uri()} --hash=sha256:{digest}\n"
                    )
            print(
                f"OK: {args.binary or args.sdk} matches the archive and the entire wheel was reproduced."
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
