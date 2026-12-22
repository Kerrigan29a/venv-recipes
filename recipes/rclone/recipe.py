"""Package rclone from the official ZIPs and OpenPGP-signed SHA256SUMS.

The recipe pins the checksum file by digest. Verify the signature separately.
"""

from venv_recipes import Asset, LicenseSection, Package, Pin, Runtime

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
    local_only=True,
    name="rclone-binary",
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
        "manylinux_2_17_i686": rclone("linux-386"),
        "manylinux_2_17_x86_64": rclone("linux-amd64"),
        "linux_armv6l": rclone("linux-arm-v6"),
        "linux_armv7l": rclone("linux-arm-v7"),
        "linux_armv5tel": rclone("linux-arm"),
        "manylinux_2_17_aarch64": rclone("linux-arm64"),
        "macosx_15_0_x86_64": rclone("osx-amd64"),
        "macosx_26_0_arm64": rclone("osx-arm64"),
        "win32": rclone("windows-386"),
        "win_amd64": rclone("windows-amd64"),
        "win_arm64": rclone("windows-arm64"),
    },
    archives={
        "aix-ppc64": rclone("aix-ppc64"),
        "freebsd-386": rclone("freebsd-386"),
        "freebsd-amd64": rclone("freebsd-amd64"),
        "freebsd-armv6": rclone("freebsd-arm-v6"),
        "freebsd-armv7": rclone("freebsd-arm-v7"),
        "freebsd-arm": rclone("freebsd-arm"),
        "linux-mips": rclone("linux-mips"),
        "linux-mipsle": rclone("linux-mipsle"),
        "netbsd-386": rclone("netbsd-386"),
        "netbsd-amd64": rclone("netbsd-amd64"),
        "netbsd-armv6": rclone("netbsd-arm-v6"),
        "netbsd-armv7": rclone("netbsd-arm-v7"),
        "netbsd-arm": rclone("netbsd-arm"),
        "openbsd-386": rclone("openbsd-386"),
        "openbsd-amd64": rclone("openbsd-amd64"),
        "plan9-386": rclone("plan9-386"),
        "plan9-amd64": rclone("plan9-amd64"),
        "solaris-amd64": rclone("solaris-amd64"),
    },
)
