"""Lean 4 and Lake. Pins from the leanprover/lean4 release asset digests.

The runtime records new Lake outputs for optional project cleanup.
"""

from wheel_recipes import SDK, Package, Runtime, read_plugin

version = "4.37.1"
base = f"https://github.com/leanprover/lean4/releases/download/v{version}"


def lean(platform: str, sha256: str) -> SDK:
    root = f"lean-{version}-{platform}"
    commands: tuple[str, ...] = ("lean", "lake", "leanc", "leanchecker")
    if platform != "windows":
        commands += ("leanmake",)
    return SDK(f"{base}/{root}.tar.zst", root, commands, sha256)


recipe = Package(
    name="lean4-toolchain",
    version=version,
    revision=4,
    runtime=Runtime(
        directories={
            "LAKE_CACHE_DIR": "cache/lake",
            "MATHLIB_CACHE_DIR": "cache/mathlib",
            "ELAN_HOME": "data/elan",
        },
        files={"LAKE_CONFIG": "config/lake.toml"},
        plugin=read_plugin(__file__),
    ),
    local_only=True,  # The full SDK exceeds the index file size limit.
    license="Apache-2.0",
    targets={
        "macosx_13_0_x86_64": lean(
            "darwin", "ec5de78c1ee5749b68de230e7181211d99ab79517b674d63f05ddeee94682b27"
        ),
        "macosx_13_0_arm64": lean(
            "darwin_aarch64",
            "0df6123af7fc756bd9f5688afebf700f1bf6412d997e581b27e341afb45c8a75",
        ),
        "linux_x86_64": lean(
            "linux", "dd354d8f12414de3ca9c53290c70c38f4272bd6d6c9b659da24fd3438873bea1"
        ),
        "linux_aarch64": lean(
            "linux_aarch64",
            "58a922df91f3ffb084639f0cacc2cf370716c520a41d26c2a4da7e22fc31078f",
        ),
        "win_amd64": lean(
            "windows",
            "a1e619c20898254ca487566410ff56fcaf896c8ce7e93a6dcd73119dcd66bdc1",
        ),
    },
)
