"""Version-independent SDK policy shared by the generator and installed manager."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from pathlib import Path

from ._download import Target, host_key, private, select_host
from ._releases import GitHubReleases, Release, exact_version, sha256
from ._sdk_tree import bounded
from .archives import TAR_SUFFIXES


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
                or not re.fullmatch(
                    r"[a-zA-Z0-9][a-zA-Z0-9._+-]*", pattern.replace("{version}", "1")
                )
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
            if "-" in exact_version(version):
                raise ValueError("Specify a numeric release series for commands")

    def commands_for(self, version: str) -> tuple[str, ...]:
        def series(value: str) -> tuple[int, ...]:
            return tuple(map(int, exact_version(value).partition("-")[0].split(".")))

        return tuple(
            name
            for name in self.commands
            if name not in self.commands_since
            or series(version) >= series(self.commands_since[name])
        )

    def filename(self, version: str) -> str:
        return self.archive.replace("{version}", exact_version(version))


@dataclass(frozen=True)
class Manager:
    source: GitHubReleases
    targets: Mapping[str, SDKTemplate]
    redirect_hosts: tuple[str, ...] = ()
    asset_versions: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.source, GitHubReleases):
            raise ValueError("Unsupported release provider")
        if not isinstance(self.targets, Mapping) or not self.targets:
            raise ValueError("Expected SDK templates by platform")
        hosts = set()
        for tag, sdk in self.targets.items():
            if not isinstance(tag, str) or not isinstance(sdk, SDKTemplate):
                raise ValueError("Expected a platform tag and SDK template")
            host = host_key(tag)
            if host in hosts:
                raise ValueError(f"Ambiguous SDK selection for {host}")
            hosts.add(host)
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

    def filename(self, tag: str, version: str) -> str:
        return self.targets[tag].filename(self.asset_versions.get(version, version))

    def host(self) -> str:
        return select_host({host_key(tag): tag for tag in self.targets})

    def settings(self) -> dict[str, object]:
        return {
            "github_releases": asdict(self.source),
            "targets": {tag: asdict(sdk) for tag, sdk in self.targets.items()},
            "redirect_hosts": self.redirect_hosts,
            "asset_versions": self.asset_versions,
        }

    @classmethod
    def from_settings(cls, settings: str) -> Manager:
        doc = json.loads(settings)
        return cls(
            GitHubReleases(**doc["github_releases"]),
            {
                tag: SDKTemplate(
                    spec["archive"],
                    spec["root"],
                    tuple(spec["commands"]),
                    spec["commands_since"],
                )
                for tag, spec in doc["targets"].items()
            },
            tuple(doc["redirect_hosts"]),
            doc["asset_versions"],
        )

    def target(
        self, tag: str, version: str, digest: str, receipt: str | None = None
    ) -> Target:
        """Always reconstruct the download URL, paths and executable names locally."""
        template = self.targets[tag]
        url = self.source.asset_url(version, self.filename(tag, version))
        executables = {
            name: name + ".exe" if tag.startswith("win") else name
            for name in template.commands_for(version)
        }
        return Target(
            tag,
            url,
            sha256(digest),
            template.root.replace(
                "{version}", self.asset_versions.get(version, version)
            ),
            executables,
            version,
            sha256(receipt) if receipt is not None else None,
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
