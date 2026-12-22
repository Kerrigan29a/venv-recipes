"""Compare gh from PyPI with GitHub CLI or build a wheel from an official release."""

import argparse
import base64
import csv
import hashlib
import io
import json
import tarfile
import urllib.request
import zipfile
from pathlib import Path

VERSION = "2.108.0"
PINS: dict[str, dict[str, str]] = json.loads(
    Path(__file__).with_name(f"gh-{VERSION}.json").read_text("utf-8")
)


def verify(data: bytes, expected: str, name: str) -> bytes:
    digest = hashlib.sha256(data).hexdigest()
    if digest != expected:
        raise SystemExit(f"Unexpected SHA-256 for {name} ({digest})")
    return data


def read_artifact(pin: dict[str, str], kind: str, directory: Path | None) -> bytes:
    url = pin[kind]
    name = url.rsplit("/", 1)[1]
    if directory is None:
        source = urllib.request.urlopen(url, timeout=60)
    else:
        source = (directory / name).open("rb")
    with source:
        # All twelve artifacts for this release are under 20 MiB each.
        data = source.read(20 * 1024 * 1024)
    return verify(data, pin[kind + "_sha256"], name)


def read_member(tar: tarfile.TarFile, name: str) -> bytes:
    member = tar.getmember(name)
    if not member.isfile():
        raise ValueError(f"Expected a regular file: {name}")
    stream = tar.extractfile(member)
    if stream is None:
        raise ValueError(f"Unreadable tar member: {name}")
    with stream:
        return stream.read()


def from_release(
    pin: dict[str, str], directory: Path | None, command: str
) -> tuple[bytes, bytes]:
    # Authenticate the archive before reading the two expected members in memory.
    archive = io.BytesIO(read_artifact(pin, "release", directory))
    name = pin["release"].rsplit("/", 1)[1]
    if name.endswith(".tar.gz"):
        root = name.removesuffix(".tar.gz")
        with tarfile.open(fileobj=archive, mode="r:gz") as tar:
            return (
                read_member(tar, f"{root}/bin/{command}"),
                read_member(tar, f"{root}/LICENSE"),
            )
    prefix = "" if command == "gh.exe" else name.removesuffix(".zip") + "/"
    with zipfile.ZipFile(archive) as z:
        return z.read(prefix + "bin/" + command), z.read(prefix + "LICENSE")


def compare_wheel(
    pin: dict[str, str], directory: Path | None, command: str, binary: bytes
) -> None:
    archive = io.BytesIO(read_artifact(pin, "wheel", directory))
    with zipfile.ZipFile(archive) as z:
        path = f"gh_cli_bin-{VERSION}.data/scripts/{command}"
        if z.read(path) != binary:
            raise SystemExit(f"{path} differs from the official executable")
        print(f"All {len(binary)} bytes of {command} match.")
        print("Other files in the PyPI wheel")
        for item in z.namelist():
            if item != path:
                print(" ", item)


def build_wheel(
    directory: Path, platform: str, command: str, binary: bytes, license_text: bytes
) -> None:
    stem = f"gh_local-{VERSION}"
    info = stem + ".dist-info"
    tag = "py3-none-" + platform
    script = f"{stem}.data/scripts/{command}"
    files = {
        script: binary,
        f"{info}/licenses/LICENSE": license_text,
        f"{info}/METADATA": (
            f"Metadata-Version: 2.4\nName: gh-local\nVersion: {VERSION}\n"
            "Summary: Local repack of GitHub CLI\nLicense-Expression: MIT\n"
            "License-File: LICENSE\nProject-URL: Upstream, https://github.com/cli/cli\n"
        ).encode(),
        f"{info}/WHEEL": (
            f"Wheel-Version: 1.0\nGenerator: gh.py\nRoot-Is-Purelib: false\nTag: {tag}\n"
        ).encode(),
    }
    record = io.StringIO(newline="")
    writer = csv.writer(record)
    for path, content in files.items():
        digest = base64.urlsafe_b64encode(hashlib.sha256(content).digest())
        writer.writerow([path, "sha256=" + digest.rstrip(b"=").decode(), len(content)])
    writer.writerow([f"{info}/RECORD", "", ""])
    files[f"{info}/RECORD"] = record.getvalue().encode()

    directory.mkdir(parents=True, exist_ok=True)
    wheel = directory / f"{stem}-{tag}.whl"
    with zipfile.ZipFile(wheel, "x") as z:
        for path, content in files.items():
            entry = zipfile.ZipInfo(path, date_time=(1980, 1, 1, 0, 0, 0))
            entry.create_system = 3  # Store Unix permissions in the ZIP archive.
            entry.external_attr = (0o100755 if path == script else 0o100644) << 16
            z.writestr(entry, content, compress_type=zipfile.ZIP_DEFLATED)
    print(wheel, hashlib.sha256(wheel.read_bytes()).hexdigest())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("platform", choices=PINS)
    parser.add_argument(
        "--from-dir",
        type=Path,
        metavar="DIR",
        help="Read local files without accessing the network",
    )
    parser.add_argument(
        "--compare", action="store_true", help="Also compare with the PyPI wheel"
    )
    parser.add_argument(
        "--build",
        type=Path,
        metavar="DIR",
        help="Write a wheel without installing it or overwriting an existing file",
    )
    args = parser.parse_args()
    pin = PINS[args.platform]
    command = "gh.exe" if args.platform.startswith("win_") else "gh"
    binary, license_text = from_release(pin, args.from_dir, command)
    verify(binary, pin["binary_sha256"], command)
    print(command, VERSION, args.platform, pin["binary_sha256"])
    if args.compare:
        compare_wheel(pin, args.from_dir, command, binary)
    if args.build:
        build_wheel(args.build, args.platform, command, binary, license_text)


if __name__ == "__main__":
    main()
