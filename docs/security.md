# Verify a wheel before installation

A version manager makes **two trust decisions**. First you install a Python wheel. Later the manager fetches a native tool or SDK. The manager checks the archive before extraction. A replacement manager could skip that check, so verify the wheel before giving it control.

| Question | How to check |
|---|---|
| Did I get the exact wheel I approved? | [Install by hash](#install-the-approved-file) using a protected wheel digest. Both [pip](https://pip.pypa.io/en/stable/topics/secure-installs/) and [uv](https://docs.astral.sh/uv/reference/cli/) support this. |
| Does the manager implement the reviewed release policy? | [Reproduce the manager](#verify-a-manager) without executing it or importing the recipe. |
| Will the manager install the SDK I approved? | [Verify the SDK](#verify-the-sdk) using an independent archive hash or a platform-specific lock. |
| Has anything changed since installation? | [Audit the environment](#check-an-installed-environment-for-changes) from a trusted external interpreter. |

The `--requirements` option on `verify-manager` records the approved wheel hash for the installer. Neither a `RECORD` file nor a digest inside `upstream.json` identifies who approved the package.

## Verify a manager

### Install from an approved lock

Use a new private environment. Obtain `recipes/<project>/requirements.txt` from a reviewed Git commit, independently of the wheel. Inspect the file before use. It should contain an exact package version and wheel digest, plus reviewed versions, environment markers and hashes for `ansi-footer`, its `wcwidth` dependency and any required decoder. Keep it with your project. Python 3.14+ builds with `compression.zstd` avoid an external Zstandard decoder.

```bash
uv --no-config --no-cache pip install --python .venv/bin/python \
  --only-binary=:all: --require-hashes -r "$APPROVED_REQUIREMENTS"
```

For a **TestPyPI-only preview**, split the reviewed requirements after the first line. Keep each decoder entry together with all its continuation lines. Install the dependencies from PyPI, then request the single manager from TestPyPI. The following commands assume a fresh activated environment and no additional indexes configured.

```bash
head -n 1 "$APPROVED_REQUIREMENTS" > manager.txt
tail -n +2 "$APPROVED_REQUIREMENTS" > dependencies.txt
uv --no-config pip install --default-index https://pypi.org/simple/ \
  --only-binary=:all: --require-hashes -r dependencies.txt
uv --no-config pip install --default-index https://test.pypi.org/simple/ \
  --only-binary=:all: --no-deps --require-hashes -r manager.txt
uv --no-config pip check
```

Pinning the version alone leaves the installer free to select any eligible file for that version. Hash checking restricts it to the approved bytes. Both the lock and the installer matter. A compromised Git revision could authorize a harmful wheel. An existing environment can already contain modified files.

### Reproduce the Python wheel offline

Use the exact reviewed generator revision corresponding to the package. Obtain the manifest digest from a trusted source independent of the candidate. Review the provider, repository, tag prefix, filename templates, allowed redirect hosts, platform choices, launcher and any plugin. Maintainers can run `venv-recipes manager-hash recipes/demo` in a trusted checkout. That command executes the recipe.

```bash
"$VERIFIER_PYTHON" -I -B -m venv_recipes verify-manager "$WHEEL" \
  --manifest-sha256 "$APPROVED_MANIFEST_SHA256" --readme "$TRUSTED_README" \
  --requirements verified.txt
```

Use the [matching source revision](development.md#reproduce-earlier-manager-builds). The verifier treats the wheel as data. It checks the manifest digest and plugin bytes, regenerates the launcher, dependencies and entry points from trusted code and compares the entire wheel byte for byte. It rejects extra files even if the internal inventory agrees with them. No SDK, network or recipe execution is needed. Compare the returned wheel digest with the approved lock. The generated `verified.txt` covers the local wheel only. Include separately approved hashes for the display and decoder dependencies.

## Verify the SDK

By default, first use selects the upstream stable release using the [recipe's provider](recipes.md#sdk-managers). The manager constructs the exact asset URL from the approved policy and checks the SHA-256 from release metadata against its private copy of the archive **before** extraction. This detects a corrupted download. A compromised release account could supply a harmful archive and a matching digest. An approved manager hash alone cannot authenticate future SDK releases.

For recipes that declare a checksum list, the manager hashes the list against the release metadata, looks up the exact filename and rejects a conflict with the archive digest. Those values can share a single source of trust. Reading a cleartext OpenPGP message does not verify its signature. An exact historical GitHub release with no published digests requires an independent archive hash. A missing required checksum list on the current release stops installation.

For a single-command manager the receipt covers the selected executable and license. A complete SDK receipt covers every installed file. The archive hash covers the original download in both cases.

Choose the level of assurance before running a tool. These examples use the [demo recipe](recipes.md#sdk-managers). Substitute the real project, version, host and archive name.

- **Inspect the release.** Run `venv-demo info 2.3.0` to print the digest and URL without installing. Compare them with independently authenticated upstream evidence. A release without a published digest requires an explicit SHA-256.
- **Pin the first download.** Run `venv-demo use 2.3.0 --sha256 "$APPROVED_SHA256"` in a new environment. The manager rejects a conflicting published digest. With `--archive PATH` and an exact version and SHA-256, it can install offline using your approval alone.
- **Require a specific installed tree.** Use a reviewed SDK lock as shown below. This also protects against a locally replaced receipt and local lock. Keep the approved copy outside the environment.

### Derive an SDK lock independently

Obtain the archive under its original name in `inputs/` and approve its SHA-256 separately. Use a trusted Python installation and a reviewed recipe. The verifier executes the recipe and measures the verified archive without installing it or running native code. Save the output in a new protected file. Check the command succeeded before using it.

```bash
set -eu
"$VERIFIER_PYTHON" -I -B -m venv_recipes sdk-lock recipes/demo \
  --platform linux_x86_64 --sdk-version 2.3.0 --from-dir inputs \
  --sha256 "$APPROVED_SHA256" > sdk.lock.json
```

A recipe can also supply optional reference locks under `recipes/<project>/locks/<version>/`. These capture previously measured files. Verify their provenance and compare them with your own approvals. They never select a version automatically.

Review the release, platform, exact URL, archive hash and receipt hash. In the environment with the approved manager, install and check that SDK.

```bash
venv-demo use --lock sdk.lock.json --archive inputs/demo-2.3.0-linux.tar.gz
venv-demo check --lock sdk.lock.json
```

Omit `--archive` to download the approved file directly. Neither path resolves a floating version. Alternatively, `venv-demo lock` verifies an existing installation and prints its lock. This records what was installed. It can repeat an approved observation, but cannot independently establish whether the first installation was safe.

### Recheck before running

Every launch compares the receipt to the local lock and rehashes the requested executable. Run `venv-demo check` for a full inventory, including libraries, or set `VENV_RECIPES_VERIFY_SDK=1` to recheck all files on every launch. These checks trust local state unless you supply `check --lock` with an independent lock. A writer with control over Python or the launcher could bypass them. Use an [external audit](#check-an-installed-environment-for-changes) for changes to the whole environment.

`VENV_RECIPES_OFFLINE=1` disables the manager's network access. The upstream program, its plugins and project code retain their own network access. Keep the environment private and avoid concurrent writers. See the [manager security review](../notes/threat-model.md).

## Install the approved file

Use a new private environment and a trusted, already installed Python. This example uses a local requirements file containing just the approved wheel and its SHA-256. Install the display dependencies and any required decoder separately from approved sources before using the manager.

```bash
set -eu
base=$(mktemp -d)
uv --no-config --offline --no-cache --no-python-downloads venv \
  --python "$(command -v python3)" "$base/.venv"
uv --no-config --offline --no-cache --no-python-downloads pip install \
  --python "$base/.venv/bin/python" --no-index --no-deps \
  --only-binary :all: --require-hashes -r verified.txt
```

These [uv options](https://docs.astral.sh/uv/reference/cli/) restrict installation to local, approved wheels. This procedure assumes trusted environment variables, tools and local storage. Only use `--no-deps` when all dependencies are accounted for. Use a separately reviewed dependency lock for the verifier itself.

Before running a tool, check which executable you will invoke. Prefer an explicit path such as `"$base/.venv/bin/demo"`. Keep unrelated packages and untrusted writers out of the environment. Delete the temporary directory when finished.

A [virtual environment](https://docs.python.org/3/library/venv.html) separates installed packages. A native executable, a Python recipe and a project's build scripts run with the permissions of their process. The installer's offline setting ends with the installer. Use OS isolation and restrict access to secrets, files and the network when evaluating untrusted code.

See the [threat assessment](../notes/threat-model.md) for limits, measured results, release controls and incident response.

## Check an installed environment for changes

Use this optional check before a sensitive build or when investigating unexpected behavior. It covers the Python manager and all installed tool versions. It follows the [Tripwire](https://github.com/Tripwire/tripwire-open-source) approach of comparing files with a previously approved baseline. The Python [installation record](https://packaging.python.org/en/latest/specifications/recording-installed-packages/) can omit hashes and does not track arbitrary additions after installation.

1. Start with a new, private environment. Verify every input independently and finish installing any SDKs you intend to use. Stop processes writing to the environment.
2. Run the verifier **from a separate trusted Python installation**. Use an absolute path for `VERIFIER_PYTHON`. Take the baseline once and keep the resulting SHA-256 in protected storage independent of the target and the baseline file. The inventory includes filenames, so keep it private.

```bash
"$VERIFIER_PYTHON" -I -B -m venv_recipes snapshot \
  --venv .venv --output approved-environment.jsonl
```

The snapshot streams [JSON Lines](https://jsonlines.org/) into a private work file and publishes the completed reference only after writing its final count. Choose an output directory outside the environment on a filesystem that supports hard links. If interrupted, rerun the snapshot command with `--resume` and the same output path. Keep the adjacent `.partial` file protected. A partial file cannot serve as a completed baseline.

Only resume an observation that you trust. Resumption reuses the saved prefix while paths and file metadata match. A torn last line or a mismatch restarts hashing at that point. Metadata alone cannot prove the earlier bytes are still present. After resuming, run a full audit before approving the new baseline. Discard untrusted checkpoints and start fresh under a different filename.

3. Later, supply the saved digest as `APPROVED_SHA256`. Recomputing it from the candidate inventory would allow an attacker to replace both copies. Leave the environment idle during the scan.

```bash
"$VERIFIER_PYTHON" -I -B -m venv_recipes audit \
  --venv .venv --baseline approved-environment.jsonl --sha256 "$APPROVED_SHA256"
```

Both commands use the generator's Python 3.11+ interpreter, even when the target uses Python 3.9. The default `--jobs auto` uses half the available logical CPUs rounded up when the GIL is enabled, or all available CPUs for a free-threaded interpreter with the GIL disabled. It respects reported affinity and caps concurrency at 32 readers. This is a starting point. Storage and load matter. Pass `--jobs N` to choose 1–32 threads, including `--jobs 1` for sequential scans. Worker count does not affect the inventory format or digest.

A full audit always starts from scratch. The verifier never launches the target interpreter. It reads all regular files, including SDK libraries, launchers, dependencies, `.pth` files, bytecode, settings and caches. It records file types, permission bits and owner IDs as reported by the OS. It hashes symlink destinations as link text without following links. Unsupported special files and junctions stop the scan. The limits are 500,000 paths and a 128 MiB inventory.

A mismatch returns a nonzero exit code and lists up to 30 added, changed or removed paths. Treat unexplained changes as a reason to stop and rebuild from trusted inputs. Preserve the old evidence. For an intentional upgrade, review the differences before approving a new baseline under a different filename. Even normal commands can create caches and bytecode. Full scans make the most sense for a stable, dedicated environment.

This measures changes between observations. It cannot detect a compromise that predates the baseline or a temporary change that was reverted. It does not cover the contents of external symlink targets, the OS, external interpreters, extended attributes or ACLs. A compromised verifier or a concurrent writer can invalidate the result. A hash is useful only while the approved value remains trustworthy. Protect or sign it outside the environment.
