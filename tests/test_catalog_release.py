"""Inspect a single approved artifact against simulated index replies."""

import io
import json
import os
import shutil
import ssl
import subprocess
import tempfile
import textwrap
import unittest
import urllib.error
import zipfile
from contextlib import chdir
from email.message import Message
from pathlib import Path
from unittest.mock import call, patch
from urllib.response import addinfourl

from scripts import catalog
from venv_recipes.wheel import digest, pack, wheel_name

PROJECT = "venv-demo"
VERSION = "1.2.3.post2"
PLAN = (PROJECT, VERSION)
WORKFLOWS = Path(__file__).resolve().parents[1] / ".github/workflows"


class CatalogReleaseTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(chdir(tmp.name))
        self.directory = Path("candidate")
        self.directory.mkdir()
        self.wheel = self.directory / wheel_name(*PLAN)
        self.info = "venv_demo-" + VERSION + ".dist-info"
        self.files = {
            f"{self.info}/METADATA": f"Name: {PROJECT}\nVersion: {VERSION}\n".encode(),
            f"{self.info}/WHEEL": b"Tag: py3-none-any\nRoot-Is-Purelib: true\n",
        }
        original = pack(self.files.copy(), self.info)
        self.wheel.write_bytes(original)
        self.sha = digest(original)
        self.pin = Path("recipes/demo/requirements.txt")
        self.pin.parent.mkdir(parents=True)
        self.pin.write_text(f"{PROJECT}=={VERSION} --hash=sha256:{self.sha}\n")
        self.test = call(catalog.TEST, *PLAN)
        self.production = call(catalog.PRODUCTION, *PLAN)

    def inspect(self, mode: str) -> dict[str, str]:
        return catalog.inspect(self.directory, "demo", *PLAN, mode)

    def test_stage_does_not_depend_on_production(self) -> None:
        with patch.object(
            catalog, "published", side_effect=[None, TimeoutError()]
        ) as index:
            self.assertEqual(
                self.inspect("stage"), {"expected": self.sha, "testpypi": "missing"}
            )
            self.assertEqual(index.call_args_list, [self.test])

    def test_preview_release_retry_and_manual_promotion(self) -> None:
        for mode, staged, production in [
            ("preview", None, None),
            ("release", self.sha, None),
            ("release", self.sha, self.sha),
            ("promote", self.sha, None),
        ]:
            with (
                self.subTest(mode=mode, staged=staged, production=production),
                patch.object(
                    catalog, "published", side_effect=[staged, production]
                ) as index,
            ):
                self.assertEqual(
                    self.inspect(mode),
                    {
                        "expected": self.sha,
                        "testpypi": "present" if staged else "missing",
                        "pypi": "present" if production else "missing",
                    },
                )
                self.assertEqual(index.call_args_list, [self.test, self.production])

    def test_conflicts_and_unstaged_promotion_stop_before_upload(self) -> None:
        with patch.object(
            catalog, "published", side_effect=[None, "b" * 64, self.sha, "b" * 64]
        ):
            with self.assertRaisesRegex(ValueError, "TestPyPI"):
                self.inspect("promote")
            for mode in ("stage", "release"):
                with self.assertRaisesRegex(ValueError, "Conflicting"):
                    self.inspect(mode)

    def test_only_the_owning_recipe_can_authorize_an_artifact(self) -> None:
        other = Path("recipes/other")
        other.mkdir()
        self.pin.rename(other / "requirements.txt")
        with patch.object(catalog, "published", side_effect=AssertionError):
            for wrong in (None, "different\n"):
                if wrong:
                    self.pin.write_text(wrong)
                with self.assertRaisesRegex(ValueError, "pin"):
                    self.inspect("stage")
            self.pin.unlink()
            self.pin.symlink_to((other / "requirements.txt").resolve())
            with self.assertRaisesRegex(ValueError, "pin"):
                self.inspect("stage")

    def test_reject_foreign_files_or_metadata_before_any_network_call(self) -> None:
        with patch.object(catalog, "published", side_effect=AssertionError):
            for member, data in [
                ("METADATA", b"Name: other\nVersion: 1.0"),
                ("METADATA", self.files[f"{self.info}/METADATA"] + b"name: ignored\n"),
                ("WHEEL", b"Root-Is-Purelib: false\nTag: py3-none-any\n"),
                ("WHEEL", b"Root-Is-Purelib: true\nTag: py3-none-win_amd64\n"),
            ]:
                altered = {**self.files, f"{self.info}/{member}": data}
                self.wheel.write_bytes(pack(altered, self.info))
                with self.assertRaisesRegex(ValueError, "Metadata|pure Python"):
                    self.inspect("stage")
            self.wheel.write_bytes(b"bad")
            with self.assertRaises(zipfile.BadZipFile):
                self.inspect("stage")
            self.wheel.unlink()
            with self.assertRaisesRegex(ValueError, "single"):
                self.inspect("stage")
            self.wheel.symlink_to(self.pin.resolve())
            with self.assertRaisesRegex(ValueError, "single"):
                self.inspect("stage")
            self.wheel.unlink()
            self.wheel.write_bytes(pack(self.files.copy(), self.info))
            (self.directory / "another.whl").touch()
            with self.assertRaisesRegex(ValueError, "single"):
                self.inspect("stage")

    def test_invalid_plan(self) -> None:
        for project, version in (
            ("venv-recipes", VERSION),
            ("../demo", VERSION),
            (PROJECT, "1.0\n"),
        ):
            with self.assertRaisesRegex(ValueError, "Invalid"):
                catalog.inspect_wheel(self.directory, project, version)
        with self.assertRaisesRegex(ValueError, "directory"):
            catalog.check_pin("../demo", *PLAN, self.sha)
        with self.assertRaisesRegex(ValueError, "mode"):
            self.inspect("all")

    def test_index_validation(self) -> None:
        url = f"https://{catalog.TEST}/pypi/{PROJECT}/{VERSION}/json"
        item = {
            "filename": self.wheel.name,
            "yanked": False,
            "digests": {"sha256": self.sha},
        }
        with patch("urllib.request.urlopen") as http:
            for code, destination in (
                (404, url),
                (503, url),
                (404, "https://other.invalid"),
            ):
                http.side_effect = urllib.error.HTTPError(
                    destination, code, "", Message(), None
                )
                if code == 404 and destination == url:
                    self.assertIsNone(catalog.published(catalog.TEST, *PLAN))
                else:
                    with self.assertRaises(urllib.error.HTTPError):
                        catalog.published(catalog.TEST, *PLAN)
            http.side_effect = None
            for files in (
                [],
                [item, item],
                [dict(item, yanked=True)],
                [dict(item, filename="other.whl")],
                [dict(item, digests={"sha256": "bad"})],
            ):
                data = json.dumps({"urls": files}).encode()
                http.return_value = addinfourl(io.BytesIO(data), Message(), url)
                with self.assertRaises(ValueError):
                    catalog.published(catalog.TEST, *PLAN)
            data = json.dumps({"urls": [item]}).encode()
            http.return_value = addinfourl(
                io.BytesIO(data), Message(), "https://other.invalid"
            )
            with self.assertRaisesRegex(ValueError, "redirect"):
                catalog.published(catalog.TEST, *PLAN)
            http.return_value = addinfourl(io.BytesIO(data), Message(), url)
            self.assertEqual(catalog.published(catalog.TEST, *PLAN), self.sha)

    def test_readback_waits_for_replication_but_stops_on_conflict(self) -> None:
        error = urllib.error.HTTPError("https://example.org", 503, "", Message(), None)
        self.addCleanup(error.close)
        with (
            patch.object(
                catalog,
                "published",
                side_effect=[error, None, TimeoutError(), self.sha],
            ) as index,
            patch("time.sleep") as sleep,
        ):
            catalog.confirm("testpypi", *PLAN, self.sha)
            self.assertEqual(index.call_args_list, [self.test] * 4)
            self.assertEqual(sleep.call_count, 3)
        with (
            patch.object(catalog, "published", return_value=None) as index,
            patch("time.sleep"),
        ):
            with self.assertRaisesRegex(ValueError, "expected"):
                catalog.confirm("pypi", *PLAN, "invalid")
            index.assert_not_called()
            with self.assertRaisesRegex(RuntimeError, "confirm"):
                catalog.confirm("pypi", *PLAN, self.sha)
            self.assertEqual(index.call_count, len(catalog.DELAYS))
            index.reset_mock()
            index.return_value = "b" * 64
            with self.assertRaisesRegex(ValueError, "Conflicting"):
                catalog.confirm("pypi", *PLAN, self.sha)
            self.assertEqual(index.call_args_list, [self.production])

    def test_slow_visibility_has_a_bounded_retry_window(self) -> None:
        elapsed = 0.0
        checks: list[float] = []

        def wait(seconds: float) -> None:
            nonlocal elapsed
            elapsed += seconds

        def visible(*args: str) -> str | None:
            checks.append(elapsed)
            return self.sha if elapsed >= 75 else None

        with (
            patch("time.monotonic", side_effect=lambda: elapsed),
            patch("time.sleep", side_effect=wait),
            patch.object(catalog, "published", side_effect=visible) as index,
        ):
            catalog.confirm("testpypi", *PLAN, self.sha)
            self.assertEqual(checks, [0, 2, 6, 14, 30, 60, 90])
            index.reset_mock()
            elapsed = 0.0
            index.side_effect = lambda *args: wait(catalog.REQUEST_TIMEOUT)
            with self.assertRaisesRegex(RuntimeError, "verification job"):
                catalog.confirm("testpypi", *PLAN, self.sha)
            self.assertLessEqual(elapsed, catalog.CONFIRM_BUDGET)
            self.assertLess(index.call_count, len(catalog.DELAYS))

    def test_readback_does_not_retry_certificate_errors(self) -> None:
        error = urllib.error.URLError(ssl.SSLCertVerificationError("Bad certificate"))
        with (
            patch.object(catalog, "published", side_effect=error) as index,
            self.assertRaises(urllib.error.URLError),
        ):
            catalog.confirm("testpypi", *PLAN, self.sha)
        index.assert_called_once()


