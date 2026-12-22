import io
import json
import subprocess
import tempfile
import unittest
import urllib.error
import zipfile
from contextlib import chdir
from email.message import Message
from pathlib import Path
from unittest.mock import patch
from urllib.response import addinfourl

from scripts import release
from wheel_recipes import Asset, Package
from wheel_recipes.sources import digest

MAIN = release.MAIN
TAG = "refs/tags/demo-v1.2.3.post1"
DEMO = Path("recipes/demo.py")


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
        DEMO.parent.mkdir()
        DEMO.write_text(
            f"from wheel_recipes import Asset, Package\nrecipe = {self.package!r}\n"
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
        second = Path("recipes/second.py")
        second.write_text("new")
        self.commit()
        DEMO.write_text("modified")
        self.commit()
        self.assertEqual(release.changed_recipes(other, MAIN), [DEMO, second])
        self.assertEqual(release.changed_recipes(release.ZERO, TAG), [DEMO])
        base = release.git("rev-parse", "HEAD")
        DEMO.unlink()
        new = second.rename("recipes/new.py")
        self.commit()
        self.assertEqual(release.changed_recipes(base, MAIN), [new])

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
            [{"recipe": "demo", "project": "local-demo"}],
        )
        Path("recipes/duplicate.py").write_text(DEMO.read_text())
        self.commit()
        with self.assertRaisesRegex(ValueError, "Multiple recipes"):
            release.plan(release.ZERO, MAIN)

    def test_prepare_and_promote(self) -> None:
        with (
            patch(
                "urllib.request.urlopen",
                side_effect=lambda url, timeout: addinfourl(
                    io.BytesIO(self.raw), Message(), url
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
        with patch("urllib.request.urlopen") as http:
            for code in (404, 503):
                http.side_effect = urllib.error.HTTPError(
                    "https://example.org", code, "", Message(), None
                )
                if code == 404:
                    self.assertEqual(release.published(release.TEST, self.package), {})
                else:
                    with self.assertRaises(urllib.error.HTTPError):
                        release.published(release.TEST, self.package)
            http.side_effect = None
            raw = json.dumps({"urls": [{"filename": "y.whl", "yanked": True}]}).encode()
            http.return_value = io.BytesIO(raw)
            with self.assertRaisesRegex(ValueError, "Yanked"):
                release.published(release.TEST, self.package)


if __name__ == "__main__":
    unittest.main()
