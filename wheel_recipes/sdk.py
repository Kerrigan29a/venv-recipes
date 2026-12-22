"""Streaming POSIX SDK wheels. Never extract a tar member to a filesystem path."""

import base64
import csv
import hashlib
import io
import json
import os
import posixpath
import tarfile
import tempfile
import unicodedata
import urllib.request
import zipfile
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path
from typing import IO

from . import SDK, Package, filename
from .archives import tar_reader
from .runtime import description, runtime_files
from .sources import MIB, Reader, bounded, tar_member

MAX_INPUT = 1024 * MIB
MAX_OUTPUT = 2 * 1024 * MIB
MAX_TREE = 6 * 1024 * MIB
MAX_ENTRIES = 60000


def copy_hash(source: Reader, dest: IO[bytes] | None, limit: int) -> tuple[bytes, int]:
    sha = hashlib.sha256()
    size = 0
    for data in iter(lambda: source.read(MIB), b""):
        size += len(data)
        if size > limit:
            raise ValueError("SDK size limit exceeded")
        sha.update(data)
        if dest is not None:
            dest.write(data)
    return sha.digest(), size


@contextmanager
def authenticated(
    sdk: SDK, directory: Path | None
) -> Generator[tarfile.TarFile, None, None]:
    """Use a private snapshot so the bytes read by tar are the ones hashed."""
    name = filename(sdk.url)
    with tempfile.TemporaryFile() as f:
        if directory is not None:
            with (directory / name).open("rb") as stream:
                sha, _ = copy_hash(stream, f, MAX_INPUT)
        else:
            with urllib.request.urlopen(sdk.url, timeout=120) as response:
                if not response.url.startswith("https://"):
                    raise ValueError("Expected an HTTPS response")
                sha, _ = copy_hash(response, f, MAX_INPUT)
        if sha.hex() != sdk.sha256:
            raise ValueError(f"SHA-256 mismatch: {name}")
        f.seek(0)
        decode = tar_reader(name)
        with (
            decode(f) as unpacked,
            tarfile.open(fileobj=unpacked, mode="r|", bufsize=65536) as tar,
        ):
            yield tar


def relative_path(root: str, path: str) -> str:
    parts = path.split("/")
    if (
        parts[0] != root
        or any(p in ("", ".", "..") for p in parts)
        or "\\" in path
        or ":" in path
        or not path.isprintable()
        or len(path) > 1024
    ):
        raise ValueError(f"Unsafe SDK path: {path!r}")
    return "/".join(parts[1:])


def launcher(name: str, profile: str, command: str) -> bytes:
    # Resolve links made by uv tool install, even when called outside the venv.
    script = """#!/bin/sh
set -eu
self=$0
while [ -L "$self" ]; do
    target=$(readlink "$self")
    case "$target" in
        /*) self=$target ;;
        *) self=$(dirname "$self")/$target ;;
    esac
done
prefix=$(CDPATH= cd -P "$(dirname "$self")/.." && pwd -P)
"""
    script += f'root="$prefix/share/wheel-recipes/{name}"\n'
    if profile == "go":
        script += """state="$prefix/var/wheel-recipes/go"
export GOROOT="$root" GOTOOLCHAIN=local
export GOPATH="${GOPATH:-$state/path}" GOCACHE="${GOCACHE:-$state/cache}"
export GOENV="${GOENV:-$state/env}" TEST_TELEMETRY_DIR="$state/telemetry"
"""
    else:
        script += """export LAKE_CACHE_DIR="${LAKE_CACHE_DIR-$prefix/var/wheel-recipes/lake}"
export ELAN_HOME="${ELAN_HOME:-$prefix/var/wheel-recipes/elan}"
"""
    script += f'exec "$root/bin/{command}" "$@"\n'
    return script.encode()


class Writer:
    """Write one file at a time and accumulate only the wheel inventory in RAM."""

    def __init__(self, wheel: zipfile.ZipFile) -> None:
        self.zip = wheel
        self.inventory = io.StringIO(newline="")
        self.csv = csv.writer(self.inventory)
        self.total = 0

    def add(
        self,
        path: str,
        source: Reader | bytes,
        executable: bool = False,
        compress: bool = True,
        record: bool = True,
    ) -> str:
        info = zipfile.ZipInfo(path, (1980, 1, 1, 0, 0, 0))
        info.create_system = 3
        info.external_attr = (0o100755 if executable else 0o100644) << 16
        if compress:
            info.compress_type = zipfile.ZIP_DEFLATED
        if isinstance(source, bytes):
            source = io.BytesIO(source)
        with self.zip.open(info, "w") as out:
            sha, size = copy_hash(source, out, MAX_TREE - self.total)
        self.total += size
        if self.zip.fp is None or self.zip.fp.tell() > MAX_OUTPUT:
            raise ValueError("SDK wheel too large")
        if record:
            encoded = base64.urlsafe_b64encode(sha).rstrip(b"=").decode()
            self.csv.writerow((path, "sha256=" + encoded, size))
        return sha.hex()

    def finish(self, info: str) -> None:
        path = f"{info}/RECORD"
        self.csv.writerow((path, "", ""))
        self.add(path, self.inventory.getvalue().encode(), record=False)


