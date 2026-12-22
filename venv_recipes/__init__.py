"""Public DSL for trusted, build-time Python recipes."""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from ._manager import Manager as Manager
from ._manager import SDKTemplate as SDKTemplate
from ._releases import GitHubReleases as GitHubReleases
from .archives import TAR_SUFFIXES
from .platforms import is_windows, wheel_platform
from .policy import Runtime as Runtime
from .policy import read_plugin as read_plugin


def require(pattern: str, text: str, field: str) -> None:
    if not isinstance(text, str) or not re.fullmatch(pattern, text):
        raise ValueError(f"Invalid {field}")


def filename(url: str) -> str:
    # Only plain HTTPS asset URLs. No local paths, credentials or dynamic queries.
    require(r"https://[a-zA-Z0-9.-]+/[a-zA-Z0-9._+/-]+", url, "asset URL")
    parts = urlsplit(url).path[1:].split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise ValueError("Invalid asset path")
    return parts[-1]


@dataclass(frozen=True)
class Pin:
    url: str
    sha256: str

    def __post_init__(self) -> None:
        filename(self.url)
        require("[0-9a-f]{64}", self.sha256, "SHA-256")


@dataclass(frozen=True)
class LicenseSection:
    """Keep the text from one unique heading up to the next named heading."""

    heading: str
    next_heading: str

    def __post_init__(self) -> None:
        for heading in (self.heading, self.next_heading):
            require(r"[ -~]{1,128}", heading, "license heading")
            if not heading.strip():
                raise ValueError("Empty license heading")
        if self.heading == self.next_heading:
            raise ValueError("License headings must be distinct")


@dataclass(frozen=True)
class Asset:
    url: str
    binary: str
    license_file: str
    sha256: str | None = None
    license_section: LicenseSection | None = None

    def __post_init__(self) -> None:
        if not filename(self.url).endswith((*TAR_SUFFIXES, ".zip")):
            raise ValueError("Unsupported command archive format")
        for path in (self.binary, self.license_file):
            require(r"[A-Za-z0-9_+./-]+", path, "archive member")
            if any(part in ("", ".", "..") for part in path.split("/")):
                raise ValueError("Invalid member path")
        if self.binary == self.license_file:
            raise ValueError("License and executable must be distinct")
        if self.license_section is not None and not isinstance(
            self.license_section, LicenseSection
        ):
            raise ValueError("Expected a LicenseSection")
        require(r"[A-Za-z0-9][A-Za-z0-9_+-]*(\.exe)?", self.command, "command")
        if self.sha256 is not None:
            Pin(self.url, self.sha256)

    @property
    def command(self) -> str:
        return self.binary.rsplit("/", 1)[-1]


@dataclass(frozen=True)
class SDK:
    """Whole toolchain exposing an ordered selection of bin/ commands."""

    url: str
    root: str
    commands: tuple[str, ...]
    sha256: str

    def __post_init__(self) -> None:
        Pin(self.url, self.sha256)
        if not filename(self.url).endswith((*TAR_SUFFIXES, ".zip")):
            raise ValueError("Unsupported SDK archive format")
        require(r"[A-Za-z0-9][A-Za-z0-9_.+-]*", self.root, "SDK root")
        if not isinstance(self.commands, tuple) or not self.commands:
            raise ValueError("Expected a nonempty tuple of SDK commands")
        for command in self.commands:
            require(r"[A-Za-z0-9][A-Za-z0-9_+-]*", command, "SDK command")
        if len(set(map(str.casefold, self.commands))) != len(self.commands):
            raise ValueError("Duplicate SDK command")

    def executables(self, tag: str) -> tuple[str, ...]:
        if is_windows(tag):
            return tuple(name + ".exe" for name in self.commands)
        return self.commands


