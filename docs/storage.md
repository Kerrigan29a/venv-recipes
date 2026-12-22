# Runtime files and cleanup

Recipes using [Runtime](recipes.md#runtime-settings) install a small Python launcher. The launcher changes the environment of the child process. The parent shell keeps its settings. Each package gets a private directory under `<venv>/var/venv-recipes/<distribution>/`. The interpreter's prefix selects the environment even if the shell has a different `VIRTUAL_ENV`. The manager checks for `pyvenv.cfg` under that prefix before fetching or running an SDK. This check occurs when the command starts. The Python installer can still put the manager wheel in a different location.

Bundled tools live under `<venv>/share/venv-recipes/<distribution>/bin/`. [Managers](recipes.md#sdk-managers) store SDKs under `versions/<version>/tree/`. A sibling `lock.json` binds each installation to the release tag, URL, checksum and installation receipt. The `active` file selects a verified version. Use `<distribution> remove VERSION` to preview removing an inactive SDK and add `--apply` to remove it. A temporary copy of the archive and the extracted files coexist during installation. An interrupted extraction can leave staging data under `cache/downloads/`. The normal cache cleanup removes it. The install lock is released by the OS. Directly running a binary bypasses the launcher and its checks.

## Download recovery

The installed manager writes a partial archive to `cache/downloads/<sha256>.part` under its private state. After a network failure or interruption, repeat the same command. An exact version or approved lock keeps the release fixed. A changed upstream digest starts a different download. Commands never reuse a stored redirect URL, which might have expired or include credentials. If extraction fails, the manager keeps the downloaded archive. A new process rehashes cached bytes before considering a network request. With the complete archive and a matching approved lock, you can retry offline. Successful extraction removes the cached archive. Stop ongoing installs before previewing cache removal with `<distribution>-clean` and applying it with `--apply`.

For transient errors, an individual request can be retried three times after 1, 2 and 4 seconds. A longer valid [Retry-After](https://www.rfc-editor.org/rfc/rfc9110.html#section-10.2.3) takes precedence. If the requested wait exceeds 30 seconds the manager stops and leaves partial bytes for a later invocation. The manager validates [partial responses](https://www.rfc-editor.org/rfc/rfc9110.html#section-14.4) before appending. A full response replaces earlier bytes. A stale partial file can require a clean download. TLS errors, disallowed origins and a mismatched full archive digest stop the operation. Only a matching complete SHA-256 permits extraction.

Generator builds and fetches can retry during a single invocation. Persistent partial files are limited to the installed manager. Local archives supplied by the user stay untouched.

## What goes where

Consult the [individual recipe READMEs](../recipes/) for the upstream locations, redirections and remaining side effects. These descriptions also appear on the corresponding package pages.

The [launcher](../venv_recipes/_runtime.py) sets `HOME`, the four XDG base directories for config, data, cache and state, plus `TMPDIR`, `TEMP` and `TMP`. On Windows it also sets `USERPROFILE`, `APPDATA` and `LOCALAPPDATA`. Tool-specific paths override inherited storage variables. Explicit command-line options can still choose other paths.

Existing settings and credentials may be hidden. A program can query the OS directly, inherit a key agent or ignore environment variables. SSH, editors and operating system services can retain state. This is path redirection without a filesystem or network sandbox.

Use absolute paths to real data, especially with sync tools. The shell can expand `~` before launch, while programs that expand it themselves may see the private home. To use ordinary locations for one invocation in a POSIX shell, prefix the command with `VENV_RECIPES_USE_SYSTEM=1`. This also disables project tracking. Check the recipe's README for any settings that still apply. Storage outside the environment in this mode is your responsibility.

## Clean up before removing the environment

1. Stop background processes, finish transfers and unmount filesystems. Back up any data you need to keep. Review shared credentials and remote grants separately.
2. Run `<distribution>-clean` for a preview. Append `--apply` to remove caches and temporary files. `--all` selects the entire private directory, including settings, installed extensions, saved accounts, credentials and inventories.
3. If the recipe supplies a [project cleanup plugin](recipes.md#optional-plugin), preview `<distribution>-clean --project .` in the same project directory. Use `--apply` to remove recorded outputs. Do this before removing the private inventory. Avoid concurrent writers.
4. Removing the environment removes its private directories. Uninstalling a manager leaves its SDKs behind. After any project cleanup, use `<distribution>-clean --all --apply` before uninstalling to remove all versions and private state. A reinstallation in the same environment can reuse a compatible installed SDK and its previous selection.

The built-in cleaner checks for `pyvenv.cfg`, refuses redirected state paths and never reads a deletion target from tool settings or shell variables. Recipe plugins run arbitrary Python with your permissions and define their own project cleanup rules. Review them before use. A project inventory is best-effort attribution. Concurrent writes can be misclassified and an interrupted launcher can miss files. Use a disposable working directory for experiments. A cleanup script cannot safely infer ownership of shared files in a home directory.

## Installer state

These launchers start **after** installation. [uv caching](https://docs.astral.sh/uv/concepts/cache/) and interpreter downloads have their own locations. Use an existing Python with `uv --no-cache --no-python-downloads venv --python /absolute/path/to/python .venv` and the same flags for `uv pip install`. For pip use `--no-cache-dir`. `uv tool install` has its own persistent environment and executable links. Use `uv tool uninstall` for that installation.
