# Finding files written by native tools

22 December 2026 · [Reproducible experiment](../examples/observe_files.py) · [Storage policy](../docs/storage.md)

## Recommendation

Combine source review, process tracing and a comparison of directories before and after each run. Each provides different evidence.

- Review tells us **which paths are possible** and which options change them.
- Process tracing tells us **who attempted which operation**, including temporary files, helper processes and failures.
- A final inventory tells us **what survived**. Repeat it after cleanup, uninstall and deletion of the environment.
- A separate ownership check answers **what we can remove**. A program may update a shared file, an intentional output or credentials. Seeing the write alone gives no permission to delete the result.

For this project, run a small disposable-directory test for every new or updated recipe. Use Linux system call tracing where possible, then check platform-specific behavior on macOS and Windows. Keep monitoring software out of the installed command. A reviewed launcher and narrow cleanup rules are enough for ordinary use.

## A small experiment that distinguishes the methods

Run `python3 -I -B examples/observe_files.py`. The program uses a temporary directory, creates one pre-existing file, then starts a controlled worker. The worker opens and removes a temporary file, changes a file from three bytes to three bytes, renames a second temporary file and starts a helper that creates a file. The observer pauses the worker twice so the observations are repeatable. All test files and raw traces are discarded.

| Operation | Final names and hashes | macOS directory kqueue and lsof | Linux strace |
|---|---|---|---|
| Open and delete `short.tmp` | Absent before and after | One directory event at each pause. lsof saw the file open at the first pause only. | `openat`, `unlink` |
| Change `old.txt` without resizing | SHA-256 changed | The directory event by itself could not identify this write. | `openat` with the path. This trace omitted write payloads. |
| Rename `next.tmp` to `kept.txt` | Only `kept.txt` appeared. | One final directory notification covered the remaining workload. | `openat` and `rename` showed both names. |
| Helper creates `from-child.txt` | The file appeared without a writer identity. | A sample of the parent alone cannot establish the helper's activity. | Following descendants exposed `openat` and `utimensat`. |

