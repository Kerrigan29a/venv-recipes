"""Wheel tags supported by the builder and the narrower public-index policy."""

import platform
import re
import sys
import sysconfig

# Keep the release allowlist in sync with Warehouse's wheel validator.
_WINDOWS = {"win32", "win_amd64", "win_arm64"}
_LINUX_ABIS = r"(?:x86_64|aarch64|i686|armv7l|ppc64le|s390x|riscv64)"
_INDEX = re.compile(
    r"macosx_[0-9]+_[0-9]+_(?:arm64|x86_64)"
    r"|linux_armv[67]l"
    rf"|(?:many|musl)linux_[0-9]+_[0-9]+_{_LINUX_ABIS}"
    r"|manylinux_[0-9]+_[0-9]+_ppc64"
)
_LOCAL = re.compile(
    rf"linux_(?:{_LINUX_ABIS}|armv5tel|loongarch64|ppc64|mips(?:64)?(?:el)?)"
    r"|(?:freebsd|openbsd|netbsd|dragonfly|solaris|aix)_[0-9][a-z0-9_]*"
)


def is_windows(tag: str) -> bool:
    return tag in _WINDOWS


def index_platform(tag: str) -> bool:
    """Check syntax only. A maintainer must establish actual binary compatibility."""
    return is_windows(tag) or _INDEX.fullmatch(tag) is not None


def wheel_platform(tag: str) -> bool:
    return index_platform(tag) or _LOCAL.fullmatch(tag) is not None


def native_tag(selector: str) -> str:
    """Derive a release-specific local tag only on a matching OS and CPU."""
    tag = sysconfig.get_platform().replace("-", "_").replace(".", "_").lower()
    system, _, cpu = selector.partition("-")
    host = platform.system().lower()
    machine = platform.machine().lower()
    bits = 64 if sys.maxsize > 2**32 else 32
    little = sys.byteorder == "little"
    if host == "sunos":
        # Both Solaris and illumos report SunOS. The user selects the distribution.
        host = "solaris"
        if system == "illumos":
            system = "solaris"
    if (
        system != host
        or not tag.startswith(host + "_")
        or not _LOCAL.fullmatch(tag)
        or index_platform(tag)
    ):
        raise ValueError(f"No native wheel for {selector} on {tag}. Use fetch instead.")
    if host == "aix" and bits == 64 and not little:
        # AIX reports a machine ID rather than the processor name.
        machine = "ppc64"
    if host == "solaris" and machine == "i86pc" and bits == 64:
        machine = "amd64"
    matches = {
        "386": bits == 32 and machine in {"i386", "i486", "i586", "i686"},
        "amd64": bits == 64 and machine in {"amd64", "x86_64"},
        "arm64": bits == 64 and machine in {"aarch64", "arm64"} and little,
        "arm": bits == 32
        and machine
        in {"arm", "armv5", "armv6", "armv7", "armv5tel", "armv6l", "armv7l"}
        and little,
        "armv6": bits == 32 and machine in {"armv6", "armv6l"} and little,
        "armv7": bits == 32 and machine in {"armv7", "armv7l"} and little,
        "ppc64": bits == 64 and machine in {"powerpc64", "ppc64"} and not little,
        "riscv64": bits == 64 and machine == "riscv64" and little,
    }
    if machine in {"mips", "mipsel", "mips64", "mips64el"}:
        name = "mips64" if bits == 64 else "mips"
        matches[name + ("le" if little else "")] = True
    if not matches.get(cpu):
        raise ValueError(
            f"Cannot match {selector} to the native CPU. Use fetch instead."
        )
    return tag
