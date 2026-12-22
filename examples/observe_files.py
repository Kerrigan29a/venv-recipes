"""Compare a final snapshot with live observations in a private scratch directory."""

import hashlib
import os
import select
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from contextlib import ExitStack
from pathlib import Path

# Synchronize with the observer so a short lifetime does not make the demo flaky.
WORKLOAD = """
from pathlib import Path
import subprocess
import sys

with Path("short.tmp").open("w") as stream:
    stream.write("temporary")
    stream.flush()
    print("open", flush=True)
    input()
Path("short.tmp").unlink()
print("removed", flush=True)
input()
Path("old.txt").write_text("new")
Path("next.tmp").write_text("data")
Path("next.tmp").replace("kept.txt")
subprocess.run(
    [sys.executable, "-I", "-B", "-S", "-c",
     "from pathlib import Path; Path('from-child.txt').touch()"],
    check=True,
)
"""


def snapshot(root: Path) -> dict[str, str]:
    return {
        file.name: hashlib.sha256(file.read_bytes()).hexdigest()
        for file in root.iterdir()
        if file.is_file() and not file.is_symlink()
    }


if sys.platform == "darwin":

    def watcher(root: Path, stack: ExitStack) -> Callable[[str, int], None]:
        fd = os.open(root, os.O_RDONLY)
        stack.callback(os.close, fd)
        queue = select.kqueue()
        stack.callback(queue.close)
        watch = select.kevent(
            fd,
            filter=select.KQ_FILTER_VNODE,
            flags=select.KQ_EV_ADD | select.KQ_EV_CLEAR,
            fflags=select.KQ_NOTE_WRITE,
        )
        queue.control([watch], 0, 0)
        lsof = shutil.which("lsof")

        def observe(phase: str, pid: int) -> None:
            print(phase, "directory events", len(queue.control(None, 10, 1)))
            if lsof and phase != "end":
                report = subprocess.run(
                    [lsof, "-nP", "-a", "-p", str(pid), "-Fn"],
                    capture_output=True,
                    text=True,
                    timeout=10,
                )
                print(phase, "lsof saw short.tmp", "short.tmp" in report.stdout)

        return observe


else:

    def watcher(root: Path, stack: ExitStack) -> Callable[[str, int], None]:
        return lambda phase, pid: None


def experiment(base: Path) -> None:
    root = base / "work"
    root.mkdir()
    (root / "old.txt").write_text("old")
    before = snapshot(root)
    trace = base / "trace"
    command = [sys.executable, "-I", "-B", "-S", "-c", WORKLOAD]
    tracer = shutil.which("strace") if sys.platform == "linux" else None
    if tracer:
        command = [
            tracer,
            "-f",
            "-qq",
            "-yy",
            "-e",
            "trace=%file,close",
            "-o",
            str(trace),
            *command,
        ]

    with ExitStack() as stack:
        observe = watcher(root, stack)
        with subprocess.Popen(
            command, cwd=root, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
        ) as child:
            assert child.stdout is not None and child.stdin is not None
            try:
                for phase in ("open", "removed"):
                    if child.stdout.readline().strip() != phase:
                        raise RuntimeError("The workload stopped before observation")
                    observe(phase, child.pid)
                    child.stdin.write("\n")
                    child.stdin.flush()
                if child.wait(timeout=15):
                    raise RuntimeError("The workload failed")
            finally:
                if child.poll() is None:
                    child.kill()
        observe("end", child.pid)

    after = snapshot(root)
    print("Added", sorted(after.keys() - before.keys()))
    print(
        "Changed",
        sorted(n for n in before.keys() & after.keys() if before[n] != after[n]),
    )
    print("Deleted", sorted(before.keys() - after.keys()))
    if tracer:
        # Print only the operations on the synthetic files. Drop raw records.
        log = trace.read_text(errors="replace").splitlines()
        for name in ("short.tmp", "old.txt", "next.tmp", "kept.txt", "from-child.txt"):
            operations = {
                line.split("(", 1)[0].split()[-1]
                for line in log
                if f'"{name}"' in line and "execve(" not in line
            }
            print("strace", name, sorted(operations))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as scratch:
        experiment(Path(scratch))
