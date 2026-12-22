"""Load a trusted recipe and its optional project description."""

import runpy
from dataclasses import replace
from pathlib import Path

from . import Package


def load(path: Path) -> Package:
    if path.is_dir():
        path = path / "recipe.py"
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Expected a regular recipe at {path}")
    recipe = runpy.run_path(str(path)).get("recipe")
    if not isinstance(recipe, Package):
        raise ValueError("Expected a Package named 'recipe'")
    readme = path.with_name("README.md")
    if path.name == "recipe.py" and readme.is_file():
        if readme.is_symlink():
            raise ValueError("Expected a regular README.md")
        return replace(recipe, readme=readme.read_text(encoding="utf-8"))
    return recipe
