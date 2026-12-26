"""Manage official Lean 4 SDK releases inside the current virtual environment."""

from venv_recipes import (
    GitHubReleases,
    Manager,
    Package,
    Runtime,
    SDKTemplate,
    read_plugin,
)


def lean(platform: str) -> SDKTemplate:
    root = "lean-{version}-" + platform
    commands: tuple[str, ...] = ("lean", "lake", "leanc", "leanchecker")
    if platform != "windows":
        commands += ("leanmake",)
    return SDKTemplate(
        root + ".tar.zst", root, commands, commands_since={"leanchecker": "4.28.0"}
    )


recipe = Package(
    name="venv-lean4",
    version="0.4.0",
    manager=Manager(
        source=GitHubReleases("leanprover/lean4"),
        redirect_hosts=("release-assets.githubusercontent.com",),
        # These tags published assets under an earlier filename. The tag and
        # its own SHA-256 still determine which bytes the manager accepts.
        asset_versions={
            "4.20.1": "4.20.0",
            "4.20.1-rc1": "4.20.0-rc1",
            "4.9.1": "4.9.0",
            "4.0.0-rc2": "4.0.0",
            "4.0.0-rc1": "4.0.0",
            "4.0.0-m5": "4.0.0",
            "4.0.0-m4": "4.0.0",
            "4.0.0-m3": "4.0.0",
        },
        targets={
            "macosx_13_0_x86_64": lean("darwin"),
            "macosx_13_0_arm64": lean("darwin_aarch64"),
            "linux_x86_64": lean("linux"),
            "linux_aarch64": lean("linux_aarch64"),
            "win_amd64": lean("windows"),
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
        cleanup_notice=(
            "Review Lake projects with venv-lean4 clean --project DIR before "
            "removing inventories. Custom outputs may remain (size unknown)."
        ),
    ),
    license="Apache-2.0",
)
