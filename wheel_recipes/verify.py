"""Verify without importing a recipe, installing the wheel or following its URLs."""

import io
import json
import subprocess
import tempfile
import zipfile
from pathlib import Path
from typing import IO, Any

from . import SDK, Asset, LicenseSection, Package, Pin, filename, require
from .build import render
from .sdk import MAX_ENTRIES, MAX_OUTPUT, copy_hash, render_sdk
from .sources import (
    MAX_ARCHIVE,
    MAX_EVIDENCE,
    MAX_WHEEL,
    check,
    digest,
    local,
    lookup,
)


def verify_signature(
    checksums: bytes | None,
    signature: bytes | None,
    identity: str,
    release: str,
    trusted_root: Path | None,
    package: Package,
    asset: Asset,
) -> str:
    if not checksums or not signature:
        raise ValueError("The wheel has no signed checksum list")
    # A reusable workflow identity alone can be shared by unrelated repositories.
    require(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+@v?[0-9.]+", release, "GitHub release")
    repo, tag = release.split("@")
    if tag.removeprefix("v") != package.version:
        raise ValueError("Unexpected upstream version")
    base = f"https://github.com/{repo}/releases/download/{tag}/"
    for source in (asset, package.checksums, package.signature):
        if source is None or source.url != base + filename(source.url):
            raise ValueError("Unexpected upstream release URL")
    # Identity and trusted roots must come from the caller, never from the wheel.
    with tempfile.TemporaryDirectory() as temp:
        directory = Path(temp)
        sums = directory / "checksums.txt"
        bundle = directory / "bundle.json"
        sums.write_bytes(checksums)
        bundle.write_bytes(signature)
        args = [
            "cosign",
            "verify-blob",
            "--bundle",
            str(bundle),
            "--certificate-identity",
            identity,
            "--certificate-oidc-issuer",
            "https://token.actions.githubusercontent.com",
            "--certificate-github-workflow-repository",
            repo,
            "--certificate-github-workflow-ref",
            f"refs/tags/{tag}",
        ]
        if trusted_root:
            args.extend(["--trusted-root", str(trusted_root)])
        subprocess.run([*args, str(sums)], check=True, timeout=90)
    return lookup(checksums, filename(asset.url))


def read_evidence(
    stream: IO[bytes], stem: str, limit: int = 10
) -> tuple[dict[str, Any], bytes | None, bytes | None]:
    with zipfile.ZipFile(stream) as z:
        names = z.namelist()
        if len(names) > limit or len(names) != len(set(names)):
            raise ValueError("Unexpected or duplicate wheel entries")

        def read(name: str) -> bytes | None:
            path = f"{stem}.dist-info/{name}"
            if path not in names:
                return None
            info = z.getinfo(path)
            if (
                info.compress_type != zipfile.ZIP_STORED
                or info.file_size > MAX_EVIDENCE
            ):
                raise ValueError("Unexpected evidence format")
            return z.read(info)

        raw = read("upstream.json")
        if not raw:
            raise ValueError("Missing upstream.json")
        doc = json.loads(raw)
        if not isinstance(doc, dict):
            raise ValueError("Invalid upstream.json")
        return doc, read("upstream.sha256"), read("upstream.sigstore.json")


def verify_sdk(
    wheel: Path,
    archive: Path,
    stem: str,
    profile: str,
    sha256: str | None,
    readme: str | None,
) -> str:
    if not sha256:
        raise ValueError("SDK verification requires --sha256")
    with wheel.open("rb") as f:
        actual, _ = copy_hash(f, None, MAX_OUTPUT)
        doc, _, _ = read_evidence(f, stem, MAX_ENTRIES + 20)
    if doc["schema"] not in (2, 4):
        raise ValueError("Expected SDK wheel")
    sdk = SDK(**doc["sdk"])
    if sdk.profile != profile or filename(sdk.url) != archive.name:
        raise ValueError("SDK profile or archive filename mismatch")
    if sdk.sha256 != sha256:
        raise ValueError("SDK SHA-256 differs from the external reference")
    tag = doc["platform"]
    package = Package(
        doc["package"],
        doc["version"],
        doc["license"],
        {tag: sdk},
        revision=doc["revision"],
        readme=readme if readme is not None else doc.get("readme"),
        runtime=doc["runtime"] if doc["schema"] == 4 else None,
    )
    with tempfile.TemporaryFile() as output:
        name, expected = render_sdk(package, tag, archive.parent, output)
    if name != wheel.name or actual.hex() != expected:
        raise ValueError("SDK wheel differs from the canonical reconstruction")
    return expected


def verify(
    wheel: Path,
    archive: Path,
    binary: str | None = None,
    *,
    sdk: str | None = None,
    readme: str | None = None,
    sha256: str | None = None,
    checksums: Path | None = None,
    identity: str | None = None,
    release: str | None = None,
    trusted_root: Path | None = None,
) -> str:
    if (binary is None) == (sdk is None):
        raise ValueError("Choose exactly one of --binary or --sdk")
    if sum(value is not None for value in (sha256, checksums, identity)) != 1:
        raise ValueError("Choose exactly one independent trust source")
    if (trusted_root is not None or release is not None) and not identity:
        raise ValueError("--trusted-root and --release require --identity")
    stem, sep, _ = wheel.name.partition("-py3-none-")
    if not sep or not wheel.name.endswith(".whl"):
        raise ValueError("Invalid wheel filename")
    if sdk is not None:
        return verify_sdk(wheel, archive, stem, sdk, sha256, readme)
    data = local(wheel, MAX_WHEEL)
    doc, sums, signature = read_evidence(io.BytesIO(data), stem)
    if doc["schema"] not in (1, 3):
        raise ValueError("Unknown schema")
    if binary is None or doc["binary"]["member"] != binary:
        raise ValueError("Unexpected executable path")
    license_file = doc["license_file"]
    asset = Asset(
        doc["archive"]["url"],
        binary,
        license_file["member"],
        doc["archive"]["sha256"],
        license_section=LicenseSection(**license_file["section"])
        if "section" in license_file
        else None,
    )
    if filename(asset.url) != archive.name:
        raise ValueError("Archive filename mismatch")
    tag = doc["platform"]
    package = Package(
        doc["package"],
        doc["version"],
        doc["license"],
        {tag: asset},
        checksums=Pin(**doc["checksums"]) if doc["checksums"] else None,
        signature=Pin(**doc["signature"]) if doc["signature"] else None,
        revision=doc["revision"],
        readme=readme if readme is not None else doc.get("readme"),
        runtime=doc["runtime"] if doc["schema"] == 3 else None,
    )
    if identity is not None:
        if not identity or not release:
            raise ValueError("Specify --identity and --release OWNER/REPO@TAG together")
        sha256 = verify_signature(
            sums, signature, identity, release, trusted_root, package, asset
        )
    elif checksums is not None:
        independent = local(checksums, MAX_EVIDENCE)
        if sums is not None and sums != independent:
            raise ValueError("Bundled checksum list differs from the external one")
        sha256 = lookup(independent, archive.name)

    if sha256 is None:
        raise ValueError("Missing trusted SHA-256")
    original = local(archive, MAX_ARCHIVE)
    check(original, sha256, archive.name)
    # Rebuild from the authenticated archive. This also rejects injected .pth files,
    # dependencies, launchers, changed permissions, altered RECORD and extra ZIP data.
    expected_name, expected = render(package, tag, original, sums, signature)
    if expected_name != wheel.name or data != expected:
        raise ValueError("Wheel differs from the canonical reconstruction")
    return digest(data)
