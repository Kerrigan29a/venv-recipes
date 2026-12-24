"""One-off storage check for draft PR 13. Only use disposable runners."""

import hashlib
import os
import subprocess
import sys
import tempfile
from importlib import import_module
from pathlib import Path

from venv_recipes.loader import load
from venv_recipes.manager import render_manager


class NativeCheck:
    def __init__(self, recipe: Path, work: Path) -> None:
        self.work = work
        self.env = dict(
            os.environ,
            PYTHONDONTWRITEBYTECODE="1",
            PYTHONIOENCODING="utf-8",
            VENV_RECIPES_PROGRESS="off",
            GOPROXY="off",
            GOSUMDB="off",
            GOWORK="off",
            CGO_ENABLED="0",
            GO111MODULE="on",
            UV_CACHE_DIR=str(work / "installer"),
        )
        for var in (
            "GH_TOKEN",
            "GITHUB_TOKEN",
            "GH_ENTERPRISE_TOKEN",
            "GITHUB_ENTERPRISE_TOKEN",
            "PYTHONHOME",
            "PYTHONPATH",
            "VIRTUAL_ENV",
            "VENV_RECIPES_USE_SYSTEM",
        ):
            self.env.pop(var, None)
        venv = work / "test venv"
        self.scripts = venv / ("Scripts" if os.name == "nt" else "bin")
        self.suffix = ".exe" if os.name == "nt" else ""
        package = load(recipe)
        self.name = package.name
        self.state = venv / "var" / "venv-recipes" / self.name
        self.recipe = recipe
        tag = package.manager.host()
        (self.lock,) = (recipe / "locks").glob(f"*/{tag}.json")
        target = package.manager.read_lock(tag, self.lock)
        self.version = target.version
        wheel, raw = render_manager(package)
        sha = hashlib.sha256(raw).hexdigest()
        assert sha in (recipe / "requirements.txt").read_text().splitlines()[0]
        print("Verifying", wheel, sha, tag, target.sha256, flush=True)
        (work / wheel).write_bytes(raw)
        self.call(
            "uv", "--offline", "--no-config", "venv", "--python", sys.executable, venv
        )
        self.call(
            "uv",
            "--offline",
            "--no-config",
            "pip",
            "install",
            "--no-index",
            "--no-deps",
            "--python",
            self.scripts / ("python" + self.suffix),
            work / wheel,
        )
        self.host = work / "outside"
        self.host.mkdir()
        for key in (
            "HOME",
            "USERPROFILE",
            "APPDATA",
            "LOCALAPPDATA",
            "XDG_DATA_HOME",
            "XDG_CONFIG_HOME",
            "XDG_STATE_HOME",
            "XDG_CACHE_HOME",
            "TMP",
            "TEMP",
            "TMPDIR",
        ):
            self.env[key] = str(self.host)

    def call(self, *args: str | Path, online: bool = False) -> str:
        result = subprocess.run(
            args,
            cwd=self.work,
            timeout=800,
            text=True,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            env={**self.env, "VENV_RECIPES_OFFLINE": "0" if online else "1"},
        )
        if result.returncode:
            raise RuntimeError(
                f"{args[:3]} failed with {result.returncode}\n{result.stderr[-1800:]}"
            )
        return result.stdout.strip()

    def run(self, tool: str, *args: str | Path, online: bool = False) -> str:
        return self.call(self.scripts / (tool + self.suffix), *args, online=online)

    def verify(self) -> None:
        assert (
            self.run(self.name, "use", "--lock", self.lock, online=True) == self.version
        )
        print(self.run(self.name, "check", "--lock", self.lock), flush=True)
        exercise = import_module(
            f"recipes.{self.recipe.name}.validate_storage"
        ).exercise
        keep: list[Path] = exercise(self)
        preview = self.run(self.name, "clean")
        print(preview, flush=True)
        assert preview == self.run(self.name + "-clean")
        assert "selected" in preview and "kept" in preview
        self.run(self.name, "clean", "--apply")
        assert not (self.state / "cache").exists() and not (self.state / "tmp").exists()
        assert self.run(self.name, "current") == self.version
        assert all(path.exists() for path in keep), keep
        self.run(self.name, "clean", "--all", "--apply")
        assert not self.state.exists()
        assert all(
            path.exists() for path in keep if not path.is_relative_to(self.state)
        )
        external = [
            p.relative_to(self.host) for p in self.host.rglob("*") if p.is_file()
        ]
        assert not external, external[:20]
        print(f"Native storage and cleanup passed for {self.name}", flush=True)


if __name__ == "__main__":
    for script in sorted(Path("recipes").resolve().glob("*/validate_storage.py")):
        with tempfile.TemporaryDirectory() as work:
            NativeCheck(script.parent, Path(work).resolve()).verify()
