"""Exercise release choices and changes between real Git trees, without credentials."""

import os
import tempfile
import unittest
from contextlib import chdir
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from scripts import catalog, release
from venv_recipes import GitHubReleases, Manager, Package, Runtime, SDKTemplate
from venv_recipes.loader import load
from venv_recipes.manager import render_manager
from venv_recipes.wheel import digest

MAIN = release.MAIN
TAG = "refs/tags/demo-v1.2.3.post1"
DEMO = Path("recipes/demo/recipe.py")
PROJECT = "venv-demo"
PLAN = {"recipe": "demo", "project": PROJECT, "version": "1.2.3.post1"}


class ReleaseTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(chdir(tmp.name))
        release.git("init", "-b", "main", "-q")
        release.git("config", "user.name", "Test")
        release.git("config", "user.email", "test@example.org")
        release.git("config", "commit.gpgsign", "false")
        self.package = Package(
            PROJECT,
            "1.2.3",
            "MIT",
            Manager(
                GitHubReleases("example/demo"),
                {"linux_x86_64": SDKTemplate("demo.zip", "demo", ("demo",))},
            ),
            Runtime(),
            revision=1,
            readme="Demo\n",
        )
        self.sha = self.write(self.package)
        self.initial = self.commit()

    def write(self, package: Package, path: Path = DEMO) -> str:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            "from venv_recipes import GitHubReleases, Manager, Package, Runtime, SDKTemplate\n"
            f"recipe = {package!r}\n"
        )
        _, data = render_manager(package)
        sha = digest(data)
        path.with_name("requirements.txt").write_text(
            f"{package.name}=={package.wheel_version} --hash=sha256:{sha}\n"
        )
        return sha

    def commit(self) -> str:
        release.git("add", "-A")
        release.git("commit", "-qm", "Test")
        release.git("update-ref", "refs/remotes/origin/main", "HEAD")
        return release.git("rev-parse", "HEAD")

    def test_select_only_changed_bytes_and_never_execute_the_old_recipe(self) -> None:
        self.assertEqual(release.plan(release.ZERO, MAIN), [PLAN])
        DEMO.write_text("raise AssertionError('untrusted old code')")
        before = self.commit()
        self.write(self.package)
        self.commit()
        DEMO.write_text(DEMO.read_text() + "# Comment only\n")
        DEMO.with_name("README.md").write_text("Demo\n")
        Path("README.md").write_text("Catalog guide")
        self.commit()
        with patch("urllib.request.urlopen", side_effect=AssertionError):
            self.assertEqual(release.plan(before, MAIN), [])
            self.assertEqual(release.plan(self.initial, MAIN), [])
        second = Path("recipes/second/recipe.py")
        self.write(replace(self.package, name="venv-second"), second)
        self.commit()
        self.write(replace(self.package, revision=2))
        self.commit()
        self.assertEqual(
            release.plan(before, MAIN),
            [
                dict(PLAN, version="1.2.3.post2"),
                dict(PLAN, recipe="second", project="venv-second"),
            ],
        )
        DEMO.unlink()
        self.commit()
        self.assertEqual([p["recipe"] for p in release.plan(before, MAIN)], ["second"])

    def test_description_change_requires_version_even_after_updating_pin(self) -> None:
        DEMO.with_name("README.md").write_text("New text")
        self.write(load(DEMO))
        self.commit()
        with self.assertRaisesRegex(ValueError, "version or revision"):
            release.plan(self.initial, MAIN)
        self.write(replace(load(DEMO), revision=2))
        self.commit()
        self.assertEqual(
            release.plan(self.initial, MAIN), [dict(PLAN, version="1.2.3.post2")]
        )

    def test_shared_runtime_drift_reports_every_affected_manager(self) -> None:
        self.write(
            replace(self.package, name="venv-second"), Path("recipes/other/recipe.py")
        )
        base = self.commit()
        with (
            patch.object(
                release, "render_manager", return_value=("new.whl", b"changed")
            ),
            self.assertRaises(ValueError) as error,
        ):
            release.plan(base, MAIN)
        self.assertIn(PROJECT, str(error.exception))
        self.assertIn("venv-second", str(error.exception))

    def test_bad_pin_duplicate_project_and_local_only(self) -> None:
        self.write(replace(self.package, local_only=True))
        self.assertEqual(release.plan(release.ZERO, MAIN), [])
        self.write(self.package)
        lock = DEMO.with_name("requirements.txt")
        lock.write_text("wrong")
        with self.assertRaisesRegex(ValueError, "pin"):
            release.plan(self.initial, MAIN)
        self.write(self.package)
        self.write(self.package, Path("recipes/second/recipe.py"))
        with self.assertRaisesRegex(ValueError, "Multiple"):
            release.plan(self.initial, MAIN)

    def test_a_recipe_tag_does_not_execute_unrelated_recipes(self) -> None:
        other = Path("recipes/another/recipe.py")
        other.parent.mkdir()
        other.write_text("raise AssertionError('not the tagged recipe')")
        self.assertEqual(release.plan(release.ZERO, TAG), [PLAN])

    def test_immutable_tags_on_main_only(self) -> None:
        self.assertEqual(release.plan(release.ZERO, TAG), [PLAN])
        for before, ref in [
            (self.initial, TAG),
            ("wrong", MAIN),
            (release.ZERO, "refs/heads/dev"),
            (release.ZERO, "refs/tags/demo-v2.0"),
            (release.ZERO, "refs/tags/absent-v1.2"),
        ]:
            with self.subTest(ref=ref), self.assertRaises(ValueError):
                release.plan(before, ref)
        DEMO.write_text(DEMO.read_text() + "# unchanged\n")
        self.commit()
        with self.assertRaisesRegex(ValueError, "changed"):
            release.plan(release.ZERO, TAG)

    def test_promote_one_exact_eligible_release_on_main(self) -> None:
        selector = PROJECT + "==1.2.3.post1"
        self.assertEqual(release.plan(release.ZERO, MAIN, selector), [PLAN])
        for before, ref, spec in [
            (self.initial, MAIN, selector),
            (release.ZERO, TAG, selector),
            (release.ZERO, MAIN, PROJECT),
            (release.ZERO, MAIN, PROJECT + "==1.2.3"),
        ]:
            with self.assertRaises(ValueError):
                release.plan(before, ref, spec)

    def test_intent(self) -> None:
        for setting, merged, message, expected in [
            ("true", True, "Merged", "release"),
            ("true", True, "Patch [TestPyPI-only] (#7)", "stage"),
            ("true", True, "", "stage"),
            ("true", False, "Direct push", "preview"),
            ("false", True, "Merged", "preview"),
            ("", False, "Push", "trusted"),
        ]:
            with self.subTest(expected=expected):
                self.assertEqual(
                    release.intent("push", MAIN, setting, merged, message, ""), expected
                )
        dispatch = "workflow_dispatch"
        exact = PROJECT + "==1.2.3.post1"
        self.assertEqual(
            release.intent(dispatch, MAIN, "true", False, "", exact), "promote"
        )
        for setting in ["true", "false", ""]:
            self.assertEqual(
                release.intent(dispatch, MAIN, setting, False, "", ""), "preview"
            )
        for event, ref, setting, selector in [
            (dispatch, MAIN, "false", exact),
            (dispatch, MAIN, "", exact),
            (dispatch, TAG, "true", exact),
            ("push", MAIN, "true", exact),
            ("push", MAIN, "yes", ""),
            ("push", TAG, "true", ""),
            ("pull_request", MAIN, "", ""),
        ]:
            with self.assertRaises(ValueError):
                release.intent(event, ref, setting, False, "", selector)

    def test_prepare_validates_new_releases_and_rehearsals_but_skips_retries(
        self,
    ) -> None:
        for mode, staged, live in [
            ("stage", None, True),
            ("release", self.sha, False),
            ("preview", self.sha, True),
            ("promote", self.sha, False),
        ]:
            output = Path(mode)
            with (
                self.subTest(mode=mode),
                patch.object(catalog, "published", return_value=staged) as index,
                patch.object(release, "resolve_sdks", return_value=[]) as resolve,
            ):
                kind = release.prepare(self.package, "demo", mode, output, MAIN, set())
                self.assertEqual(kind, "candidate")
                self.assertEqual(resolve.called, live)
                index.assert_called_once_with(
                    catalog.TEST, PROJECT, self.package.wheel_version
                )
                self.assertEqual(
                    catalog.inspect_wheel(output, PROJECT, self.package.wheel_version),
                    self.sha,
                )

    def test_prepare_never_promotes_unstaged_or_conflicting_bytes(self) -> None:
        with (
            patch.object(catalog, "published", side_effect=[None, "b" * 64]),
            patch.object(release, "resolve_sdks", side_effect=AssertionError),
        ):
            for mode in ("promote", "stage"):
                with self.assertRaises(ValueError):
                    release.prepare(self.package, "demo", mode, Path(mode), MAIN, set())

    def test_trusted_publishing_remains_an_explicit_fork_choice(self) -> None:
        with (
            patch.object(
                catalog, "published", side_effect=[None, None, self.sha, self.sha, None]
            ),
            patch.object(release, "resolve_sdks", return_value=[]) as resolve,
        ):
            for label, ref, enabled, expected in [
                ("disabled", MAIN, set(), "candidate"),
                ("initial", MAIN, {PROJECT}, "publish"),
                ("retry", MAIN, {PROJECT}, "unchanged"),
                ("tagged", TAG, set(), "publish"),
            ]:
                with self.subTest(label=label):
                    self.assertEqual(
                        release.prepare(
                            self.package, "demo", "trusted", Path(label), ref, enabled
                        ),
                        expected,
                    )
            self.assertEqual(resolve.call_count, 2)

    def test_main_writes_stage_plan_and_rejects_identity_changes(self) -> None:
        env = {
            "PUSH_BEFORE": release.ZERO,
            "GITHUB_REF": MAIN,
            "GITHUB_OUTPUT": "out",
            "GITHUB_EVENT_NAME": "push",
            "MERGED": "true",
            "PUBLISH_ON_MERGE": "true",
            "COMMIT_MESSAGE": "Merge [testpypi-only]",
        }
        with patch.dict(os.environ, env):
            release.main()
        self.assertIn("mode=stage", Path("out").read_text())
        with (
            patch.dict(
                os.environ,
                {
                    "GITHUB_REF": MAIN,
                    "RECIPE": "demo",
                    "PROJECT": PROJECT,
                    "VERSION": "2.0",
                },
            ),
            self.assertRaisesRegex(ValueError, "identity"),
        ):
            release.main()
