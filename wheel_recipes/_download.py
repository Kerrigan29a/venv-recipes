"""First-use installation of a pinned SDK inside an existing virtual environment."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import platform
import stat
import subprocess
import sys
import tarfile
import tempfile
import unicodedata
import urllib.error
import urllib.request
import zipfile
from contextlib import closing, contextmanager
from dataclasses import dataclass
from http.client import HTTPException, HTTPMessage
from importlib import import_module
from pathlib import Path
from typing import IO, Generator
from urllib.parse import urlsplit

from ._progress import Progress
from ._runtime import Launcher, state_path
from ._sdk_tree import (
    MAX_ENTRIES,
    MAX_SDK,
    MAX_TREE,
    MIB,
    Reader,
    archive_entries,
    bounded,
    copy_hash,
    write_tree,
)
from .archives import tar_reader

RECEIPT = ".wheel-recipes.json"


@dataclass(frozen=True)
class Target:
    tag: str
    url: str
    sha256: str
    root: str
    executables: dict[str, str]
    receipt_sha256: str


def host_key(tag: str) -> str:
    """Map supported SDK tags to unambiguous host keys for a Python wheel."""
    if tag.startswith("macosx_"):
        cpu = tag.split("_", 3)[3]
        return "darwin-" + ("aarch64" if cpu == "arm64" else cpu)
    if tag.startswith("linux_"):
        return "linux-" + tag.removeprefix("linux_")
    if tag in ("win_amd64", "win_arm64", "win32"):
        return {
            "win_amd64": "windows-x86_64",
            "win_arm64": "windows-aarch64",
            "win32": "windows-i686",
        }[tag]
    raise ValueError(f"Unsupported downloader platform tag: {tag}")


def select_target(targets: dict[str, Target]) -> Target:
    machine = platform.machine().lower()
    cpu = {"amd64": "x86_64", "arm64": "aarch64", "i386": "i686"}.get(machine, machine)
    if sys.maxsize <= 2**32 and cpu == "x86_64":
        cpu = "i686"
    host = platform.system().lower() + "-" + cpu
    target = targets.get(host)
    if target is None:
        raise ValueError(
            f"Unsupported host {host}. Supported hosts: {', '.join(sorted(targets))}"
        )
    if target.tag.startswith("macosx_"):
        minimum = tuple(map(int, target.tag.split("_")[1:3]))
        current = tuple(map(int, platform.mac_ver()[0].split(".")[:2]))
        if current < minimum:
            raise ValueError(f"Requires macOS {minimum[0]}.{minimum[1]} or newer")
    return target


class _Redirects(urllib.request.HTTPRedirectHandler):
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


def receive(
    target: Target,
    hosts: tuple[str, ...],
    source: Path | None,
    dest: IO[bytes],
    progress: Progress | None = None,
) -> None:
    """Authenticate a private snapshot before passing any bytes to a decoder."""
    label = "Reading SDK archive" if source is not None else "Downloading SDK"

    def transfer(stream: Reader, length: int) -> bytes:
        def update(size: int) -> None:
            if progress is not None:
                total = (length + MIB - 1) // MIB if 0 < length <= MAX_SDK else 0
                done = total if size == length else size // MIB
                progress.update(label, done, total, "MiB")

        update(0)
        return copy_hash(stream, dest, MAX_SDK, update)[0]

    if source is not None:
        if not source.is_file():
            raise ValueError("Expected a regular SDK archive")
        with source.open("rb") as stream:
            sha = transfer(stream, os.fstat(stream.fileno()).st_size)
    else:
        if os.environ.get("WHEEL_RECIPES_OFFLINE") == "1":
            raise ValueError(
                "SDK missing in offline mode. Supply an archive with --archive."
            )
        guard = _Redirects({urlsplit(target.url).netloc.lower(), *hosts})
        guard.validate(target.url)
        if progress is not None:
            progress.update("Connecting to upstream")
        opener = urllib.request.build_opener(guard)
        try:
            with opener.open(target.url, timeout=120) as response:
                guard.validate(response.geturl())
                length = response.headers.get("Content-Length", "")
                total = int(length) if len(length) <= 10 and length.isdecimal() else 0
                sha = transfer(response, total)
        except urllib.error.HTTPError as error:
            error.close()
            raise ValueError(f"SDK download returned HTTP {error.code}") from error
    if progress is not None:
        progress.update("Checking archive SHA-256")
    if sha.hex() != target.sha256:
        raise ValueError("SDK archive SHA-256 mismatch")
    dest.seek(0)


def private(path: Path) -> Path:
    if path.resolve() != path or path.is_symlink():
        raise ValueError(f"Refusing a redirected SDK path: {path}")
    return path


def fingerprint(files: dict[str, str]) -> str:
    raw = json.dumps(files, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


class Inventory:
    """Measure a verified archive, optionally materializing it in a new directory."""

    def __init__(
        self, root: Path | None, windows: bool, progress: Progress | None = None
    ) -> None:
        self.root = root
        self.windows = windows
        self.progress = progress
        self.total = 0
        self.hashes: dict[str, str] = {}
        self.sizes: dict[str, int] = {}

    def add(self, path: str, source: Reader | bytes, executable: bool) -> str:
        if isinstance(source, bytes):
            source = io.BytesIO(source)
        if self.root is None:
            sha, size = copy_hash(source, None, MAX_TREE - self.total)
        else:
            dest = self.root / path
            dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with dest.open("xb") as file:
                sha, size = copy_hash(source, file, MAX_TREE - self.total)
            dest.chmod(0o700 if executable else 0o600)
        self.total += size
        self.sizes[path] = size
        mode = "x" if executable and not self.windows else "-"
        self.hashes[unicodedata.normalize("NFC", path)] = mode + sha.hex()
        if self.progress is not None:
            self.progress.update("Extracting SDK", len(self.hashes), unit="files")
        return sha.hex()

    def copy(self, path: str, target: str, executable: bool) -> None:
        if self.root is None:
            self.total += self.sizes[target]
            if self.total > MAX_TREE:
                raise ValueError("File size limit exceeded")
            self.hashes[unicodedata.normalize("NFC", path)] = self.hashes[
                unicodedata.normalize("NFC", target)
            ]
            return
        with (self.root / target).open("rb") as source:
            self.add(path, source, executable)

    def receipt(self, archive: str, commands: dict[str, str]) -> bytes:
        doc = {
            "archive": archive,
            "commands": commands,
            "files": len(self.hashes),
            "tree": fingerprint(self.hashes),
        }
        return (json.dumps(doc, sort_keys=True, indent=2) + "\n").encode()


def check_receipt(raw: bytes, target: Target) -> None:
    if hashlib.sha256(raw).hexdigest() != target.receipt_sha256:
        raise ValueError("SDK receipt differs from the pinned installation")


@contextmanager
def install_lock(directory: Path) -> Generator[None, None, None]:
    """The OS releases this lock even when a download is interrupted."""
    path = private(directory / ".lock")
    with path.open("a+b") as lock:
        try:
            if os.name == "nt":
                api = import_module("msvcrt")
                lock.seek(0)
                api.locking(lock.fileno(), api.LK_NBLCK, 1)
            else:
                api = import_module("fcntl")
                api.flock(lock.fileno(), api.LOCK_EX | api.LOCK_NB)
        except OSError as exc:
            raise ValueError(
                "Cannot lock the SDK. Check for another installation and retry."
            ) from exc
        yield


def install(
    target: Target,
    directory: Path,
    hosts: tuple[str, ...],
    source: Path | None = None,
    progress: Progress | None = None,
) -> Path:
    """Only make a fully extracted SDK visible. Never overlay an existing tree."""
    sdk = private(directory / "sdk")
    dest = private(sdk / target.sha256[:20])
    if dest.exists():
        if source is not None:
            raise ValueError(
                "SDK already present. Check it with --check before replacing it."
            )
        return dest
    if not target.url.endswith(".zip"):
        tar_reader(target.url)
    private(directory).mkdir(mode=0o700, parents=True, exist_ok=True)
    sdk.mkdir(mode=0o700, exist_ok=True)
    with install_lock(sdk):
        if dest.exists():
            if source is not None:
                raise ValueError("SDK already present")
            return dest
        with tempfile.TemporaryDirectory(dir=sdk) as work:
            folder = Path(work) / "tree"
            folder.mkdir(mode=0o700)
            files = Inventory(folder, target.tag.startswith("win"), progress)
            with tempfile.TemporaryFile(dir=work) as archive:
                receive(target, hosts, source, archive, progress)
                with closing(archive_entries(target.url, archive)) as entries:
                    _, commands, _, _ = write_tree(
                        files,
                        entries,
                        target.root,
                        target.executables,
                        target.tag.startswith("win"),
                    )
            if progress is not None:
                progress.update("Verifying SDK inventory")
            raw = files.receipt(target.sha256, commands)
            check_receipt(raw, target)
            with (folder / RECEIPT).open("xb") as receipt:
                receipt.write(raw)
            folder.rename(dest)
    return dest


def check_installation(
    directory: Path,
    target: Target,
    command: str | None,
    progress: Progress | None = None,
) -> None:
    """Check the selected executable on launch, or the complete tree on request."""
    with private(directory / RECEIPT).open("rb") as stream:
        raw = bounded(stream, MIB)
    check_receipt(raw, target)
    info = json.loads(raw)
    if not isinstance(info, dict) or info.get("archive") != target.sha256:
        raise ValueError("Invalid SDK receipt")
    commands = info.get("commands")
    if not isinstance(commands, dict) or set(commands) != set(target.executables):
        raise ValueError("Invalid SDK command inventory")
    for name, executable in target.executables.items():
        if command is not None and name != command:
            continue
        path = private(directory / "bin" / executable)
        if not path.is_file() or not os.access(path, os.X_OK):
            raise ValueError(f"Missing SDK command: {name}")
        with path.open("rb") as stream:
            sha, _ = copy_hash(stream, None, MAX_TREE)
        if sha.hex() != commands[name]:
            raise ValueError(f"SDK command changed: {name}")
    if command is not None:
        return
    hashes: dict[str, str] = {}
    total = 0
    for path, mode in installed_paths(private(directory)):
        if path == directory / RECEIPT:
            continue
        if not stat.S_ISREG(mode) or len(hashes) >= MAX_ENTRIES:
            raise ValueError("Unexpected SDK file")
        with path.open("rb") as stream:
            sha, size = copy_hash(stream, None, MAX_TREE - total)
        total += size
        relative = unicodedata.normalize("NFC", path.relative_to(directory).as_posix())
        if relative in hashes:
            raise ValueError("Duplicate SDK file")
        can_run = bool(mode & stat.S_IXUSR) and not target.tag.startswith("win")
        hashes[relative] = ("x" if can_run else "-") + sha.hex()
        if progress is not None:
            progress.update(
                "Checking installed SDK", len(hashes), info["files"], "files"
            )
    if len(hashes) != info.get("files") or fingerprint(hashes) != info.get("tree"):
        raise ValueError("SDK files differ from the pinned installation")


def installed_paths(directory: Path) -> Generator[tuple[Path, int], None, None]:
    # Check every path component once. Propagate unreadable directories and
    # reject Windows junctions as well as symlinks before descending.
    remaining = [directory]
    while remaining:
        with os.scandir(remaining.pop()) as children:
            for entry in children:
                info = entry.stat(follow_symlinks=False)
                if stat.S_ISLNK(info.st_mode) or (
                    getattr(info, "st_file_attributes", 0)
                    & stat.FILE_ATTRIBUTE_REPARSE_POINT
                ):
                    raise ValueError(f"Refusing a redirected SDK path: {entry.path}")
                if stat.S_ISDIR(info.st_mode):
                    remaining.append(Path(entry.path))
                else:
                    yield Path(entry.path), info.st_mode


@dataclass(frozen=True)
class Installer:
    launcher: Launcher
    targets: dict[str, Target]
    redirect_hosts: tuple[str, ...]

    def run(self, command: str | None = None) -> int:
        try:
            target = select_target(self.targets)
            root = state_path(Path(sys.prefix).resolve(), self.launcher.name)
            source = None
            if command is None:
                parser = argparse.ArgumentParser(
                    description="Prepare or inspect the pinned SDK."
                )
                mode = parser.add_mutually_exclusive_group()
                mode.add_argument(
                    "--archive",
                    type=Path,
                    help="Use a local archive with the pinned SHA-256",
                )
                mode.add_argument(
                    "--info",
                    action="store_true",
                    help="Show the origin and digest without downloading",
                )
                mode.add_argument(
                    "--check",
                    action="store_true",
                    help="Check every installed file against the pinned SDK inventory",
                )
                args = parser.parse_args()
                if args.info:
                    print(f"{target.sha256}  {target.url}")
                    return 0
                if args.check:
                    folder = private(root / "sdk" / target.sha256[:20])
                    if not folder.is_dir():
                        raise ValueError("No SDK installed")
                    with closing(Progress()) as progress:
                        check_installation(folder, target, None, progress)
                    print("SDK matches the pinned installation.")
                    return 0
                source = args.archive
            elif command not in target.executables:
                raise ValueError(f"{command} is unavailable for {target.tag}")
            with closing(Progress()) as progress:
                folder = install(target, root, self.redirect_hosts, source, progress)
                full = os.environ.get("WHEEL_RECIPES_VERIFY_SDK") == "1"
                check_installation(folder, target, None if full else command, progress)
            if command is None:
                print(folder)
                return 0
        except (
            OSError,
            EOFError,
            ValueError,
            HTTPException,
            tarfile.TarError,
            zipfile.BadZipFile,
        ) as exc:
            raise SystemExit(f"{self.launcher.name}: {exc}") from exc
        return self.launch(target.executables[command], root, folder)

    def launch(self, executable: str, root: Path, folder: Path) -> int:
        args = [str(folder / "bin" / executable), *sys.argv[1:]]
        system = os.environ.get("WHEEL_RECIPES_USE_SYSTEM") == "1"
        env = os.environ.copy() if system else self.launcher.environment(root)
        # SDK tools often invoke sibling commands by name, even when called
        # through an absolute launcher path in an inactive virtual environment.
        env["PATH"] = str(folder / "bin") + os.pathsep + env.get("PATH", os.defpath)
        for key, value in self.launcher.always.items():
            env[key] = value.replace("{install}", str(folder))
        if not system:
            hook = getattr(self.launcher.plugin(), "run", None)
            if hook is not None:
                result = hook(executable, args, env, root)
                if result is not None:
                    if type(result) is not int:
                        raise TypeError("Plugin run must return an exit code or None")
                    return result
        if os.name == "nt":
            return subprocess.call(args, env=env)
        os.execve(args[0], args, env)
