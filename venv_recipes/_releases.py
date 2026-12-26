"""Discover releases over HTTPS. Only reviewed providers construct request URLs."""

from __future__ import annotations

import io
import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, replace
from functools import cached_property
from typing import Iterator
from urllib.parse import urlsplit

from ._sdk_tree import MIB, bounded
from ._transfer import Redirects, download, retry

# Preserve upstream spelling. A tag such as 1.09 is distinct from 1.9.
_NUMERIC = r"[0-9]{1,9}"
_STABLE = rf"{_NUMERIC}(?:\.{_NUMERIC}){{0,3}}"
_VERSION = rf"{_STABLE}(?:-[a-zA-Z0-9][a-zA-Z0-9.-]{{0,39}}|(?:rc|beta){_NUMERIC})?"
_FILE = r"[a-zA-Z0-9][a-zA-Z0-9._+-]*"
_REPO = r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9][A-Za-z0-9._-]*"
PAGE_SIZE = 50
MAX_PAGES = 40


def _parse_version(tag: object, prefix: str = "") -> str | None:
    """An upstream tag can be unrelated to the project. Preserve exact spellings."""
    if not isinstance(tag, str) or not tag.startswith(prefix):
        return None
    version = tag.removeprefix(prefix)
    if not re.fullmatch(_VERSION, version) or version.endswith("."):
        return None
    return version


def exact_version(version: str) -> str:
    if _parse_version(version) is None:
        raise ValueError("Expected an exact upstream version")
    return version


def is_asset_name(name: str) -> bool:
    return re.fullmatch(_FILE, name) is not None


