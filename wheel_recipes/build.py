"""Produce deterministic wheels for single executables and toolchains."""

import json
from collections.abc import Iterator, Sequence
from dataclasses import asdict, replace
from pathlib import Path

from . import SDK, Asset, Package, filename
from .archives import tar_reader
from .downloader import render_downloader
from .platforms import native_tag
from .runtime import description, runtime_files, upstream_link
from .sdk import build_sdk
from .sources import (
    MAX_ARCHIVE,
    MAX_EVIDENCE,
    archive_pin,
    check,
    digest,
    fetch,
    members,
)
from .wheel import pack


def render(
    package: Package,
    platform: str,
    archive: bytes,
    checksums: bytes | None,
    signature: bytes | None,
) -> tuple[str, bytes]:
    """Build and verify share a single, deterministic serialization."""
    asset = package.targets[platform]
    if not isinstance(asset, Asset):
        raise ValueError("Expected a single executable")
    for pin, data in ((package.checksums, checksums), (package.signature, signature)):
        if (pin is None) != (data is None):
            raise ValueError("Incomplete upstream evidence")
        if pin is not None and data is not None:
            check(data, pin.sha256, pin.url)
    pin = archive_pin(asset, checksums)
    check(archive, pin.sha256, pin.url)
    binary, license_data = members(asset, archive)
    stem = package.name.replace("-", "_") + "-" + package.wheel_version
    info = stem + ".dist-info"
    tag = "py3-none-" + platform
    command = f"{stem}.data/scripts/{asset.command}"
    if package.runtime:
        command = (
            f"{stem}.data/data/share/wheel-recipes/{package.name}/bin/{asset.command}"
        )

    license_file: dict[str, object] = {
        "member": asset.license_file,
        "sha256": digest(license_data),
    }
    if asset.license_section is not None:
        license_file["section"] = asdict(asset.license_section)

    manifest = {
        "schema": 1,
        "package": package.name,
        "version": package.version,
        "revision": package.revision,
        "platform": platform,
        "license": package.license,
        "archive": asdict(pin),
        "binary": {"member": asset.binary, "sha256": digest(binary)},
        "license_file": license_file,
        "checksums": asdict(package.checksums)
        if package.checksums is not None
        else None,
        "signature": asdict(package.signature)
        if package.signature is not None
        else None,
    }
    if package.runtime:
        manifest.update(schema=5, runtime=package.runtime.manifest())
    if package.readme is not None:
        manifest["readme"] = package.readme
    if package.release_url is not None:
        manifest["release_url"] = package.release_url
    metadata = (
        f"Metadata-Version: 2.4\nName: {package.name}\nVersion: {package.wheel_version}\n"
        f"Summary: Unofficial binary distribution of {asset.command}\n"
        f"License-Expression: {package.license}\nLicense-File: LICENSE\n"
        + upstream_link(package, pin.url)
    )
    metadata += (
        description(package)
        if package.runtime or package.readme
        else (
            "Description-Content-Type: text/markdown\n\n"
            "Unofficial redistribution. Verify the archive and its contents independently.\n\n"
            "Each wheel includes a platform-specific `upstream.json` in its "
            "`.dist-info` directory with source URLs, member paths and SHA-256 digests.\n"
        )
    )
    files = {
        command: binary,
        **runtime_files(package, platform, info),
        f"{info}/licenses/LICENSE": license_data,
        f"{info}/METADATA": metadata.encode(),
        f"{info}/WHEEL": (
            "Wheel-Version: 1.0\nGenerator: wheel-recipes/1\nRoot-Is-Purelib: false\n"
            f"Tag: {tag}\n"
        ).encode(),
        f"{info}/upstream.json": (
            json.dumps(manifest, indent=2, sort_keys=True) + "\n"
        ).encode(),
    }
    if checksums is not None:
        files[f"{info}/upstream.sha256"] = checksums
    if signature is not None:
        files[f"{info}/upstream.sigstore.json"] = signature
    return f"{stem}-{tag}.whl", pack(files, info, command)


def native_package(package: Package, selector: str) -> Package:
    """Bind one upstream archive to the running interpreter's local platform."""
    if selector not in package.archives:
        raise ValueError(f"Unknown archive selector: {selector}")
    tag = native_tag(selector)
    return replace(
        package,
        targets={tag: package.archives[selector]},
        archives={},
        local_only=True,
        downloader=None,
    )


def build(
    package: Package, platforms: Sequence[str], directory: Path | None, output: Path
) -> Iterator[tuple[Path, str]]:
    if list(platforms) == ["any"]:
        name, wheel = render_downloader(package)
        output.mkdir(parents=True, exist_ok=True)
        with (output / name).open("xb") as file:
            file.write(wheel)
        yield output / name, digest(wheel)
        return
    if any(tag in package.archives for tag in platforms):
        raise ValueError("Use fetch --platform or build --native for an archive")
    if not platforms or any(tag not in package.targets for tag in platforms):
        raise ValueError(f"Choose from: {', '.join(package.targets)}")
    # Check only the requested targets before fetching any large release files.
    for tag in platforms:
        name = filename(package.targets[tag].url)
        if not name.endswith(".zip"):
            tar_reader(name)
    checksums = (
        fetch(package.checksums, directory, MAX_EVIDENCE) if package.checksums else None
    )
    signature = (
        fetch(package.signature, directory, MAX_EVIDENCE) if package.signature else None
    )
    output.mkdir(parents=True, exist_ok=True)
    for tag in platforms:
        target = package.targets[tag]
        if isinstance(target, SDK):
            yield build_sdk(package, tag, directory, output)
            continue
        pin = archive_pin(target, checksums)
        archive = fetch(pin, directory, MAX_ARCHIVE)
        name, wheel = render(package, tag, archive, checksums, signature)
        with (output / name).open("xb") as file:
            file.write(wheel)
        yield output / name, digest(wheel)
