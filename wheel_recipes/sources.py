"""Read pinned downloads or local copies, never extract an archive into the filesystem."""

import hashlib
import io
import re
import stat
import tarfile
import urllib.request
import zipfile
from pathlib import Path
from typing import IO, Protocol

from . import Asset, LicenseSection, Pin, filename
from .archives import tar_reader


class Reader(Protocol):
    def read(self, size: int, /) -> bytes: ...


MIB = 1024 * 1024
MAX_ARCHIVE = 100 * MIB
MAX_WHEEL = 100 * MIB
MAX_EVIDENCE = MIB
MAX_LICENSE_DOCUMENT = 4 * MIB
MAX_UNPACKED = 256 * MIB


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


def fetch(pin: Pin, directory: Path | None, limit: int) -> bytes:
    name = filename(pin.url)
    if directory is not None:
        data = local(directory / name, limit)
    else:
        with urllib.request.urlopen(pin.url, timeout=60) as response:
            if not response.url.startswith("https://"):
                raise ValueError("Expected an HTTPS response")
            data = bounded(response, limit)
    check(data, pin.sha256, name)
    return data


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


def archive_pin(asset: Asset, checksums: bytes | None) -> Pin:
    if checksums is None:
        if asset.sha256 is None:
            raise ValueError("Missing archive SHA-256")
        return Pin(asset.url, asset.sha256)
    declared = lookup(checksums, filename(asset.url))
    if asset.sha256 is not None and declared != asset.sha256:
        raise ValueError("Recipe and checksum list disagree")
    return Pin(asset.url, declared)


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