Measured on Intel macOS 15.7.4 and an [Ubuntu 24.04 GitHub runner](https://github.com/Kerrigan29a/wheel-recipes/actions/runs/51037077372/job/157575516366), using Python 3.14. On this Mac `fs_usage` required root, and a separate FSEvents stream for a private directory failed to start. No privileged trace was collected. Windows coverage below is based on documentation.

## Options and tradeoffs

| Method | Best use | Important blind spots |
|---|---|---|
| Source, dependency and documentation review | Locate default paths, environment settings, migrations, update checks, credentials, lazy writes and OS-specific branches. Inspect the exact release and its locked dependencies. | Build options, third-party libraries, launch helpers and runtime configuration can diverge from expectations. |
| Built-in path diagnostics | Identify resolved paths in a particular environment. Compare raw and wrapped runs. | A reported path can be unused. Other features can write elsewhere. Even a version or help command can initialize state. |
| Directory inventories and hashes | Find persistent additions, modifications and deletions. Compare file identity, type, permissions, timestamps and link targets. Hash when content matters. | Misses transient writes, changes reverted before the final scan and paths outside the scanned set. Concurrent writers can contaminate results. |
| Directory notifications | Find short-lived activity within known trees at modest cost. Use [FSEvents](https://developer.apple.com/library/archive/documentation/Darwin/Conceptual/FSEvents_ProgGuide/UsingtheFSEventsFramework/UsingtheFSEventsFramework.html), [kqueue](https://docs.python.org/3/library/select.html#kqueue-objects), [inotify](https://man7.org/linux/man-pages/man7/inotify.7.html) or [ReadDirectoryChangesW](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-readdirectorychangesw). Libraries such as [watchdog](https://python-watchdog.readthedocs.io/en/stable/) simplify portability. | Limited writer attribution. Events can coalesce. Buffers can overflow and new subdirectories can race watch registration. Re-scan on loss. |
| Open file inspection | Use [lsof](https://man7.org/linux/man-pages/man8/lsof.8.html) or [/proc/PID/fd](https://man7.org/linux/man-pages/man5/proc_pid_fd.5.html) to diagnose a running process and files still held open after unlink. | Sampling misses short opens. A handle gives no complete history of writes. |
| Process and OS tracing | Attribute file operations to the tool or its helpers. Follow process creation, exits, renames and failures. | Overhead, access restrictions, missed events, path resolution and sensitive logs. Shared services can act outside the descendant tree. |
| Application instrumentation | Add explicit diagnostics to code you own. Python [audit events](https://docs.python.org/3/library/audit_events.html) can cover the Python packaging process. | Python hooks cannot observe all native system calls after process replacement. Interposition is incomplete for static binaries and direct system calls. |
| Disposable filesystem or VM | Discover writes outside expected paths or confine experiments. Compare a clean home or a VM disk before and after. On Linux, [OverlayFS](https://docs.kernel.org/filesystems/overlayfs.html) exposes changes in an upper layer. [Bubblewrap](https://github.com/containers/bubblewrap) can provide a restricted view without Docker where namespaces are supported. | Setup cost, shared mounts, copy-up, whiteouts and changed behavior under restrictions. An isolated disk cannot undo remote effects. |

## OS-specific investigations

### macOS

Start with two private directories, one for the home and one for the project. Compare file inventories, watch known directories, and sample `lsof -nP -p PID`. For an unexplained write, use [Instruments file activity](https://developer.apple.com/documentation/xcode/reducing-disk-writes) or a short [fs_usage](https://developer.apple.com/library/archive/documentation/Performance/Conceptual/FileSystem/Articles/FileSystemCalls.html) session in an authorized test environment. Filter by PID or command, and include helpers. For example, an administrator could use `sudo fs_usage -w -f filesystem -t 15 COMMAND_NAME` while a separate unprivileged user runs the workload.

For process lineage and file events, Apple supplies [eslogger](https://developer.apple.com/videos/play/wwdc2022/110345/). Review `man eslogger` and the local event list. It requires superuser privileges and Full Disk Access for the responsible process. It also suppresses its own process group. Use a separate terminal for the workload. Broad captures can expose unrelated users' data. The local `opensnoop` and `dtruss` tools require privileges and [System Integrity Protection](https://developer.apple.com/library/archive/documentation/Security/Conceptual/System_Integrity_Protection_Guide/RuntimeProtections/RuntimeProtections.html) restricts tracing protected processes. Keep those protections enabled.

Check `~/Library/Application Support`, `~/Library/Caches`, preferences, XDG paths and the user temporary directory. OS keychain and privacy grants require separate inspection. An empty fake home cannot rule out those effects.

### Linux

For a known workload launched by the current user, [strace](https://man7.org/linux/man-pages/man1/strace.1.html) is usually the most useful first trace. Where tracing is permitted, run it without elevating the tool.

```bash
umask 077
trace_dir=$(mktemp -d)
strace -f -qq -yy -e trace=%file,close -o "$trace_dir/files.log" -- COMMAND ARGUMENT
```

This first pass exposes path operations and follows descendants. Resolve relative names using the working directory or directory descriptor. Distinguish a failed attempt from a successful call, and a read-only open from creation or truncation. An open for writing does not prove a write. Investigate descriptor I/O, mapped files and inherited descriptors separately when necessary. Tracing writes can record data. Even a path-oriented trace can contain arguments and secrets.

For long-running or system-wide investigations, administrators can consider [Linux Audit](https://man7.org/linux/man-pages/man8/auditctl.8.html), [fanotify](https://man7.org/linux/man-pages/man7/fanotify.7.html) with process information, or [eBPF tracing](https://github.com/bpftrace/bpftrace). Access depends on privileges and kernel policy. These tools are excessive as runtime dependencies of a wheel.

### Windows

Use [Process Monitor](https://learn.microsoft.com/en-us/sysinternals/downloads/procmon) in a clean test account. Capture a short run. Find the launcher in Process Tree and include the actual binary and child PIDs. Inspect successful creates, writes, renames, deletes and Registry changes. Also look for denied operations followed by fallback paths. Check the user profile, roaming and local AppData, temporary directory and per-user Registry. Review Credential Manager separately. For deeper performance work, [Windows Performance Recorder](https://learn.microsoft.com/en-us/windows-hardware/test/wpt/windows-performance-recorder) can capture ETW events. Directory notifications and the [NTFS change journal](https://learn.microsoft.com/en-us/windows/win32/fileio/change-journals) help reconcile changes to a tree or volume.

## Per-release procedure

1. Record OS, architecture, tool version, original digest, wheel digest and test cases. Keep test credentials and raw paths out of public logs.
2. Use an existing interpreter, a fresh environment and a private empty project. Record installation separately from execution. Prevent installer caches from contaminating the comparison.
3. Compare the upstream binary with the launcher in two clean, equivalent fixtures. Test a cold start, a warm start, configuration, ordinary work, failure, cancellation, and any background updater. Include a pre-existing file and a file changed after execution. Repeat with a read-only or missing target to expose fallbacks.
4. Watch the process tree and take snapshots before and after the workload. Wait for background helpers. Observe the remaining state after cleanup, uninstallation and venv removal. Check native stores separately.
5. Classify each write as temporary, cache, persistent settings, credentials, project output, externally requested data or unknown. Prefer redirection for the first two. Protect settings and credentials. Default to keeping ambiguous paths. Never replay a trace as a deletion list.
6. Record ordinary paths, redirected paths, explicit overrides and exceptions in that project's README. Recheck the assumptions when a release, dependency or platform changes.

The [five project directories](../recipes/) contain the current policies. The installed cleanup commands stay within their private state unless an explicit project cleanup mode can match observed outputs. Measurements cover the exercised operations only.
