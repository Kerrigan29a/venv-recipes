import json
import sys
import tempfile
import unittest
from contextlib import chdir
from pathlib import Path

from recipes.lean.plugin import clean_project, ledger, run
from wheel_recipes import SDK
from wheel_recipes.loader import load


class PluginTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.prefix = Path(tmp.name).resolve() / "environment with spaces"
        self.prefix.mkdir()

    def test_entry_points(self) -> None:
        recipe = load(Path(__file__).parent)
        self.assertTrue(recipe.local_only)
        self.assertEqual(len(recipe.targets), 4)
        for target in recipe.targets.values():
            assert isinstance(target, SDK)
            self.assertEqual(
                target.commands, ("lean", "lake", "leanc", "leanchecker", "leanmake")
            )
        self.assertIsNone(run("lean", [], {}, self.prefix))

    def test_record_only_new_unchanged_lake_files_in_this_project(self) -> None:
        root = self.prefix
        project = self.prefix.parent / "project"
        build = project / ".lake/build"
        build.mkdir(parents=True)
        previous = build / "existing"
        previous.touch()
        outside = project / "user-file"
        outside.touch()
        (build / "link").symlink_to(outside)
        args = [
            sys.executable,
            "-c",
            "from pathlib import Path; Path('.lake/build/new').touch(); Path('.lake/build/edit').touch()",
        ]
        with chdir(project):
            self.assertEqual(run("lake", args, {}, root), 0)
        changed = build / "edit"
        changed.write_text("updated")
        journal = ledger(root, project)
        entries = json.loads(journal.read_text())
        self.assertEqual(set(entries), {".lake/build/new", ".lake/build/edit"})
        entries[str(outside)] = entries[".lake/build/new"]
        journal.write_text(json.dumps(entries))
        clean_project(root, project, False)
        self.assertTrue((build / "new").exists())
        clean_project(root, project, True)
        self.assertFalse((build / "new").exists())
        self.assertEqual(changed.read_text(), "updated")
        self.assertTrue(previous.exists())
        self.assertTrue(outside.exists())
        self.assertTrue((build / "link").is_symlink())

    def test_only_new_empty_lake_directories_are_removed(self) -> None:
        root = self.prefix
        project = self.prefix.parent / "project"
        project.mkdir()
        args = [
            sys.executable,
            "-c",
            "from pathlib import Path; Path('.lake/config/sub').mkdir(parents=True)",
        ]
        with chdir(project):
            self.assertEqual(run("lake", args, {}, root), 0)
        clean_project(root, project, True)
        self.assertFalse((project / ".lake").exists())
