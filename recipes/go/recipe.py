"""Go toolchain. Pins from https://go.dev/dl/?mode=json&include=all.

The runtime keeps build, module and telemetry files in the environment.
"""

from wheel_recipes import SDK, Package, Runtime

version = "1.27.5"


def go(platform: str, sha256: str) -> SDK:
    return SDK(
        f"https://go.dev/dl/go{version}.{platform}.tar.gz",
        "go",
        ("go", "gofmt"),
        sha256,
    )


recipe = Package(
    name="local-go",
    version=version,
    revision=4,
    runtime=Runtime(
        directories={
            "GOPATH": "data/go",
            "GOMODCACHE": "cache/mod",
            "GOCACHE": "cache/build",
            "GOTMPDIR": "tmp",
            "TEST_TELEMETRY_DIR": "state/telemetry",
        },
        files={"GOENV": "config/env"},
        always={"GOROOT": "{install}", "GOTOOLCHAIN": "local"},
        # Downloaded module directories can be read-only.
        writable_directories=True,
    ),
    license="BSD-3-Clause",
    targets={
        "macosx_13_0_x86_64": go(
            "darwin-amd64",
            "830cfc7aa9cac957f03908131bee2a0e0e5d5b22f1596e2b5dcdd8740e1ee597",
        ),
        "macosx_13_0_arm64": go(
            "darwin-arm64",
            "fc3e42ad253316ca380b8c79650e5949a2070035240bcba14020400eef19d2b0",
        ),
        "linux_x86_64": go(
            "linux-amd64",
            "174b28eaedab04ef98bf14ee72d24122d14f66fcde618c76028b61d9f88fff91",
        ),
        "linux_aarch64": go(
            "linux-arm64",
            "6646f0fca41f88090aef3ebbfc2b93a80b33c329f16f8a140302809eea0ebbdb",
        ),
    },
)