def sha256(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch("[a-f0-9]{64}", value):
        raise ValueError("Expected a lowercase SHA-256 digest")
    return value


def _unique(items: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(items)
    if len(result) != len(items):
        raise ValueError("Duplicate key in release metadata")
    return result


def _metadata(url: str, accept: str = "application/json") -> object:
    if os.environ.get("VENV_RECIPES_OFFLINE") == "1":
        raise ValueError(
            "Cannot discover releases in offline mode. Use an installed version or an SDK lock."
        )
    request = urllib.request.Request(
        url, headers={"Accept": accept, "User-Agent": "venv-recipes"}
    )
    opener = urllib.request.build_opener(Redirects({urlsplit(url).netloc}))

    def get_page() -> bytes:
        with opener.open(request, timeout=30) as response:
            if response.geturl() != url:
                raise ValueError("Unexpected release metadata redirect")
            return bounded(response, 8 * MIB)

    try:
        return json.loads(retry(get_page), object_pairs_hook=_unique)
    except urllib.error.HTTPError as error:
        if error.code == 404:
            raise ValueError("Upstream release not found") from error
        if error.code in (403, 429):
            raise ValueError(
                "Release API refused the request. Check the rate limit or use an SDK lock."
            ) from error
        raise ValueError(f"Release API returned HTTP {error.code}") from error


def _checksums(data: bytes) -> dict[str, str]:
    """Parse SHA-256 lines. Authentication of an OpenPGP signature is separate."""
    entries: dict[str, str] = {}
    lines = data.decode("utf-8").splitlines()
    header = "-----BEGIN PGP SIGNED MESSAGE-----"
    signature = "-----BEGIN PGP SIGNATURE-----"
    end = "-----END PGP SIGNATURE-----"
    if any(marker in lines for marker in (header, signature, end)):
        if (
            lines[0] != header
            or lines[-1] != end
            or any(lines.count(marker) != 1 for marker in (header, signature, end))
            or "" not in lines[: lines.index(signature)]
        ):
            raise ValueError("Invalid cleartext checksum list")
        lines = lines[lines.index("") + 1 : lines.index(signature)]
    for line in lines:
        match = re.fullmatch(rf"([0-9a-fA-F]{{64}}) [ *]({_FILE})", line)
        if match:
            name = match[2]
            if name in entries:
                raise ValueError("Duplicate entry in the release checksum list")
            entries[name] = match[1].lower()
    if not entries:
        raise ValueError("Empty release checksum list")
    return entries


@dataclass(frozen=True)
class Release:
    version: str
    prerelease: bool
    assets: dict[str, str | None]
    checksums: dict[str, str] | None = None

    def digest(self, filename: str, expected: str | None = None) -> str:
        if filename not in self.assets:
            raise ValueError(f"No upstream asset named {filename} for {self.version}")
        published = self.assets[filename]
        if self.checksums is not None:
            listed = self.checksums.get(filename)
            if listed is None or (published is not None and published != listed):
                raise ValueError("Release asset and checksum list disagree")
            published = listed
        if expected is not None:
            sha256(expected)
            if published is not None and published != expected:
                raise ValueError("Expected and published archive SHA-256 disagree")
            return expected
        if published is None:
            raise ValueError(
                f"No published SHA-256 for {filename}. Supply an independent --sha256."
            )
        return sha256(published)


@dataclass(frozen=True)
class GitHubReleases:
    """Use the project's latest stable designation and exact release asset names."""

    repository: str
    tag_prefix: str = "v"
    checksums: str | None = None

    def __post_init__(self) -> None:
        if not re.fullmatch(_REPO, self.repository) or self.repository.endswith("."):
            raise ValueError("Invalid GitHub repository")
        if not re.fullmatch("[A-Za-z0-9_-]*", self.tag_prefix):
            raise ValueError("Invalid GitHub tag prefix")
        if self.checksums is not None and (
            self.checksums.count("{version}") > 1
            or not is_asset_name(self.checksums.replace("{version}", "1"))
        ):
            raise ValueError("Invalid release checksum filename")

    @property
    def url(self) -> str:
        return f"https://github.com/{self.repository}/releases"

    def asset_url(self, version: str, filename: str) -> str:
        if not is_asset_name(filename):
            raise ValueError("Invalid upstream asset name")
        return (
            f"{self.url}/download/{self.tag_prefix}{exact_version(version)}/{filename}"
        )

    def _read(self, endpoint: str) -> object:
        url = f"https://api.github.com/repos/{self.repository}/releases{endpoint}"
        return _metadata(url, "application/vnd.github+json")

    def _parse(self, item: object) -> Release | None:
        if not isinstance(item, dict) or type(item.get("draft")) is not bool:
            raise ValueError("Invalid release metadata")
        if item["draft"]:
            return None
        version = _parse_version(item.get("tag_name"), self.tag_prefix)
        if version is None:
            return None
        prerelease, assets = item.get("prerelease"), item.get("assets")
        if type(prerelease) is not bool or not isinstance(assets, list):
            raise ValueError("Invalid upstream release")
        digests: dict[str, str | None] = {}
        for asset in assets:
            if not isinstance(asset, dict) or not isinstance(asset.get("name"), str):
                raise ValueError("Invalid asset metadata")
            name = asset["name"]
            if asset.get("state") != "uploaded" or not is_asset_name(name):
                continue
            if name in digests or asset.get("browser_download_url") != self.asset_url(
                version, name
            ):
                raise ValueError("Duplicate or unexpected release asset URL")
            digest = asset.get("digest")
            if digest is not None:
                if not isinstance(digest, str) or not digest.startswith("sha256:"):
                    raise ValueError("Unsupported release asset digest")
                digest = sha256(digest[7:])
            digests[name] = digest
        return Release(
            version, prerelease or not re.fullmatch(_STABLE, version), digests
        )

    def _metadata_for(self, selector: str) -> Release:
        latest = selector == "stable"
        path = (
            "/latest" if latest else f"/tags/{self.tag_prefix}{exact_version(selector)}"
        )
        release = self._parse(self._read(path))
        if (
            release is None
            or (latest and release.prerelease)
            or (not latest and release.version != selector)
        ):
            raise ValueError("Upstream did not return the requested release")
        return release

    def latest_version(self) -> str:
        """Listing only needs the release designation, never a checksum download."""
        return self._metadata_for("stable").version

    def resolve(self, selector: str) -> Release:
        release = self._metadata_for(selector)
        if self.checksums:
            name = self.checksums.replace("{version}", release.version)
            checksum_pin = release.assets.get(name)
            if checksum_pin is None:
                # A historical release without hashes requires a separate pin.
                if selector == "stable" or any(release.assets.values()):
                    raise ValueError("Missing release checksum list or its SHA-256")
                return release
            with io.BytesIO() as data:
                download(
                    self.asset_url(release.version, name),
                    checksum_pin,
                    data,
                    MIB,
                    Redirects({"github.com", "release-assets.githubusercontent.com"}),
                    30,
                )
                return Release(
                    release.version,
                    release.prerelease,
                    release.assets,
                    _checksums(data.getvalue()),
                )
        return release

    def releases(self) -> Iterator[Release]:
        seen = set()
        for page in range(1, MAX_PAGES + 1):
            items = self._read(f"?per_page={PAGE_SIZE}&page={page}")
            if not isinstance(items, list) or len(items) > PAGE_SIZE:
                raise ValueError("Invalid release listing")
            for item in items:
                release = self._parse(item)
                if release is not None and release.version not in seen:
                    seen.add(release.version)
                    yield release
            if len(items) < PAGE_SIZE:
                return
        raise ValueError("Release listing exceeded the configured safety limit")


@dataclass(frozen=True)
class JSONReleases:
    """An HTTPS array of version records with stable flags and archive metadata."""

    url: str
    index: str
    tag_prefix: str = ""

    def __post_init__(self) -> None:
        for location in (self.url, self.index):
            parts = urlsplit(location)
            if (
                parts.scheme != "https"
                or not re.fullmatch(r"[a-z0-9]+(?:[.-][a-z0-9]+)*", parts.netloc)
                or parts.fragment
                or not re.fullmatch(r"/[A-Za-z0-9._/-]*", parts.path)
                or any(item in (".", "..") for item in parts.path.split("/"))
                or not re.fullmatch(r"[A-Za-z0-9_&=.-]*", parts.query)
                or not location.startswith("https://")
                or not location.isascii()
                or not location.isprintable()
            ):
                raise ValueError("Invalid release catalog URL")
        if not self.url.endswith("/") or "?" in self.url:
            raise ValueError("Expected an HTTPS archive directory")
        if not re.fullmatch("[a-zA-Z0-9_-]*", self.tag_prefix):
            raise ValueError("Invalid release prefix")

    def asset_url(self, version: str, filename: str) -> str:
        prefix = self.tag_prefix + exact_version(version) + "."
        if not is_asset_name(filename) or not filename.startswith(prefix):
            raise ValueError("Invalid catalog asset name for this version")
        return self.url + filename

    @cached_property
    def _catalog(self) -> dict[str, Release]:
        # Listing and stable selection share a snapshot for this provider instance.
        data = _metadata(self.index)
        if not isinstance(data, list) or not data or len(data) > 10000:
            raise ValueError("Invalid release catalog")
        result: dict[str, Release] = {}
        for record in data:
            if (
                not isinstance(record, dict)
                or not isinstance(record.get("version"), str)
                or type(record.get("stable")) is not bool
                or not isinstance(record.get("files"), list)
            ):
                raise ValueError("Invalid catalog release")
            version = _parse_version(record["version"], self.tag_prefix)
            if version is None:
                continue
            if version in result:
                raise ValueError("Duplicate catalog version")
            assets = self._archive_digests(version, record["files"])
            preview = not record["stable"] or not re.fullmatch(_STABLE, version)
            result[version] = Release(version, preview, assets)
        return result

    def _archive_digests(
        self, version: str, files: list[object]
    ) -> dict[str, str | None]:
        assets: dict[str, str | None] = {}
        for item in files:
            if not isinstance(item, dict):
                raise ValueError("Invalid catalog file")
            if item.get("kind") != "archive":
                continue
            name = item.get("filename")
            if (
                not isinstance(name, str)
                or name in assets
                or item.get("version") != self.tag_prefix + version
            ):
                raise ValueError("Duplicate or unexpected catalog asset")
            url = self.asset_url(version, name)
            if item.get("url", url) != url:
                raise ValueError("Unexpected catalog asset URL")
            digest = item.get("sha256")
            assets[name] = None if digest in (None, "") else sha256(digest)
        return assets

    def releases(self) -> Iterator[Release]:
        for version in self._catalog:
            yield self.resolve(version)

    def latest_version(self) -> str:
        stable: dict[tuple[int, ...], str] = {}
        for item in self._catalog.values():
            if item.prerelease:
                continue
            series = tuple(map(int, item.version.split(".")))
            if series in stable:
                raise ValueError("Ambiguous numeric versions in release catalog")
            stable[series] = item.version
        if not stable:
            raise ValueError("No stable release in the catalog")
        return stable[max(stable)]

    def resolve(self, selector: str) -> Release:
        """Share one metadata request. Each caller owns its returned asset map."""
        version = (
            self.latest_version() if selector == "stable" else exact_version(selector)
        )
        release = self._catalog.get(version)
        if release is None:
            raise ValueError("Upstream release not found")
        return replace(release, assets=release.assets.copy())
