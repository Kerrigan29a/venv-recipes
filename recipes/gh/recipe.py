"""Install one verified GitHub CLI executable and its license per release."""

from venv_recipes import BinaryTemplate, GitHubReleases, Manager, Package, Runtime


def gh(target: str) -> BinaryTemplate:
    stem = "gh_{version}_" + target
    if target.startswith("windows"):
        return BinaryTemplate(f"{stem}.zip", "bin/gh.exe", "LICENSE")
    ext = "tar.gz" if target.startswith("linux") else "zip"
    return BinaryTemplate(f"{stem}.{ext}", f"{stem}/bin/gh", f"{stem}/LICENSE")


recipe = Package(
    name="venv-gh",
    version="0.4.1",
    license="MIT",
    runtime=Runtime(
        directories={"GH_CONFIG_DIR": "config/gh"},
        variables={
            "GH_TELEMETRY": "disabled",
            "GH_NO_UPDATE_NOTIFIER": "1",
            "GH_NO_EXTENSION_UPDATE_NOTIFIER": "1",
        },
        cleanup_notice=(
            "Manual review (size unknown)  Run gh auth status before deleting "
            "settings. OS keychain entries, Git, SSH and clones may remain."
        ),
    ),
    manager=Manager(
        source=GitHubReleases("cli/cli", checksums="gh_{version}_checksums.txt"),
        redirect_hosts=("release-assets.githubusercontent.com",),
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
    ),
)
