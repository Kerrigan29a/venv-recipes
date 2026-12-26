"""Remove local development outputs without installing any dependencies."""

import argparse
import shutil
from pathlib import Path


def clean(root: Path, *, include_env: bool = False) -> None:
    root = root.resolve()
    targets = [
        root / name
        for name in (
            "build",
            "dist/engine",
            "dist/managers",
            ".mypy_cache",
            ".ruff_cache",
            "__pycache__",
        )
    ]
    for name in ("venv_recipes", "recipes", "scripts", "tests"):
        source = root / name
        if source.resolve() == source:
            targets.extend(source.rglob("__pycache__"))
    if include_env:
        targets.append(root / ".venv-dev")

    for path in targets:
        # A symlink or junction in a parent such as dist can redirect deletion.
        if path.is_dir() and path.resolve() == path:
            print(f"Removing {path.relative_to(root)}")
            shutil.rmtree(path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--all", action="store_true", help="Also remove .venv-dev.")
    clean(Path(__file__).resolve().parents[1], include_env=parser.parse_args().all)
