"""Development cleanup must leave user environments and local inputs intact."""

import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from scripts.clean import clean


class CleanTests(unittest.TestCase):
    def setUp(self) -> None:
        work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root = work / "checkout"
        self.root.mkdir()
        self.enterContext(redirect_stdout(io.StringIO()))

    def test_scoped_cleanup_and_repeat_runs(self) -> None:
        generated = (
            "build",
            "dist/engine",
            "dist/managers",
            ".mypy_cache",
            ".ruff_cache",
            "__pycache__",
            "recipes/example/__pycache__",
            "scripts/__pycache__",
            "tests/__pycache__",
            "venv_recipes/__pycache__",
        )
        kept = (".venv", ".venv-other", "inputs", "dist/previous", "dist/demo")
        for path in (*generated, *kept, ".venv-dev"):
            directory = self.root / path
            directory.mkdir(parents=True)
            (directory / "sample").touch()

        clean(self.root)
        self.assertTrue(all(not (self.root / path).exists() for path in generated))
        self.assertTrue((self.root / ".venv-dev/sample").is_file())
        clean(self.root, include_env=True)
        clean(self.root, include_env=True)
        self.assertFalse((self.root / ".venv-dev").exists())
        for path in kept:
            self.assertTrue((self.root / path / "sample").is_file())

    def test_linked_output_parent(self) -> None:
        other = self.root.parent / "other"
        (other / "engine").mkdir(parents=True)
        try:
            (self.root / "dist").symlink_to(other, target_is_directory=True)
        except OSError as error:
            self.skipTest(f"Directory symlinks unavailable: {error}")
        clean(self.root, include_env=True)
        self.assertTrue((other / "engine").is_dir())
