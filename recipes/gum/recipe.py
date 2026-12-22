"""Gum from Charm. Reviewed release, independent of the unrelated 'gum' on PyPI.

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
    name="local-gum",
    version=version,
    revision=3,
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
        "macosx_13_0_x86_64": gum("Darwin_x86_64"),
        "macosx_13_0_arm64": gum("Darwin_arm64"),
        "manylinux_2_17_x86_64": gum("Linux_x86_64"),
        "manylinux_2_17_aarch64": gum("Linux_arm64"),
        "win_amd64": gum("Windows_x86_64"),
    },
)
