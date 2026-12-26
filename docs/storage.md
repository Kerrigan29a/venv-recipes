# Runtime files and cleanup

Each manager installs a small [Python launcher](recipes.md#runtime-settings). The launcher changes the environment of the child process. The parent shell keeps its settings. Each package gets a private directory under `<venv>/var/venv-recipes/<distribution>/`. The interpreter's prefix selects the environment even if the shell has a different `VIRTUAL_ENV`. The manager checks for `pyvenv.cfg` under that prefix before fetching or running an SDK. This check occurs when the command starts. The Python installer can still put the manager wheel in a different location.

The manager stores each tool version under `versions/<version>/tree/`. A sibling `lock.json` binds each installation to the release tag, URL, checksum and installation receipt. The `active` file selects a verified version. Use `<distribution> remove VERSION` to preview removing an inactive SDK and add `--apply` to remove it. A temporary copy of the archive and the extracted files coexist during installation. An interrupted extraction can leave staging data under `cache/downloads/`. The normal cache cleanup removes it. The install lock is released by the OS. Directly running a binary bypasses the launcher and its checks.

## Download recovery

The installed manager writes a partial archive to `cache/downloads/<sha256>.part` under its private state. After a network failure or interruption, repeat the same command. An exact version or approved lock keeps the release fixed. A changed upstream digest starts a different download. Commands never reuse a stored redirect URL, which might have expired or include credentials. If extraction fails, the manager keeps the downloaded archive. A new process rehashes cached bytes before considering a network request. With the complete archive and a matching approved lock, you can retry offline. Successful extraction removes the cached archive. Stop ongoing installs before previewing cache removal with `<distribution> clean` and applying it with `--apply`.

For transient errors, an individual request can be retried three times after 1, 2 and 4 seconds. A longer valid [Retry-After](https://www.rfc-editor.org/rfc/rfc9110.html#section-10.2.3) takes precedence. If the requested wait exceeds 30 seconds the manager stops and leaves partial bytes for a later invocation. The manager validates [partial responses](https://www.rfc-editor.org/rfc/rfc9110.html#section-14.4) before appending. A full response replaces earlier bytes. A stale partial file can require a clean download. TLS errors, disallowed origins and a mismatched full archive digest stop the operation. Only a matching complete SHA-256 permits extraction.

Press Ctrl+C during a download to stop the manager. It exits with status 130 and keeps the previous selection. A subsequent run can resume the transfer even if you interrupted a retry countdown. Progress settings affect only the display. Once a native tool takes over, it handles its own interrupts.

The generator’s `fetch` command retries within a single invocation. Building a wheel runs offline. Persistent partial files are limited to the installed manager. Local archives supplied by the user stay untouched.

## What goes where

Consult the [individual recipe READMEs](../recipes/) for the upstream locations, redirections and remaining side effects. These descriptions also appear on the corresponding package pages.

The [launcher](../venv_recipes/_runtime.py) sets `HOME`, the four XDG base directories for config, data, cache and state, plus `TMPDIR`, `TEMP` and `TMP`. On Windows it also sets `USERPROFILE`, `APPDATA` and `LOCALAPPDATA`. Tool-specific paths override inherited storage variables. Explicit command-line options can still choose other paths.

Existing settings and credentials may be hidden. A program can query the OS directly, inherit a key agent or ignore environment variables. SSH, editors and operating system services can retain state. This is path redirection without a filesystem or network sandbox.

Use absolute paths to real data, especially with sync tools. The shell can expand `~` before launch, while programs that expand it themselves may see the private home. To use ordinary locations for one invocation in a POSIX shell, prefix the command with `VENV_RECIPES_USE_SYSTEM=1`. This also disables project tracking. A marker inside the environment reminds you to check the tool's normal locations on the next cleanup. Check the recipe's README for any settings that still apply. Storage outside the environment in this mode is your responsibility.

## Clean up before removing the environment

Stop running tools and background jobs. Finish pending transfers and unmount filesystems. Review saved credentials and back up settings you want to keep. Run the following commands **before** uninstalling a manager or deleting the environment. Replace `<distribution>` with the manager's package name.

| Goal | Preview | Apply |
|---|---|---|
| Remove caches, partial downloads and temporary files | `<distribution> clean` | `<distribution> clean --apply` |
| Review recorded outputs for one project, where supported | `<distribution> clean --project DIR` | `<distribution> clean --project DIR --apply` |
| Remove all private state for this manager, including every SDK and saved account | `<distribution> clean --all` | `<distribution> clean --all --apply` |

The previous `<distribution>-clean` entry point accepts the same flags. Cleanup works offline even without a selected SDK. Each manager has a separate report.

1. Read the default preview. It groups private files by directory and shows the logical bytes selected for removal and kept. A normal cleanup preserves installations, settings and inventories.
2. Check any external paths. **Manual review** means you decide whether to keep or remove the item. Shared files and external credentials may be used by other installations. Consult the [recipe](../recipes/) for the exact locations and limitations.
3. For recipes with a project cleanup hook, review each project separately before deleting its inventory. Only an explicit `--project DIR --apply` can request project cleanup. `--all` never selects a project outside the private directory.
4. Save any report you still need. Deleting the environment or applying `--all` loses its local tracking records. Uninstalling the wheel alone leaves the private state available for reuse.

The manager uses one zero-byte coordination file at `<venv>/var/venv-recipes/.<distribution>.lock` to prevent simultaneous installation, removal and cleanup. It stays outside the removable directory so Windows can hold the lock during deletion. The OS releases the lock on exit. Removing the environment also removes this file. Running tools and other applications can still change files during a scan.

### What the sizes mean

Sizes add up regular file lengths per path. Hard links, compression, sparse files and filesystem allocation can change the space you actually recover. The scanner skips symbolic links and Windows junctions. An interrupted or unreadable scan reports an incomplete size or `size unknown`. Cleanup refuses to remove a private tree that it cannot inspect completely. Unmount volumes first, including bind mounts that share a filesystem with their parent.

A recipe can compare file metadata before and after the command. Changed paths are stored locally under the manager's private directory, without copying arguments, environment variables or file contents. When you run `clean`, the manager checks each path again. The reported size is the whole file's current length. A separate project inventory can include names and file metadata for safe cleanup. Project totals may include pre-existing files. No home directory scan is required.

Reports cover the paths declared by each recipe. A path change cannot prove which process wrote it. Custom output paths, helpers, background jobs and interrupted commands can escape observation. A missing warning cannot establish that the tool left no trace. The cleaner never deletes a file based solely on a path in a report. Review [plugins](recipes.md#optional-plugin) before use, as they run with your permissions.

## Installer state

The manager starts **after** the installer finishes. [uv](https://docs.astral.sh/uv/concepts/cache/) and [pip](https://pip.pypa.io/en/stable/topics/caching/#disabling-caching) can keep shared caches outside the environment. The manager cannot attribute those files to a single installation. To avoid a persistent installer cache, start with an existing Python and use one of the following options.

```sh
uv --no-cache --no-python-downloads venv --python /absolute/path/to/python .venv
# Activate the environment, then choose one installer.
uv --no-cache --no-python-downloads pip install --only-binary=:all: "<distribution>"
python -m pip install --no-cache-dir --only-binary=:all: "<distribution>"
```

With pip, use an environment that already includes pip, for example one created with `python -m venv .venv`. The no-cache flags do not remove previously cached data. `uv tool install` has its own persistent environment and executable links. Use `uv tool uninstall` for that installation.
