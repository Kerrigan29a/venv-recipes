"""Read pinned downloads or local copies, never extract an archive into the filesystem."""

import hashlib
import io
import os
import re
import stat
import tarfile
import tempfile
import urllib.request
import zipfile
from collections.abc import Sequence
from pathlib import Path
from typing import IO, Protocol

from . import SDK, Asset, LicenseSection, Package, Pin, filename
from .archives import tar_reader


class Reader(Protocol):
    def read(self, size: int, /) -> bytes: ...


MIB = 1024 * 1024
MAX_ARCHIVE = 100 * MIB
MAX_SDK = 1024 * MIB
MAX_WHEEL = 100 * MIB
MAX_EVIDENCE = MIB
MAX_LICENSE_DOCUMENT = 4 * MIB
MAX_UNPACKED = 256 * MIB


def copy_hash(source: Reader, dest: IO[bytes] | None, limit: int) -> tuple[bytes, int]:
    sha = hashlib.sha256()
    size = 0
    for data in iter(lambda: source.read(MIB), b""):
        size += len(data)
        if size > limit:
            raise ValueError("File size limit exceeded")
        sha.update(data)
        if dest is not None:
            dest.write(data)
    return sha.digest(), size


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def check(data: bytes, expected: str, label: str) -> None:
    if digest(data) != expected:
        raise ValueError(f"SHA-256 mismatch: {label}")


def bounded(stream: Reader, limit: int) -> bytes:
    data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError(f"Input exceeds {limit} bytes")
    return data


def local(path: Path, limit: int) -> bytes:
    with path.open("rb") as stream:
        return bounded(stream, limit)


def copy_pinned(pin: Pin, directory: Path | None, dest: IO[bytes], limit: int) -> None:
    """Write to a private file. The caller must discard it on verification failure."""
    name = filename(pin.url)
    if directory is not None:
        with (directory / name).open("rb") as stream:
            sha, _ = copy_hash(stream, dest, limit)
    else:
        timeout = 120 if limit > MAX_ARCHIVE else 60
        with urllib.request.urlopen(pin.url, timeout=timeout) as response:
            if not response.url.startswith("https://"):
                raise ValueError("Expected an HTTPS response")
            sha, _ = copy_hash(response, dest, limit)
    if sha.hex() != pin.sha256:
        raise ValueError(f"SHA-256 mismatch: {name}")


def fetch(pin: Pin, directory: Path | None, limit: int) -> bytes:
    with io.BytesIO() as data:
        copy_pinned(pin, directory, data, limit)
        return data.getvalue()


def lookup(checksums: bytes, name: str) -> str:
    """Match an exact GNU sha256sum filename. Never accept ambiguous entries."""
    matches = []
    for line in checksums.decode("utf-8").splitlines():
        match = re.fullmatch(r"([0-9a-fA-F]{64}) [ *](.+)", line)
        if match and match[2] == name:
            matches.append(match[1].lower())
    if len(matches) != 1:
        raise ValueError(f"Expected one checksum for {name}, found {len(matches)}")
    return matches[0]


def archive_pin(asset: Asset | SDK, checksums: bytes | None) -> Pin:
    if checksums is None:
        if asset.sha256 is None:
            raise ValueError("Missing archive SHA-256")
        return Pin(asset.url, asset.sha256)
    declared = lookup(checksums, filename(asset.url))
    if asset.sha256 is not None and declared != asset.sha256:
        raise ValueError("Recipe and checksum list disagree")
    return Pin(asset.url, declared)


