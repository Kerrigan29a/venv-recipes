# Runtime files and cleanup

Recipes using a runtime profile install an upstream program and a small Python launcher. The launcher changes the environment of the child process. The parent shell keeps its settings. Each package gets a private directory under `<venv>/var/wheel-recipes/<distribution>/` and keeps the original executable under `<venv>/share/wheel-recipes/<distribution>/bin/`. Neither path depends on the active shell's `VIRTUAL_ENV`. Directly running the original binary bypasses the launcher.

## What goes where

Consult the [individual recipe READMEs](../recipes/) for the upstream locations, redirections and remaining side effects. These descriptions also appear on the corresponding package pages.

The [launcher](../wheel_recipes/_runtime.py) sets `HOME`, the four XDG base directories for config, data, cache and state, plus `TMPDIR`, `TEMP` and `TMP`. On Windows it also sets `USERPROFILE`, `APPDATA` and `LOCALAPPDATA`. Tool-specific paths override inherited storage variables. Explicit command-line options can still choose other paths.

Existing settings and credentials may be hidden. A program can query the OS directly, inherit a key agent or ignore environment variables. SSH, editors and operating system services can retain state. This is path redirection without a filesystem or network sandbox.

Use absolute paths to real data, especially with sync tools. The shell can expand `~` before launch, while programs that expand it themselves may see the private home. To intentionally use ordinary locations for one invocation, run `WHEEL_RECIPES_USE_SYSTEM=1 gh auth status` in a POSIX shell. This also disables project tracking. Go still uses the bundled SDK and `GOTOOLCHAIN=local`. Storage outside the environment in this mode is your responsibility.

## Clean up before removing the environment

1. Stop background processes, finish transfers and unmount filesystems. Back up any data you need to keep. Review shared credentials and remote grants separately.
2. Run `<distribution>-clean` for a preview. Append `--apply` to remove caches and temporary files. `--all` selects the entire private directory, including settings, installed extensions, saved accounts, credentials and inventories.
3. For profiles with project tracking, preview `<distribution>-clean --project .` in the same project directory. Use `--apply` to remove recorded outputs. Do this before removing the private inventory. Avoid concurrent writers.
4. Removing the environment removes its private directories. Uninstalling an individual wheel can leave its runtime state behind. A reinstallation in the same environment can reuse that state.

The cleaner checks for `pyvenv.cfg`, refuses redirected state paths and never reads a deletion target from tool settings or shell variables. Use a private, trusted environment. A project inventory is best-effort attribution. Concurrent writes can be misclassified and an interrupted launcher can miss files. Use a disposable working directory for experiments. A cleanup script cannot safely infer ownership of shared files in a home directory.

## Installer state

These launchers start **after** installation. [uv caching](https://docs.astral.sh/uv/concepts/cache/) and interpreter downloads have their own locations. Use an existing Python with `uv --no-cache --no-python-downloads venv --python /absolute/path/to/python .venv` and the same flags for `uv pip install`. For pip use `--no-cache-dir`. `uv tool install` has its own persistent environment and executable links. Use `uv tool uninstall` for that installation.
