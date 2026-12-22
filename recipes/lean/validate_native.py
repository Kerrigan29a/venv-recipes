"""One-off verification of a candidate wheel and a pinned native SDK."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from venv_recipes.loader import load
from venv_recipes.manager import render_manager


def run(*args: str | Path, cwd: Path) -> str:
    result = subprocess.run(
        args, check=True, stdout=subprocess.PIPE, text=True, timeout=600, cwd=cwd
    )
    print(result.stdout.strip(), flush=True)
    return result.stdout.strip()


def validate(folder: Path) -> None:
    project = Path("recipes/lean").resolve()
    recipe = load(project)
    assert recipe.manager
    tag = recipe.manager.host()
    lock = project / "locks/4.37.1" / f"{tag}.json"
    sdk = recipe.manager.read_lock(tag, lock)
    name, data = render_manager(recipe)
    (folder / name).write_bytes(data)
    print("Approved", tag, sdk.sha256, sdk.receipt_sha256, flush=True)
    venv = folder / "test venv"
    run(
        "uv",
        "--no-config",
        "--offline",
        "venv",
        "--python",
        sys.executable,
        venv,
        cwd=folder,
    )
    bin_dir = venv / ("Scripts" if os.name == "nt" else "bin")
    suffix = ".exe" if os.name == "nt" else ""
    run(
        "uv",
        "--no-config",
        "--offline",
        "pip",
        "install",
        "--no-index",
        "--only-binary=:all:",
        "--require-hashes",
        "--find-links",
        folder,
        "--python",
        bin_dir / ("python" + suffix),
        "-r",
        project / "requirements.txt",
        cwd=folder,
    )
    root = venv / "var" / "venv-recipes" / recipe.name
    part = root / "cache/downloads" / (sdk.sha256 + ".part")
    manager = bin_dir / (recipe.name + suffix)
    arguments = (manager, "use", "--lock", lock)
    # Start Python directly so terminate() reaches the Python process on
    # Windows as well as on Unix, even with an executable script wrapper.
    entry = (
        "from importlib.metadata import distribution; import sys; "
        "name=sys.argv[1]; sys.argv=sys.argv[1:]; "
        "ep,=[i for i in distribution(name).entry_points if i.name == name]; "
        "sys.exit(ep.load()())"
    )
    with subprocess.Popen(
        [
            bin_dir / ("python" + suffix),
            "-I",
            "-B",
            "-c",
            entry,
            recipe.name,
            "use",
            "--lock",
            lock,
        ],
        cwd=folder,
    ) as p:
        deadline = time.monotonic() + 180
        try:
            while time.monotonic() < deadline:
                if p.poll() is not None:
                    raise RuntimeError(f"First process exited early: {p.returncode}")
                if part.exists() and part.stat().st_size >= 8 * 1024 * 1024:
                    break
                time.sleep(0.01)
            else:
                raise TimeoutError("Partial download did not start")
        finally:
            if p.poll() is None:
                p.terminate()
            p.wait(timeout=20)
    assert not (root / "active").exists()
    size = part.stat().st_size
    print("Interrupted", size, "bytes", flush=True)
    assert size >= 8 * 1024 * 1024
    assert run(*arguments, cwd=folder) == sdk.version
    assert not part.exists()
    os.environ["VENV_RECIPES_OFFLINE"] = "1"
    assert sdk.version == run(manager, "current", cwd=folder)
    run(manager, "check", "--lock", lock, cwd=folder)
    assert sdk.version in run(bin_dir / ("lean" + suffix), "--version", cwd=folder)
    assert sdk.version in run(bin_dir / ("lake" + suffix), "--version", cwd=folder)
    proof = folder / "Proof.lean"
    proof.write_text(
        "import Std\nexample : (2 : Nat) + 2 = 4 := by decide\n"
        'def main : IO Unit := IO.println "Verified local Lean installation"\n',
        encoding="utf-8",
    )
    assert "Verified local Lean installation" in run(
        bin_dir / ("lean" + suffix), "--run", proof, cwd=folder
    )
    run(bin_dir / (recipe.name + "-clean" + suffix), "--all", "--apply", cwd=folder)
    assert not root.exists()
    print("Verified native launch, proof, lock, recovery and cleanup", tag)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        validate(Path(work).resolve())
