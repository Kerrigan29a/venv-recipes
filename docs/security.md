# Verifying a native wheel before installation

**Upstream verification is optional.** You can install and run a generated wheel without Wheel Recipes. A normal installation with `pip` or `uv` skips the comparison with the official archive.

Choose the check that answers your question.

| Question | How to check |
|---|---|
| Does the complete wheel match a reconstruction from the official archive? | Follow the steps below with a trusted copy of `wheel-recipes verify` and independently authenticated inputs. You can do this without obtaining or executing the recipe. |
| Am I installing the exact wheel I already trust? | [Install by hash](#install-the-approved-file) using a trusted wheel digest. Both [pip](https://pip.pypa.io/en/stable/topics/secure-installs/) and [uv](https://docs.astral.sh/uv/reference/cli/) support `--require-hashes`. |

You can combine both checks. The verifier's `--requirements` option records the wheel hash for the installer. Neither a `RECORD` file nor a digest inside `upstream.json` establishes who approved the package.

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

The upstream producer authenticates its own archive. A redistributor can add environment settings, cleanup behavior and Python code. A second digest binds the distribution name, all declared runtime settings and the SHA-256 of any packaged plugin. The expected executable path or SDK commands are separate inputs. The verifier regenerates the shared launcher from its own trusted source.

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

These [uv options](https://docs.astral.sh/uv/reference/cli/) restrict installation to local, approved wheels. This procedure assumes trusted environment variables, tools and local storage. The packaged launchers require Python 3.9 or newer and have no third-party dependencies. Use a separately reviewed dependency lock for the verifier itself.

Before running a tool, check which executable you will invoke. Prefer an explicit path such as `"$base/.venv/bin/demo"`. Keep unrelated packages and untrusted writers out of the environment. Delete the temporary directory when finished.

A [virtual environment](https://docs.python.org/3/library/venv.html) separates installed packages. A native executable, a Python recipe and a project's build scripts run with the permissions of their process. The installer's offline setting ends with the installer. Use OS isolation and restrict access to secrets, files and the network when evaluating untrusted code.

See the [threat assessment](../notes/threat-model.md) for limits, measured results, release controls and incident response.
