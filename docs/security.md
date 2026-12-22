# Verify a wheel before installation

**There are two separate downloads for an SDK downloader.** A normal install by name trusts the Python package selected by `pip` or `uv`. The installed downloader then checks the upstream archive automatically, before extraction. A replacement downloader could skip those checks. Verify the Python wheel before giving it control.

For a bundled wheel the comparison with the official archive remains optional. A normal installation by name skips it.

Choose the check that answers your question.

| Question | How to check |
|---|---|
| Does the downloader implement a specific reviewed policy? | [Reproduce the downloader](#verify-a-downloader) without executing it or importing the recipe. |
| Does the complete wheel match a reconstruction from the official archive? | Follow the steps below with a trusted copy of `wheel-recipes verify` and independently authenticated inputs. You can do this without obtaining or executing the recipe. |
| Am I installing the exact wheel I already trust? | [Install by hash](#install-the-approved-file) using a trusted wheel digest. Both [pip](https://pip.pypa.io/en/stable/topics/secure-installs/) and [uv](https://docs.astral.sh/uv/reference/cli/) support `--require-hashes`. |

You can combine both checks. The verifier's `--requirements` option records the wheel hash for the installer. Neither a `RECORD` file nor a digest inside `upstream.json` establishes who approved the package.

## Verify a downloader

### Install from an approved lock

Use a new private environment. Obtain `recipes/<project>/requirements.txt` from a reviewed Git commit, independently of the wheel. Inspect the file before use. It should contain an exact package version and wheel digest, plus any required decoder versions, environment markers and hashes. The lock is short enough to store in your project. Python 3.14+ builds with `compression.zstd` avoid an external Zstandard decoder.

```bash
uv --no-config --no-cache pip install --python .venv/bin/python \
  --only-binary=:all: --require-hashes -r "$APPROVED_REQUIREMENTS"
```

Pinning the version alone leaves the installer free to select any eligible file for that version. Hash checking restricts it to the approved bytes. Both the lock and the installer matter. A compromised Git revision could authorize a harmful wheel. An existing environment can already contain modified files.

### Reproduce the Python wheel offline

For a separate audit use the exact reviewed generator revision corresponding to the release. Obtain the manifest digest from a trusted source independent of the candidate. Confirm all upstream URLs and SHA-256 values against the producer's release evidence. Review the launcher, any plugin, allowed redirect hosts, platform choices and expected installation hashes. Maintainers can run `wheel-recipes downloader-hash recipes/demo` on a trusted checkout. That command executes the recipe.

```bash
"$VERIFIER_PYTHON" -I -B -m wheel_recipes verify-downloader "$WHEEL" \
  --manifest-sha256 "$APPROVED_MANIFEST_SHA256" --readme "$TRUSTED_README" \
  --requirements verified.txt
```

The verifier treats the wheel as data. It checks the manifest digest, verifies plugin bytes, regenerates the launcher, dependencies and entry points from trusted code and compares the entire wheel byte for byte. It rejects extra files even if the internal inventory agrees with them. No SDK, network, recipe execution or imports from the candidate are needed. Compare the returned wheel digest with the lock. The generated `verified.txt` covers the local wheel only. For a required decoder include separately reviewed dependencies in the install as well.

### Verify the second download

- `<distribution>-fetch --info` prints the expected SHA-256 and exact upstream URL for the selected host. Compare with the official release. Use this command only after trusting the downloader.
- `<distribution>-fetch` prepares the SDK without running it. For offline use, provide `--archive PATH`. Both paths authenticate the complete private copy before decompression and check the extracted inventory before exposing the SDK. There is no update to a floating version or fallback to a different archive.
- `<distribution>-fetch --check` rehashes installed files against the pinned receipt. Each launch checks that receipt and the selected command. Set `WHEEL_RECIPES_VERIFY_SDK=1` to recheck all files on every launch, including libraries. This reads the full SDK each time.
- `WHEEL_RECIPES_OFFLINE=1` disables the downloader's network access. The upstream program, its plugins and project code retain their own network access.

An attacker who can write to the interpreter, its imports or the launcher can disable checks. Keep the environment private and avoid concurrent writers. The [downloader threat assessment](../notes/downloader-security.md) covers the trust assumptions and remaining risks.

## Decide what to accept

1. Use a known installation of Python, uv and the verifier. Keep the verifier in a separate environment with reviewed dependencies. Record its artifact hash. Work in a private directory outside the received project, with a trusted `PATH` and no publishing credentials.
2. Record the expected distribution, upstream project, version, packaging revision, platform, wheel filename, command path or ordered SDK commands, archive name and origin. Get the archive digest or signing policy independently of the wheel. For a launcher, also obtain an approved runtime digest. Choose the verification method before downloading. If a signature is required, stop if it is missing or fails.
3. Check that the release is still approved. A previously valid digest remains valid after a withdrawal. Compare the candidate filename with the approved filename, including any `.postN` revision. Check the target against the intended OS and architecture.

| Input | What to provide to `verify` |
|---|---|
| SDK | `--sdk compiler,formatter` with the exact ordered command list and an independent archive `--sha256`. |
| Command | `--binary` with the exact member path and either an independent archive `--sha256` or an authenticated `--checksums` file. |
| Command with a Sigstore bundle | `--binary`, the approved workflow `--identity` and `--release OWNER/REPO@TAG`. Use an independently trusted Cosign installation. Pass `--trusted-root PATH` for offline trust material. |
| OpenPGP-signed checksums | Authenticate the list separately and pass the approved archive digest or list. |
| Any recipe with `Runtime` | `--runtime-sha256 HEX` from a separate trusted source. Required for wrapped commands and SDKs, including those with no plugin. |
| Package documentation | `--readme PATH` compares the Markdown with a trusted copy without running the recipe. Without this option, the verifier uses the wheel's own Markdown as a declaration. |

## Approve the launcher

The upstream producer supplies evidence for its own archive. A redistributor can add environment settings, cleanup behavior and Python code. A second digest binds the distribution name, any declared release URL, runtime settings and the SHA-256 of any packaged plugin. The expected executable path or SDK commands are separate inputs. The verifier regenerates the shared launcher from its own trusted source.

Use the digest from an independently reviewed release record or trusted checkout. A value copied from the candidate wheel or its package page cannot authenticate that same wheel. A maintainer can run `wheel-recipes runtime-hash recipes/demo` on a trusted checkout. **This command executes the recipe.** The offline `verify` command only reads data and compares the plugin bytes. It never imports the recipe, launcher or plugin. Providing a runtime digest also rejects a wheel that silently drops its launcher.

Version 0.6 uses schema 5 for wrapped commands and schema 6 for SDKs. To reproduce wheels made with older fixed launchers, use the matching reviewed verifier version. Keep its digest with the release record.

## Reconstruct the wheel

Find the project in the [recipe catalog](../recipes/README.md) and open its README for the exact arguments. The example below assumes a wrapped command and independently verified digests. Omit `--runtime-sha256` for direct installation without a runtime. Set the paths and variables before running it.

```bash
set -eu
"$VERIFIER_PYTHON" -I -B -m wheel_recipes verify "$WHEEL" \
  --binary "$MEMBER" --archive "$ARCHIVE" --readme "$TRUSTED_README" \
  --runtime-sha256 "$APPROVED_RUNTIME_SHA256" \
  --sha256 "$ARCHIVE_SHA256" --requirements verified.txt
```

The verifier checks the archive and reconstructs the complete wheel, including the launchers, cleanup commands and package descriptions. Use the reviewed verifier revision that generated the wheel. It uses some declarations supplied by the wheel itself. **You still have to approve the release identity.** After a successful check, inspect the manifest without importing the received package.

```bash
"$VERIFIER_PYTHON" -I -B - "$WHEEL" <<'PY'
import json
import sys
import zipfile

with zipfile.ZipFile(sys.argv[1]) as wheel:
    (manifest,) = [p for p in wheel.namelist() if p.endswith(".dist-info/upstream.json")]
    print(json.dumps(json.loads(wheel.read(manifest)), indent=2))
PY
```

Compare the name, version, revision, target, upstream URL, runtime settings, SDK root or member paths and license with your release record. If you have an expected wheel hash, compare it with the result as well. Stop on any discrepancy. Differences in SDK compression can require investigation even when the file contents agree.

The generated file binds the absolute local wheel URL to the verified **wheel** digest. Keep it under your control between verification and installation. Never substitute a requirements file supplied next to an untrusted download. Anyone able to change both the file and the wheel can change the install decision.

## Install the approved file

Use a new private environment and a trusted, already installed Python. This example uses a local requirements file containing just the approved wheel and its SHA-256. For several native wheels, supply another `-r` argument per verified file.

```bash
set -eu
base=$(mktemp -d)
uv --no-config --offline --no-cache --no-python-downloads venv \
  --python "$(command -v python3)" "$base/.venv"
uv --no-config --offline --no-cache --no-python-downloads pip install \
  --python "$base/.venv/bin/python" --no-index --no-deps \
  --only-binary :all: --require-hashes -r verified.txt
```

These [uv options](https://docs.astral.sh/uv/reference/cli/) restrict installation to local, approved wheels. This procedure assumes trusted environment variables, tools and local storage. Bundled launchers use the Python 3.9+ standard library. Only use `--no-deps` when all dependencies are accounted for. Use a separately reviewed dependency lock for the verifier itself.

Before running a tool, check which executable you will invoke. Prefer an explicit path such as `"$base/.venv/bin/demo"`. Keep unrelated packages and untrusted writers out of the environment. Delete the temporary directory when finished.

A [virtual environment](https://docs.python.org/3/library/venv.html) separates installed packages. A native executable, a Python recipe and a project's build scripts run with the permissions of their process. The installer's offline setting ends with the installer. Use OS isolation and restrict access to secrets, files and the network when evaluating untrusted code.

See the [threat assessment](../notes/threat-model.md) for limits, measured results, release controls and incident response.

## Check an installed environment for changes

Use this optional check before a sensitive build or when investigating unexpected behavior. It works with bundled tools and downloaded SDKs. It follows the [Tripwire](https://github.com/Tripwire/tripwire-open-source) approach of comparing files with a previously approved baseline. The Python [installation record](https://packaging.python.org/en/latest/specifications/recording-installed-packages/) can omit hashes and does not track arbitrary additions after installation.

1. Start with a new, private environment. Verify every input independently and finish installing any SDKs you intend to use. Stop processes writing to the environment.
2. Run the verifier **from a separate trusted Python installation**. Use an absolute path for `VERIFIER_PYTHON`. Take the baseline once and keep the resulting SHA-256 in protected storage independent of the target and the baseline file. The inventory includes filenames, so keep it private.

```bash
"$VERIFIER_PYTHON" -I -B -m wheel_recipes snapshot \
  --venv .venv --output approved-environment.jsonl
```

The snapshot streams [JSON Lines](https://jsonlines.org/) into a private work file and publishes the completed reference only after writing its final count. Choose an output directory outside the environment on a filesystem that supports hard links. If interrupted, rerun the snapshot command with `--resume` and the same output path. Keep the adjacent `.partial` file protected. A partial file cannot serve as a completed baseline.

Only resume an observation that you trust. Resumption reuses the saved prefix while paths and file metadata match. A torn last line or a mismatch restarts hashing at that point. Metadata alone cannot prove the earlier bytes are still present. After resuming, run a full audit before approving the new baseline. Discard untrusted checkpoints and start fresh under a different filename.

3. Later, supply the saved digest as `APPROVED_SHA256`. Recomputing it from the candidate inventory would allow an attacker to replace both copies. Leave the environment idle during the scan.

```bash
"$VERIFIER_PYTHON" -I -B -m wheel_recipes audit \
  --venv .venv --baseline approved-environment.jsonl --sha256 "$APPROVED_SHA256"
```

Both commands use the generator's Python 3.11+ interpreter, even when the target uses Python 3.9. The default `--jobs auto` uses half the available logical CPUs rounded up when the GIL is enabled, or all available CPUs for a free-threaded interpreter with the GIL disabled. It respects reported affinity and caps concurrency at 32 readers. This is a starting point. Storage and load matter. Pass `--jobs N` to choose 1–32 threads, including `--jobs 1` for sequential scans. Worker count does not affect the inventory format or digest.

A full audit always starts from scratch. The verifier never launches the target interpreter. It reads all regular files, including SDK libraries, launchers, dependencies, `.pth` files, bytecode, settings and caches. It records file types, permission bits and owner IDs as reported by the OS. It hashes symlink destinations as link text without following links. Unsupported special files and junctions stop the scan. The limits are 500,000 paths and a 128 MiB inventory.

A mismatch returns a nonzero exit code and lists up to 30 added, changed or removed paths. Treat unexplained changes as a reason to stop and rebuild from trusted inputs. Preserve the old evidence. For an intentional upgrade, review the differences before approving a new baseline under a different filename. Even normal commands can create caches and bytecode. Full scans make the most sense for a stable, dedicated environment.

This measures changes between observations. It cannot detect a compromise that predates the baseline or a temporary change that was reverted. It does not cover the contents of external symlink targets, the OS, external interpreters, extended attributes or ACLs. A compromised verifier or a concurrent writer can invalidate the result. A hash is useful only while the approved value remains trustworthy. Protect or sign it outside the environment.
