"""One-off verification of the candidate wheels and official archives."""

import hashlib
import json
import os
import platform
import subprocess
import sys
import tempfile
from pathlib import Path

from venv_recipes.loader import load
from venv_recipes.manager import render_manager

ROOT = Path.cwd().resolve()
VERSIONS = {"gh": "2.108.0", "go": "1.27.5", "rclone": "1.76.1"}


def exercise(work: Path) -> None:
    env = dict(
        os.environ,
        PYTHONDONTWRITEBYTECODE="1",
        GOPROXY="off",
        GOSUMDB="off",
        CGO_ENABLED="0",
        GO111MODULE="off",
    )
    for key in (
        "GH_TOKEN",
        "GITHUB_TOKEN",
        "GITHUB_ENTERPRISE_TOKEN",
        "GH_ENTERPRISE_TOKEN",
        "VIRTUAL_ENV",
        "PYTHONPATH",
        "PYTHONHOME",
        "VENV_RECIPES_USE_SYSTEM",
        "VENV_RECIPES_OFFLINE",
    ):
        env.pop(key, None)
    venv = work / "test venv"
    scripts = venv / ("Scripts" if os.name == "nt" else "bin")
    suffix = ".exe" if os.name == "nt" else ""
    python = scripts / ("python" + suffix)
    data = venv / "var/venv-recipes"

    def run(*args: str | Path, offline: bool = False) -> str:
        proc = subprocess.run(
            args,
            cwd=work,
            env={**env, "VENV_RECIPES_OFFLINE": "1" if offline else "0"},
            text=True,
            capture_output=True,
            timeout=360,
        )
        if proc.returncode:
            raise RuntimeError(f"{args[0]} {args[1:3]} failed\n{proc.stderr[-1800:]}")
        return proc.stdout.strip()

    run("uv", "--no-config", "--offline", "venv", "--python", sys.executable, venv)
    print(
        "Native host",
        platform.system(),
        platform.machine(),
        run(python, "--version"),
        flush=True,
    )
    wheels = work / "wheels"
    wheels.mkdir()
    requirements: list[str | Path] = []
    for name in VERSIONS:
        path = ROOT / "recipes" / name
        filename, raw = render_manager(load(path))
        (wheels / filename).write_bytes(raw)
        print("Candidate", filename, hashlib.sha256(raw).hexdigest(), flush=True)
        requirements.extend(["-r", path / "requirements.txt"])
    run(
        "uv",
        "--no-config",
        "--offline",
        "pip",
        "install",
        "--python",
        python,
        "--no-index",
        "--find-links",
        wheels,
        "--require-hashes",
        "--only-binary=:all:",
        "--no-deps",
        *requirements,
    )
    for name, version in VERSIONS.items():
        path = ROOT / "recipes" / name
        package = load(path)
        manager = package.manager
        assert manager
        tag = manager.host()
        lock = path / "locks" / version / (tag + ".json")
        target = manager.read_lock(tag, lock)
        print("Verifying", package.name, tag, version, target.sha256, flush=True)
        cli = scripts / (package.name + suffix)
        cleaner = scripts / (package.name + "-clean" + suffix)
        native = scripts / (name + suffix)
        state = data / package.name
        assert not run(cli, "list", "--installed", offline=True)
        assert not (state / "active").exists()
        assert run(cli, "info") == f"{target.sha256}  {target.url}"
        assert run(cli, "use", version, "--sha256", target.sha256) == version
        assert run(cli, "current", offline=True) == version
        assert json.loads(run(cli, "lock", offline=True)) == target.lock()
        print(package.name, run(cli, "check", "--lock", lock, offline=True), flush=True)
        executable = run(
            native, "--version" if name == "gh" else "version", offline=True
        )
        assert version in executable, executable
        print("Launched", executable.splitlines()[0], flush=True)
        if name == "go":
            settings = json.loads(
                run(
                    native,
                    "env",
                    "-json",
                    "GOROOT",
                    "GOTOOLCHAIN",
                    "GOMODCACHE",
                    "GOCACHE",
                    "GOPATH",
                    "GOENV",
                    "GOTMPDIR",
                    "GOTELEMETRYDIR",
                    offline=True,
                )
            )
            assert settings.pop("GOTOOLCHAIN") == "local"
            for key, location in settings.items():
                assert Path(location).resolve().is_relative_to(state.resolve()), (
                    key,
                    location,
                )
            program = work / "hello.go"
            program.write_text(
                'package main\nimport "fmt"\nfunc main(){fmt.Print("verified")}\n',
                encoding="utf-8",
            )
            run(scripts / ("gofmt" + suffix), "-w", program, offline=True)
            run(native, "build", "-o", work / ("hello" + suffix), program, offline=True)
            assert run(work / ("hello" + suffix), offline=True) == "verified"
            print("Go compiled, formatted and executed a local program", flush=True)
        elif name == "rclone":
            paths = run(native, "config", "paths", offline=True)
            assert (
                str(state / "data/rclone") in paths
                and str(state / "config/rclone.conf") in paths
            ), paths
            source = work / "from.txt"
            output = work / "to.txt"
            source.write_bytes(b"local rclone check")
            run(native, "copyto", source, output, offline=True)
            assert source.read_bytes() == output.read_bytes()
            (state / "data/rclone/sentinel").write_bytes(b"pending transfer")
            print("rclone copied a local file", flush=True)
        else:
            assert (state / "config/gh").is_dir()
        run(cleaner, "--apply", offline=True)
        if name == "rclone":
            assert (state / "data/rclone/sentinel").read_bytes() == b"pending transfer"
        assert run(cli, "current", offline=True) == version
        run(cleaner, "--all", "--apply", offline=True)
        assert not state.exists()
        print("Native verification passed for", package.name, tag, flush=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as root:
        exercise(Path(root).resolve())