@dataclass(frozen=True)
class Package:
    name: str
    version: str
    license: str
    targets: Mapping[str, Asset | SDK] = field(default_factory=dict)
    checksums: Pin | None = None
    signature: Pin | None = None
    revision: int = 0
    runtime: Runtime | None = None
    readme: str | None = None
    local_only: bool = False
    archives: Mapping[str, Asset | SDK] = field(default_factory=dict)
    release_url: str | None = None
    manager: Manager | None = None

    def __post_init__(self) -> None:
        require(r"[a-z0-9]+(-[a-z0-9]+)*", self.name, "distribution name")
        require(r"(0|[1-9][0-9]*)(\.(0|[1-9][0-9]*)){1,3}", self.version, "version")
        require(r"[A-Za-z0-9][A-Za-z0-9.+-]*", self.license, "license identifier")
        if type(self.revision) is not int or self.revision < 0:
            raise ValueError("Invalid packaging revision")
        if self.readme is not None and (
            not isinstance(self.readme, str)
            or not self.readme.strip()
            or len(self.readme.encode()) > 65536
            or "\x00" in self.readme
            or "\r" in self.readme
        ):
            raise ValueError(
                "Expected a nonempty UTF-8 README up to 64 KiB with LF line endings"
            )
        if type(self.local_only) is not bool:
            raise ValueError("Expected a boolean local_only flag")
        if self.release_url is not None:
            require(
                r"https://[a-zA-Z0-9.-]+/[a-zA-Z0-9._+/#~-]*",
                self.release_url,
                "release URL",
            )
        if self.manager is not None:
            if not isinstance(self.manager, Manager):
                raise ValueError("Expected a Manager declaration")
            if not self.runtime:
                raise ValueError("Managers require a runtime")
            if (
                self.targets
                or self.archives
                or self.checksums
                or self.signature
                or self.release_url
            ):
                raise ValueError(
                    "Managers derive downloads and the release URL from their source"
                )
            reserved = {self.name, f"{self.name}-clean"}
            for tag, template in self.manager.targets.items():
                if not wheel_platform(tag):
                    raise ValueError("Invalid manager platform tag")
                if reserved.intersection(map(str.casefold, template.commands)):
                    raise ValueError(
                        "Command conflicts with manager or cleanup entry point"
                    )
        if self.checksums is not None and not isinstance(self.checksums, Pin):
            raise ValueError("Expected a Pin for checksums")
        if self.signature is not None and (
            not isinstance(self.signature, Pin) or not self.checksums
        ):
            raise ValueError("A signature must refer to a pinned checksum list")
        if not self.targets and not self.archives and not self.manager:
            raise ValueError("At least one target is required")
        if self.runtime is not None and not isinstance(self.runtime, Runtime):
            raise ValueError("Expected a Runtime declaration")
        for tag in self.targets:
            if not isinstance(tag, str) or not wheel_platform(tag):
                raise ValueError("Invalid platform tag")
        for selector in self.archives:
            require(r"[a-z0-9]+(?:[-_][a-z0-9]+)*", selector, "archive selector")
            if selector in self.targets:
                raise ValueError("Duplicate platform selector")
        for tag, asset in {**self.targets, **self.archives}.items():
            if not isinstance(asset, (Asset, SDK)):
                raise ValueError("Expected an Asset or SDK for each platform")
            commands = (
                asset.commands
                if isinstance(asset, SDK)
                else (asset.command.removesuffix(".exe"),)
            )
            if self.runtime and f"{self.name}-clean" in map(str.casefold, commands):
                raise ValueError("Command conflicts with cleanup entry point")
            if isinstance(asset, SDK):
                if self.checksums is not None:
                    raise ValueError("SDKs require direct SHA-256 pins")
                if is_windows(tag) and self.runtime is None:
                    raise ValueError("Windows SDKs require a runtime")
                continue
            if tag in self.targets and is_windows(tag) != asset.command.endswith(
                ".exe"
            ):
                raise ValueError("Incorrect executable suffix for platform")
            if asset.sha256 is None and self.checksums is None:
                raise ValueError("Pin the archive or its official checksum list")

    @property
    def wheel_version(self) -> str:
        return self.version + (f".post{self.revision}" if self.revision else "")

    @property
    def runtime_sha256(self) -> str | None:
        return (
            self.runtime.digest(self.name, self.release_url) if self.runtime else None
        )
