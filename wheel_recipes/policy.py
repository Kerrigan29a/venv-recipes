"""Portable launcher declarations, shared by the builder and offline verifier."""

import ast
import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path


def read_plugin(recipe_file: str | Path) -> str:
    """Read the recipe's adjacent plugin as source, without importing it."""
    path = Path(recipe_file).with_name("plugin.py")
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 65536:
        raise ValueError("Expected a regular plugin.py up to 64 KiB")
    source = path.read_text(encoding="utf-8")
    try:
        tree = ast.parse(source, filename=str(path), feature_version=(3, 9))
        compile(tree, str(path), "exec")
    except SyntaxError as exc:
        raise ValueError(f"Invalid plugin syntax: {exc}") from exc
    if not any(
        isinstance(node, ast.FunctionDef) and node.name in ("run", "clean_project")
        for node in tree.body
    ):
        raise ValueError("Expected run or clean_project in plugin.py")
    return source


@dataclass(frozen=True, kw_only=True)
class Runtime:
    """Isolate a program's state and optionally include reviewed Python hooks."""

    directories: dict[str, str] = field(default_factory=dict)
    files: dict[str, str] = field(default_factory=dict)
    variables: dict[str, str] = field(default_factory=dict)
    always: dict[str, str] = field(default_factory=dict)
    cleanup_notice: str = ""
    writable_directories: bool = False
    plugin: str | None = None

    def __post_init__(self) -> None:
        seen: set[str] = set()
        for group in (self.directories, self.files, self.variables, self.always):
            if not isinstance(group, dict):
                raise ValueError("Expected a dictionary of environment variables")
            for key, value in group.items():
                if (
                    not isinstance(key, str)
                    or not re.fullmatch("[A-Z_][A-Z_0-9]*", key)
                    or key in seen
                    or not isinstance(value, str)
                    or "\x00" in value
                ):
                    raise ValueError("Invalid or duplicate environment variable")
                seen.add(key)
        for path in (*self.directories.values(), *self.files.values()):
            if any(
                not re.fullmatch(r"[a-zA-Z0-9._+-]+", part) or part.endswith(".")
                for part in path.split("/")
            ):
                raise ValueError("Expected a relative private storage path")
        if type(self.writable_directories) is not bool or not isinstance(
            self.cleanup_notice, str
        ):
            raise ValueError("Invalid cleanup settings")
        if self.plugin is not None and (
            not isinstance(self.plugin, str)
            or not self.plugin.strip()
            or "\x00" in self.plugin
            or "\r" in self.plugin
            or len(self.plugin.encode()) > 65536
        ):
            raise ValueError("Expected UTF-8 plugin source up to 64 KiB")
        if len(json.dumps(self.settings())) > 65536:
            raise ValueError("Runtime settings exceed 64 KiB")

    def settings(self) -> dict[str, object]:
        return {
            "directories": self.directories,
            "files": self.files,
            "variables": self.variables,
            "always": self.always,
            "cleanup_notice": self.cleanup_notice,
            "writable_directories": self.writable_directories,
        }

    def manifest(self) -> dict[str, object]:
        plugin_sha256 = (
            hashlib.sha256(self.plugin.encode()).hexdigest() if self.plugin else None
        )
        return {**self.settings(), "plugin_sha256": plugin_sha256}

    def digest(self, name: str, release_url: str | None = None) -> str:
        policy = {"package": name, "runtime": self.manifest()}
        if release_url is not None:
            policy["release_url"] = release_url
        raw = json.dumps(policy, sort_keys=True, separators=(",", ":")).encode()
        return hashlib.sha256(raw).hexdigest()
