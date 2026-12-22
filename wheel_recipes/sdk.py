"""Streaming SDK wheels. Never extract a member to a filesystem path."""

import base64
import csv
import io
import json
import os
import tempfile
import zipfile
from collections.abc import Generator
from contextlib import closing
from dataclasses import asdict
from pathlib import Path
from typing import IO

from . import SDK, Package, Pin, filename
from ._sdk_tree import (
    MAX_SDK,
    MAX_TREE,
    MIB,
    Entry,
    Reader,
    archive_entries,
    copy_hash,
    write_tree,
)
from .platforms import is_windows
from .runtime import description, runtime_files, upstream_link
from .sources import copy_pinned

MAX_OUTPUT = 2 * 1024 * MIB


def authenticated(sdk: SDK, directory: Path | None) -> Generator[Entry, None, None]:
    """Decode only a private snapshot after checking its full SHA-256."""
    name = filename(sdk.url)
    with tempfile.TemporaryFile() as f:
        copy_pinned(Pin(sdk.url, sdk.sha256), directory, f, MAX_SDK)
        f.seek(0)
        yield from archive_entries(name, f)


def launcher(name: str, command: str) -> bytes:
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

    def copy(self, path: str, target: str, executable: bool) -> None:
        # zipfile cannot read and write a member at the same time.
        with tempfile.SpooledTemporaryFile(max_size=MIB) as copy:
            with self.zip.open(target) as content:
                copy_hash(content, copy, MAX_TREE - self.total)
            copy.seek(0)
            self.add(path, copy, executable)

    def finish(self, info: str) -> None:
        path = f"{info}/RECORD"
        self.csv.writerow((path, "", ""))
        self.add(path, self.inventory.getvalue().encode(), record=False)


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
    with (
        closing(authenticated(sdk, directory)) as entries,
        zipfile.ZipFile(output, "w") as wheel,
    ):
        writer = Writer(wheel)
        licenses, commands, count, links = write_tree(
            writer,
            entries,
            sdk.root,
            dict(zip(sdk.commands, sdk.executables(tag), strict=True)),
            is_windows(tag),
            tree,
        )
        if package.runtime:
            for path, content in runtime_files(package, tag, info).items():
                writer.add(path, content, compress=False)
        else:
            for cmd in sdk.commands:
                writer.add(
                    f"{stem}.data/scripts/{cmd}",
                    launcher(package.name, cmd),
                    executable=True,
                    compress=False,
                )
        for license_name, content in licenses.items():
            writer.add(f"{info}/licenses/{license_name}", content)
        license_fields = "".join(f"License-File: {item}\n" for item in licenses)
        system = "Windows" if is_windows(tag) else "POSIX"
        metadata = (
            f"Metadata-Version: 2.4\nName: {package.name}\nVersion: {package.wheel_version}\n"
            f"Summary: Unofficial {sdk.commands[0]} toolchain for {system}\n"
            f"License-Expression: {package.license}\n{license_fields}"
            + upstream_link(package, sdk.url)
        )
        metadata += (
            description(package)
            if package.runtime or package.readme
            else (
                "\nUnofficial redistribution with POSIX launchers. Verify against the original archive.\n"
            )
        )
        manifest = {
            "schema": 6,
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
            manifest["runtime"] = package.runtime.manifest()
        if package.readme is not None:
            manifest["readme"] = package.readme
        if package.release_url is not None:
            manifest["release_url"] = package.release_url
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
