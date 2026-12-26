"""Public DSL for trusted, build-time Python recipes."""

import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from ._binary import LicenseSection as LicenseSection
from ._releases import GitHubReleases as GitHubReleases
from ._releases import JSONReleases as JSONReleases
from ._sdk_policy import BinaryTemplate as BinaryTemplate
from ._sdk_policy import Manager as Manager
from ._sdk_policy import SDKTemplate as SDKTemplate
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
class Package:
    """One pure Python manager distribution, independently versioned on PyPI."""

    name: str
    version: str
    license: str
    manager: Manager
    runtime: Runtime
    revision: int = 0
    readme: str | None = None
    local_only: bool = False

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
        if not isinstance(self.manager, Manager):
            raise ValueError("Expected a Manager declaration")
        if not isinstance(self.runtime, Runtime):
            raise ValueError("Expected a Runtime declaration")
        reserved = {self.name, f"{self.name}-clean"}
        for template in self.manager.targets.values():
            if reserved.intersection(map(str.casefold, template.commands)):
                raise ValueError(
                    "Command conflicts with manager or cleanup entry point"
                )

    @property
    def wheel_version(self) -> str:
        return self.version + (f".post{self.revision}" if self.revision else "")
