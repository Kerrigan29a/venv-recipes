"""Catalog releases are checked using synthetic archives and simulated index replies."""

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import textwrap
import unittest
import urllib.error
import zipfile
from email.message import Message
from pathlib import Path
from unittest.mock import call, patch

from scripts import catalog

PROJECT = "local-demo"
VERSION = "1.2.3.post2"
TARGETS = "win_amd64,macosx_13_0_arm64"
PLAN = (PROJECT, VERSION, TARGETS)
WORKFLOWS = Path(__file__).resolve().parents[1] / ".github/workflows"


class CatalogReleaseTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.artifact = self.root / "candidate"
        self.artifact.mkdir()
        self.first, self.second = sorted(catalog.filenames(*PLAN))
        self.files = {}
        for name in (self.first, self.second):
            path = self.artifact / name
            self.write_wheel(path, PROJECT)
            self.files[name] = hashlib.sha256(path.read_bytes()).hexdigest()
        self.partial = {self.first: self.files[self.first]}

    def write_wheel(self, path: Path, project: str) -> None:
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr(
                f"local_demo-{VERSION}.dist-info/METADATA",
                f"Metadata-Version: 2.4\nName: {project}\nVersion: {VERSION}\n\n",
            )
            archive.writestr("payload", path.name)

    def test_preview_reads_both_indexes_and_emits_full_set(self) -> None:
        output = self.root / "out"
        env = dict(
            PROJECT=PROJECT,
            VERSION=VERSION,
            TARGETS=TARGETS,
            RUNNER_TEMP=str(self.root),
            GITHUB_OUTPUT=str(output),
        )
        with (
            patch.dict(os.environ, env),
            patch("sys.argv", ["catalog", "inspect"]),
            patch.object(catalog, "index_files", side_effect=[{}, {}]) as index,
        ):
            catalog.main()
        lines = dict(line.split("=", 1) for line in output.read_text().splitlines())
        self.assertEqual(lines["testpypi"], "all")
        self.assertEqual(lines["pypi"], "all")
        self.assertEqual(json.loads(lines["expected"]), self.files)
        self.assertEqual(
            index.call_args_list,
            [
                call("test.pypi.org", PROJECT, VERSION),
                call("pypi.org", PROJECT, VERSION),
            ],
        )

    def test_retry_uses_the_same_missing_bytes_for_each_index(self) -> None:
        for index, replies in (
            ("testpypi", [self.partial, self.files]),
            ("pypi", [self.files, self.partial]),
        ):
            with patch.object(catalog, "index_files", side_effect=replies):
                result = catalog.inspect(self.root, *PLAN)
            other = "pypi" if index == "testpypi" else "testpypi"
            self.assertEqual(result[index], "subset")
            self.assertEqual(result[other], "none")
            self.assertEqual(json.loads(result["expected"]), self.files)
            (wheel,) = (self.root / index).iterdir()
            self.assertEqual(wheel.name, self.second)
            self.assertEqual(
                wheel.read_bytes(), (self.artifact / self.second).read_bytes()
            )

    def test_conflicts_stop_before_upload(self) -> None:
        for replies in ([{self.first: "0" * 64}], [{}, {"extra.whl": "a" * 64}]):
            with (
                patch.object(catalog, "index_files", side_effect=replies),
                self.assertRaisesRegex(ValueError, "Conflicting"),
            ):
                catalog.inspect(self.root, *PLAN)

    def test_unexpected_files_and_metadata_stop_before_network(self) -> None:
        path = self.artifact / self.first
        with patch.object(catalog, "index_files") as index:
            with (
                patch.object(catalog, "MAX_UPLOAD", 1),
                self.assertRaisesRegex(ValueError, "size"),
            ):
                catalog.inspect(self.root, *PLAN)
            self.write_wheel(path, "another-project")
            with self.assertRaisesRegex(ValueError, "Metadata"):
                catalog.inspect(self.root, *PLAN)
            path.write_bytes(b"bad")
            with self.assertRaises(zipfile.BadZipFile):
                catalog.inspect(self.root, *PLAN)
            path.unlink()
            with self.assertRaisesRegex(ValueError, "missing"):
                catalog.inspect(self.root, *PLAN)
            path.symlink_to(self.artifact / self.second)
            with self.assertRaisesRegex(ValueError, "Invalid"):
                catalog.inspect(self.root, *PLAN)
            (self.artifact / "other.tar.gz").touch()
            with self.assertRaisesRegex(ValueError, "Unexpected"):
                catalog.inspect(self.root, *PLAN)
            index.assert_not_called()

    def test_invalid_plan(self) -> None:
        for plan in (
            ("wheel-recipes", VERSION, TARGETS),
            ("../demo", VERSION, TARGETS),
            (PROJECT, "1.0\n", TARGETS),
            (PROJECT, VERSION, "linux_x86_64"),
            (PROJECT, VERSION, "win_amd64,win_amd64"),
            (PROJECT, VERSION, "any,win_amd64"),
            (PROJECT, VERSION, ""),
        ):
            with self.assertRaisesRegex(ValueError, "Invalid"):
                catalog.filenames(*plan)

    def test_readback_waits_for_replication(self) -> None:
        error = urllib.error.HTTPError("https://example.org", 503, "", Message(), None)
        self.addCleanup(error.close)
        with (
            patch.object(
                catalog,
                "index_files",
                side_effect=[error, {}, self.partial, self.files],
            ) as index,
            patch("time.sleep") as sleep,
        ):
            catalog.confirm("testpypi", *PLAN, self.files)
            index.assert_called_with("test.pypi.org", PROJECT, VERSION)
            self.assertEqual(sleep.call_count, 3)

    def test_readback_rejects_mismatch_and_times_out_on_incomplete_release(
        self,
    ) -> None:
        with (
            patch.object(catalog, "index_files", return_value=self.partial) as index,
            patch("time.sleep"),
        ):
            with self.assertRaisesRegex(ValueError, "expected"):
                catalog.confirm("pypi", *PLAN, {})
            index.assert_not_called()
            with self.assertRaisesRegex(RuntimeError, "complete"):
                catalog.confirm("pypi", *PLAN, self.files)
            self.assertEqual(index.call_count, len(catalog.DELAYS))
            index.reset_mock()
            index.return_value = {self.first: "b" * 64}
            with self.assertRaisesRegex(ValueError, "Conflicting"):
                catalog.confirm("pypi", *PLAN, self.files)
            index.assert_called_once_with("pypi.org", PROJECT, VERSION)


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
