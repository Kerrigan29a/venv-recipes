"""Lean 4 and Lake. Pins from the leanprover/lean4 release asset digests.

The runtime records new Lake outputs for optional project cleanup.
"""

from wheel_recipes import SDK, Downloader, Package, Runtime, read_plugin

version = "4.37.1"
base = f"https://github.com/leanprover/lean4/releases/download/v{version}"


def lean(platform: str, sha256: str) -> SDK:
    root = f"lean-{version}-{platform}"
    commands: tuple[str, ...] = ("lean", "lake", "leanc", "leanchecker")
    if platform != "windows":
        commands += ("leanmake",)
    return SDK(f"{base}/{root}.tar.zst", root, commands, sha256)


recipe = Package(
    name="lean4-downloader",
    version=version,
    release_url=f"https://github.com/leanprover/lean4/releases/tag/v{version}",
    downloader=Downloader(
        redirect_hosts=("release-assets.githubusercontent.com",),
        receipts={
            "macosx_13_0_x86_64": "304580eb49231f770a8e06a2628f25d83c90c0e764385d40208c1a8dfd341b8a",
            "macosx_13_0_arm64": "6fc803949aa8649bccc0af9c0e3145beaa4e0062bea8cb0f0edf5ca3b9e6b75a",
            "linux_x86_64": "f9efc0e73c7e97935563ee9a078e89e9f876faa17555a0bc832d22ef8ff610dd",
            "linux_aarch64": "ab3789fe41cacf9c36c8830181e738be5a65481c79d0e51d95b36baefd491d73",
            "win_amd64": "9ad25a69cb1ce539f8d55d011590e4858f11709e1b3bb3d6c4e97352c3a4a211",
        },
    ),
    runtime=Runtime(
        directories={
            "LAKE_CACHE_DIR": "cache/lake",
            "MATHLIB_CACHE_DIR": "cache/mathlib",
            "ELAN_HOME": "data/elan",
        },
        files={"LAKE_CONFIG": "config/lake.toml"},
        plugin=read_plugin(__file__),
    ),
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
