"""Rclone command from the official ZIPs and OpenPGP-signed SHA256SUMS."""

from wheel_recipes import Asset, LicenseSection, Package, Pin, Runtime

version = "1.76.1"
base = f"https://github.com/rclone/rclone/releases/download/v{version}"


def rclone(target: str) -> Asset:
    root = f"rclone-v{version}-{target}"
    command = "rclone.exe" if target.startswith("windows-") else "rclone"
    return Asset(
        url=f"{base}/{root}.zip",
        binary=f"{root}/{command}",
        license_file=f"{root}/README.txt",
        license_section=LicenseSection("License", "Authors and contributors"),
    )


recipe = Package(
    name="local-rclone",
    version=version,
    revision=4,
    runtime=Runtime(
        directories={
            "RCLONE_CACHE_DIR": "cache/rclone",
            "RCLONE_TEMP_DIR": "tmp",
            "RCLONE_BISYNC_WORKDIR": "cache/rclone/bisync",
        },
        files={"RCLONE_CONFIG": "config/rclone.conf"},
    ),
    license="MIT",
    checksums=Pin(
        f"{base}/SHA256SUMS",
        "b696a9be533b6e60112674b04b6e913c82dcd92842bc46e7e215c0cf7b1cb791",
    ),
    targets={
        # Both binaries declare macOS 26. The Intel build also ran on 15.7.4.
        "macosx_15_0_x86_64": rclone("osx-amd64"),
        "macosx_26_0_arm64": rclone("osx-arm64"),
        "manylinux_2_17_x86_64": rclone("linux-amd64"),
        "manylinux_2_17_aarch64": rclone("linux-arm64"),
        "win_amd64": rclone("windows-amd64"),
        "win_arm64": rclone("windows-arm64"),
    },
)
