"""Discover releases over HTTPS. Only reviewed providers construct request URLs."""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from http.client import HTTPMessage
from typing import IO, Iterator
from urllib.parse import urlsplit

from ._sdk_tree import MIB, bounded

_NUMERIC = r"(?:0|[1-9][0-9]{0,8})"
_STABLE = rf"{_NUMERIC}(?:\.{_NUMERIC}){{1,3}}"
_VERSION = rf"{_STABLE}(?:-[a-zA-Z0-9][a-zA-Z0-9.-]{{0,39}})?"
_REPO = r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9][A-Za-z0-9._-]*"
MAX_PAGES = 20


def exact_version(version: str) -> str:
    if (
        not isinstance(version, str)
        or not re.fullmatch(_VERSION, version)
        or version.endswith(".")
    ):
        raise ValueError("Expected an exact upstream version")
    return version


def sha256(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch("[a-f0-9]{64}", value):
        raise ValueError("Expected a lowercase SHA-256 digest")
    return value


class Redirects(urllib.request.HTTPRedirectHandler):
    def __init__(self, hosts: set[str]) -> None:
        self.hosts = hosts

    def validate(self, url: str) -> None:
        parts = urlsplit(url)
        if parts.scheme != "https" or parts.netloc.lower() not in self.hosts:
            raise ValueError("Unapproved SDK download origin")

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: HTTPMessage,
        newurl: str,
    ) -> urllib.request.Request | None:
        self.validate(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


@dataclass(frozen=True)
class Release:
    version: str
    prerelease: bool
    assets: dict[str, str | None]

    def digest(self, filename: str, expected: str | None = None) -> str:
        if filename not in self.assets:
            raise ValueError(f"No upstream asset named {filename} for {self.version}")
        published = self.assets[filename]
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

    def __post_init__(self) -> None:
        if not re.fullmatch(_REPO, self.repository) or self.repository.endswith("."):
            raise ValueError("Invalid GitHub repository")
        if not re.fullmatch("[A-Za-z0-9_-]*", self.tag_prefix):
            raise ValueError("Invalid GitHub tag prefix")

    @property
    def url(self) -> str:
        return f"https://github.com/{self.repository}/releases"

    def asset_url(self, version: str, filename: str) -> str:
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._+-]*", filename):
            raise ValueError("Invalid upstream asset name")
        return (
            f"{self.url}/download/{self.tag_prefix}{exact_version(version)}/{filename}"
        )

    def _read(self, endpoint: str) -> object:
        if os.environ.get("VENV_RECIPES_OFFLINE") == "1":
            raise ValueError(
                "Cannot discover releases in offline mode. Use an installed version or an SDK lock."
            )
        url = f"https://api.github.com/repos/{self.repository}/releases{endpoint}"
        request = urllib.request.Request(
            url,
            headers={
                "Accept": "application/vnd.github+json",
                "User-Agent": "venv-recipes",
            },
        )
        opener = urllib.request.build_opener(Redirects({"api.github.com"}))
        try:
            with opener.open(request, timeout=30) as response:
                if response.geturl() != url:
                    raise ValueError("Unexpected release metadata redirect")
                return json.loads(bounded(response, 8 * MIB))
        except urllib.error.HTTPError as error:
            error.close()
            if error.code == 404:
                raise ValueError("Upstream release not found") from error
            if error.code in (403, 429):
                raise ValueError(
                    "Release API refused the request. Check the rate limit or use an SDK lock."
                ) from error
            raise ValueError(f"Release API returned HTTP {error.code}") from error

    def _parse(self, item: object) -> Release | None:
        if not isinstance(item, dict) or type(item.get("draft")) is not bool:
            raise ValueError("Invalid release metadata")
        tag = item.get("tag_name")
        if (
            item["draft"]
            or not isinstance(tag, str)
            or not tag.startswith(self.tag_prefix)
        ):
            return None
        version = tag.removeprefix(self.tag_prefix)
        if not re.fullmatch(_VERSION, version) or version.endswith("."):
            return None
        prerelease, assets = item.get("prerelease"), item.get("assets")
        if type(prerelease) is not bool or not isinstance(assets, list):
            raise ValueError("Invalid upstream release")
        digests: dict[str, str | None] = {}
        for asset in assets:
            if not isinstance(asset, dict) or not isinstance(asset.get("name"), str):
                raise ValueError("Invalid asset metadata")
            name = asset["name"]
            if asset.get("state") != "uploaded" or not re.fullmatch(
                r"[a-zA-Z0-9][a-zA-Z0-9._+-]*", name
            ):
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

    def resolve(self, selector: str) -> Release:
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

    def releases(self) -> Iterator[Release]:
        seen = set()
        for page in range(1, MAX_PAGES + 1):
            items = self._read(f"?per_page=100&page={page}")
            if not isinstance(items, list) or len(items) > 100:
                raise ValueError("Invalid release listing")
            for item in items:
                release = self._parse(item)
                if release is not None and release.version not in seen:
                    seen.add(release.version)
                    yield release
            if len(items) < 100:
                return
        raise ValueError("Release listing exceeded the configured safety limit")
