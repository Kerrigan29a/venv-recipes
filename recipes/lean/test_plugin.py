import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import chdir, redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from recipes.lean import plugin
from recipes.lean.plugin import clean_project, lake_entries, ledger, run
from venv_recipes import GitHubReleases, SDKTemplate
from venv_recipes._runtime import Launcher
from venv_recipes._storage import state_path
from venv_recipes.loader import load


class LakeStorageTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        work = Path(tmp.name).resolve()
        self.project = work / "my project"
        self.project.mkdir()
        self.prefix = work / "environment"
        self.prefix.mkdir()
        (self.prefix / "pyvenv.cfg").touch()
        recipe = load(Path(__file__).parent)
        self.root = state_path(self.prefix, recipe.name)
        self.launcher = Launcher.from_settings(
            recipe.name, json.dumps(recipe.runtime.settings()), True
        )
        self.env = self.launcher.environment(self.root)

    def clean(self, *args: str) -> str:
        buffer = io.StringIO()
        with (
            patch.object(sys, "prefix", str(self.prefix)),
            patch.object(Launcher, "plugin", return_value=plugin),
            redirect_stdout(buffer),
        ):
            self.launcher.clean(list(args))
        return buffer.getvalue()

    def test_report_from_another_directory_and_keep_shared_or_changed_files(
        self,
    ) -> None:
        build = self.project / ".lake" / "build"
        build.mkdir(parents=True)
        (build / "existing").write_bytes(b"old")
        command = [
            sys.executable,
            "-I",
            "-B",
            "-c",
            "from pathlib import Path; "
            "Path('.lake/build/new').write_bytes(b'1234'); "
            "Path('.lake/build/changed').touch(); "
            "Path('.lake/packages').mkdir(); "
            "Path('.lake/packages/dependency').write_bytes(b'12345678'); "
            "Path('lake-manifest.json').write_bytes(b'{}'); raise SystemExit(5)",
        ]
        with chdir(self.project):
            self.assertEqual(run("lake.exe", command, self.env, self.root), 5)
        edited = build / "changed"
        edited.write_bytes(b"edited")
        report = self.clean("--apply")
        self.assertIn(f"13 B  {build}", report)
        self.assertIn(f"8 B  {build.parent / 'packages'}", report)
        self.assertIn(f"2 B  {self.project / 'lake-manifest.json'}", report)
        self.assertIn("4 bytes selected", self.clean("--project", str(self.project)))
        self.assertTrue((build / "new").exists())
        result = self.clean("--project", str(self.project), "--apply")
        self.assertIn("Keeping changed file", result)
        self.assertIn("4 bytes removed", result)
        self.assertFalse((build / "new").exists())
        report = self.clean("--all", "--apply")
        self.assertIn(f"9 B  {build}", report)
        self.assertFalse(self.root.exists())
        self.assertEqual(edited.read_bytes(), b"edited")
        self.assertEqual((build / "existing").read_bytes(), b"old")
        self.assertTrue((build.parent / "packages" / "dependency").is_file())

    def test_legacy_inventory_can_be_reviewed_from_an_explicit_project(self) -> None:
        build = self.project / ".lake" / "build"
        build.mkdir(parents=True)
        (build / "generated").write_bytes(b"xyz")
        record = ledger(self.root, self.project)
        record.write_text(json.dumps(lake_entries(self.project)), encoding="utf-8")
        self.assertIn("Older Lake inventory", self.clean())
        self.assertIn("3 bytes selected", self.clean("--project", str(self.project)))
        self.clean("--project", str(self.project), "--apply")
        self.assertFalse(build.exists())

    def test_cleanup_rechecks_files_after_the_scan_and_keeps_nonempty_parents(
        self,
    ) -> None:
        build = self.project / ".lake" / "build"
        build.mkdir(parents=True)
        changed = build / "changed"
        changed.touch()
        empty = build / "empty"
        empty.touch()
        scanned = lake_entries(self.project)
        record = ledger(self.root, self.project)
        record.write_text(json.dumps(scanned), encoding="utf-8")
        # Reproduce a file changing between the walk and the individual unlink.
        changed.write_text("keep this")
        with patch.object(plugin, "lake_entries", return_value=scanned):
            output = self.clean("--project", str(self.project), "--apply")
        self.assertIn("Keeping changed file", output)
        self.assertEqual(changed.read_text(), "keep this")
        self.assertFalse(empty.exists())
        self.assertTrue(build.is_dir())

    def test_incomplete_scan_cannot_claim_previously_hidden_files(self) -> None:
        build = self.project / ".lake" / "build"
        build.mkdir(parents=True)
        existing = build / "personal"
        existing.write_bytes(b"personal")
        warning = io.StringIO()
        with (
            chdir(self.project),
            patch("os.scandir", side_effect=PermissionError("unreadable")) as scan,
            patch("subprocess.call", return_value=7),
            redirect_stderr(warning),
        ):
            self.assertEqual(run("lake", ["lake", "build"], self.env, self.root), 7)
            scan.assert_called_once()
        self.assertIn("Incomplete Lake inventory", warning.getvalue())
        self.assertIn(f"8 B  {build}", self.clean())
        result = self.clean("--project", str(self.project), "--apply")
        self.assertIn("0 bytes removed", result)
        self.assertEqual(existing.read_bytes(), b"personal")

    def test_an_existing_hard_link_cannot_become_a_new_output(self) -> None:
        build = self.project / ".lake" / "build"
        build.mkdir(parents=True)
        existing = build / "personal"
        existing.write_bytes(b"shared")
        alias = self.project / "alias"
        os.link(existing, alias)
        with chdir(self.project):
            command = [
                sys.executable,
                "-I",
                "-B",
                "-c",
                "import os; os.unlink('alias')",
            ]
            self.assertEqual(run("lake", command, self.env, self.root), 0)
        self.assertFalse(alias.exists())
        self.clean("--project", str(self.project), "--apply")
        self.assertEqual(existing.read_bytes(), b"shared")

    def test_redirection_is_never_an_authorization(self) -> None:
        build = self.project / ".lake" / "build"
        build.mkdir(parents=True)
        file = build / "precious"
        file.touch()
        record = ledger(self.root, self.project)
        record.write_text(
            json.dumps(
                {"project": str(self.prefix), "entries": lake_entries(self.project)}
            ),
            encoding="utf-8",
        )
        self.assertIn("Invalid Lake inventory", self.clean())
        with self.assertRaisesRegex(SystemExit, "does not match"):
            self.clean("--project", str(self.project), "--apply")
        self.assertTrue(file.exists())

    def test_leading_directory_option_and_hard_link(self) -> None:
        command = ["lake", f"--dir={self.project}", "build"]
        build = self.project / ".lake" / "build"
        build.mkdir(parents=True)
        existing = self.project / "personal"
        existing.write_bytes(b"preserve")
        with patch(
            "subprocess.call",
            side_effect=lambda *a, **k: os.link(existing, build / "alias"),
        ):
            run("lake", command, self.env, self.root)
        self.assertIn(str(build), self.clean())
        self.clean("--project", str(self.project), "--apply")
        self.assertEqual((build / "alias").read_bytes(), b"preserve")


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
        self.assertEqual(recipe.name, "venv-lean4")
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
        record = json.loads(journal.read_text())
        self.assertEqual(record["project"], str(project))
        entries = record["entries"]
        self.assertEqual(set(entries), {".lake/build/new", ".lake/build/edit"})
        entries[str(outside)] = entries[".lake/build/new"]
        journal.write_text(json.dumps(record))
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
