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
2. Record the expected distribution, upstream project, version, packaging revision, platform, wheel filename, command path or SDK profile, archive name and origin. Get the archive digest or signing policy independently of the wheel. Choose the verification method before downloading. If a signature is required, stop if it is missing or fails.
3. Check that the release is still approved. A previously valid digest remains valid after a withdrawal. Compare the candidate filename with the approved filename, including any `.postN` revision. Check the target against the intended OS and architecture.

| Input | What to provide to `verify` |
|---|---|
| Go or Lean SDK | `--sdk go` or `--sdk lean` and an independent archive `--sha256`. See [SDK sources and exact commands](sdks.md#verify-the-original-archives). |
| Single command | `--binary` with the exact member path and either an independent archive `--sha256` or an authenticated `--checksums` file. |
| Single command with a Sigstore bundle | `--binary`, the approved workflow `--identity` and `--release OWNER/REPO@TAG`. Use a trusted Cosign installation. See the [signed example](recipes.md#verify-before-installing) for optional offline trust roots. |
| rclone with an OpenPGP-signed checksum list | Authenticate the list separately and pass the ZIP digest with `--sha256`. See [rclone verification](rclone.md#optional-verification). |

## Reconstruct the wheel

This example uses Go on an Intel Mac. Set `VERIFIER_PYTHON` to the absolute path of the Python interpreter in the trusted verifier environment. Set `ARCHIVE_SHA256` to the previously approved SHA-256 for the exact [Go archive](https://go.dev/dl/#go1.27.5). Place the two files in a private working directory. Start with an unused path for the requirements file.

```bash
set -eu
wheel=local_go-1.27.5.post1-py3-none-macosx_13_0_x86_64.whl
"$VERIFIER_PYTHON" -I -B -m wheel_recipes verify "$wheel" \
  --sdk go --archive go1.27.5.darwin-amd64.tar.gz \
  --sha256 "$ARCHIVE_SHA256" --requirements go-verified.txt
```

The verifier checks the archive and reconstructs the complete wheel, including the launchers, cleanup commands and package descriptions. Use the reviewed verifier revision that generated the wheel. It uses some declarations supplied by the wheel itself. **You still have to approve the release identity.** After a successful check, inspect the manifest without importing the received package.

```bash
"$VERIFIER_PYTHON" -I -B - "$wheel" <<'PY'
import json
import sys
import zipfile

with zipfile.ZipFile(sys.argv[1]) as wheel:
    (manifest,) = [p for p in wheel.namelist() if p.endswith(".dist-info/upstream.json")]
    print(json.dumps(json.loads(wheel.read(manifest)), indent=2))
PY
```

Compare the name, version, revision, target, upstream URL, runtime profile, SDK root or member paths and license with your release record. If you have an expected wheel hash, compare it with the result as well. Stop on any discrepancy. Differences in SDK compression can require investigation even when the file contents agree.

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
  --only-binary :all: --require-hashes -r go-verified.txt
```

These [uv options](https://docs.astral.sh/uv/reference/cli/) restrict installation to local, approved wheels. This procedure assumes trusted environment variables, tools and local storage. The native wheels have no Python dependencies. Use a separately reviewed dependency lock for the verifier itself.

Before running a tool, check which executable you will invoke. Prefer an explicit path such as `"$base/.venv/bin/go"`. Keep unrelated packages and untrusted writers out of the environment. Delete the temporary directory when finished.

A [virtual environment](https://docs.python.org/3/library/venv.html) separates installed packages. A native executable, a Python recipe and a project's build scripts run with the permissions of their process. The installer's offline setting ends with the installer. Use OS isolation and restrict access to secrets, files and the network when evaluating untrusted code.

See the [threat assessment](../notes/threat-model.md) for limits, measured results, release controls and incident response.
