"""Keep verified Go toolchains, standard libraries and build tools in the venv."""

from venv_recipes import (
    JSONReleases,
    Manager,
    Package,
    Runtime,
    SDKTemplate,
    read_plugin,
)


def go(platform: str) -> SDKTemplate:
    ext = "zip" if platform.startswith("windows-") else "tar.gz"
    return SDKTemplate("go{version}." + platform + "." + ext, "go", ("go", "gofmt"))


# These identifiers are persisted in SDK locks. They select OS and CPU.
tags = {
    "darwin-amd64": "macosx_13_0_x86_64",
    "darwin-arm64": "macosx_13_0_arm64",
    "linux-386": "manylinux_2_17_i686",
    "linux-amd64": "manylinux_2_17_x86_64",
    "linux-arm64": "manylinux_2_17_aarch64",
    "linux-armv6l": "linux_armv6l",
    "linux-loong64": "linux_loongarch64",
    "linux-ppc64": "manylinux_2_17_ppc64",
    "linux-ppc64le": "manylinux_2_17_ppc64le",
    "linux-riscv64": "manylinux_2_27_riscv64",
    "linux-s390x": "manylinux_2_17_s390x",
    "windows-386": "win32",
    "windows-amd64": "win_amd64",
    "windows-arm64": "win_arm64",
}


# Other upstream builds are available through an explicit archive selector.
extra = (
    "aix-ppc64",
    "dragonfly-amd64",
    "freebsd-386",
    "freebsd-amd64",
    "freebsd-arm",
    "freebsd-arm64",
    "illumos-amd64",
    "linux-mips",
    "linux-mips64",
    "linux-mips64le",
    "linux-mipsle",
    "netbsd-386",
    "netbsd-amd64",
    "netbsd-arm",
    "netbsd-arm64",
    "openbsd-386",
    "openbsd-amd64",
    "openbsd-arm",
    "openbsd-arm64",
    "openbsd-ppc64",
    "openbsd-riscv64",
    "plan9-386",
    "plan9-amd64",
    "plan9-arm",
    "solaris-amd64",
)

recipe = Package(
    name="venv-go",
    version="0.4.0",
    license="BSD-3-Clause",
    runtime=Runtime(
        directories={
            "GOPATH": "data/go",
            "GOMODCACHE": "cache/mod",
            "GOCACHE": "cache/build",
            "GOTMPDIR": "tmp",
            "TEST_TELEMETRY_DIR": "state/telemetry",
        },
        files={"GOENV": "config/env"},
        # Clear an inherited install destination and use the private GOPATH.
        variables={"GOBIN": ""},
        always={"GOROOT": "{install}", "GOTOOLCHAIN": "local"},
        # Downloaded module directories can be read-only.
        writable_directories=True,
        plugin=read_plugin(__file__),
        cleanup_notice=(
            "Check project binaries, vendor directories, tests and custom outputs "
            "separately. Their size is unknown."
        ),
    ),
    manager=Manager(
        source=JSONReleases(
            url="https://go.dev/dl/",
            index="https://go.dev/dl/?mode=json&include=all",
            tag_prefix="go",
        ),
        redirect_hosts=("dl.google.com",),
        targets={tag: go(platform) for platform, tag in tags.items()},
        archives={platform: go(platform) for platform in extra},
    ),
)
