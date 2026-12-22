"""Atomic version selection and offline reuse inside a private virtual environment."""

from __future__ import annotations

import os
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from ._download import Target, check_installation, install, install_lock, private
from ._manager import Manager
from ._progress import Progress
from ._releases import exact_version, sha256
from ._sdk_tree import bounded


@dataclass(frozen=True)
class Selection:
    manager: Manager
    tag: str
    root: Path

    @property
    def versions(self) -> Path:
        return private(self.root / "versions")

    def directory(self, version: str) -> Path:
        return private(self.versions / exact_version(version))

    def folder(self, target: Target) -> Path:
        return private(self.directory(target.version) / "tree")

    def active(self) -> str | None:
        path = private(self.root / "active")
        if not path.exists():
            return None
        if not path.is_file():
            raise ValueError("Invalid SDK selector")
        with path.open("rb") as stream:
            value = bounded(stream, 128).decode("ascii")
        return exact_version(value.removesuffix("\n"))

    def read(self, version: str) -> Target:
        directory = self.directory(version)
        if not directory.is_dir():
            raise ValueError(f"SDK {version} is not installed")
        target = self.manager.read_lock(self.tag, directory / "lock.json")
        if target.version != version or not self.folder(target).is_dir():
            raise ValueError("SDK lock does not match the installation")
        return target

    def current(self) -> Target:
        version = self.active()
        if version is None:
            raise ValueError("No SDK selected. Run use stable or use VERSION.")
        return self.read(version)

    def installed(self) -> list[str]:
        if not self.versions.exists():
            return []
        return sorted(
            self.read(path.name).version
            for path in self.versions.iterdir()
            if not path.name.startswith(".")
        )

    def _activate(self, target: Target) -> None:
        path = private(self.root / "active")
        with tempfile.TemporaryDirectory(dir=self.root, prefix=".select-") as work:
            pending = Path(work) / "active"
            pending.write_bytes((target.version + "\n").encode("ascii"))
            pending.replace(path)

    def use(
        self,
        selector: str,
        progress: Progress,
        *,
        archive: Path | None = None,
        expected: str | None = None,
        locked: Target | None = None,
        first_use: bool = False,
    ) -> Target:
        """Keep the previous selection until the new SDK passes verification."""
        if locked is not None and (locked.version != selector or expected is not None):
            raise ValueError("An SDK lock supplies both the version and the SHA-256")
        if selector != "stable":
            exact_version(selector)
        if expected is not None:
            sha256(expected)
        self.versions.mkdir(mode=0o700, parents=True, exist_ok=True)
        with install_lock(self.versions):
            if first_use:
                active = self.active()
                if active is not None:
                    return self.read(active)
                if self.installed():
                    raise ValueError(
                        "Missing SDK selector. Choose an installed version with use VERSION."
                    )
            proposed = self._resolve(selector, archive, expected, locked, progress)
            path = self.directory(proposed.version)
            if path.exists():
                if archive is not None:
                    raise ValueError("SDK already installed. Use check to verify it.")
                target = self.read(proposed.version)
                if proposed.sha256 != target.sha256 or (
                    proposed.receipt_sha256 is not None and proposed != target
                ):
                    raise ValueError(
                        "The installed SDK differs from the requested lock or upstream SHA-256"
                    )
            else:
                target = install(
                    proposed,
                    path,
                    self.manager.redirect_hosts,
                    archive,
                    progress,
                    cache=self.root / "cache" / "downloads",
                )
            check_installation(self.folder(target), target, None, progress)
            self._activate(target)
            return target

    def _resolve(
        self,
        selector: str,
        archive: Path | None,
        expected: str | None,
        locked: Target | None,
        progress: Progress,
    ) -> Target:
        if locked is not None:
            return locked
        if selector != "stable":
            if self.directory(selector).exists():
                cached = self.read(selector)
                if expected is not None and cached.sha256 != expected:
                    raise ValueError("Expected and installed archive SHA-256 disagree")
                return cached
            if archive is not None and expected is not None:
                return self.manager.target(self.tag, selector, expected)
        progress.update("Resolving upstream release")
        release = self.manager.source.resolve(selector)
        return self.manager.resolve(self.tag, release, expected)

    def launch_target(self, command: str, progress: Progress) -> Target:
        if command not in self.manager.targets[self.tag].commands:
            raise ValueError(f"{command} is unavailable for {self.tag}")
        if self.active() is None:
            target = self.use("stable", progress, first_use=True)
        else:
            target = self.current()
        if command not in target.executables:
            raise ValueError(f"{command} is unavailable for SDK {target.version}")
        full = os.environ.get("VENV_RECIPES_VERIFY_SDK") == "1"
        check_installation(
            self.folder(target), target, None if full else command, progress
        )
        return target

    def check(
        self,
        progress: Progress,
        locked: Target | None = None,
        workers: int | None = None,
    ) -> Target:
        target = self.current()
        if locked is not None and locked != target:
            raise ValueError("Selected SDK does not match the supplied lock")
        check_installation(self.folder(target), target, None, progress, workers)
        return target

    def remove(self, version: str, apply: bool) -> None:
        path = self.directory(version)
        if not self.versions.is_dir():
            raise ValueError("No SDKs installed")
        with install_lock(self.versions):
            self.read(version)
            if self.active() == version:
                raise ValueError(
                    "Select another SDK before removing the active version"
                )
            if not apply:
                print("Preview only. Use --apply to delete.")
            print(path)
            if apply:
                shutil.rmtree(path)

    def list_versions(self, installed: bool, all_releases: bool) -> None:
        selected = self.active()
        cached = self.installed()
        if installed:
            for version in cached:
                print(version, "*" if version == selected else "")
            return
        latest = self.manager.source.resolve("stable")
        for release in self.manager.source.releases():
            if release.prerelease and not all_releases:
                continue
            version = release.version
            name = self.manager.filename(self.tag, version)
            flags = []
            if release.prerelease:
                flags.append("prerelease")
            elif version == latest.version:
                flags.append("latest stable")
            if version == selected:
                flags.append("active")
            elif version in cached:
                flags.append("installed")
            if name not in release.assets:
                flags.append("no archive for this host")
            elif release.assets[name] is None:
                flags.append("requires --sha256")
            print(version, *flags, sep="\t")
