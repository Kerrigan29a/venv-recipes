# Writing a recipe

Use `venv-<tool>` for new public packages in this catalog. Keep the upstream command names, and use the distribution name as the manager command. The prefix is a naming convention. Check ownership and [PyPI naming restrictions](https://docs.pypi.org/project-management/choosing-a-name/) for each distribution.

Each project gets its own directory under [recipes](../recipes/). Put the definition in `recipe.py`, the package documentation in `README.md` and any project-specific tests in `test_*.py`. An optional `plugin.py` supplies Python hooks for the installed tools. The engine has no project registry.

Use a short directory name beginning with a lower-case letter, followed by lower-case letters, digits, underscores or hyphens. The directory identifies the recipe in Git. The `Package.name` field identifies its distribution on the index.

The generator and verifier require Python 3.11 or newer. The installed managers support Python 3.9+. A recipe is trusted Python code. Review it before running any generator command that takes a recipe path.

## SDK managers

Each recipe describes a command or a whole SDK hosted by its producer. The distribution version tracks the Python manager. The recipe describes where to discover upstream versions and how to select their assets. A new upstream release that follows those rules needs no recipe edit or PyPI upload.

```python
from venv_recipes import GitHubReleases, Manager, Package, Runtime, SDKTemplate

recipe = Package(
    name="venv-demo",
    version="0.1.0",
    license="MIT",
    runtime=Runtime(),
    manager=Manager(
        source=GitHubReleases("example/demo", tag_prefix="v"),
        redirect_hosts=("release-assets.githubusercontent.com",),
        targets={
            "linux_x86_64": SDKTemplate(
                archive="demo-{version}-linux.tar.gz",
                root="demo-{version}",
                commands=("demo", "formatter"),
                commands_since={"formatter": "2.3.0"},
            ),
        },
    ),
)
```

Use one template per supported OS and CPU. Common identifiers are `linux_x86_64`, `linux_aarch64`, `win_amd64`, `win_arm64`, `macosx_13_0_x86_64` and `macosx_13_0_arm64`. A macOS identifier specifies a minimum OS version. Prefer `linux_<cpu>` for new Linux targets. Existing `manylinux_…` identifiers are persistent lock keys. The manager uses the CPU portion for selection. If the **upstream executable** needs a minimum glibc version, declare it explicitly on `Manager`, for example `minimum_glibc={"linux_x86_64": "2.28"}`. This rejects hosts where the required version is unavailable or cannot be determined. Leave static commands unconstrained.

The only placeholder is `{version}`. For each URL the provider combines a reviewed origin, tag prefix, version and filename. It rejects conflicting metadata. Specify any additional download redirect hosts explicitly, without wildcards.

- `GitHubReleases("example/demo")` uses the project's [latest release](https://docs.github.com/en/rest/releases/releases) and excludes drafts and previews by default. To require a published checksum list for current releases, add `checksums="demo-{version}_checksums.txt"`. Both the list and the archive are checked against the available GitHub SHA-256 values. The named entry must match. Cleartext OpenPGP messages can supply the list. Authenticating the signature is a separate step.
- `JSONReleases(url="https://example.org/dl/", index="https://example.org/dl/?all=1", tag_prefix="demo")` uses a JSON array of records with `version`, a boolean `stable` flag and `files`. Each archive record has `kind="archive"`, the matching `version`, a `filename` beginning with the tag and a dot, and a `sha256`. The highest numeric stable version wins regardless of index order. Compact `rcN`, `betaN` and hyphenated previews require an explicit choice.

For a single command replace the SDK template with a `BinaryTemplate`. The manager installs the exact executable as `bin/demo` and the notice as `LICENSE`. Use `demo.exe` on Windows. For a notice embedded in another document, set `license_section=LicenseSection("License", "Credits")` to keep the exact text between unique heading lines, including the first heading. Only the two selected regular files reach the installed tree.

```python
from venv_recipes import BinaryTemplate

linux = BinaryTemplate(
    archive="demo-{version}-linux.zip",
    binary="demo-{version}/bin/demo",
    license_file="demo-{version}/LICENSE",
)
```

Use `commands_since` for a tool introduced in a specific numeric release series, including its prereleases. List only the commands available on each host. If a tag reused a different release's archive name and root, declare a reviewed exception such as `asset_versions={"2.1.1": "2.1.0"}` on the manager. The tag and digest still belong to the requested release.

The manager command uses the distribution name. `venv-demo list` shows stable releases and `list --all` includes previews. Both use metadata only. Use `info VERSION` for the expected archive digest and URL. A tool invocation selects the latest stable release only on first use. `use VERSION` installs or switches explicitly. `use stable` refreshes the selection. `list --installed` and `current` work offline. Provide an adjacent README documenting the host requirements, download size, storage, cleanup and [security options](security.md#verify-a-manager). Installation by package name alone trusts whoever supplied the manager.

## Build locally

From a reviewed checkout, run `uv run --no-project --python 3.14 python -m venv_recipes` in place of `venv-recipes` if the generator is not installed. Use a fresh output directory. Building the Python wheel requires neither network access nor a copy of the upstream program.

```bash
venv-recipes manager-hash recipes/demo
# Include the approved manifest digest next to --manifest-sha256 in the README.
venv-recipes build recipes/demo --out-dir dist/new
```

Commit an adjacent `requirements.txt`. Its first line must be `venv-demo==0.1.0 --hash=sha256:<wheel-digest>`. Use the printed wheel SHA-256 after reproducing the wheel independently. On subsequent lines include the reviewed pins for `ansi-footer`, `wcwidth` and any required decoder, with environment markers and approved wheel hashes. Keep this file outside the wheel to avoid a circular hash. Include an exact install example, the verification command with a wheel filename and manifest digest, and a row in the [catalog](../recipes/README.md). Run `python -m scripts.review` to see the proposed updates together. The [release guide](publishing.md#prepare-the-pull-request) describes the checks.

The public release contains one `py3-none-any` wheel. For a new release, CI resolves the current stable version once, checks the archive SHA-256 for each declared platform and measures the extracted contents without executing them. That exercise tests the policy against current release data. Future downloads are verified separately. See [SDK locks](security.md#verify-the-sdk).

## Upstream archives

Declare an upstream archive for each distinct OS and CPU build. When a producer offers several formats of the same build, choose one with good verification evidence and a suitable download size. `Manager.targets` holds automatically selected hosts. Put other supported archive layouts in `Manager.archives` using selectors such as `freebsd-amd64`. Those are available by explicit request. Only managed targets get launchers. Additional archive selectors stay in the reviewed recipe. They remain available to `targets`, `fetch` and `sdk-lock`, and are excluded from both the installed manager and its manifest. Keep counts of extra archives in the catalog so changing them leaves package metadata alone.

```bash
venv-recipes targets recipes/demo
venv-recipes fetch recipes/demo --platform linux_x86_64 \
  --sdk-version 2.3.0 --sha256 "$ARCHIVE_SHA256" --out-dir inputs
```

`fetch` accepts a managed platform or additional archive selector. It verifies the complete download before saving the original file and refuses to overwrite an existing one. Omit `--sdk-version` for the current stable release. Online, you can omit `--sha256` if the provider supplies a digest. To verify a local copy offline, give `--from-dir DIR`, the exact version and SHA-256. Raw archives have no launcher, private storage or cleanup command. For repeatable managed installations, [derive a lock from the verified file](security.md#derive-an-sdk-lock-independently).

ZIP and tar.gz use the standard library. To measure a tar.zst archive on Python 3.11–3.13, install the generator's `zstd` extra. Python 3.14+ uses `compression.zstd` when available. Generated managers declare the required decoder in their own metadata. [Additional formats](development.md#adding-an-archive-format) can use third-party dependencies.

## Interactive progress

Managers install `ansi-footer==0.8.0` on Python 3.9 and newer. A fresh install keeps a four-step result on interactive standard error. The header identifies the upstream tool, version and platform.

| Step | What it measures |
|---|---|
| `Download` | Bytes fetched from the approved release. Local and cached inputs are labeled separately. |
| `Check SHA-256` | Compare the archive digest with the lock, supplied hash or upstream evidence before extraction. |
| `Extract` | Count files written to the staging directory and build their inventory. |
| `Check files` | Read the installed files and compare their contents, paths and executable bits with the inventory. |

One footer uses the library’s native progress bars and refreshes about ten times per second, including during network waits. A gray dot marks each pending step. Only the marker takes the tree color. A spinner marks the active step. When space is limited, the footer shows just that step and restores the tree as space returns. A quick executable check generally finishes before the renderer loads.

The transfer percentage includes bytes kept across retries. Speed and ETA use only bytes received since the latest request. During backoff the count stays visible alongside a retry countdown. An unknown total still allows a count and a rate. Extraction counts files and bytes as it writes them. The subsequent `Check files` step uses both totals with `ansi_footer.estimators.LinearCostEstimator`. It samples every 128 files and waits for at least three seconds and 5% of both totals before showing an estimate. Small or uniform workloads may finish without an ETA. A separate `check` has only the file count in the receipt and skips the estimate.

Reaching 100% only completes the count. The manager still compares digests and activates the release before reporting success.

Progress uses interactive standard error. The default `auto` mode uses the dark palette on an interactive Unicode terminal and falls back to ASCII when necessary. Set `VENV_RECIPES_PROGRESS` to `dark`, `light` or `ascii` for a specific appearance, `plain` for a text counter or `off` for silence. A nonempty `NO_COLOR` suppresses color. The manager never probes terminal input. An unavailable renderer falls back to text. A redirected standard error or `TERM=dumb` disables progress. JSON and other command results go to standard output. Presentation failures never authorize downloaded bytes or change verification results.

The independent generator has no display dependency. Its `fetch`, `sdk-lock`, `snapshot` and `audit` commands default to plain progress. To use the footer there, install the reviewed renderer in the generator environment and set `VENV_RECIPES_PROGRESS=ansi-footer`. The generator never loads packages from the environment under inspection.

## Runtime settings

Each package declares a [Runtime](../venv_recipes/policy.py). Use `runtime=Runtime()` for the default [private storage and cleanup](storage.md) policy.

Apply the [design principles](../README.md#design-principles) on each supported OS. Check where the tool writes on first use and during a typical task. Redirect every configurable storage path the default launcher misses. Respect explicit output paths and document any remaining external effects in the package README.

| Argument | Behavior |
|---|---|
| `directories` | Map environment variables to private directories to create. |
| `files` | Map variables to private files. Only their parent directories are created. |
| `variables` | Set literal values, for example to disable an update check. System mode skips these settings. |
| `always` | Set variables even in system mode. The literal token `{install}` expands to the selected tool's root containing `bin/`. |
| `cleanup_notice` | Show manual checks and possible external effects during each cleanup. |
| `writable_directories` | Set to `True` for tools that leave read-only directories. The cleaner makes directories writable within the selected private tree before removal. |
| `plugin` | Use `read_plugin(__file__)` to include an adjacent, reviewed Python module. |

Use upper-case environment names once each. Private paths are relative to the distribution's state directory. Use forward slashes and avoid empty components, `.` and `..`. The default cleaner removes `cache/` and `tmp/` on request. Put persistent data in other subdirectories.

Use `cleanup_notice` when a manual check is enough. Add a project cleanup hook only when the recipe can reliably identify disposable files. If ownership is uncertain, report the path and size when known and leave the file in place.

## Optional plugin

Use a plugin for behavior that requires code, such as observing files before and after a child process runs. In `recipe.py`, import `read_plugin` from `venv_recipes` and pass `plugin=read_plugin(__file__)` to `Runtime`. Placing an unreferenced file next to the recipe has no effect on a build.

The example below is a complete `plugin.py`. It sets a variable for one command and delegates execution to the generic launcher.

```python
from __future__ import annotations

from pathlib import Path


def run(command: str, args: list[str], env: dict[str, str], root: Path) -> int | None:
    if command == "compiler":
        env["DEMO_WORK"] = str(root / "tmp")
    return None
```

- `run(command, args, env, root)` receives the executable basename, the full argument list starting with the absolute binary path, the child environment and the private state directory. Return `None` to delegate or an integer exit code if the plugin ran the command itself. System mode bypasses this hook.
- `watch_files(command, args, env)` returns individual file paths to check before and after the child runs. Choose only predictable local outputs. The launcher records paths whose metadata changed outside the environment. A later cleanup reports their current size and never deletes them. The hook runs only when execution is delegated to the launcher. Avoid inferring paths from arbitrary arguments or storing secrets.
- `project_paths(root: Path, project: Path | None)` yields specific project files or directories for read-only size reports. With no project argument, consult private records of previous runs. Validate those records and restrict directory scans to well-defined locations. Keep shared output separate from private storage.
- `clean_project(root: Path, project: Path, apply: bool) -> None` enables `<distribution> clean --project DIR`. The project is resolved to an existing path. Preview when `apply` is false. Restrict removal to recorded outputs that still match a fresh inspection. Leave uncertain files in place. The normal cache and full-state cleanup operations remain available separately.

Define only the hooks your recipe needs. Use Python 3.9-compatible standard library code in one regular UTF-8 file up to 64 KiB. Keep module import free of side effects. The builder checks syntax and hook names without importing the plugin. The installed launcher imports its own packaged copy. **Plugins run with the user's permissions**, including when the cleaner loads them. Review them as carefully as the native program.

## Packaging and description

- Set `local_only=True` to exclude a recipe from both indexes. The manager can still be built offline.
- Use numeric versions with two to four components. A packaging change can use `revision=1` to produce a [post-release](https://packaging.python.org/en/latest/discussions/versioning/) such as `1.2.3.post1`. Increment the revision for each change to already published bytes.
- The [loader](../venv_recipes/loader.py) uses the adjacent `README.md` as the package description. Use UTF-8 Markdown up to 64 KiB. Use absolute web links for PyPI. Document release sources, verification, installation, persistent state and cleanup. Avoid putting the final wheel digest inside its own inputs.

## Release checklist

- Check redistribution permissions, notices, name collisions, [PyPI terms](https://policies.python.org/pypi.org/Terms-of-Use/) and [storage quotas](https://docs.pypi.org/project-management/storage-limits/). Prefer publication by the original producer.
- Test each managed executable on its minimum supported OS. The generator cannot certify compatibility.
- Separate build and verification from publication credentials. Review each recipe before merging. If you run your own catalog, [choose how GitHub Actions authenticates](own-catalog.md). Check the producer's archive evidence separately.
- Record the reviewed source commit and wheel hash. Document any authenticated upstream evidence and keep reference locks outside the wheel.
- Place a notice next to the install command on each package page. Identify the unofficial package, distinguish automatic checks from optional ones and link to verification instructions for that release.
