"""Match stable recipe tags to the system and CPU seen by Python."""

from __future__ import annotations

import os
import platform
import re
import sys
from collections.abc import Iterable, Mapping


def host_key(tag: str) -> str:
    """Map persistent platform identifiers in SDK locks to native host keys."""
    if re.fullmatch(r"macosx_[0-9]+_[0-9]+_(?:arm64|x86_64)", tag):
        cpu = tag.split("_", 3)[3]
        return "darwin-" + ("aarch64" if cpu == "arm64" else cpu)
    if re.fullmatch(r"linux_[a-z0-9]+(?:_[a-z0-9]+)*", tag):
        return "linux-" + tag.removeprefix("linux_")
    if match := re.fullmatch(
        r"manylinux_[0-9]+_[0-9]+_([a-z0-9]+(?:_[a-z0-9]+)*)", tag
    ):
        return "linux-" + match[1]
    if tag in ("win_amd64", "win_arm64", "win32"):
        return {
            "win_amd64": "windows-x86_64",
            "win_arm64": "windows-aarch64",
            "win32": "windows-i686",
        }[tag]
    raise ValueError(f"Unsupported manager platform tag: {tag}")


def current_host() -> str:
    machine = platform.machine().lower()
    cpu = {
        "amd64": "x86_64",
        "x86": "i686",
        "arm64": "aarch64",
        "i386": "i686",
        "i486": "i686",
        "i586": "i686",
        "armv8l": "armv7l",
    }.get(machine, machine)
    if sys.maxsize <= 2**32 and cpu == "x86_64":
        cpu = "i686"
    return platform.system().lower() + "-" + cpu


def select_host(tags: Iterable[str], minimum_glibc: Mapping[str, str]) -> str:
    """Prefer a direct match. Inspect only the selected runtime's requirements."""
    hosts = {host_key(tag): tag for tag in tags}
    host = current_host()
    tag = hosts.get(host)
    if tag is None and host == "linux-armv7l":
        tag = hosts.get("linux-armv6l")
    if tag is None:
        raise ValueError(
            f"Unsupported host {host}. Supported hosts: {', '.join(sorted(hosts))}"
        )
    if tag.startswith("macosx_"):
        minimum = tuple(map(int, tag.split("_")[1:3]))
        current = tuple(map(int, platform.mac_ver()[0].split(".")[:2]))
        if current < minimum:
            raise ValueError(f"Requires macOS {minimum[0]}.{minimum[1]} or newer")
    # The platform identifier is also part of existing locks. Only the
    # producer's runtime requirements determine whether libc matters.
    if tag in minimum_glibc:
        _require_glibc(minimum_glibc[tag])
    return tag


def _require_glibc(minimum: str) -> None:
    try:
        current = os.confstr("CS_GNU_LIBC_VERSION")
    except (AttributeError, OSError, ValueError):
        current = None
    match = re.fullmatch(r"glibc ([0-9]+)\.([0-9]+)", current or "")
    if not match or tuple(map(int, match.groups())) < tuple(
        map(int, minimum.split("."))
    ):
        raise ValueError(f"Requires glibc {minimum} or newer")
