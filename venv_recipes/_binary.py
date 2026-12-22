"""Select a single verified command and its license without unpacking siblings."""

from __future__ import annotations

import io
import re
from dataclasses import dataclass
from typing import Iterator

from ._sdk_tree import MIB, Entry, bounded, relative_path


@dataclass(frozen=True)
class LicenseSection:
    """Keep the text from one unique heading up to the next named heading."""

    heading: str
    next_heading: str

    def __post_init__(self) -> None:
        for heading in (self.heading, self.next_heading):
            if (
                not isinstance(heading, str)
                or not re.fullmatch(r"[ -~]{1,128}", heading)
                or not heading.strip()
            ):
                raise ValueError("Invalid license heading")
        if self.heading == self.next_heading:
            raise ValueError("License headings must be distinct")


@dataclass(frozen=True)
class BinaryLayout:
    binary: str
    license_file: str
    license_section: LicenseSection | None = None

    def __post_init__(self) -> None:
        for path in (self.binary, self.license_file):
            if (
                not isinstance(path, str)
                or not re.fullmatch(r"[A-Za-z0-9_+./-]+", path)
                or any(part in ("", ".", "..") for part in path.split("/"))
            ):
                raise ValueError("Invalid member path")
        if self.binary == self.license_file:
            raise ValueError("License and executable must be distinct")
        if self.license_section is not None and not isinstance(
            self.license_section, LicenseSection
        ):
            raise ValueError("Expected a LicenseSection")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_+-]*(\.exe)?", self.command):
            raise ValueError("Invalid command")

    @property
    def command(self) -> str:
        return self.binary.rsplit("/", 1)[-1]


def selected_entries(layout: BinaryLayout, entries: Iterator[Entry]) -> Iterator[Entry]:
    """Normalize two reviewed member names for the existing verified tree writer."""
    names = {layout.binary: "bin/" + layout.command, layout.license_file: "LICENSE"}
    seen: set[str] = set()
    for entry in entries:
        name = relative_path("payload", "payload/" + entry.name)
        if name not in names:
            continue
        if entry.stream is None or entry.link is not None or name in seen:
            raise ValueError(f"Expected a unique regular archive member: {name}")
        seen.add(name)
        binary = name == layout.binary
        path = "payload/" + names[name]
        if binary:
            if not entry.executable and not layout.command.endswith(".exe"):
                raise ValueError("Missing executable bit on archive command")
            yield Entry(path, True, entry.stream)
        else:
            section = layout.license_section
            doc = bounded(entry.stream, 4 * MIB if section else MIB)
            notice = license_excerpt(doc, section) if section else doc
            yield Entry(path, False, io.BytesIO(notice))
    if names.keys() != seen:
        raise ValueError("Missing archive command or license")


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
