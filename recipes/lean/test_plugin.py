import json
import sys
import tempfile
import unittest
from contextlib import chdir
from pathlib import Path
from unittest.mock import patch

from recipes.lean.plugin import clean_project, lake_entries, ledger, run
from venv_recipes import GitHubReleases, SDKTemplate
from venv_recipes.loader import load


class PluginTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.prefix = Path(tmp.name).resolve() / "environment with spaces"
        self.prefix.mkdir()

    def test_entry_points(self) -> None:
        recipe = load(Path(__file__).parent)
        self.assertFalse(recipe.local_only)
        manager = recipe.manager
        assert manager is not None
        self.assertEqual(recipe.name, "venv-lean4")
        self.assertEqual(recipe.wheel_version, "0.1.0")
        self.assertFalse(recipe.targets)
        assert isinstance(manager.source, GitHubReleases)
        self.assertEqual(manager.source.repository, "leanprover/lean4")
        self.assertEqual(len(manager.targets), 5)
        for tag, target in manager.targets.items():
            assert isinstance(target, SDKTemplate)
            self.assertIn("{version}", target.archive)
            self.assertTrue(target.archive.endswith(".tar.zst"))
            self.assertEqual(
                target.filename("4.99.0"),
                target.root.replace("{version}", "4.99.0") + ".tar.zst",
            )
            common = ("lean", "lake", "leanc", "leanchecker")
            expected = common if tag == "win_amd64" else (*common, "leanmake")
            self.assertEqual(target.commands, expected)
            self.assertEqual(target.commands_for("4.28.0"), expected)
            self.assertNotIn("leanchecker", target.commands_for("4.27.0"))
            self.assertEqual(
                manager.filename(tag, "4.20.1"), manager.filename(tag, "4.20.0")
            )
            self.assertIn("/v4.20.1/", manager.target(tag, "4.20.1", "0" * 64).url)
        self.assertIsNone(run("lean", [], {}, self.prefix))

    def test_reference_locks_match_the_recipe_and_platform(self) -> None:
        root = Path(__file__).parent
        recipe = load(root)
        manager = recipe.manager
        assert manager is not None
        locks = root / "locks" / "4.37.1"
        self.assertEqual({p.stem for p in locks.glob("*.json")}, set(manager.targets))
        for tag in manager.targets:
            with self.subTest(platform=tag):
                path = locks / f"{tag}.json"
                target = manager.read_lock(tag, path)
                self.assertEqual(target.version, locks.name)
                self.assertIn(f"/locks/{locks.name}/{path.name}", recipe.readme or "")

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
            self.assertEqual(run("lake.exe", args, {}, root), 0)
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

    def test_walk_cannot_record_a_redirected_directory(self) -> None:
        project = self.prefix.parent / "project"
        build = project / ".lake/build"
        build.mkdir(parents=True)
        link = build / "redirect"
        link.symlink_to(self.prefix, target_is_directory=True)
        (self.prefix / "unrelated").touch()
        branches = ["child"]
        with patch(
            "recipes.lean.plugin.os.walk",
            return_value=[
                (str(build), ["redirect"], []),
                (str(link), branches, ["unrelated"]),
            ],
        ):
            entries = lake_entries(project)
        self.assertEqual(branches, [])
        self.assertEqual(set(entries), {".lake", str(build.relative_to(project))})
