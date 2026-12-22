# Runtime files and cleanup

The five recipes with `revision=1` install an upstream program and a small Python launcher. The launcher changes the environment of the child process. The parent shell keeps its settings. Each package gets a private directory under `<venv>/var/wheel-recipes/<distribution>/` and keeps the original executable under `<venv>/share/wheel-recipes/<distribution>/bin/`. Neither path depends on the active shell's `VIRTUAL_ENV`. Directly running the original binary bypasses the launcher.

## What goes where

The package descriptions below also appear in wheel metadata. They list ordinary upstream locations, redirections and remaining side effects.

| Package | Inside its private directory | Outside the environment |
|---|---|---|
| [local-gh](../wheel_recipes/readmes/gh.md) | `config/gh`, `state/gh` including extensions, `data/gh`, `cache/gh` | OS keychain, OAuth grants, explicit Git operations, external programs and downloads |
| [local-rclone](../wheel_recipes/readmes/rclone.md) | `config/rclone.conf`, `cache/rclone`, `tmp` | Sync destinations, mounts, backend state and explicit log or work paths |
| [local-gum](../wheel_recipes/readmes/gum.md) | Editor drafts in `tmp`, private home and XDG directories | Requested log files, shell redirections, editors and commands Gum runs |
| [local-go](../wheel_recipes/readmes/go.md) | Module and build caches, `data/go`, `config/env`, `state/telemetry`, `tmp` | Module files, binaries written to the project, test data, VCS tools and programs you run |
| [local-lean](../wheel_recipes/readmes/lean.md) | Lake configuration, Lake and Mathlib caches, Elan home, per-project inventories | Project `.lake/`, manifests, output paths, dependencies and build scripts |

The [launcher](../wheel_recipes/_runtime.py) sets `HOME`, the four XDG base directories for config, data, cache and state, plus `TMPDIR`, `TEMP` and `TMP`. On Windows it also sets `USERPROFILE`, `APPDATA` and `LOCALAPPDATA`. Tool-specific paths override inherited storage variables. For example, an exported `RCLONE_CONFIG` is replaced in the child. Explicit command-line options can still choose other paths.

Existing settings and credentials may be hidden. [GitHub CLI](https://cli.github.com/manual/gh_help_environment) can still use environment tokens. A program can query the OS directly, inherit a key agent or ignore environment variables. SSH, editors and operating system services can retain state. This is path redirection without a filesystem or network sandbox.

Use absolute paths to real data, especially with sync tools. The shell can expand `~` before launch, while programs that expand it themselves may see the private home. To intentionally use ordinary locations for one invocation, run `WHEEL_RECIPES_USE_SYSTEM=1 gh auth status` in a POSIX shell. This also disables project tracking. Go still uses the bundled SDK and `GOTOOLCHAIN=local`. Storage outside the environment in this mode is your responsibility.

## Clean up before removing the environment

1. Stop the program and its background processes. Finish transfers and unmount rclone filesystems. Its cache can contain pending writes or bisync information. Check accounts with `gh auth status` and log out of the intended account before deleting settings if needed. Review shared credentials and remote grants separately.
2. Run the package's cleanup command for a preview. Add `--apply` to remove caches and temporary files. `--all` includes the entire private directory, including settings, installed extensions, saved remotes, credentials and inventories. Make a secure backup first if you need any of them.
3. For Lake, clean each project **before** removing its inventory. In the directory used to invoke `lake`, run `local-lean-clean --project .` and inspect the list. Use `--project . --apply` to remove those files. Run one build at a time.
4. Removing the venv removes all five private directories. Uninstalling an individual wheel can leave its runtime state behind. A reinstallation in the same environment can reuse that state.

```bash
.venv/bin/local-gh-clean
.venv/bin/local-go-clean --apply
.venv/bin/local-gum-clean --all --apply
.venv/bin/local-rclone-clean --all
.venv/bin/local-lean-clean --project /path/to/project
```

On Windows use `.venv\Scripts\local-gh-clean.exe`, for example. The cleaner looks for `pyvenv.cfg`, refuses redirected state paths and never reads a deletion target from a tool's settings or a shell variable. Use a private, trusted environment. Do not share it with another writer.

### Lake project files

The launcher compares regular files under `.lake/build` and `.lake/config` before and after the `lake` subprocess. It records relative names, device and inode numbers, size, and change and modification times. An inventory is specific to the environment and absolute working directory. Cleanup scans those same subtrees again, ignores symbolic links and skips changed files. It removes newly created directories only if they are empty and still have their recorded identity. It leaves existing directories, manifests, pre-existing files, checkouts, custom paths and outputs from other working directories alone.

This is best-effort attribution. Concurrent writes can be misclassified. A killed launcher can miss files. Use a disposable project directory for experiments with untrusted builds. A cleaner cannot undo arbitrary program execution or safely infer ownership of shared files in a home directory.

## Installer state

These launchers start **after** installation. [uv caching](https://docs.astral.sh/uv/concepts/cache/) and interpreter downloads have their own locations. Use an existing Python with `uv --no-cache --no-python-downloads venv --python /absolute/path/to/python .venv` and the same flags for `uv pip install`. For pip use `--no-cache-dir`. `uv tool install` has its own persistent environment and executable links. Use `uv tool uninstall` for that installation.