def write_tree(
    writer: Writer, tar: tarfile.TarFile, sdk: SDK, prefix: str
) -> tuple[dict[str, bytes], dict[str, str], int, int]:
    seen = set()
    links = {}
    files = {}
    licenses = {}
    for i, member in enumerate(tar):
        if i >= MAX_ENTRIES or member.offset_data + member.size > MAX_TREE:
            raise ValueError("SDK archive exceeds limits")
        path = relative_path(sdk.root, member.name)
        key = unicodedata.normalize("NFC", path).casefold()
        if key in seen:
            raise ValueError(f"Duplicate SDK path: {path}")
        seen.add(key)
        if member.isdir():
            continue
        if not path:
            raise ValueError("Expected a directory as SDK root")
        if member.issym() or member.islnk():
            dest = member.linkname
            if member.issym():
                dest = posixpath.join(posixpath.dirname(member.name), dest)
            links[path] = relative_path(sdk.root, posixpath.normpath(dest))
            continue
        if not member.isfile() or member.size < 0:
            raise ValueError(f"Unexpected SDK file type: {path}")
        executable = bool(member.mode & 0o111)
        with tar_member(tar, member) as member_stream:
            if path in ("LICENSE", "LICENSES", "PATENTS"):
                licenses[path] = bounded(member_stream, MIB)
                sha = writer.add(prefix + path, licenses[path], executable)
            else:
                sha = writer.add(prefix + path, member_stream, executable)
        files[path] = (executable, sha)

    # Wheel installers have no portable symlink support. Only copy files from
    # inside this verified archive, and reject cycles, directories and escapes.
    for path, target in links.items():
        chain = {path}
        while target in links:
            if target in chain or len(chain) > 40:
                raise ValueError("Invalid SDK link chain")
            chain.add(target)
            target = links[target]
        if target not in files:
            raise ValueError(f"Missing SDK link target: {target}")
        executable, sha = files[target]
        # zipfile cannot read and write a member at the same time.
        with tempfile.SpooledTemporaryFile(max_size=MIB) as copy:
            with writer.zip.open(prefix + target) as content:
                copy_hash(content, copy, MAX_TREE - writer.total)
            copy.seek(0)
            writer.add(prefix + path, copy, executable)
        files[path] = (executable, sha)

    if not licenses.get("LICENSE"):
        raise ValueError("Missing SDK license")
    commands = {}
    for cmd in sdk.commands:
        path = f"bin/{cmd}"
        if path not in files or not files[path][0]:
            raise ValueError(f"Missing executable SDK command: {cmd}")
        commands[cmd] = files[path][1]
    return licenses, commands, len(files), len(links)


def wheel_parts(package: Package, tag: str) -> tuple[str, str, str]:
    stem = package.name.replace("-", "_") + "-" + package.wheel_version
    wheel_tag = "py3-none-" + tag
    return stem, wheel_tag, f"{stem}-{wheel_tag}.whl"


def render_sdk(
    package: Package, tag: str, directory: Path | None, output: IO[bytes]
) -> tuple[str, str]:
    sdk = package.targets[tag]
    if not isinstance(sdk, SDK):
        raise ValueError("Expected an SDK")
    stem, wheel_tag, name = wheel_parts(package, tag)
    info = stem + ".dist-info"
    tree = f"{stem}.data/data/share/wheel-recipes/{package.name}/"
    with authenticated(sdk, directory) as tar, zipfile.ZipFile(output, "w") as wheel:
        writer = Writer(wheel)
        licenses, commands, count, links = write_tree(writer, tar, sdk, tree)
        if package.runtime:
            for path, content in runtime_files(package, tag, info).items():
                writer.add(path, content, compress=False)
        else:
            for cmd in sdk.commands:
                writer.add(
                    f"{stem}.data/scripts/{cmd}",
                    launcher(package.name, sdk.profile, cmd),
                    executable=True,
                    compress=False,
                )
        for license_name, content in licenses.items():
            writer.add(f"{info}/licenses/{license_name}", content)
        license_fields = "".join(f"License-File: {item}\n" for item in licenses)
        metadata = (
            f"Metadata-Version: 2.4\nName: {package.name}\nVersion: {package.wheel_version}\n"
            f"Summary: Unofficial {sdk.profile} toolchain for POSIX\n"
            f"License-Expression: {package.license}\n{license_fields}"
            f"Project-URL: Upstream archive, {sdk.url}\n"
        )
        metadata += (
            description(package)
            if package.runtime or package.readme
            else (
                "\nUnofficial redistribution with POSIX launchers. Verify against the original archive.\n"
            )
        )
        manifest = {
            "schema": 2,
            "package": package.name,
            "version": package.version,
            "revision": package.revision,
            "license": package.license,
            "platform": tag,
            "sdk": asdict(sdk),
            "files": count,
            "links_copied": links,
            "commands": commands,
        }
        if package.runtime:
            manifest.update(schema=4, runtime=package.runtime)
        if package.readme is not None:
            manifest["readme"] = package.readme
        writer.add(f"{info}/METADATA", metadata.encode())
        writer.add(
            f"{info}/WHEEL",
            (
                "Wheel-Version: 1.0\nGenerator: wheel-recipes/2\nRoot-Is-Purelib: false\n"
                f"Tag: {wheel_tag}\n"
            ).encode(),
        )
        writer.add(
            f"{info}/upstream.json",
            (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode(),
            compress=False,
        )
        writer.finish(info)
    output.seek(0)
    sha, _ = copy_hash(output, None, MAX_OUTPUT)
    return name, sha.hex()


def build_sdk(
    package: Package, tag: str, directory: Path | None, output: Path
) -> tuple[Path, str]:
    # Publish only a fully finished wheel, without replacing an existing one.
    _, _, name = wheel_parts(package, tag)
    if (output / name).exists():
        raise FileExistsError(f"Wheel already exists: {output / name}")
    with tempfile.TemporaryDirectory(dir=output) as temp:
        path = Path(temp) / "sdk.whl"
        with path.open("w+b") as f:
            name, sha = render_sdk(package, tag, directory, f)
        os.link(path, output / name)
    return output / name, sha
