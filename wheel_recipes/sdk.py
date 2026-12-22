"""Streaming SDK wheels. Never extract a member to a filesystem path."""

import base64
import csv
import io
import json
import os
import posixpath
import re
import stat
import tarfile
import tempfile
import unicodedata
import zipfile
from collections.abc import Generator, Iterator
from contextlib import closing
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import IO

from . import SDK, Package, Pin, filename
from .archives import tar_reader
from .platforms import is_windows
from .runtime import description, runtime_files
from .sources import MAX_SDK, MIB, Reader, bounded, copy_hash, copy_pinned, tar_member

MAX_OUTPUT = 2 * 1024 * MIB
MAX_TREE = 6 * 1024 * MIB
MAX_ENTRIES = 60000


@dataclass(frozen=True)
class Entry:
    name: str
    executable: bool = False
    stream: Reader | None = None
    link: str | None = None


def zip_entries(archive: IO[bytes]) -> Iterator[Entry]:
    total = 0
    with zipfile.ZipFile(archive) as source:
        if len(source.infolist()) > MAX_ENTRIES:
            raise ValueError("SDK archive exceeds limits")
        for item in source.infolist():
            total += item.file_size
            if total > MAX_TREE:
                raise ValueError("SDK archive exceeds limits")
            mode = item.external_attr >> 16
            kind = stat.S_IFMT(mode)
            if item.orig_filename != item.filename or item.flag_bits & 1:
                raise ValueError("Invalid SDK ZIP member")
            if item.is_dir():
                if kind not in (0, stat.S_IFDIR) or item.file_size:
                    raise ValueError("Invalid SDK directory")
                yield Entry(item.filename.removesuffix("/"))
            else:
                if kind not in (0, stat.S_IFREG):
                    raise ValueError(f"Unexpected SDK file type: {item.filename}")
                with source.open(item) as stream:
                    yield Entry(item.filename, bool(mode & 0o111), stream)


def tar_entries(tar: tarfile.TarFile) -> Iterator[Entry]:
    for i, member in enumerate(tar):
        if i >= MAX_ENTRIES or member.offset_data + member.size > MAX_TREE:
            raise ValueError("SDK archive exceeds limits")
        if member.isdir():
            yield Entry(member.name)
        elif member.issym() or member.islnk():
            dest = member.linkname
            if member.issym():
                dest = posixpath.join(posixpath.dirname(member.name), dest)
            yield Entry(member.name, link=posixpath.normpath(dest))
        elif member.isfile() and member.size >= 0:
            with tar_member(tar, member) as stream:
                yield Entry(member.name, bool(member.mode & 0o111), stream)
        else:
            raise ValueError(f"Unexpected SDK file type: {member.name}")


def authenticated(sdk: SDK, directory: Path | None) -> Generator[Entry, None, None]:
    """Decode only a private snapshot after checking its full SHA-256."""
    name = filename(sdk.url)
    with tempfile.TemporaryFile() as f:
        copy_pinned(Pin(sdk.url, sdk.sha256), directory, f, MAX_SDK)
        f.seek(0)
        if name.endswith(".zip"):
            yield from zip_entries(f)
        else:
            decode = tar_reader(name)
            with (
                decode(f) as unpacked,
                tarfile.open(fileobj=unpacked, mode="r|", bufsize=65536) as tar,
            ):
                yield from tar_entries(tar)


_WINDOWS_DEVICE = re.compile(
    r"(?:con|prn|aux|nul|conin\$|conout\$|(?:com|lpt)[0-9¹²³])", re.IGNORECASE
)


def check_windows_path(path: str) -> None:
    for part in path.split("/"):
        if (
            part.endswith((" ", "."))
            or any(c in part for c in '<>"|?*')
            or _WINDOWS_DEVICE.fullmatch(part.partition(".")[0].rstrip(" "))
        ):
            raise ValueError(f"Unsafe Windows SDK path: {path!r}")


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

    def finish(self, info: str) -> None:
        path = f"{info}/RECORD"
        self.csv.writerow((path, "", ""))
        self.add(path, self.inventory.getvalue().encode(), record=False)


def write_tree(
    writer: Writer, entries: Iterator[Entry], sdk: SDK, prefix: str, tag: str
) -> tuple[dict[str, bytes], dict[str, str], int, int]:
    windows = is_windows(tag)
    seen = set()
    directories: set[str] = set()
    leaves: set[str] = set()
    links = {}
    files = {}
    licenses = {}
    for entry in entries:
        path = relative_path(sdk.root, entry.name)
        if windows:
            check_windows_path(path)
        key = unicodedata.normalize("NFC", path).casefold()
        if key in seen:
            raise ValueError(f"Duplicate SDK path: {path}")
        seen.add(key)
        parent = posixpath.dirname(key)
        while parent:
            if parent in leaves:
                raise ValueError(f"SDK file used as directory: {path}")
            directories.add(parent)
            parent = posixpath.dirname(parent)
        if entry.stream is None and entry.link is None:
            directories.add(key)
            continue
        if not path or key in directories:
            raise ValueError(f"Expected SDK directory: {entry.name}")
        leaves.add(key)
        if entry.link is not None:
            links[path] = relative_path(sdk.root, entry.link)
            continue
        assert entry.stream is not None
        executable = entry.executable or (windows and path.lower().endswith(".exe"))
        if path in ("LICENSE", "LICENSES", "PATENTS"):
            licenses[path] = bounded(entry.stream, MIB)
            sha = writer.add(prefix + path, licenses[path], executable)
        else:
            sha = writer.add(prefix + path, entry.stream, executable)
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
    for cmd, exe in zip(sdk.commands, sdk.executables(tag), strict=True):
        path = f"bin/{exe}"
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
    with (
        closing(authenticated(sdk, directory)) as entries,
        zipfile.ZipFile(output, "w") as wheel,
    ):
        writer = Writer(wheel)
        licenses, commands, count, links = write_tree(writer, entries, sdk, tree, tag)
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