class PublishingCredentialsTests(unittest.TestCase):
    def test_only_named_environment_tokens_reach_their_upload_steps(self) -> None:
        caller = (WORKFLOWS / "publish.yml").read_text()
        call = caller.split("\n  catalog:\n", 1)[1].split("\n  publish:\n", 1)[0]
        workflow = (WORKFLOWS / "catalog.yml").read_text()
        contract, jobs = workflow.split("\njobs:\n", 1)
        self.assertNotIn("secrets: inherit", call)
        for index in ("testpypi", "pypi"):
            with self.subTest(index=index):
                secret = index.upper() + "_API_TOKEN"
                reference = "${{ secrets." + secret + " }}"
                self.assertIn(f"      {secret}: {reference}\n", call)
                self.assertIn(f"      {secret}:\n        required: true", contract)
                job = jobs.split(f"  {index}:\n", 1)[1].split(
                    f"\n  verify-{index}:\n", 1
                )[0]
                self.assertIn(f"name: catalog-{index}\n", job)
                self.assertIn("permissions: {}", job)
                self.assertNotIn("actions/checkout@", job)
                self.assertIn("password: " + reference, job)
                self.assertEqual(jobs.count(reference), 1)


@unittest.skipUnless(shutil.which("jq") and shutil.which("bash"), "Needs jq and bash")
class MergeTests(unittest.TestCase):
    def test_only_the_merged_tip_into_this_repository_counts(self) -> None:
        workflow = (WORKFLOWS / "publish.yml").read_text()
        script = (
            workflow.split("id: merge\n", 1)[1]
            .split("run: |\n", 1)[1]
            .split("\n      - name:", 1)[0]
        )
        repo = "owner/project"
        sha = "a" * 40
        base = {"ref": "main", "repo": {"full_name": repo}}
        merged = {"merged_at": "2026-01-01", "base": base, "merge_commit_sha": sha}
        for data, expected in (
            ([], "false"),
            ([{**merged, "merged_at": None}], "false"),
            ([{**merged, "merge_commit_sha": "b" * 40}], "false"),
            ([{**merged, "base": {**base, "ref": "dev"}}], "false"),
            (
                [{**merged, "base": {**base, "repo": {"full_name": "other/repo"}}}],
                "false",
            ),
            ([merged], "true"),
        ):
            with self.subTest(data=data), tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp) / "output"
                subprocess.run(
                    [
                        "bash",
                        "-c",
                        'gh() { printf "%s\\n" "[]" "$RESPONSE"; }\n'
                        + textwrap.dedent(script),
                    ],
                    env={
                        "PATH": os.environ["PATH"],
                        "GITHUB_REPOSITORY": repo,
                        "GITHUB_SHA": sha,
                        "GITHUB_OUTPUT": str(out),
                        "RESPONSE": json.dumps(data),
                    },
                    check=True,
                )
                self.assertEqual(out.read_text().strip(), "merged=" + expected)
