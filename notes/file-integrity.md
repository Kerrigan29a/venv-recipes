# External inventory measurements

22 December 2026 · [How to audit an environment](../docs/security.md#check-an-installed-environment-for-changes)

## Decision

Use an external, protected reference for environments that stay in use. Verify the input wheel and upstream archive before trusting the first observation. Scan again before a sensitive operation, or after an unexpected change. An always-on daemon would add state and still could not establish that the initial download was safe.

The [Tripwire model](https://github.com/Tripwire/tripwire-open-source) compares observations against a trusted baseline. Our CLI uses SHA-256 digests. It does not create a digital signature or manage signing keys. Whoever controls the expected baseline digest controls the result. Protect it through a separate channel, such as a reviewed immutable commit or an independently signed release record. Never approve a changed baseline automatically.

## Threading

The sample was a private virtual environment on Intel macOS with eight logical CPUs. Its 3.5 GB SDK was installed from a verified archive. An external verifier recorded 19,390 paths, including 18,725 regular files and three links. Its first sequential snapshot took 19.7 seconds. A separate set of three initial sequential checks took 22.3, 23.9 and 24.0 seconds.

The table reports median elapsed seconds for the threaded prototype. Each of three rounds shuffled all twelve combinations. Each run checked against the same protected reference and included reading, hashing and comparing the files. Every scan matched. We checked the GIL state in the running process. No filesystem cache was flushed.

| CPython 3.14.11 | 1 worker | 2 workers | 4 workers | 8 workers |
|---|---:|---:|---:|---:|
| Standard build, GIL enabled | 19.69 | 16.10 | 9.79 | 13.73 |
| Free-threaded build, GIL enabled | 22.89 | 13.07 | 12.87 | 8.29 |
| Free-threaded build, GIL disabled | 19.87 | 13.32 | 8.24 | 5.43 |

These are single-machine measurements under variable load. One eight-worker run with the GIL forced on in the free-threaded build took 27.62 seconds. The final implementation also rechecks pathname metadata after each read for Windows compatibility. Re-measure on the actual device before changing the default.

[Hashlib](https://docs.python.org/3/library/hashlib.html) can release the GIL while hashing larger buffers. [ThreadPoolExecutor](https://docs.python.org/3.9/library/concurrent.futures.html#concurrent.futures.Executor.map) lets independent file reads overlap on standard Python. The implementation uses bounded batches for compatibility with Python versions before 3.14. File comparisons preserve the same sorted inventory across thread counts. The default scales with available CPUs and the GIL state. The measured machine selects four workers on the standard interpreter and eight on the free-threaded interpreter with the GIL disabled. The `--jobs` option lets users tune for storage, CPU limits and contention. No special Python build is required.

## Reference storage

A separate experiment used the same relative paths and values. The table shows one write and the median of five full reads and comparisons. JSON reads also verified the reference digest. The `dbm` comparison did a lookup for every expected key and checked the count. It did not authenticate the database file. Database files and scratch directories were temporary.

| Python | Backend | File bytes | Write (ms) | Read and compare (ms) |
|---|---|---:|---:|---:|
| 3.9.6 | JSON | 3,733,321 | 150 | 55 |
| 3.9.6 | `dbm.ndbm` | 5,435,392 | 226 | 77 |
| 3.14.11 | JSON | 3,733,321 | 38 | 59 |
| 3.14.11 | `dbm.sqlite3` | 6,279,168 | 4,315 | 184 |

The 3.9 measurement isolates storage. The external CLI requires Python 3.11+. [The default dbm backend](https://docs.python.org/3/library/dbm.html) depends on the interpreter and available modules. A database may help frequent random lookups. A full integrity audit must still read the actual files. Matching modification times and lengths alone can miss replacements. The prototype JSON representation is small compared with the SDK, has one digest, and can be inspected with standard tools.

## Interrupted scans

The final implementation streams [JSON Lines](https://jsonlines.org/) in a stable traversal order. One record describes one path. The external reference contains a header and a final count. A separate checkpoint binds the root to the current machine and includes file identity and timestamp hints. Only an explicit `snapshot --resume` trusts the previously observed prefix. A full `audit` never trusts those hints. No credentials or file contents are recorded.

We interrupted a four-thread snapshot after 9,369 regular file records and deliberately appended an incomplete line. Resumption hashed the remaining 9,356 files in 7.41 seconds. A new snapshot took 10.27 seconds. Both files were 3,655,775 bytes and identical. A subsequent full audit took 12.15 seconds. The storage comparison above concerns the earlier single-object format.

## Mutation test

In a disposable copy we changed a launcher’s permission bits, removed one SDK module and added an inert `.pth` file. The audit listed all three paths and passed after the files were restored. The unit tests also cover replacing a file while preserving length and timestamp, redirected links, a changed baseline and worker failures. A file added and removed between checks leaves no evidence in this model.
