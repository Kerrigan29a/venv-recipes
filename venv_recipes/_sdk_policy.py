"""Map a release and host to an SDK, and validate locks against that policy."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from pathlib import Path

from ._binary import BinaryLayout, LicenseSection
from ._platforms import host_key, select_host
from ._releases import (
    GitHubReleases,
    JSONReleases,
    Release,
    exact_version,
    is_asset_name,
    sha256,
)
from ._sdk_tree import bounded
from ._storage import private
from .archives import TAR_SUFFIXES


@dataclass(frozen=True)
class Target:
    tag: str
    url: str
    sha256: str
    root: str
    executables: dict[str, str]
    version: str
    receipt_sha256: str | None = None
    layout: BinaryLayout | None = None

    def lock(self) -> dict[str, str]:
        """Only fully measured installations can be exported or reused."""
        if self.receipt_sha256 is None:
            raise ValueError("Missing SDK receipt digest")
        return {
            "format": "venv-recipes-sdk-1",
            "version": self.version,
            "platform": self.tag,
            "url": self.url,
            "sha256": self.sha256,
            "receipt_sha256": self.receipt_sha256,
        }


@dataclass(frozen=True)
class SDKTemplate:
    """Only literal filenames and the reviewed {version} placeholder are allowed."""

    archive: str
    root: str
    commands: tuple[str, ...]
    commands_since: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for pattern in (self.archive, self.root):
            if (
                not isinstance(pattern, str)
                or pattern.count("{version}") > 1
                or not is_asset_name(pattern.replace("{version}", "1"))
            ):
                raise ValueError("Invalid SDK template")
        if not self.archive.endswith((*TAR_SUFFIXES, ".zip")):
            raise ValueError("Unsupported SDK archive format")
        if not isinstance(self.commands, tuple) or not self.commands:
            raise ValueError("Expected SDK commands")
        if any(
            not isinstance(cmd, str)
            or not re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_+-]*", cmd)
            for cmd in self.commands
        ):
            raise ValueError("Invalid SDK command")
        if len(set(map(str.casefold, self.commands))) != len(self.commands):
            raise ValueError("Duplicate SDK command")

        if not isinstance(self.commands_since, dict) or not set(
            self.commands_since
        ) < set(self.commands):
            raise ValueError(
                "A template needs at least one command available in all releases"
            )
        for version in self.commands_since.values():
            if not re.fullmatch(r"[0-9.]+", exact_version(version)):
                raise ValueError("Specify a numeric release series for commands")

    def commands_for(self, version: str) -> tuple[str, ...]:
        def series(value: str) -> tuple[int, ...]:
            numeric = re.split(r"[-a-zA-Z]", exact_version(value), maxsplit=1)[0]
            return tuple(map(int, numeric.split(".")))

        return tuple(
            name
            for name in self.commands
            if name not in self.commands_since
            or series(version) >= series(self.commands_since[name])
        )

    def filename(self, version: str) -> str:
        return self.archive.replace("{version}", exact_version(version))


def _pattern(value: str) -> str:
    if not isinstance(value, str) or value.count("{version}") > 1:
        raise ValueError("Invalid archive template")
    return value.replace("{version}", "1")


@dataclass(frozen=True)
class BinaryTemplate:
    """Pick an executable and a license from an archive of any supported layout."""

    archive: str
    binary: str
    license_file: str
    license_section: LicenseSection | None = None

    def __post_init__(self) -> None:
        if not is_asset_name(_pattern(self.archive)):
            raise ValueError("Invalid binary template")
        if not self.archive.endswith((*TAR_SUFFIXES, ".zip")):
            raise ValueError("Unsupported command archive format")
        BinaryLayout(
            _pattern(self.binary), _pattern(self.license_file), self.license_section
        )
        if "{version}" in self.binary.rsplit("/", 1)[-1]:
            raise ValueError("A command name must stay constant")

    @property
    def commands(self) -> tuple[str, ...]:
        return (self.binary.rsplit("/", 1)[-1].removesuffix(".exe"),)

    def filename(self, version: str) -> str:
        return self.archive.replace("{version}", exact_version(version))

    def layout(self, version: str) -> BinaryLayout:
        return BinaryLayout(
            self.binary.replace("{version}", exact_version(version)),
            self.license_file.replace("{version}", version),
            self.license_section,
        )


def _templates(
    items: dict[str, dict[str, object]],
) -> dict[str, SDKTemplate | BinaryTemplate]:
    result: dict[str, SDKTemplate | BinaryTemplate] = {}
    for tag, spec in items.items():
        archive = spec["archive"]
        if not isinstance(archive, str):
            raise ValueError("Invalid archive template")
        if "binary" in spec:
            binary, license_file = spec["binary"], spec["license_file"]
            section = spec.get("license_section")
            if not isinstance(binary, str) or not isinstance(license_file, str):
                raise ValueError("Expected archive member names")
            if section is not None and not isinstance(section, dict):
                raise ValueError("Invalid license section")
            result[tag] = BinaryTemplate(
                archive,
                binary,
                license_file,
                LicenseSection(**section) if section is not None else None,
            )
        else:
            root, commands = spec["root"], spec["commands"]
            since = spec["commands_since"]
            if (
                not isinstance(root, str)
                or not isinstance(commands, list)
                or not isinstance(since, dict)
            ):
                raise ValueError("Invalid SDK settings")
            result[tag] = SDKTemplate(archive, root, tuple(commands), since)
    return result


@dataclass(frozen=True)
class Manager:
    source: GitHubReleases | JSONReleases
    targets: Mapping[str, SDKTemplate | BinaryTemplate]
    redirect_hosts: tuple[str, ...] = ()
    asset_versions: dict[str, str] = field(default_factory=dict)
    archives: Mapping[str, SDKTemplate | BinaryTemplate] = field(default_factory=dict)
    minimum_glibc: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.source, (GitHubReleases, JSONReleases)):
            raise ValueError("Unsupported release provider")
        self._check_managed_targets()
        self._check_extra_archives()
        if not isinstance(self.redirect_hosts, tuple):
            raise ValueError("Expected a tuple of allowed redirect hosts")
        for host in self.redirect_hosts:
            if not isinstance(host, str) or not re.fullmatch(
                r"[a-z0-9]+(?:[.-][a-z0-9]+)*", host
            ):
                raise ValueError("Invalid redirect host")

        if not isinstance(self.asset_versions, dict):
            raise ValueError("Expected archive naming overrides by version")
        for version, label in self.asset_versions.items():
            exact_version(version)
            exact_version(label)

    def _check_managed_targets(self) -> None:
        """Each native host must have at most one automatically selectable target."""
        if not isinstance(self.targets, Mapping) or not self.targets:
            raise ValueError("Expected SDK templates by platform")
        hosts = set()
        for tag, sdk in self.targets.items():
            if not isinstance(tag, str) or not isinstance(
                sdk, (SDKTemplate, BinaryTemplate)
            ):
                raise ValueError("Expected a platform tag and SDK template")
            if isinstance(sdk, BinaryTemplate):
                if tag.startswith("win") != sdk.binary.endswith(".exe"):
                    raise ValueError("Incorrect executable suffix for platform")
            host = host_key(tag)
            if host in hosts:
                raise ValueError(f"Ambiguous SDK selection for {host}")
            hosts.add(host)
        if not isinstance(self.minimum_glibc, dict) or any(
            tag not in self.targets
            or not host_key(tag).startswith("linux-")
            or not isinstance(version, str)
            or not re.fullmatch(r"[0-9]{1,3}\.[0-9]{1,3}", version)
            for tag, version in self.minimum_glibc.items()
        ):
            raise ValueError(
                "Expected a minimum glibc version for a managed Linux host"
            )

    def _check_extra_archives(self) -> None:
        """Fetch-only selectors share the namespace but never participate in host selection."""
        if not isinstance(self.archives, Mapping):
            raise ValueError("Expected additional archive templates")
        for selector, spec in self.archives.items():
            if (
                not isinstance(selector, str)
                or not re.fullmatch(r"[a-z0-9]+(?:[-_][a-z0-9]+)*", selector)
                or selector in self.targets
                or not isinstance(spec, (SDKTemplate, BinaryTemplate))
            ):
                raise ValueError("Invalid additional archive selector")

    def template(self, tag: str) -> SDKTemplate | BinaryTemplate:
        return self.targets[tag] if tag in self.targets else self.archives[tag]

    def filename(self, tag: str, version: str) -> str:
        return self.template(tag).filename(self.asset_versions.get(version, version))

    def host(self) -> str:
        return select_host(self.targets, self.minimum_glibc)

    def settings(self) -> dict[str, object]:
        """Only managed hosts reach the installed launcher and its manifest."""
        spec: dict[str, object] = {
            "targets": {tag: asdict(sdk) for tag, sdk in self.targets.items()},
            "redirect_hosts": self.redirect_hosts,
            "asset_versions": self.asset_versions.copy(),
        }
        if isinstance(self.source, GitHubReleases):
            source = asdict(self.source)
            if source["checksums"] is None:
                del source["checksums"]
            spec["github_releases"] = source
        else:
            spec["json_releases"] = asdict(self.source)
        if self.minimum_glibc:
            spec["minimum_glibc"] = self.minimum_glibc.copy()
        return spec

    @classmethod
    def from_settings(cls, settings: str) -> Manager:
        doc = json.loads(settings, object_pairs_hook=_unique)
        if ("github_releases" in doc) == ("json_releases" in doc):
            raise ValueError("Expected exactly one release provider")
        return cls(
            GitHubReleases(**doc["github_releases"])
            if "github_releases" in doc
            else JSONReleases(**doc["json_releases"]),
            _templates(doc["targets"]),
            tuple(doc["redirect_hosts"]),
            doc["asset_versions"],
            minimum_glibc=doc.get("minimum_glibc", {}),
        )

    def target(
        self, tag: str, version: str, digest: str, receipt: str | None = None
    ) -> Target:
        """Always reconstruct the download URL, paths and executable names locally."""
        template = self.template(tag)
        url = self.source.asset_url(version, self.filename(tag, version))
        label = self.asset_versions.get(version, version)
        if isinstance(template, BinaryTemplate):
            layout = template.layout(label)
            commands = template.commands
            root = "payload"
        else:
            layout = None
            commands = template.commands_for(version)
            root = template.root.replace("{version}", label)
        executables = {
            name: name + ".exe" if tag.startswith("win") else name for name in commands
        }
        return Target(
            tag,
            url,
            sha256(digest),
            root,
            executables,
            version,
            sha256(receipt) if receipt is not None else None,
            layout,
        )

    def resolve(
        self, tag: str, release: Release, expected: str | None = None
    ) -> Target:
        filename = self.filename(tag, release.version)
        return self.target(tag, release.version, release.digest(filename, expected))

    def read_lock(self, tag: str, file: Path) -> Target:
        """Reject foreign locks, ambiguous JSON and URL or platform overrides."""
        if not private(file.absolute()).is_file():
            raise ValueError(f"Missing SDK lock at {file}")
        with file.open("rb") as stream:
            doc = json.loads(bounded(stream, 16384), object_pairs_hook=_unique)
        if not isinstance(doc, dict) or not all(
            isinstance(v, str) for v in doc.values()
        ):
            raise ValueError("Invalid SDK lock")
        target = self.target(
            tag,
            doc.get("version", ""),
            doc.get("sha256", ""),
            doc.get("receipt_sha256", ""),
        )
        if doc != target.lock():
            raise ValueError("SDK lock does not match this platform and release policy")
        return target


def _unique(items: list[tuple[str, object]]) -> dict[str, object]:
    doc = dict(items)
    if len(doc) != len(items):
        raise ValueError("Duplicate key in SDK lock")
    return doc