def download(
    package: Package,
    selectors: Sequence[str],
    output: Path,
    directory: Path | None = None,
) -> list[tuple[Path, str]]:
    """Verify whole archives and any pinned evidence before exposing their bytes."""
    assets = {**package.targets, **package.archives}
    if not selectors or any(key not in assets for key in selectors):
        raise ValueError(f"Choose from: {', '.join(assets)}")
    evidence = [pin for pin in (package.checksums, package.signature) if pin]
    chosen = [assets[key] for key in selectors]
    names = [filename(source.url) for source in [*evidence, *chosen]]
    if len(set(map(str.casefold, names))) != len(names):
        raise ValueError("Conflicting download filenames")
    output.mkdir(parents=True, exist_ok=True)
    for name in names:
        if (output / name).exists():
            raise FileExistsError(f"File already exists: {output / name}")
    files = []
    with tempfile.TemporaryDirectory(dir=output) as temp:
        sums = None
        for pin in evidence:
            data = fetch(pin, directory, MAX_EVIDENCE)
            if pin == package.checksums:
                sums = data
            path = Path(temp) / filename(pin.url)
            path.write_bytes(data)
            files.append((output / path.name, pin.sha256))
        for asset in chosen:
            pin = archive_pin(asset, sums)
            limit = MAX_SDK if isinstance(asset, SDK) else MAX_ARCHIVE
            path = Path(temp) / filename(pin.url)
            with path.open("xb") as file:
                copy_pinned(pin, directory, file, limit)
            files.append((output / path.name, pin.sha256))
        for dest, _ in files:
            os.link(Path(temp) / dest.name, dest)
    return files


def tar_member(tar: tarfile.TarFile, entry: tarfile.TarInfo) -> IO[bytes]:
    if not entry.isfile():
        raise ValueError(f"Not a regular file: {entry.name}")
    stream = tar.extractfile(entry)
    if stream is None:
        raise ValueError(f"Unreadable tar member: {entry.name}")
    return stream


def license_excerpt(document: bytes, section: LicenseSection) -> bytes:
    """Select whole lines without changing the original bytes or line endings."""
    first = section.heading.encode("ascii")
    last = section.next_heading.encode("ascii")
    offsets: dict[bytes, int] = {}
    offset = 0
    for line in io.BytesIO(document):
        heading = line.rstrip(b"\r\n")
        if heading in (first, last):
            if heading in offsets:
                raise ValueError("Duplicate license heading")
            offsets[heading] = offset
        offset += len(line)
    if first not in offsets or last not in offsets or offsets[first] >= offsets[last]:
        raise ValueError("Missing or out-of-order license headings")
    if offsets[last] - offsets[first] > MIB:
        raise ValueError("License section exceeds 1 MiB")
    excerpt = document[offsets[first] : offsets[last]]
    if not excerpt[len(first) :].strip():
        raise ValueError("Empty license section")
    return excerpt


def members(asset: Asset, archive: bytes) -> tuple[bytes, bytes]:
    """Read just the two declared regular files from an already authenticated archive."""
    license_limit = MAX_LICENSE_DOCUMENT if asset.license_section else MIB
    wanted = {asset.binary: MAX_WHEEL, asset.license_file: license_limit}
    result: dict[str, bytes] = {}

    def add(name: str, stream: Reader) -> None:
        if name in result:
            raise ValueError(f"Not a unique regular file: {name}")
        data = bounded(stream, wanted[name])
        if not data:
            raise ValueError(f"Empty archive member: {name}")
        if name == asset.license_file and asset.license_section is not None:
            data = license_excerpt(data, asset.license_section)
        result[name] = data

    source = io.BytesIO(archive)
    if asset.url.endswith(".zip"):
        with zipfile.ZipFile(source) as z:
            for info in z.infolist():
                if info.filename in wanted:
                    kind = stat.S_IFMT(info.external_attr >> 16)
                    if kind not in (0, stat.S_IFREG):
                        raise ValueError(f"Not a regular file: {info.filename}")
                    with z.open(info) as zipped:
                        add(info.filename, zipped)
    else:
        decode = tar_reader(filename(asset.url))
        with decode(source) as stream:
            unpacked = bounded(stream, MAX_UNPACKED)
        with tarfile.open(fileobj=io.BytesIO(unpacked), mode="r:") as tar:
            for entry in tar:
                if entry.name in wanted:
                    with tar_member(tar, entry) as extracted:
                        add(entry.name, extracted)

    if result.keys() != wanted.keys():
        raise ValueError(
            f"Missing archive members: {sorted(wanted.keys() - result.keys())}"
        )
    return result[asset.binary], result[asset.license_file]
