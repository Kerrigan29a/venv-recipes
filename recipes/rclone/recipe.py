"""Manage official rclone ZIPs with release metadata and the SHA256SUMS list."""

from venv_recipes import (
    BinaryTemplate,
    GitHubReleases,
    LicenseSection,
    Manager,
    Package,
    Runtime,
    read_plugin,
)


def rclone(target: str) -> BinaryTemplate:
    root = "rclone-v{version}-" + target
    command = "rclone.exe" if target.startswith("windows-") else "rclone"
    return BinaryTemplate(
        archive=f"{root}.zip",
        binary=f"{root}/{command}",
        license_file=f"{root}/README.txt",
        license_section=LicenseSection("License", "Authors and contributors"),
    )


recipe = Package(
    name="venv-rclone",
    version="0.4.0",
    license="MIT",
    runtime=Runtime(
        directories={
            # VFS may still hold unsent writes. Keep it out of routine cleanup.
            "RCLONE_CACHE_DIR": "data/rclone",
            "RCLONE_TEMP_DIR": "tmp",
            "RCLONE_BISYNC_WORKDIR": "state/bisync",
        },
        files={"RCLONE_CONFIG": "config/rclone.conf"},
        plugin=read_plugin(__file__),
        cleanup_notice=(
            "Finish transfers and unmount first. The VFS cache may contain unsent files. "
            "Check custom cache, temp and work directories and rotated logs separately "
            "(size unknown)."
        ),
    ),
    manager=Manager(
        source=GitHubReleases("rclone/rclone", checksums="SHA256SUMS"),
        redirect_hosts=("release-assets.githubusercontent.com",),
        targets={
            "manylinux_2_17_i686": rclone("linux-386"),
            "manylinux_2_17_x86_64": rclone("linux-amd64"),
            "linux_armv6l": rclone("linux-arm-v6"),
            "linux_armv7l": rclone("linux-arm-v7"),
            "linux_armv5tel": rclone("linux-arm"),
            "manylinux_2_17_aarch64": rclone("linux-arm64"),
            "macosx_15_0_x86_64": rclone("osx-amd64"),
            "macosx_15_0_arm64": rclone("osx-arm64"),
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
    ),
)
