# Writing a recipe

Use `venv-<tool>` for new public packages in this catalog. Keep the upstream command names, and use the distribution name as the manager command. The prefix is a naming convention. Check ownership and [PyPI naming restrictions](https://docs.pypi.org/project-management/choosing-a-name/) for each distribution.

Each project gets its own directory under [recipes](../recipes/). Put the definition in `recipe.py`, the package documentation in `README.md` and any project-specific tests in `test_*.py`. An optional `plugin.py` supplies Python hooks for the installed tools. The engine has no project registry.

Use a short directory name beginning with a lower-case letter, followed by lower-case letters, digits, underscores or hyphens. The directory identifies the recipe in Git. The `Package.name` field identifies its distribution on the index.

The distribution name also determines the cleanup command and private storage directory for wrapped tools. Renaming a distribution changes its [runtime digest](security.md#approve-the-launcher).

For bundled wheels, set `release_url` to an HTTPS page for the whole upstream version, including every platform. PyPI [uses metadata from the first uploaded file](https://docs.pypi.org/api/json/). Every wheel should show the same **Upstream release** link. Exact archive URLs remain in the evidence. Older recipes without this field retain their original per-file metadata for reproducibility.

## Command wheels

This illustrative definition needs a real release URL and an independently verified digest before use.

```python
from venv_recipes import Asset, Package, Runtime

recipe = Package(
    name="venv-demo",
    version="1.2.3",
    license="MIT",
    runtime=Runtime(
        directories={"DEMO_CACHE": "cache/demo"},
        files={"DEMO_CONFIG": "config/demo.ini"},
        variables={"DEMO_AUTO_UPDATE": "off"},
    ),
    targets={
        "macosx_13_0_x86_64": Asset(
            url="https://example.org/demo-1.2.3.tar.gz",
            binary="demo-1.2.3/bin/demo",
            license_file="demo-1.2.3/LICENSE",
            sha256="0" * 64,
        ),
    },
)
```

A recipe is trusted Python code with the builder's permissions. It defines a `Package` called `recipe`. Each target pairs a wheel platform tag with an official archive. Keep the executable's original name. Pin the archive directly or pass `checksums=Pin(url, sha256)` for a GNU-style list with one exact match per filename. A `signature=Pin(...)` can also preserve a Sigstore bundle. Authenticating a signature requires an independent signing policy.

An `Asset` selects a regular executable and license file. When the notice is part of a larger document, use `license_section=LicenseSection("First heading", "Next heading")`. Each heading must occur exactly once on its own line. The selected bytes include the first heading and stop before the second. The source document can be up to 4 MiB. The selected notice must fit in 1 MiB.

Command wheels accept ZIP, tar.gz and tar.zst inputs. Current limits are 100 MiB per archive or wheel, 256 MiB per decompressed tar and 1 MiB per evidence file. Command inputs are processed in memory.

## SDKs

An `SDK(url, root, commands, sha256)` describes a complete toolchain from a ZIP, tar.gz or tar.zst archive. Pin the archive directly. The root identifies the upstream directory. List the command names under its `bin/` directory in an ordered tuple. For example, `commands=("compiler", "formatter")` exposes two tools. For a single command use `("compiler",)`. During verification pass the same ordered names as `--sdk compiler,formatter`.

Windows SDKs require `runtime=Runtime(...)`. The builder looks up `bin/compiler.exe` for `compiler` and creates a console entry point named `compiler`. List only the commands available on each platform. Other files stay inside the SDK. On Unix, each declared command must have its executable bit set.

The generator copies internal tar links as files, normalizes modes to 0644 or 0755, and rejects unsafe paths, duplicates, dangling links, cycles, ZIP links and special files. It limits each input to 1 GiB, the expanded tree to 6 GiB and the wheel to 2 GiB. Allow space for reconstruction during verification. Different DEFLATE implementations can produce different wheel bytes.

## SDK managers

Choose a manager for a command or complete SDK that should stay on its producer's release service. The distribution version tracks the Python manager. The recipe describes where to discover upstream versions and how to select their assets. A new upstream release that follows those rules needs no recipe edit or PyPI upload.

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

Use one template per OS and CPU. The only placeholder is `{version}`. For each URL the provider combines a reviewed origin, tag prefix, version and filename. It rejects conflicting metadata. Specify any additional download redirect hosts explicitly, without wildcards.

- `GitHubReleases("example/demo")` uses the project's [latest release](https://docs.github.com/en/rest/releases/releases) and excludes drafts and previews by default. To require a published checksum list for current releases, add `checksums="demo-{version}_checksums.txt"`. Both the list and the archive are checked against the available GitHub SHA-256 values. The named entry must match. Cleartext OpenPGP messages can supply the list. Authenticating the signature is a separate step.
- `JSONReleases(url="https://example.org/dl/", index="https://example.org/dl/?all=1", tag_prefix="demo")` uses a JSON array of records with `version`, a boolean `stable` flag and `files`. Each archive record has `kind="archive"`, the matching `version`, a `filename` beginning with the tag and a dot, and a `sha256`. The highest numeric stable version wins regardless of index order. Compact `rcN`, `betaN` and hyphenated previews require an explicit choice.

For a single command replace the SDK template with a `BinaryTemplate`. The manager installs the exact executable as `bin/demo` and the notice as `LICENSE`. Use `demo.exe` on Windows. The layout can include an optional `license_section=LicenseSection(...)` as for bundled command wheels. Only the two selected regular files reach the installed tree.

```python
from venv_recipes import BinaryTemplate

linux = BinaryTemplate(
    archive="demo-{version}-linux.zip",
    binary="demo-{version}/bin/demo",
    license_file="demo-{version}/LICENSE",
)
```

Use `commands_since` for a tool introduced in a specific numeric release series, including its prereleases. List only the commands available on each host. If a tag reused a different release's archive name and root, declare a reviewed exception such as `asset_versions={"2.1.1": "2.1.0"}` on the manager. The tag and digest still belong to the requested release.

The manager command uses the distribution name. `venv-demo list` shows stable releases and `list --all` includes previews. A tool invocation selects the latest stable release only on first use. `use VERSION` installs or switches explicitly. `use stable` refreshes the selection. `list --installed` and `current` work offline. Provide an adjacent README documenting the host requirements, download size, storage, cleanup and [security options](security.md#verify-a-manager). Installation by package name alone trusts whoever supplied the manager.

### Build the manager

Run these commands only on reviewed code. The generator can build the Python wheel without a network connection or an SDK.

```bash
venv-recipes manager-hash recipes/demo
# Include the approved manifest digest next to --manifest-sha256 in the README.
venv-recipes build recipes/demo --manager --out-dir dist/new
```

Commit an adjacent `requirements.txt`. Its first line must be `venv-demo==0.1.0 --hash=sha256:<wheel-digest>`. Use the printed wheel SHA-256 after reproducing the wheel independently. Pin decoder versions and include approved hashes of their supported wheels on subsequent lines. Keep this file outside the wheel to avoid a circular hash. Update it when any wheel input changes. PR tests rebuild each public manager and check the first line. The publication workflow checks the digest again before uploading.

The public release contains one `py3-none-any` wheel. CI resolves the current stable release once, checks the archive SHA-256 for each declared platform and measures the extracted contents without executing them. That exercise tests the policy against current release data. Future downloads are verified separately. See [SDK locks](security.md#verify-the-sdk).

### Build or fetch an individual SDK

```bash
venv-recipes fetch recipes/demo --platform linux_x86_64 \
  --sdk-version 2.3.0 --sha256 "$ARCHIVE_SHA256" --out-dir inputs
venv-recipes build recipes/demo --platform linux_x86_64 \
  --sdk-version 2.3.0 --sha256 "$ARCHIVE_SHA256" --from-dir inputs --out-dir dist/local
```

Online, omit `--sdk-version` to use the current stable release. You can omit `--sha256` when the release supplies a digest. Local inputs require an exact version and SHA-256. A local wheel uses the numeric upstream version and appends `-sdk` for a full SDK or `-binary` for a single command to the distribution name. Install it in a separate environment because the command names overlap. The manager itself also supports exact prerelease versions. Use `--all` for all managed targets of a numeric release with published digests.

Interactive progress goes to standard error. Use `VENV_RECIPES_PROGRESS=off` to silence it. On Python 3.12+ with an independently installed and trusted `ansi_footer` module, `VENV_RECIPES_PROGRESS=ansi-footer` enables a live footer. This setting opts into running that module. The manager never installs a renderer and uses plain progress when it is absent. Redirected streams receive no progress output.

## Upstream archives

Inventory each distinct precompiled OS and CPU combination in a release. When the same build comes in several formats, choose one official archive with verification evidence. Use `targets` for hosts that can be selected automatically. For other downloads use `archives` with selectors such as `freebsd-amd64`. A manager takes both mappings on `Manager` with [binary or SDK templates](#sdk-managers). Bundled recipes put the mappings on `Package` with fixed `Asset` or `SDK` values. Both mappings share the release and runtime policy.

After [installing the generator](#build-locally), list the available selectors and save one original download in a fresh directory. These commands execute the trusted recipe. Set `PROJECT` and `SELECTOR` to the chosen directory name and selector.

```bash
venv-recipes targets "recipes/${PROJECT:?}"
venv-recipes fetch "recipes/$PROJECT" --platform "${SELECTOR:?}" --out-dir inputs
```

`fetch` accepts a wheel tag or an archive selector. It verifies the SHA-256 of the entire download and any pinned checksum list or signature bundle before writing the final files. A matching bundle hash does not authenticate a signer. Use the project's verification instructions for that. Add `--from-dir DIR` to verify local copies offline.

For a fixed wheel tag use `build --platform TAG`. For an archive selector on a supported host, build against the current interpreter's [platform tag](https://packaging.python.org/en/latest/specifications/platform-compatibility-tags/) instead.

```bash
venv-recipes build "recipes/$PROJECT" --native "$SELECTOR" --from-dir inputs --out-dir dist/new
```

`--native` checks the OS, CPU, interpreter bitness and, where needed, byte order. It supports matching BSD, AIX, Solaris, illumos and Linux MIPS targets. Solaris and illumos both identify as SunOS, so select the correct archive yourself. Keep these wheels on the build host. Some platform tags omit details such as MIPS byte order. If a host cannot be matched or has no suitable Python interpreter, fetch the archive on another machine and follow upstream installation instructions. Raw downloads have no Venv Recipes launcher, storage isolation or cleanup command.

`build --all` covers the fixed wheel targets only. CI never uploads archive selectors or host-specific builds. The `index candidate` label describes eligibility under this catalog's rules. Check actual availability and compatibility separately.

## Runtime settings

Set `runtime=Runtime()` to install a Python launcher with [private storage and cleanup](storage.md). Omitting `runtime` installs a command directly or uses a minimal POSIX script for each SDK command. The same [Runtime declaration](../venv_recipes/policy.py) works for both kinds of archive.

| Argument | Behavior |
|---|---|
| `directories` | Map environment variables to private directories to create. |
| `files` | Map variables to private files. Only their parent directories are created. |
| `variables` | Set literal values during isolated execution, for example to disable an update check. |
| `always` | Set variables even in system mode. The literal token `{install}` expands to the packaged tool's root containing `bin/`. |
| `cleanup_notice` | Print a reminder when the user selects `--all`. |
| `writable_directories` | Set to `True` for tools that leave read-only directories. The cleaner makes directories writable within the selected private tree before removal. |
| `plugin` | Use `read_plugin(__file__)` to include an adjacent, reviewed Python module. |

Use upper-case environment names once each. Private paths are relative to the distribution's state directory. Use forward slashes and avoid empty components, `.` and `..`. The default cleaner removes `cache/` and `tmp/` on request. Put persistent data in other subdirectories.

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
- `clean_project(root: Path, project: Path, apply: bool) -> None` enables `<distribution>-clean --project DIR`. The project is resolved to an existing path. Preview when `apply` is false. Restrict removal to recorded outputs that still match a fresh inspection. Leave uncertain files in place. The normal cache and full-state cleanup operations remain available separately.

Define either hook or both. Use Python 3.9-compatible standard library code in one regular UTF-8 file up to 64 KiB. Keep module import free of side effects. The builder checks syntax and hook names without importing the plugin. The installed launcher imports its own packaged copy. **Plugins run with the user's permissions**, including when the cleaner loads them. Review them as carefully as the native program.

## Packaging and description

- Set `local_only=True` to exclude a recipe from both indexes. Local builds still accept all declared targets.
- Use numeric versions with two to four components. A packaging change can use `revision=1` to produce a [post-release](https://packaging.python.org/en/latest/discussions/versioning/) such as `1.2.3.post1`. Increment the revision for each change to already published bytes.
- The [loader](../venv_recipes/loader.py) reads an optional adjacent `README.md` for `recipe.py`. Use UTF-8 Markdown up to 64 KiB. It appears in the package description. Use absolute web links for PyPI. Document release sources, verification, installation, persistent state and cleanup. Avoid putting the final wheel digest inside its own inputs.

## Build locally

The generator and verifier require Python 3.11 or newer. The installed launchers and managers support Python 3.9+. Some managers declare a decoder dependency. Check the upstream program's platform requirements separately.

Choose a trusted recipe in the [catalog](../recipes/README.md). Review its code and any plugin before running it. From the repository root, set `PROJECT` to the recipe directory name and `PLATFORM` to one of the platform tags listed in its `targets`. The following POSIX shell commands build one wheel from a ZIP or tar.gz archive in a fresh output directory.

```bash
uv venv --python 3.11 .venv
uv pip install --python .venv/bin/python .
.venv/bin/venv-recipes build "recipes/${PROJECT:?}" \
  --platform "${PLATFORM:?}" --out-dir "dist/$PROJECT"
```

For tar.zst inputs on Python 3.11–3.13, install the optional decoder with `uv pip install --python .venv/bin/python '.[zstd]'` before building. Python 3.14 and later use [`compression.zstd`](https://docs.python.org/3/library/compression.zstd.html) when available. Choose the upstream format that best fits the recipe. See [Adding an archive format](development.md#adding-an-archive-format) for other decoders. An SDK manager also needs the decoder in the user's environment and declares it in the wheel metadata.

## Verify a build

Use a fresh output directory from the project root. Supply the directory or the path to its `recipe.py`. Replace the illustrative project name, archive and digest with reviewed values. As a maintainer, obtain the runtime digest from a reviewed checkout and include it in the package README. The `runtime-hash` command executes the trusted recipe. It excludes the README, so the digest can appear in the instructions.

```bash
python -m venv_recipes runtime-hash recipes/demo
python -m venv_recipes build recipes/demo --all --out-dir dist/new
python -m venv_recipes verify "$WHEEL" --archive "$ARCHIVE" \
  --binary demo-1.2.3/bin/demo --sha256 "$ARCHIVE_SHA256" \
  --runtime-sha256 "$APPROVED_RUNTIME_SHA256" \
  --readme recipes/demo/README.md --requirements dist/new/verified.txt
```

For a recipe without a runtime, omit both the hash command and `--runtime-sha256`. Use `--platform TAG` for one target. Add `--from-dir DIR` to read original files under their upstream names. Output files are created exclusively. A failed build can leave earlier targets behind.

See [verification](security.md) for trust inputs, [publishing](publishing.md) for automatic releases after a merge and [the recipe catalog](../recipes/README.md) for working examples.

## Release checklist

- Check redistribution permissions, notices, name collisions, [PyPI terms](https://policies.python.org/pypi.org/Terms-of-Use/) and [storage quotas](https://docs.pypi.org/project-management/storage-limits/). Prefer publication by the original producer.
- Test each advertised [platform tag](https://packaging.python.org/en/latest/specifications/platform-compatibility-tags/) on the minimum supported OS. The generator cannot certify compatibility.
- Separate build and verification from publication credentials. Review each recipe before merging. If you run your own catalog, [choose how GitHub Actions authenticates](own-catalog.md). Check the producer's archive evidence separately.
- Document the upstream URL, signer, recipe revision, archive, executable and final wheel digests outside the wheel. Provide update history and a security contact.
- Place a notice next to the install command on each package page. Identify the unofficial package, distinguish automatic checks from optional ones and link to verification instructions for that release.
