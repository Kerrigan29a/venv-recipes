import io
import json
import os
import subprocess
import tempfile
import unittest
import urllib.error
import zipfile
from contextlib import chdir
from dataclasses import replace
from email.message import Message
from pathlib import Path
from unittest.mock import patch
from urllib.response import addinfourl

from scripts import release
from venv_recipes import Asset, Package
from venv_recipes.loader import load
from venv_recipes.sources import digest
from venv_recipes.verify import verify

MAIN = release.MAIN
TAG = "refs/tags/demo-v1.2.3.post1"
DEMO = Path("recipes/demo/recipe.py")


class ReleaseTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(chdir(tmp.name))
        release.git("init", "-b", "main", "-q")
        release.git("config", "user.name", "Test")
        release.git("config", "user.email", "test@example.org")
        release.git("config", "commit.gpgsign", "false")
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("demo", b"unexecuted command")
            z.writestr("LICENSE", b"MIT")
        self.raw = archive.getvalue()
        self.asset = Asset(
            "https://example.org/demo.zip", "demo", "LICENSE", digest(self.raw)
        )
        self.package = Package(
            "local-demo", "1.2.3", "MIT", {"macosx_13_0_x86_64": self.asset}, revision=1
        )
        DEMO.parent.mkdir(parents=True)
        DEMO.write_text(
            f"from venv_recipes import Asset, Package\nrecipe = {self.package!r}\n"
        )
        self.initial = self.commit()

    def commit(self) -> str:
        release.git("add", "-A")
        release.git("commit", "-qm", "Test")
        release.git("update-ref", "refs/remotes/origin/main", "HEAD")
        return release.git("rev-parse", "HEAD")

    def test_push_boundaries(self) -> None:
        self.assertEqual(release.changed_recipes(release.ZERO, MAIN), [DEMO])
        Path("README.md").write_text("Documentation")
        other = self.commit()
        self.assertEqual(release.changed_recipes(self.initial, MAIN), [])
        with self.assertRaisesRegex(ValueError, "changed"):
            release.changed_recipes(release.ZERO, TAG)
        second = Path("recipes/second/recipe.py")
        second.parent.mkdir()
        second.write_text("new")
        self.commit()
        DEMO.write_text("modified")
        self.commit()
        self.assertEqual(release.changed_recipes(other, MAIN), [DEMO, second])
        self.assertEqual(release.changed_recipes(release.ZERO, TAG), [DEMO])
        base = release.git("rev-parse", "HEAD")
        DEMO.unlink()
        new = second.parent.rename("recipes/new") / "recipe.py"
        self.commit()
        self.assertEqual(release.changed_recipes(base, MAIN), [new])

    def test_adjacent_readme_and_deleted_recipe(self) -> None:
        readme = DEMO.with_name("README.md")
        readme.write_text("# Demo\n")
        changed = self.commit()
        self.assertEqual(release.changed_recipes(self.initial, MAIN), [DEMO])
        self.assertEqual(load(DEMO.parent), load(DEMO))
        package = load(DEMO)
        self.assertEqual(package.readme, "# Demo\n")
        self.assertEqual(release.platforms(replace(package, local_only=True)), [])
        archive = Path("demo.zip")
        archive.write_bytes(self.raw)
        files = release.build_verified(
            package, list(package.targets), Path("."), Path("out")
        )
        (name,) = files
        wheel = Path("out") / name
        with zipfile.ZipFile(wheel) as z:
            metadata = next(path for path in z.namelist() if path.endswith("/METADATA"))
            self.assertIn(b"# Demo", z.read(metadata))
        with self.assertRaisesRegex(ValueError, "canonical"):
            verify(wheel, archive, "demo", sha256=digest(self.raw), readme="# Other")
        readme.unlink()
        removed = self.commit()
        self.assertEqual(release.changed_recipes(changed, MAIN), [DEMO])
        DEMO.unlink()
        self.commit()
        self.assertEqual(release.changed_recipes(removed, MAIN), [])

    def test_plugin_changes_select_the_owning_recipe(self) -> None:
        plugin = DEMO.with_name("plugin.py")
        plugin.write_text("def run(): pass")
        added = self.commit()
        self.assertEqual(release.changed_recipes(self.initial, MAIN), [DEMO])
        plugin.write_text("def run(): return 0")
        changed = self.commit()
        self.assertEqual(release.changed_recipes(added, MAIN), [DEMO])
        plugin.unlink()
        deleted = self.commit()
        self.assertEqual(release.changed_recipes(changed, MAIN), [DEMO])
        DEMO.with_name("test_recipe.py").write_text("# Test only")
        self.commit()
        self.assertEqual(release.changed_recipes(deleted, MAIN), [])

    def test_immutable_tags_on_main_only(self) -> None:
        self.assertEqual(release.changed_recipes(release.ZERO, TAG), [DEMO])
        self.assertEqual(release.load_recipe(DEMO, TAG), self.package)
        with self.assertRaisesRegex(ValueError, "Expected tag"):
            release.load_recipe(DEMO, "refs/tags/demo-v1.2.3")
        with self.assertRaisesRegex(ValueError, "new recipe"):
            release.changed_recipes(self.initial, TAG)
        release.git("checkout", "-qb", "side")
        DEMO.write_text("modified")
        release.git("commit", "-qam", "Side commit")
        with self.assertRaises(subprocess.CalledProcessError):
            release.changed_recipes(release.ZERO, TAG)

    def test_plan_rejects_duplicate_projects(self) -> None:
        self.assertEqual(
            release.plan(release.ZERO, MAIN),
            [
                {
                    "recipe": "demo",
                    "project": "local-demo",
                    "version": "1.2.3.post1",
                    "targets": "macosx_13_0_x86_64",
                }
            ],
        )
        Path("recipes/duplicate").mkdir()
        Path("recipes/duplicate/recipe.py").write_text(DEMO.read_text())
        self.commit()
        with self.assertRaisesRegex(ValueError, "Multiple recipes"):
            release.plan(release.ZERO, MAIN)

    def test_promote_one_exact_eligible_release_on_main(self) -> None:
        second = Path("recipes/second/recipe.py")
        second.parent.mkdir()
        second.write_text(DEMO.read_text().replace("local-demo", "local-second"))
        self.commit()
        requested = "local-second==1.2.3.post1"
        self.assertEqual(len(release.plan(release.ZERO, MAIN)), 2)
        (selected,) = release.plan(release.ZERO, MAIN, requested)
        self.assertEqual(selected["recipe"], "second")
        for value in ("local-demo", "local-second==1.2.3", "*", requested + "\n"):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "one"):
                release.plan(release.ZERO, MAIN, value)
        for before, ref in [(self.initial, MAIN), (release.ZERO, TAG)]:
            with self.assertRaisesRegex(ValueError, "on main"):
                release.plan(before, ref, requested)
        with patch.object(release, "platforms", return_value=[]):
            with self.assertRaisesRegex(ValueError, "one"):
                release.plan(release.ZERO, MAIN, requested)

    def test_promotion_requires_manual_dispatch_and_active_catalog(self) -> None:
        output = Path("outputs")
        env = {
            "GITHUB_REF": MAIN,
            "GITHUB_EVENT_NAME": "push",
            "GITHUB_OUTPUT": str(output),
            "PUSH_BEFORE": release.ZERO,
            "PROMOTE": "local-demo==1.2.3.post1",
            "PUBLISH_ON_MERGE": "true",
        }
        with patch.dict(os.environ, env):
            with self.assertRaisesRegex(ValueError, "explicit manual"):
                release.main()
            os.environ["GITHUB_EVENT_NAME"] = "workflow_dispatch"
            for value in ("false", ""):
                os.environ["PUBLISH_ON_MERGE"] = value
                with self.assertRaisesRegex(ValueError, "active catalog"):
                    release.main()
            self.assertFalse(output.exists())
            os.environ["PUBLISH_ON_MERGE"] = "true"
            release.main()
            self.assertEqual(
                json.loads(output.read_text().removeprefix("projects=")),
                release.plan(release.ZERO, MAIN),
            )

    def test_prepare_and_promote(self) -> None:
        with (
            patch(
                "urllib.request.OpenerDirector.open",
                side_effect=lambda request, timeout: addinfourl(
                    io.BytesIO(self.raw), Message(), request.full_url, 200
                ),
            ),
            patch.object(release, "published") as index,
        ):
            self.assertEqual(
                release.prepare(self.package, MAIN, set(), Path("preview")), "preview"
            )
            index.assert_not_called()
            index.return_value = {}
            self.assertEqual(
                release.prepare(self.package, MAIN, {"local-demo"}, Path("test")),
                "publish",
            )
            (wheel,) = Path("test").glob("*.whl")
            self.assertEqual(
                wheel.name, "local_demo-1.2.3.post1-py3-none-macosx_13_0_x86_64.whl"
            )
            tested = {wheel.name: digest(wheel.read_bytes())}
            index.side_effect = [tested, {}]
            self.assertEqual(
                release.prepare(self.package, TAG, set(), Path("prod")), "publish"
            )
            self.assertEqual(
                wheel.read_bytes(), (Path("prod") / wheel.name).read_bytes()
            )
            with (
                patch.object(release, "MAX_UPLOAD", 1),
                self.assertRaisesRegex(ValueError, "limit"),
            ):
                release.prepare(self.package, MAIN, set(), Path("large"))

    def test_retry_and_conflicts(self) -> None:
        files = {"first.whl": "a", "second.whl": "b"}
        with patch.object(release, "published") as index:
            index.return_value = {"first.whl": "a"}
            self.assertEqual(
                release.pending(self.package, files, False), {"second.whl"}
            )
            with self.assertRaisesRegex(ValueError, "TestPyPI"):
                release.pending(self.package, files, True)
            index.return_value = files
            self.assertEqual(release.pending(self.package, files, True), set())
            for conflict in ({"first.whl": "other"}, {"unknown.whl": "a"}):
                index.side_effect = [files, conflict]
                with self.assertRaisesRegex(ValueError, "revision"):
                    release.pending(self.package, files, True)

    def test_index_errors(self) -> None:
        url = "https://test.pypi.org/pypi/local-demo/1.2.3.post1/json"
        with patch("urllib.request.urlopen") as http:
            for code in (404, 503):
                http.side_effect = urllib.error.HTTPError(
                    url, code, "", Message(), None
                )
                if code == 404:
                    self.assertEqual(release.published(release.TEST, self.package), {})
                else:
                    with self.assertRaises(urllib.error.HTTPError):
                        release.published(release.TEST, self.package)
            http.side_effect = None
            raw = json.dumps({"urls": [{"filename": "y.whl", "yanked": True}]}).encode()
            http.return_value = addinfourl(io.BytesIO(raw), Message(), url)
            with self.assertRaisesRegex(ValueError, "Yanked"):
                release.published(release.TEST, self.package)
            http.return_value = addinfourl(
                io.BytesIO(raw), Message(), "https://other.example/"
            )
            with self.assertRaisesRegex(ValueError, "redirect"):
                release.published(release.TEST, self.package)


if __name__ == "__main__":
    unittest.main()
