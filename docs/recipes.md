# Writing a recipe

Each project gets its own directory under [recipes](../recipes/). Put the definition in `recipe.py`, the package documentation in `README.md` and any project-specific tests in `test_*.py`. An optional `plugin.py` supplies Python hooks for the installed tools. The engine has no project registry.

Use a short directory name beginning with a lower-case letter, followed by lower-case letters, digits, underscores or hyphens. The directory identifies the recipe in Git. The `Package.name` field identifies its distribution on the index.

Choose a [distribution name](https://docs.pypi.org/project-management/choosing-a-name/) that describes what the user installs. For example, `demo-binary` can ship a single executable and `demo-toolchain` a complete SDK. The name also determines the cleanup command and private storage directory for wrapped tools. Renaming a distribution changes its [runtime digest](security.md#approve-the-launcher).

Set `release_url` to an HTTPS page for the whole upstream version, including every platform. PyPI [uses metadata from the first uploaded file](https://docs.pypi.org/api/json/). Every wheel should show the same **Upstream release** link. Exact archive URLs remain in the evidence. Older recipes without this field retain their original per-file metadata for reproducibility.

## Command wheels

This illustrative definition needs a real release URL and an independently verified digest before use.

```python
from wheel_recipes import Asset, Package, Runtime

recipe = Package(
    name="demo-binary",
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

## SDK downloaders

Choose a name such as `demo-downloader` when the package fetches the SDK on first use. Start with a `Package` containing fixed `SDK` targets, a `release_url`, a `Runtime` and an adjacent README. Review the upstream hashes independently. For each target, obtain the archive and measure the installation without running any of its programs.

```bash
wheel-recipes fetch recipes/demo --platform linux_x86_64 --out-dir inputs
wheel-recipes sdk-hash recipes/demo --platform linux_x86_64 --from-dir inputs
```

Add a `downloader` argument to the package. Import `Downloader` from `wheel_recipes`. Supply the measured SHA-256 for each tag. List only the exact additional HTTPS hosts the producer uses for redirects. Leave the tuple empty for direct downloads.

```python
downloader = Downloader(
    receipts={"linux_x86_64": approved_receipt_sha256},
    redirect_hosts=("assets.example.org",),
)
```

Each OS and CPU must select a single SDK. The installer understands fixed macOS, generic Linux and Windows targets. Confirm the minimum OS and runtime libraries yourself. An unsupported system can install the Python wheel and will fail before downloading an SDK. Document the version, supported hosts, first-use network and disk requirements, the `-fetch` and `-clean` commands and [verification options](security.md#verify-a-downloader).

```bash
wheel-recipes downloader-hash recipes/demo
# Copy the reviewed manifest digest into the README's --manifest-sha256 argument.
wheel-recipes build recipes/demo --downloader --out-dir dist/new
```

Commit an adjacent `requirements.txt` whose first line is `demo-downloader==1.2.3 --hash=sha256:<wheel-digest>`. Use the printed wheel SHA-256 after reproducing the wheel independently. Pin any decoder versions and include approved hashes of the supported dependency wheels on subsequent lines. Keep this file outside the wheel to avoid a circular hash. Update it when any wheel input changes. The catalog checks the approved wheel digest again before uploading.

The public release contains one `py3-none-any` wheel. The SDKs remain available for local bundled builds with `--platform` or `--all`. A downloader builds offline without an SDK once the receipt hashes are recorded. Release preparation checks every archive and recomputes every receipt.

Interactive progress goes to standard error. Use `WHEEL_RECIPES_PROGRESS=off` to silence it. On Python 3.12+ with an independently installed and trusted `ansi_footer` module, `WHEEL_RECIPES_PROGRESS=ansi-footer` enables a live footer. This setting opts into running that module. The downloader never installs a renderer and uses plain progress when it is absent. Redirected streams receive no progress output.

## Upstream archives

Inventory each distinct precompiled OS and CPU combination in a release. When the same build comes in several formats, choose one official archive with verification evidence. Use `targets` for fixed wheel tags. For releases that depend on the exact host OS version or CPU byte order, use a second mapping, `archives`, with selectors such as `freebsd-amd64`. Each value is an ordinary `Asset` or `SDK`. Both mappings share the same pins and runtime policy.

After [installing the generator](#build-locally), list the available selectors and save one original download in a fresh directory. These commands execute the trusted recipe. Set `PROJECT` and `SELECTOR` to the chosen directory name and selector.

```bash
wheel-recipes targets "recipes/${PROJECT:?}"
wheel-recipes fetch "recipes/$PROJECT" --platform "${SELECTOR:?}" --out-dir inputs
```

`fetch` accepts a wheel tag or an archive selector. It verifies the SHA-256 of the entire download and any pinned checksum list or signature bundle before writing the final files. A matching bundle hash does not authenticate a signer. Use the project's verification instructions for that. Add `--from-dir DIR` to verify local copies offline.

For a fixed wheel tag use `build --platform TAG`. For an archive selector on a supported host, build against the current interpreter's [platform tag](https://packaging.python.org/en/latest/specifications/platform-compatibility-tags/) instead.

```bash
wheel-recipes build "recipes/$PROJECT" --native "$SELECTOR" --from-dir inputs --out-dir dist/new
```

`--native` checks the OS, CPU, interpreter bitness and, where needed, byte order. It supports matching BSD, AIX, Solaris, illumos and Linux MIPS targets. Solaris and illumos both identify as SunOS, so select the correct archive yourself. Keep these wheels on the build host. Some platform tags omit details such as MIPS byte order. If a host cannot be matched or has no suitable Python interpreter, fetch the archive on another machine and follow upstream installation instructions. Raw downloads have no Wheel Recipes launcher, storage isolation or cleanup command.

`build --all` covers the fixed wheel targets only. CI never uploads archive selectors or host-specific builds. The `index candidate` label describes eligibility under this catalog's rules. Check actual availability and compatibility separately.

## Runtime settings

Set `runtime=Runtime()` to install a Python launcher with [private storage and cleanup](storage.md). Omitting `runtime` installs a command directly or uses a minimal POSIX script for each SDK command. The same [Runtime declaration](../wheel_recipes/policy.py) works for both kinds of archive.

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

Use a plugin for behavior that requires code, such as observing files before and after a child process runs. In `recipe.py`, import `read_plugin` from `wheel_recipes` and pass `plugin=read_plugin(__file__)` to `Runtime`. Placing an unreferenced file next to the recipe has no effect on a build.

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
- The [loader](../wheel_recipes/loader.py) reads an optional adjacent `README.md` for `recipe.py`. Use UTF-8 Markdown up to 64 KiB. It appears in the package description. Use absolute web links for PyPI. Document release sources, verification, installation, persistent state and cleanup. Avoid putting the final wheel digest inside its own inputs.

## Build locally

The generator and verifier require Python 3.11 or newer. The launchers in the generated wheels use the Python 3.9+ standard library in a virtual environment. Check the upstream program's platform requirements separately.

Choose a trusted recipe in the [catalog](../recipes/README.md). Review its code and any plugin before running it. From the repository root, set `PROJECT` to the recipe directory name and `PLATFORM` to one of the platform tags listed in its `targets`. The following POSIX shell commands build one wheel from a ZIP or tar.gz archive in a fresh output directory.

```bash
uv venv --python 3.11 .venv
uv pip install --python .venv/bin/python .
.venv/bin/wheel-recipes build "recipes/${PROJECT:?}" \
  --platform "${PLATFORM:?}" --out-dir "dist/$PROJECT"
```

For tar.zst inputs on Python 3.11–3.13, install the optional decoder with `uv pip install --python .venv/bin/python '.[zstd]'` before building. Python 3.14 and later use [`compression.zstd`](https://docs.python.org/3/library/compression.zstd.html) when available. Choose the upstream format that best fits the recipe. See [Adding an archive format](development.md#adding-an-archive-format) for other decoders. A downloader also needs the decoder in the user's environment and declares it in the wheel metadata.

## Verify a build

Use a fresh output directory from the project root. Supply the directory or the path to its `recipe.py`. Replace the illustrative project name, archive and digest with reviewed values. As a maintainer, obtain the runtime digest from a reviewed checkout and include it in the package README. The `runtime-hash` command executes the trusted recipe. It excludes the README, so the digest can appear in the instructions.

```bash
python -m wheel_recipes runtime-hash recipes/demo
python -m wheel_recipes build recipes/demo --all --out-dir dist/new
python -m wheel_recipes verify "$WHEEL" --archive "$ARCHIVE" \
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
