"""Package Gum from Charm with the release checksum list and Sigstore bundle.

Verifying the signing identity is a separate step.
The runtime puts external editor drafts in the environment.
"""

from wheel_recipes import Asset, Package, Pin, Runtime

version = "2.0.2"
base = f"https://github.com/charmbracelet/gum/releases/download/v{version}"


def gum(target: str) -> Asset:
    folder = f"gum_{version}_{target}"
    windows = target.startswith("Windows")
    ext = "zip" if windows else "tar.gz"
    command = "gum.exe" if windows else "gum"
    return Asset(f"{base}/{folder}.{ext}", f"{folder}/{command}", f"{folder}/LICENSE")


recipe = Package(
    name="gum-binary",
    version=version,
    revision=4,
    runtime=Runtime(),
    license="MIT",
    checksums=Pin(
        f"{base}/checksums.txt",
        "297d032d04b71082c1d3c3614c8ffffce9b096a854e97fa363818e64e7652b7d",
    ),
    signature=Pin(
        f"{base}/checksums.txt.sigstore.json",
        "6dc56c102f8aa5253256f789ba68d00169b9136eb132d5c38f1ba5e9b717debf",
    ),
    targets={
        "macosx_13_0_arm64": gum("Darwin_arm64"),
        "macosx_13_0_x86_64": gum("Darwin_x86_64"),
        "manylinux_2_17_aarch64": gum("Linux_arm64"),
        "linux_armv6l": gum("Linux_armv6"),
        "linux_armv7l": gum("Linux_armv7"),
        "manylinux_2_17_i686": gum("Linux_i386"),
        "manylinux_2_17_x86_64": gum("Linux_x86_64"),
        "win32": gum("Windows_i386"),
        "win_amd64": gum("Windows_x86_64"),
    },
    archives={
        "freebsd-arm64": gum("Freebsd_arm64"),
        "freebsd-armv6": gum("Freebsd_armv6"),
        "freebsd-armv7": gum("Freebsd_armv7"),
        "freebsd-386": gum("Freebsd_i386"),
        "freebsd-amd64": gum("Freebsd_x86_64"),
        "netbsd-arm64": gum("Netbsd_arm64"),
        "netbsd-armv6": gum("Netbsd_armv6"),
        "netbsd-armv7": gum("Netbsd_armv7"),
        "netbsd-386": gum("Netbsd_i386"),
        "netbsd-amd64": gum("Netbsd_x86_64"),
        "openbsd-arm64": gum("Openbsd_arm64"),
        "openbsd-armv6": gum("Openbsd_armv6"),
        "openbsd-armv7": gum("Openbsd_armv7"),
        "openbsd-386": gum("Openbsd_i386"),
        "openbsd-amd64": gum("Openbsd_x86_64"),
    },
)
