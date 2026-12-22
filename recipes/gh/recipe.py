"""Package GitHub CLI from archives pinned by the release checksum list.

Windows ZIPs contain bin/gh.exe directly under the archive root.
The runtime redirects GitHub CLI state and leaves the system keychain alone.
"""

from venv_recipes import Asset, Package, Pin, Runtime

version = "2.108.0"
base = f"https://github.com/cli/cli/releases/download/v{version}"


def gh(target: str) -> Asset:
    stem = f"gh_{version}_{target}"
    if target.startswith("windows"):
        return Asset(f"{base}/{stem}.zip", "bin/gh.exe", "LICENSE")
    ext = "tar.gz" if target.startswith("linux") else "zip"
    return Asset(f"{base}/{stem}.{ext}", f"{stem}/bin/gh", f"{stem}/LICENSE")


recipe = Package(
    local_only=True,
    name="gh-binary",
    version=version,
    revision=4,
    runtime=Runtime(
        directories={"GH_CONFIG_DIR": "config/gh"},
        variables={
            "GH_TELEMETRY": "disabled",
            "GH_NO_UPDATE_NOTIFIER": "1",
            "GH_NO_EXTENSION_UPDATE_NOTIFIER": "1",
        },
        cleanup_notice="Log out of gh before removing settings. OS keychain entries are separate.",
    ),
    license="MIT",
    checksums=Pin(
        f"{base}/gh_{version}_checksums.txt",
        "4fd0bf8b248d6a2c9f8a2701af24241e577d0995c5bba6cdcc2e4cf81ed13cac",
    ),
    targets={
        "manylinux_2_17_i686": gh("linux_386"),
        "manylinux_2_17_x86_64": gh("linux_amd64"),
        "manylinux_2_17_aarch64": gh("linux_arm64"),
        "linux_armv6l": gh("linux_armv6"),
        "macosx_13_0_x86_64": gh("macOS_amd64"),
        "macosx_13_0_arm64": gh("macOS_arm64"),
        "win32": gh("windows_386"),
        "win_amd64": gh("windows_amd64"),
        "win_arm64": gh("windows_arm64"),
    },
)
