# Writing a recipe

Each project gets its own directory under [recipes](../recipes/). Place the executable definition in `recipe.py` and project documentation in `README.md`. Use a short directory name beginning with a lower-case letter, followed by lower-case letters, digits, underscores or hyphens. The directory identifies the recipe in Git and release tags. The `Package.name` field identifies its distribution on the index.

## Command wheels

This illustrative definition needs a real release URL and an independently verified digest before use.

```python
from wheel_recipes import Asset, Package

recipe = Package(
    name="local-demo",
    version="1.2.3",
    license="MIT",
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

An `SDK(url, root, profile, sha256)` describes a complete POSIX toolchain. Pin the archive directly. The root must identify the upstream directory. The trusted profile defines which commands to expose. The generator copies internal links as files, normalizes modes to 0644 or 0755, and rejects unsafe paths, duplicates, dangling links, cycles and special files. It limits each compressed tar input to 1 GiB, the expanded tree to 6 GiB and the wheel to 2 GiB. Allow space for reconstruction during verification. Different DEFLATE implementations can produce different wheel bytes.

## Settings and package description

- Set `runtime` to a supported [launcher profile](../wheel_recipes/_runtime.py) that matches the command or SDK. This adds [private storage and cleanup](storage.md). Omitting the option preserves direct command installation or the original POSIX SDK launcher.
- Set `local_only=True` to exclude a recipe from both indexes. Local builds still accept all declared targets.
- Use numeric versions with two to four components. A packaging change can use `revision=1` to produce a [post-release](https://packaging.python.org/en/latest/discussions/versioning/) such as `1.2.3.post1`. Increment the revision for each change to already published bytes.
- The [loader](../wheel_recipes/loader.py) reads an optional adjacent `README.md` for `recipe.py`. Use UTF-8 Markdown up to 64 KiB. It appears in the package description. Use absolute web links for PyPI. Document release sources, verification, installation, persistent state and cleanup. Avoid putting the final wheel digest inside its own inputs.

## Build and verify

Use a fresh output directory from the project root. Supply the directory or the path to its `recipe.py`. Replace the illustrative project name, archive and digest with reviewed values.

```bash
python -m wheel_recipes build recipes/demo --all --out-dir dist/new
python -m wheel_recipes verify "$WHEEL" --archive "$ARCHIVE" \
  --binary demo-1.2.3/bin/demo --sha256 "$ARCHIVE_SHA256" \
  --readme recipes/demo/README.md --requirements dist/new/verified.txt
```

Use `--platform TAG` instead of `--all` for one target. Add `--from-dir DIR` to read original files under their upstream names. Output files are created exclusively. A failed build can leave earlier targets behind. For tar.zst archives use the generator's zstd extra on Python 3.11–3.13 or the standard library decoder where available on Python 3.14 and newer.

See [verification](security.md) for trust inputs, [publishing](publishing.md) for release tags and [the recipe catalog](../README.md#quick-start) for working examples.

## Release checklist

- Check redistribution permissions, notices, name collisions, [PyPI terms](https://policies.python.org/pypi.org/Terms-of-Use/) and [storage quotas](https://docs.pypi.org/project-management/storage-limits/). Prefer publication by the original producer.
- Test each advertised [platform tag](https://packaging.python.org/en/latest/specifications/platform-compatibility-tags/) on the minimum supported OS. The generator cannot certify compatibility.
- Separate build and verification from publication credentials. Publish only reviewed outputs using [Trusted Publishing and attestations](https://docs.pypi.org/attestations/producing-attestations/). [Publisher provenance](https://docs.pypi.org/using-pypi/package-security/provenance/) and the producer's archive evidence answer different questions.
- Document the upstream URL, signer, recipe revision, archive, executable and final wheel digests outside the wheel. Provide update history and a security contact.
- Place a notice next to the install command on each package page. Identify the unofficial redistribution, explain that upstream verification is optional and link to the verification instructions for that release.
